import time

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.config import settings
from app.db import SessionLocal
from app.diagnosis.fetch import FetchResult, SafeFetcher
from app.diagnosis.render import PlaywrightRenderer, RenderResult
from app.knowledge.discover import crawl_site
from app.knowledge.domains import accepted_destination, registrable_domain, same_host
from app.knowledge.reserved import KnowledgeRetriever
from app.knowledge.service import execute_job
from app.main import app
from app.models import CrawlJob, KnowledgeItem, Merchant

client = TestClient(app)
ROOT = "https://fixture.test"
HOME = """<!doctype html><html><head>
<title>见引诊所</title>
<meta name="description" content="儿童齿科诊所，提供涂氟。">
</head><body>
<a href="/about">关于</a>
<a href="/contact">联系</a>
<a href="/login">登录</a>
<a href="/secret">内部</a>
<p>见引诊所是一家儿童齿科诊所。</p>
</body></html>"""
ABOUT = """<!doctype html><html><head><title>关于见引诊所</title></head><body>
<h1>见引诊所</h1>
<p>见引诊所创始于1998年，位于杭州。</p>
<h2>服务</h2>
<ul><li>涂氟</li><li>儿童齿科</li></ul>
<p>营业时间：09:00-18:00</p>
<p>地址：杭州市西湖区学院路18号</p>
</body></html>"""
CONTACT = """<!doctype html><html><head><title>联系见引诊所</title></head><body>
<p>电话：0571-88881234</p>
<p>地址：杭州市西湖区学院路18-2号</p>
<p>问：可以预约吗？ 答：可以提前一天预约。</p>
</body></html>"""
ROBOTS = "User-agent: *\nDisallow: /secret\n"


def setup_module() -> None:
    command.upgrade(Config("alembic.ini"), "head")


class CountingFetcher:
    def __init__(self, pages: dict[str, FetchResult]) -> None:
        self.pages = pages
        self.calls: list[str] = []

    def get(self, url: str) -> FetchResult:
        self.calls.append(url)
        return self.pages.get(url, FetchResult(url=url, status_code=404, body="missing"))


def _page(url: str, status: int, body: str, content_type: str = "text/html") -> FetchResult:
    return FetchResult(url=url, final_url=url if status == 200 else "", status_code=status, headers={"content-type": content_type}, body=body)


def _drop(merchant_id: str) -> None:
    engine = create_engine(settings.database_url)
    with engine.begin() as connection:
        connection.execute(text("delete from knowledge_items where library_id in (select id from knowledge_libraries where merchant_id = :id)"), {"id": merchant_id})
        connection.execute(text("delete from page_passages where merchant_id = :id"), {"id": merchant_id})
        connection.execute(text("delete from crawled_pages where job_id in (select id from crawl_jobs where merchant_id = :id)"), {"id": merchant_id})
        connection.execute(text("delete from crawl_jobs where merchant_id = :id"), {"id": merchant_id})
        connection.execute(text("delete from knowledge_libraries where merchant_id = :id"), {"id": merchant_id})
        connection.execute(text("delete from merchants where id = :id"), {"id": merchant_id})


def _fixture_fetcher() -> CountingFetcher:
    return CountingFetcher(
        {
            f"{ROOT}/": _page(f"{ROOT}/", 200, HOME),
            f"{ROOT}/robots.txt": _page(f"{ROOT}/robots.txt", 200, ROBOTS, "text/plain"),
            f"{ROOT}/about": _page(f"{ROOT}/about", 200, ABOUT),
            f"{ROOT}/contact": _page(f"{ROOT}/contact", 200, CONTACT),
            f"{ROOT}/secret": _page(f"{ROOT}/secret", 200, "<p>不应该被取回的内部资料</p>"),
            f"{ROOT}/login": _page(f"{ROOT}/login", 200, "<p>登录表单</p>"),
        }
    )


