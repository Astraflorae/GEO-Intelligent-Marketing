import socket
import time

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.config import settings
from app.diagnosis.evaluate import evaluate
from app.diagnosis.fetch import FetchResult, SafeFetcher, UnsafeTarget, ensure_public, is_public_ip
from app.diagnosis.render import RENDER_SLOTS, PlaywrightRenderer, RenderResult, browser_request_decision
from app.diagnosis.rules import DISCLAIMER, POINTS
from app.main import app
import ipaddress

client = TestClient(app)
RICH_PAGE = """<!doctype html>
<html lang="zh-CN"><head>
<title>见引诊所官网</title>
<meta name="description" content="这是一家提供儿童齿科和涂氟服务的诊所简介。">
<script type="application/ld+json">
{"@context":"https://schema.org","@graph":[
 {"@type":"WebSite","name":"见引诊所","url":"https://fixture.test/"},
 {"@type":"Dentist","name":"见引诊所","url":"https://fixture.test/","telephone":"0571-0000","address":"杭州"}
]}
</script>
</head><body>
<h1>儿童齿科</h1>
<p>价格 128 元。正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文正文</p>
<h2>服务</h2>
<ul><li>涂氟</li></ul>
</body></html>
"""


def setup_module() -> None:
    command.upgrade(Config("alembic.ini"), "head")


class MapFetcher:
    def __init__(self, pages: dict[str, FetchResult]) -> None:
        self.pages = pages

    def get(self, url: str) -> FetchResult:
        return self.pages.get(url, FetchResult(url=url, status_code=404, body="missing"))


def _page(url: str, status: int, body: str, content_type: str) -> FetchResult:
    return FetchResult(url=url, final_url=url if status == 200 else "", status_code=status, headers={"content-type": content_type}, body=body)


def test_weights_cover_one_hundred() -> None:
    assert sum(POINTS.values()) == 100
    assert POINTS["structure"] == 10
    assert POINTS["schema"] == 14
    assert POINTS["citability"] == 10


def test_private_targets_are_refused_before_connection() -> None:
    assert is_public_ip(ipaddress.ip_address("8.8.8.8"))
    for target in ("http://127.0.0.1/", "http://10.1.2.3/", "http://192.168.0.8/", "http://169.254.169.254/", "http://[::1]/", "http://localhost/", "file:///etc/passwd"):
        try:
            ensure_public(target)
        except UnsafeTarget:
            continue
        raise AssertionError(target)


def test_fixture_page_score_is_explainable_and_optional_files_are_not_access_failures() -> None:
    root = "https://fixture.test"
    result = evaluate(
        f"{root}/",
        MapFetcher(
            {
                f"{root}/": _page(f"{root}/", 200, RICH_PAGE, "text/html"),
                f"{root}/robots.txt": _page(f"{root}/robots.txt", 404, "missing", "text/plain"),
                f"{root}/llms.txt": _page(f"{root}/llms.txt", 404, "missing", "text/plain"),
                f"{root}/sitemap.xml": _page(f"{root}/sitemap.xml", 200, "<urlset></urlset>", "application/xml"),
            }
        ),
    )
    by_key = {item.key: item for item in result.checks}
    assert result.score == 94, [(item.key, item.status, item.score, item.summary) for item in result.checks]
    assert by_key["llms"].status == "warn"
    assert "不能解释为" in by_key["llms"].detail
    assert "默认允许" in by_key["robots"].summary
    assert by_key["ai_crawlers"].status == "pass"
    assert DISCLAIMER in result.summary
    assert all(item.evidence for item in result.checks)


def test_dns_failure_is_unable_for_every_fetch() -> None:
    class DnsFetcher:
        def get(self, url: str) -> FetchResult:
            return FetchResult(url=url, error="域名没有解析结果。", error_kind="dns")

    result = evaluate("https://nanshan.example/", DnsFetcher())
    assert {item.status for item in result.checks} == {"unable"}
    llms = next(item for item in result.checks if item.key == "llms")
    assert "不能说明网站无法被访问" in llms.detail


