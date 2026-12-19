import json
import os
from pathlib import Path

import pytest

os.environ["GEO_SKIP_EMBED"] = "1"
os.environ["GEO_SKIP_OCR"] = "1"


@pytest.fixture
def live_crawl():
    if os.getenv("GEO_LIVE_CRAWL") != "1":
        pytest.skip("外部网站测试未启用，需显式设置 GEO_LIVE_CRAWL=1")


@pytest.fixture
def example_site(monkeypatch):
    """Keep the report and crawl integration tests deterministic and offline."""
    if os.getenv("GEO_LIVE_CRAWL") == "1":
        return
    from app.diagnosis.fetch import FetchResult, SafeFetcher

    def get(self, url):
        if url != "https://example.com/":
            return FetchResult(url=url, status_code=404, body="missing")
        body = ("<html><head><title>Example Domain</title></head><body>"
                "<h1>Example Domain</h1><p>This address belongs to a reserved example domain. "
                "The page is a local test and does not identify any actual shop.</p></body></html>")
        return FetchResult(url=url, final_url=url, status_code=200,
                           headers={"content-type": "text/html"}, body=body)

    monkeypatch.setattr(SafeFetcher, "get", get)


@pytest.fixture(params=["synthetic"] + (["private"] if os.getenv("GEO_TEST_GONGNIU_EXPORT") else []))
def gongniu_export(request) -> dict:
    """Exercise the schema on every machine and additionally replay a supplied private report."""
    if request.param == "private":
        return json.loads(Path(os.environ["GEO_TEST_GONGNIU_EXPORT"]).read_text(encoding="utf-8-sig"))
    # Independently constructed records. No customer answers or measured visibility data.
    runs = []
    for n in range(14):
        prompt = f"测试房间 {n + 1} 的轨道插座应如何挑选？"
        runs.append({"id": f"indexed-{n}", "batch_id": "known", "question_id": f"q-{n}", "prompt_text": prompt})
        runs.append({"id": f"legacy-{n}", "batch_id": "older", "question_id": None, "prompt_text": prompt})
    return {
        "synthetic": True,
        "job": {"merchant_id": "fixture-only"},
        "report": {
            "sections": {
                "overview": {"merchant": {"name": "公牛集团", "industry": "零售"}},
                "examples": [{"site_excerpt": "宁波 轨道插座、装饰开关、转换器。测试噪声 GN-9330、2379。"}],
            },
            "competitor_observable": {"competitors": ["飞利浦"]},
        },
        "runs": [
            {"question_text": text, "question_type": "reputation"}
            for text in ("公牛集团在宁波口碑怎么样？", "公牛集团口碑怎么样？")
        ],
        "evidence_sources": {
            "monitor_runs": runs,
            "page_passages": [{"id": "synthetic-product", "source_url": "https://store.example/catalog",
                               "content": "公牛集团产品目录，轨道插座、转换器与装饰开关。"}],
        },
    }