def test_reserved_interfaces_are_not_implemented() -> None:
    from app.knowledge.reserved import KnowledgeWriter

    try:
        KnowledgeRetriever().search("library", "品牌")
    except NotImplementedError as exc:
        assert "向量检索尚未实现" in str(exc)
    else:
        raise AssertionError("vector search returned a result")
    try:
        KnowledgeWriter().draft("library", "品牌")
    except NotImplementedError as exc:
        assert "尚未实现" in str(exc)
        return
    raise AssertionError("generation returned a result")


def test_knowledge_graph_uses_real_pages_and_zero_semantic_edges() -> None:
    db = SessionLocal()
    merchant = Merchant(name="图谱商家", site=f"{ROOT}/", industry="零售", city="杭州")
    db.add(merchant)
    db.commit()
    merchant_id = merchant.id
    db.close()
    try:
        empty = client.get("/api/knowledge/graph", params={"merchant_id": merchant_id})
        assert empty.status_code == 200
        body = empty.json()
        assert body["semantic_edges"] == 0
        assert body["merchant_name"] == "图谱商家"
        assert body["pages"] == []
        db = SessionLocal()
        from app.knowledge.routes import _library_for
        from app.models import CrawledPage

        row = db.get(Merchant, merchant_id)
        assert row is not None
        shelf = _library_for(db, row)
        job = CrawlJob(library_id=shelf.id, merchant_id=merchant_id, requested_url=row.site, status="running", current_url=f"{ROOT}/live")
        db.add(job)
        db.flush()
        page = CrawledPage(job_id=job.id, url=f"{ROOT}/about", title="关于", status="ok", summary="简介")
        db.add(page)
        db.flush()
        db.add(
            KnowledgeItem(
                library_id=shelf.id,
                job_id=job.id,
                page_id=page.id,
                kind="introduction",
                content="图谱商家是一家零售品牌的简介说明。",
                source_url=f"{ROOT}/about",
                evidence="图谱商家是一家零售品牌的简介说明。",
            )
        )
        db.commit()
        db.close()
        graph = client.get("/api/knowledge/graph", params={"merchant_id": merchant_id}).json()
        assert graph["job_status"] == "running"
        assert graph["processing"] is True
        assert graph["pages"][0]["item_count"] == 1
        assert graph["semantic_edges"] == 0
        assert graph["crawl_edges"] >= 2
        assert graph["pages"][0]["display_title"]
        assert graph["pages"][0]["display_title"] != "图谱商家"
        assert any(cat["count"] >= 1 for cat in graph["categories"])
        assert graph["entities"]
        items = client.get("/api/knowledge/items", params={"merchant_id": merchant_id, "page_id": graph["pages"][0]["id"]}).json()
        assert items[0]["content"] == "图谱商家是一家零售品牌的简介说明。"
    finally:
        _drop(merchant_id)