def test_robots_disallow_is_a_crawler_rule_not_a_down_site() -> None:
    root = "https://blocked.test"
    robots = "User-agent: *\nDisallow: /\n"
    result = evaluate(
        f"{root}/",
        MapFetcher(
            {
                f"{root}/": _page(f"{root}/", 200, RICH_PAGE, "text/html"),
                f"{root}/robots.txt": _page(f"{root}/robots.txt", 200, robots, "text/plain"),
                f"{root}/llms.txt": _page(f"{root}/llms.txt", 404, "", "text/plain"),
                f"{root}/sitemap.xml": _page(f"{root}/sitemap.xml", 404, "", "text/plain"),
            }
        ),
    )
    crawlers = next(item for item in result.checks if item.key == "ai_crawlers")
    reach = next(item for item in result.checks if item.key == "reachability")
    assert crawlers.status == "fail"
    assert crawlers.score == 0
    assert reach.status == "pass"


def test_private_url_is_rejected_and_report_is_stored(example_site) -> None:
    engine = create_engine(settings.database_url)
    with engine.connect() as connection:
        merchants_before = connection.execute(text("select count(*) from merchants")).scalar_one()
        tasks_before = connection.execute(text("select count(*) from monitoring_tasks")).scalar_one()
    refused = client.post("/api/diagnosis/reports", json={"url": "http://127.0.0.1/"})
    assert refused.status_code == 422

    created = client.post("/api/diagnosis/reports", json={"merchant_id": "00000000-0000-4000-8000-000000000003", "url": "https://example.com/"})
    assert created.status_code == 201, created.text
    report_id = created.json()["id"]
    body = {}
    for _ in range(120):
        body = client.get(f"/api/diagnosis/reports/{report_id}").json()
        if body["status"] != "running":
            break
        time.sleep(0.5)
    assert body["status"] == "completed", body
    assert body["merchant_name"] == "澄明口腔"
    assert body["rule_version"] == "jianyin-geo-tech-v1"
    assert "不等于真实 AI 推荐率" in body["summary"]
    https = next(item for item in body["checks"] if item["key"] == "https")
    llms = next(item for item in body["checks"] if item["key"] == "llms")
    meta = next(item for item in body["checks"] if item["key"] == "meta")
    assert https["status"] == "pass"
    assert llms["status"] in {"warn", "pass"}
    assert "无法访问网站" not in llms["summary"] or "不能" in llms["detail"]
    assert "Example" in str(meta["evidence"])
    assert body["extract_mode"] == "static"
    assert body["rule_version"] == "jianyin-geo-tech-v1"

    again = client.post("/api/diagnosis/reports", json={"url": "https://example.com/"})
    assert again.status_code == 201
    second_id = again.json()["id"]
    second = {}
    for _ in range(120):
        second = client.get(f"/api/diagnosis/reports/{second_id}").json()
        if second["status"] != "running":
            break
        time.sleep(0.5)
    compared = client.get("/api/diagnosis/reports/compare", params={"left": report_id, "right": second_id})
    assert compared.status_code == 200
    assert compared.json()["deltas"]

    with engine.begin() as connection:
        connection.execute(text("delete from diagnosis_reports where id in (:left, :right)"), {"left": report_id, "right": second_id})
        merchants_after = connection.execute(text("select count(*) from merchants")).scalar_one()
        tasks_after = connection.execute(text("select count(*) from monitoring_tasks")).scalar_one()
        rivals = connection.execute(text("select count(*) from competitors where merchant_id = '00000000-0000-4000-8000-000000000003'")).scalar_one()
    assert merchants_before == merchants_after
    assert tasks_before == tasks_after
    assert rivals == 2


SHELL_PAGE = """<!doctype html><html><head><title>壳</title></head><body>
<noscript>We're sorry but demo doesn't work properly without JavaScript enabled.</noscript>
<div id=app></div><script>window["webpackJsonp"]=[]</script>
</body></html>"""