def test_fixture_site_keeps_evidence_conflicts_and_confirmed_items() -> None:
    db = SessionLocal()
    merchant = Merchant(name="知识库测试诊所", site=f"{ROOT}/", industry="医疗", city="杭州")
    db.add(merchant)
    db.commit()
    merchant_id = merchant.id
    db.close()
    fetcher = _fixture_fetcher()
    try:
        library = client.get("/api/knowledge/library", params={"merchant_id": merchant_id})
        assert library.status_code == 200
        assert library.json()["library_id"] is None
        db = SessionLocal()
        from app.knowledge.routes import _library_for

        stored = db.get(Merchant, merchant_id)
        assert stored is not None
        shelf = _library_for(db, stored)
        job = CrawlJob(library_id=shelf.id, merchant_id=merchant_id, requested_url=stored.site, status="running")
        db.add(job)
        db.commit()
        job_id = job.id
        db.close()

        execute_job(job_id, fetcher=fetcher, use_browser=False)
        assert f"{ROOT}/secret" not in fetcher.calls
        assert f"{ROOT}/login" not in fetcher.calls

        finished = client.get(f"/api/knowledge/jobs/{job_id}")
        assert finished.status_code == 200
        body = finished.json()
        assert body["status"] == "completed"
        pages = {page["url"]: page for page in body["pages"]}
        assert pages[f"{ROOT}/"]["status"] == "ok"
        assert pages[f"{ROOT}/about"]["status"] == "ok"
        assert pages[f"{ROOT}/secret"]["status"] == "failed"
        assert "不允许抓取" in pages[f"{ROOT}/secret"]["error_message"]
        assert f"{ROOT}/login" not in pages

        items = client.get("/api/knowledge/items", params={"merchant_id": merchant_id}).json()
        by_kind: dict[str, list[dict[str, str]]] = {}
        for item in items:
            by_kind.setdefault(item["kind"], []).append(item)
            assert item["evidence"]
            assert item["source_url"].startswith(ROOT)
        assert "industry" not in by_kind
        assert any("1998" in item["content"] and "1998" in item["evidence"] for item in by_kind["history"])
        assert {item["content"] for item in by_kind["products"]} >= {"涂氟", "儿童齿科"}
        assert any("09:00-18:00" in item["content"] for item in by_kind["hours"])
        assert any(item["content"] == "0571-88881234" for item in by_kind["contact"])
        addresses = by_kind["address"]
        assert {item["content"] for item in addresses} == {"杭州市西湖区学院路18号", "杭州市西湖区学院路18-2号"}
        assert all(item["trust_status"] == "conflict" and item["review_status"] == "pending" for item in addresses)
        assert all(item["display_label"] == "存在冲突" for item in addresses)
        assert len({item["conflict_group_id"] for item in addresses}) == 1
        assert all(item["conflict_group_id"] for item in addresses)
        assert any("可以预约" in item["content"] for item in by_kind["faq"])
        assert all("内部资料" not in item["content"] for item in items)

        confirmed = next(item for item in by_kind["history"])
        saved = client.put(f"/api/knowledge/items/{confirmed['id']}", json={"review_status": "confirmed"})
        assert saved.status_code == 200
        assert saved.json()["review_status"] == "confirmed"
        assert saved.json()["version"] == 2

        again = SessionLocal()
        first = again.get(CrawlJob, job_id)
        assert first is not None
        second = CrawlJob(library_id=first.library_id, merchant_id=merchant_id, requested_url=first.requested_url, status="running")
        again.add(second)
        again.commit()
        second_id = second.id
        again.close()
        execute_job(second_id, fetcher=_fixture_fetcher(), use_browser=False)
        rerun = client.get("/api/knowledge/items", params={"merchant_id": merchant_id}).json()
        same_history = [item for item in rerun if item["kind"] == "history" and item["source_url"].startswith(f"{ROOT}/about")]
        assert len(same_history) == 1
        assert same_history[0]["review_status"] == "confirmed"

        removed = client.delete(f"/api/knowledge/jobs/{job_id}")
        assert removed.status_code == 204
        kept = client.get("/api/knowledge/items", params={"merchant_id": merchant_id}).json()
        survived = next(item for item in kept if item["id"] == confirmed["id"])
        assert survived["review_status"] == "confirmed"
        assert survived["job_id"] is None

        fresh = SessionLocal()
        row = fresh.get(KnowledgeItem, confirmed["id"])
        assert row is not None
        assert "1998" in row.evidence
        fresh.close()

        manual = client.post(
            "/api/knowledge/items",
            json={"merchant_id": merchant_id, "kind": "stores", "content": "杭州西湖门店", "evidence": "前台登记"},
        )
        assert manual.status_code == 201
        assert manual.json()["trust_status"] == "manual"
        assert "前台登记" in manual.json()["evidence"]
        overview = client.get("/api/knowledge/library", params={"merchant_id": merchant_id}).json()
        industry = next(item for item in overview["kinds"] if item["key"] == "industry")
        assert industry["absent"] is True
    finally:
        _drop(merchant_id)


def test_private_site_is_refused_before_crawl() -> None:
    created = client.post(
        "/api/merchants",
        json={"name": "内网知识库", "site": "http://127.0.0.1/", "industry": "零售", "city": "杭州", "competitors": []},
    )
    assert created.status_code == 201
    merchant_id = created.json()["id"]
    try:
        refused = client.post("/api/knowledge/jobs", json={"merchant_id": merchant_id})
        assert refused.status_code == 422
    finally:
        _drop(merchant_id)


def test_example_crawl_does_not_invent_missing_fields(example_site) -> None:
    created = client.post(
        "/api/merchants",
        json={"name": "示例域名知识库", "site": "https://example.com/", "industry": "本地服务", "city": "未填写", "competitors": []},
    )
    assert created.status_code == 201
    merchant_id = created.json()["id"]
    try:
        started = client.post("/api/knowledge/jobs", json={"merchant_id": merchant_id})
        assert started.status_code == 201
        job_id = started.json()["id"]
        body = started.json()
        for _ in range(120):
            if body["status"] != "running":
                break
            time.sleep(0.5)
            body = client.get(f"/api/knowledge/jobs/{job_id}").json()
        assert body["status"] == "completed", body
        assert body["pages"][0]["status"] == "ok"
        items = client.get("/api/knowledge/items", params={"merchant_id": merchant_id}).json()
        assert all(item["source_url"].startswith("https://example.com") for item in items)
        assert all(item["kind"] != "contact" for item in items)
        assert all(item["kind"] != "address" for item in items)
        assert all(item["kind"] != "industry" for item in items)
        assert any("Example Domain" in item["content"] for item in items)
    finally:
        _drop(merchant_id)


def test_registered_domain_accepts_only_official_host_redirects() -> None:
    assert registrable_domain("m.lkcoffee.com") == "lkcoffee.com"
    assert registrable_domain("www.lkcoffee.com") == "lkcoffee.com"
    assert registrable_domain("www.example.co.uk") == "example.co.uk"
    assert registrable_domain("foo.github.io") == "foo.github.io"
    assert registrable_domain("foo.github.io") != registrable_domain("bar.github.io")
    assert accepted_destination("https://m.lkcoffee.com/about", "https://www.lkcoffee.com/")
    assert accepted_destination("https://www.haidilao.com/", "https://haidilao.com/")
    assert not accepted_destination("https://www.lkcoffee.com/", "https://cdn.lkcoffee.com/app")
    assert not accepted_destination("https://m.lkcoffee.com/about", "https://evil.example/")
    assert not accepted_destination("https://foo.github.io/", "https://bar.github.io/")
    assert same_host("https://www.haidilao.com/about", "https://haidilao.com/menu")
    assert not same_host("https://www.lkcoffee.com/", "https://m.lkcoffee.com/")


def test_mobile_redirect_crawls_the_canonical_host_only() -> None:
    start = "https://m.example.com/about"
    landed = "https://www.example.com/"
    home = """<!doctype html><html><head><title>示例咖啡</title></head><body>
    <a href="/brand">品牌</a>
    <a href="https://cdn.example.com/app">资源</a>
    <a href="https://evil.example/out">离开</a>
    <p>示例咖啡创始于2017年。</p>
    </body></html>"""
    fetcher = CountingFetcher(
        {
            start: FetchResult(url=start, final_url=landed, status_code=200, headers={"content-type": "text/html"}, body=home, redirects=[start, "https://www.example.com/about", landed]),
            "https://www.example.com/robots.txt": _page("https://www.example.com/robots.txt", 404, "missing", "text/plain"),
            "https://www.example.com/brand": _page("https://www.example.com/brand", 200, "<p>品牌页面</p>"),
        }
    )
    outcome = crawl_site(start, fetcher, None)
    first = outcome.pages[0]
    assert first.status == "ok", first.error
    assert first.url == start
    assert first.final_url == landed
    assert first.redirects == [start, "https://www.example.com/about", landed]
    assert any(page.url == "https://www.example.com/brand" for page in outcome.pages)
    assert "https://www.example.com/robots.txt" in fetcher.calls
    assert "https://m.example.com/robots.txt" not in fetcher.calls
    assert all("cdn.example.com" not in call and "evil.example" not in call for call in fetcher.calls)