RENDERED_PAGE = """<!doctype html><html><head>
<title>海底捞品牌介绍</title>
<meta name="description" content="这是渲染后的品牌介绍，用来核对原有评分规则。">
</head><body><div id=app>
<h3>中国</h3>
<p>海底捞品牌于1994年创始于四川简阳。""" + ("正文" * 120) + """</p>
<ul><li>门店 1300</li></ul>
</div></body></html>"""


class BoomRenderer:
    def render(self, url: str) -> RenderResult:
        raise AssertionError(url)


class FixedRenderer:
    def __init__(self, html: str) -> None:
        self.html = html
        self.calls = 0

    def render(self, url: str) -> RenderResult:
        self.calls += 1
        return RenderResult(ok=True, html=self.html, final_url=url, elapsed_ms=25, browser="fake")


def _bundle(html: str) -> MapFetcher:
    root = "https://fixture.test"
    return MapFetcher(
        {
            f"{root}/": _page(f"{root}/", 200, html, "text/html"),
            f"{root}/robots.txt": _page(f"{root}/robots.txt", 404, "missing", "text/plain"),
            f"{root}/llms.txt": _page(f"{root}/llms.txt", 404, "missing", "text/plain"),
            f"{root}/sitemap.xml": _page(f"{root}/sitemap.xml", 200, "<urlset></urlset>", "application/xml"),
        }
    )


def test_long_page_is_not_sent_to_the_browser() -> None:
    result = evaluate("https://fixture.test/", _bundle(RICH_PAGE + "<div id=app></div>"), renderer=BoomRenderer())
    assert result.extract_mode == "static"
    assert result.score == 94


def test_rendered_dom_keeps_the_original_rules() -> None:
    renderer = FixedRenderer(RENDERED_PAGE)
    result = evaluate("https://fixture.test/", _bundle(SHELL_PAGE), renderer=renderer)
    by_key = {item.key: item for item in result.checks}
    assert renderer.calls == 1
    assert result.extract_mode == "rendered"
    assert by_key["citability"].score == 10
    assert by_key["citability"].status == "pass"
    assert "1994" in str(by_key["citability"].evidence)
    assert by_key["structure"].score == 0
    assert by_key["structure"].evidence["H1数量"] == 0
    assert by_key["structure"].evidence["H2数量"] == 0
    assert by_key["schema"].score == 0
    assert by_key["schema"].status == "warn"
    assert "Playwright" in str(by_key["citability"].evidence["提取方式"])
    compared = {item["项目"]: item for item in result.extract_evidence["对比"]}
    assert compared["内容可引用性"]["静态分"] == 0
    assert compared["内容可引用性"]["渲染分"] == 10
    assert compared["标题结构"]["渲染分"] == 0
    assert compared["Schema.org"]["渲染分"] == 0
    assert result.extract_evidence["静态文本单位"] < 40
    assert "原有规则" in result.summary


def test_render_failure_is_not_reported_as_missing_content() -> None:
    class FailedRenderer:
        def render(self, url: str) -> RenderResult:
            return RenderResult(ok=False, error="浏览器没有完成页面导航。这不能说明网站没有内容。")

    result = evaluate("https://fixture.test/", _bundle(SHELL_PAGE), renderer=FailedRenderer())
    by_key = {item.key: item for item in result.checks}
    assert result.extract_mode == "render_failed"
    assert by_key["reachability"].status == "pass"
    for key in ("meta", "structure", "schema", "citability"):
        assert by_key[key].status == "unable"
        assert by_key[key].score == 0
        assert "不能说明网站没有内容" in by_key[key].detail
        assert "几乎没有" not in by_key[key].summary
    assert "没有内容" not in by_key["citability"].summary
    assert result.score == 48