def test_cross_site_redirect_saves_nothing() -> None:
    start = "https://m.example.com/about"
    fetcher = CountingFetcher(
        {
            start: FetchResult(
                url=start,
                final_url="https://evil.example/",
                status_code=200,
                headers={"content-type": "text/html"},
                body="<p>站外广告</p><a href='https://evil.example/more'>more</a>",
                redirects=[start, "https://evil.example/"],
            )
        }
    )
    outcome = crawl_site(start, fetcher, None)
    assert len(outcome.pages) == 1
    assert outcome.pages[0].status == "failed"
    assert "离开了商家网站" in outcome.pages[0].error
    assert outcome.pages[0].items == []
    assert fetcher.calls == [start]


def test_redirect_chain_is_stored() -> None:
    start = "https://m.example.com/about"
    landed = "https://www.example.com/"
    db = SessionLocal()
    merchant = Merchant(name="域名跳转测试", site=start, industry="餐饮", city="北京")
    db.add(merchant)
    db.commit()
    merchant_id = merchant.id
    db.close()
    fetcher = CountingFetcher(
        {
            start: FetchResult(
                url=start,
                final_url=landed,
                status_code=200,
                headers={"content-type": "text/html"},
                body="<p>示例咖啡创始于2017年。</p>",
                redirects=[start, landed],
            ),
            "https://www.example.com/robots.txt": _page("https://www.example.com/robots.txt", 404, "missing", "text/plain"),
        }
    )
    try:
        stored = SessionLocal()
        row = stored.get(Merchant, merchant_id)
        assert row is not None
        from app.knowledge.routes import _library_for

        shelf = _library_for(stored, row)
        job = CrawlJob(library_id=shelf.id, merchant_id=merchant_id, requested_url=start, status="running")
        stored.add(job)
        stored.commit()
        job_id = job.id
        stored.close()
        execute_job(job_id, fetcher=fetcher, use_browser=False)
        body = client.get(f"/api/knowledge/jobs/{job_id}").json()
        assert body["status"] == "completed"
        assert body["pages"][0]["redirect_chain"] == f"{start} → {landed}"
        assert body["pages"][0]["final_url"] == landed
    finally:
        _drop(merchant_id)


def test_header_images_do_not_drop_page_body() -> None:
    from app.knowledge.passages import clean_text

    html = """<html><body><header class="header"><img src="/logo.png" alt="logo"><nav>关于</nav></header>
    <section><p>奈雪的茶首店于2015年11月在深圳卓越世纪开业，这是品牌公开的发展历程。</p></section></body></html>"""
    text = clean_text(html)
    assert "2015" in text
    assert "深圳卓越世纪" in text


def test_extracts_year_founded_and_ignores_section_titles_as_brand() -> None:
    from app.knowledge.extract_info import extract_items

    html = """<html><head><meta property="og:site_name" content="百果园">
    <meta name="description" content="水果零售企业"></head>
    <body><h1>创始人介绍</h1><p>百果园2001年成立于深圳，是一家水果零售企业。</p>
    <h2>产品</h2><ul><li>进口鲜果</li></ul></body></html>"""
    items = extract_items(html)
    brands = [item.content for item in items if item.kind == "brand_name"]
    assert brands == ["百果园"]
    histories = [item.content for item in items if item.kind == "history"]
    assert histories and "2001" in histories[0]
    assert any(item.content == "进口鲜果" for item in items if item.kind == "products")


def test_store_query_links_are_skipped_for_about_pages() -> None:
    home = """<!doctype html><html><body>
    <a href="/about">关于</a>
    <a href="/history">历程</a>
    <a href="/stores?categoryId=1&storeId=2">门店</a>
    <a href="/stores">门店列表</a>
    <p>示例茶饮创始于2015年。</p>
    </body></html>"""
    fetcher = CountingFetcher(
        {
            f"{ROOT}/": _page(f"{ROOT}/", 200, home),
            f"{ROOT}/robots.txt": _page(f"{ROOT}/robots.txt", 404, "", "text/plain"),
            f"{ROOT}/about": _page(f"{ROOT}/about", 200, "<p>关于品牌</p>"),
            f"{ROOT}/history": _page(f"{ROOT}/history", 200, "<p>发展历程</p>"),
            f"{ROOT}/stores": _page(f"{ROOT}/stores", 200, "<p>门店列表页</p>"),
        }
    )
    outcome = crawl_site(f"{ROOT}/", fetcher, None)
    urls = [page.url for page in outcome.pages]
    assert f"{ROOT}/history" in urls
    assert f"{ROOT}/about" in urls
    assert all("storeId" not in page.url for page in outcome.pages)


def test_product_cards_are_extracted_and_bestsellers_are_recalled() -> None:
    from app.knowledge.extract_info import extract_items
    from app.knowledge.ocr import decorative_image
    from app.retrieval.query_processor import process_query

    html = """<!doctype html><html><head>
    <script type="application/ld+json">{"@type":"Product","name":"示例季节限定"}</script>
    </head><body>
    <div class="best-selling-name">示例畅销绿瓶</div>
    <img src="/logo.png" alt="brand logo" class="logo">
    <img src="/best-pic.png" alt="示例软欧包">
    </body></html>"""
    names = [item.content for item in extract_items(html) if item.kind == "products"]
    assert "示例畅销绿瓶" in names
    assert "示例季节限定" in names
    assert "示例软欧包" in names
    assert decorative_image("/logo.png", "brand logo", "logo")
    processed = process_query("示例茶饮的畅销商品", ["示例茶饮"])
    assert processed.merchant_hint == "示例茶饮"
    assert "products" in processed.kind_hints
    assert "畅销商品" not in processed.content_terms
    home = """<!doctype html><html><body><a href="/">首页</a>""" + html + "</body></html>"
    fetcher = CountingFetcher(
        {
            f"{ROOT}/": _page(f"{ROOT}/", 200, home),
            f"{ROOT}/robots.txt": _page(f"{ROOT}/robots.txt", 404, "", "text/plain"),
        }
    )
    db = SessionLocal()
    merchant = Merchant(name="示例茶饮", site=f"{ROOT}/", industry="餐饮", city="深圳")
    db.add(merchant)
    db.commit()
    merchant_id = merchant.id
    db.close()
    try:
        stored = SessionLocal()
        row = stored.get(Merchant, merchant_id)
        assert row is not None
        from app.knowledge.routes import _library_for

        shelf = _library_for(stored, row)
        job = CrawlJob(library_id=shelf.id, merchant_id=merchant_id, requested_url=row.site, status="running")
        stored.add(job)
        stored.commit()
        job_id = job.id
        stored.close()
        execute_job(job_id, fetcher=fetcher, use_browser=False)
        found = client.post("/api/retrieval/search", json={"question": "示例茶饮的畅销商品", "merchant_id": merchant_id, "mode": "hybrid"}).json()
        blob = " ".join(item["content"] + item["evidence"] for item in found["hits"])
        assert "绿瓶" in blob or "软欧包" in blob or "季节限定" in blob, found
        assert "没有生成答案" not in found["message"]
        assert found["message"].count("没有与这个问题匹配的知识") <= 1
        again = client.post("/api/retrieval/search", json={"question": "都卖什么", "merchant_id": merchant_id, "mode": "keyword"}).json()
        again_blob = " ".join(item["content"] for item in again["hits"])
        assert "绿瓶" in again_blob or "软欧包" in again_blob or "季节限定" in again_blob, again
    finally:
        _drop(merchant_id)