def test_browser_guard_blocks_private_targets_and_resource_limits(monkeypatch) -> None:
    # Exercise the actual address checks without depending on the workstation's DNS.
    def lookup(host, port):
        if host == "offline.test":
            raise socket.gaierror()
        assert host in {"example.com", "mixed.test"} and port is None
        addresses = ["93.184.216.34"]
        if host == "mixed.test":
            addresses.append("192.168.0.1")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 0)) for address in addresses]

    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    assert browser_request_decision("https://offline.test/", "document", 0, 0) == "block"
    assert browser_request_decision("https://mixed.test/a.png", "image", 0, 0) == "block"
    assert browser_request_decision("about:blank", "document", 0, 0) == "passthrough"
    assert browser_request_decision("http://127.0.0.1/", "document", 0, 0) == "block"
    assert browser_request_decision("http://10.1.2.3/secret", "xhr", 0, 0) == "block"
    assert browser_request_decision("http://192.168.0.8/a.png", "image", 0, 0) == "block"
    assert browser_request_decision("http://169.254.169.254/", "fetch", 0, 0) == "block"
    assert browser_request_decision("http://[::1]/", "document", 0, 0) == "block"
    assert browser_request_decision("file:///etc/passwd", "document", 0, 0) == "block"
    assert browser_request_decision("https://example.com/next", "document", 0, 6) == "block"
    assert browser_request_decision("https://example.com/a.png", "image", 0, 0) == "skip"
    assert browser_request_decision("https://example.com/a.js", "script", 80, 0) == "skip"
    assert browser_request_decision("https://example.com/app.js", "script", 3, 0) == "allow"
    refused = PlaywrightRenderer().render("http://127.0.0.1/")
    assert refused.ok is False
    assert "不能说明网站没有内容" in refused.error
    assert RENDER_SLOTS.acquire(blocking=False)
    try:
        busy = PlaywrightRenderer(slot_wait=0.05).render("https://example.com/")
        assert busy.ok is False
        assert "占用" in busy.error
        assert "不能说明网站没有内容" in busy.error
    finally:
        RENDER_SLOTS.release()


def test_historical_reports_remain_readable() -> None:
    listed = client.get("/api/diagnosis/reports")
    assert listed.status_code == 200
    for item in listed.json():
        assert item["extract_mode"] in {"", "static", "rendered", "render_failed"}
        assert item["rule_version"] == "jianyin-geo-tech-v1"
        assert item["score"] is None or 0 <= item["score"] <= 100


def test_haidilao_render_improves_citability_without_relaxing_headings_or_schema(live_crawl) -> None:
    result = evaluate("https://www.haidilao.com/", SafeFetcher())
    by_key = {item.key: item for item in result.checks}
    assert result.extract_mode == "rendered", result.extract_evidence
    assert by_key["citability"].score >= 7
    assert "1994" in str(by_key["citability"].evidence) or "简阳" in str(by_key["citability"].evidence)
    assert by_key["structure"].score == 0
    assert by_key["structure"].evidence["H1数量"] == 0
    assert by_key["structure"].evidence["H2数量"] == 0
    assert by_key["schema"].score == 0
    assert int(result.extract_evidence["静态文本单位"]) < 40
    assert int(result.extract_evidence["渲染文本单位"]) > int(result.extract_evidence["静态文本单位"])


def test_browser_blocks_loopback_subresource() -> None:
    from playwright.sync_api import sync_playwright

    from app.diagnosis.render import _route

    state: dict[str, object] = {"continued": 0, "blocked": []}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page()
        page.route("**/*", lambda route: _route(route, state))
        page.route("https://example.com/", lambda route: route.fulfill(status=200, content_type="text/html",
                                                                       body="<title>Example</title>"))
        page.goto("https://example.com/", wait_until="domcontentloaded", timeout=15000)
        outcome = page.evaluate(
            """async () => {
                try {
                    await fetch('http://127.0.0.1:9/');
                    return 'allowed';
                } catch (error) {
                    return 'blocked';
                }
            }"""
        )
        browser.close()
    assert outcome == "blocked"
    assert any("127.0.0.1" in item for item in state["blocked"])