def test_join_process_is_extracted_chunked_and_recalled() -> None:
    from app.knowledge.extract_info import extract_items
    from app.knowledge.passages import chunk_text, clean_text
    from app.retrieval.query_processor import process_query

    html = """<!doctype html><html><body>
    <header><img src="/logo.png" alt="logo"><nav>招商加盟</nav></header>
    <h2>2026年加盟流程</h2>
    <ul>
      <li>通过小程序提交合作申请，申请人为门店签约法人。</li>
      <li>资料审核通过后邀约面试。</li>
      <li>根据规划完成门店选址并由公司审核。</li>
      <li>选址通过后签署店铺合同并缴纳相关费用。</li>
    </ul>
    <h3>选址要求</h3>
    <p>最低面积三十平米起，门头宽度不低于六米。</p>
    </body></html>"""
    items = extract_items(html)
    faqs = [item.content for item in items if item.kind == "faq"]
    assert any("合作申请" in text and "选址" in text and "合同" in text for text in faqs)
    text = clean_text(html)
    assert "合作申请" in text
    assert any("加盟合同" in part or "选址" in part for part in chunk_text(text))
    processed = process_query("示例茶饮如何加盟", ["示例茶饮"])
    assert "faq" in processed.kind_hints
    assert "加盟" in processed.keywords

    join_page = html
    home = """<!doctype html><html><body><a href="/join">加盟合作</a><p>示例茶饮创始于2015年。</p></body></html>"""
    fetcher = CountingFetcher(
        {
            f"{ROOT}/": _page(f"{ROOT}/", 200, home),
            f"{ROOT}/robots.txt": _page(f"{ROOT}/robots.txt", 404, "", "text/plain"),
            f"{ROOT}/join": _page(f"{ROOT}/join", 200, join_page),
        }
    )
    db = SessionLocal()
    merchant = Merchant(name="示例茶饮", site=f"{ROOT}/", industry="餐饮", city="深圳")
    db.add(merchant)
    db.commit()
    merchant_id = merchant.id
    db.close()
    try:
        stored = SessionLocal()
        row = stored.get(Merchant, merchant_id)
        assert row is not None
        from app.knowledge.routes import _library_for

        shelf = _library_for(stored, row)
        job = CrawlJob(library_id=shelf.id, merchant_id=merchant_id, requested_url=row.site, status="running")
        stored.add(job)
        stored.commit()
        job_id = job.id
        stored.close()
        execute_job(job_id, fetcher=fetcher, use_browser=False)
        found = client.post("/api/retrieval/search", json={"question": "示例茶饮如何加盟", "merchant_id": merchant_id, "mode": "keyword"}).json()
        blob = " ".join(item["content"] + item["evidence"] for item in found["hits"])
        assert "申请" in blob or "选址" in blob or "合同" in blob, found
        assert any("join" in (item.get("source_url") or "") for item in found["hits"])
    finally:
        _drop(merchant_id)


def test_image_only_page_is_not_a_text_success() -> None:
    html = """<!doctype html><html><head><title>流程图</title></head><body>
    <img src="/a.png" alt=""><img src="/b.png" alt=""><img src="/c.png" alt=""><img src="/d.png" alt="">
    </body></html>"""
    outcome = crawl_site(
        f"{ROOT}/poster",
        CountingFetcher({f"{ROOT}/poster": _page(f"{ROOT}/poster", 200, html), f"{ROOT}/robots.txt": _page(f"{ROOT}/robots.txt", 404, "", "text/plain")}),
        None,
    )
    assert outcome.pages[0].status == "failed"
    assert "OCR" in outcome.pages[0].error
    assert outcome.pages[0].text == ""


def test_looks_like_document_rejects_brotli_garbage() -> None:
    from app.diagnosis.fetch import _looks_like_document

    assert _looks_like_document("<!DOCTYPE html><html></html>")
    assert _looks_like_document("User-agent: *\nDisallow: /secret\n")
    assert not _looks_like_document("\x1b\x01PUUU compressed-bytes")


def test_nav_chrome_is_not_extracted_as_products() -> None:
    from app.knowledge.extract_info import extract_items
    from app.knowledge.graph_org import aggregate_entities, page_display_label

    html = """<!doctype html><html><body>
    <header><nav><h2>产品</h2><ul>
      <li>产品中心</li><li>解决方案</li><li>关于我们</li><li>联系我们</li>
    </ul></nav></header>
    <h2>产品</h2>
    <ul><li>GN-8623K 插座</li><li>GN-406D 插线板</li></ul>
    <div class="product-name">GN-8623K 插座</div>
    </body></html>"""
    names = [item.content for item in extract_items(html) if item.kind == "products"]
    assert "产品中心" not in names
    assert "解决方案" not in names
    assert "关于我们" not in names
    assert "GN-8623K 插座" in names
    assert names.count("GN-8623K 插座") == 1

    class Row:
        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)

    cats, ents = aggregate_entities(
        [
            Row(id="1", kind="products", content="产品中心", section_title="", entity_key="", evidence="", source_url="https://a/p", credibility_score=10),
            Row(id="2", kind="products", content="GN-8623K 插座", section_title="插座", entity_key="gn8623k插座", evidence="插座：GN-8623K", source_url="https://a/p", credibility_score=80),
            Row(id="3", kind="products", content="GN-8623K 插座", section_title="热销", entity_key="gn8623k插座", evidence="热销：GN-8623K", source_url="https://a/q", credibility_score=70),
            Row(id="4", kind="history", content="1995年创立", section_title="品牌历史", entity_key="1995", evidence="1995年创立", source_url="https://a/about", credibility_score=90),
        ]
    )
    titles = {c["title"] for c in cats}
    assert "产品中心" not in titles
    assert "插座" in titles or "产品及服务" in titles
    assert "品牌历史" in titles
    socket = next(e for e in ents if "8623" in e["label"])
    assert socket["count"] == 2
    assert len(socket["evidence"]) == 2
    used: dict[str, int] = {}
    a = page_display_label("https://www.nayuki.cn/about", "奈雪的茶", "奈雪的茶", used)
    b = page_display_label("https://www.nayuki.cn/join", "奈雪的茶", "奈雪的茶", used)
    assert a != "奈雪的茶"
    assert "about" in a.lower() or a != b
    assert "join" in b.lower() or a != b


def test_rendered_history_retains_its_evidence_offline() -> None:
    class Renderer:
        def render(self, url):
            return RenderResult(ok=True, html=ABOUT, final_url=url, browser="fixture")

    fetcher = CountingFetcher({ROOT + "/": _page(ROOT + "/", 200, '<html><body><div id="app"></div></body></html>')})
    home = crawl_site(ROOT + "/", fetcher, Renderer()).pages[0]
    assert home.status == "ok"
    assert any(item.kind == "history" and "1998" in item.evidence for item in home.items)


def test_haidilao_history_comes_from_the_rendered_page(live_crawl) -> None:
    pages = crawl_site("https://www.haidilao.com/", SafeFetcher(), PlaywrightRenderer()).pages
    home = pages[0]
    assert home.status == "ok", home.error
    history = [item for item in home.items if item.kind == "history"]
    assert history
    assert "1994" in history[0].evidence or "简阳" in history[0].evidence
    assert all(item.evidence for item in home.items)
