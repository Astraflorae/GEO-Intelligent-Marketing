"""Start the locally built application on a disposable demo database."""

import argparse
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from smoke_web import CHART_FIXTURE_ID, local_site, seed_demo
from paired_practice import PRACTICE_ID
from preview_practice import DINING_ID, MOUSE_ID


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify startup, seed and deep links, then exit")
    parser.add_argument("--practice", action="store_true", help="Add a clearly fictional monitoring review exercise")
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--open-copy", action="store_true", help="Open local copy review in your browser after startup")
    target.add_argument("--open-preview", action="store_true", help="Open the excerpt comparison after startup")
    args = parser.parse_args()
    with local_site(chart_fixture=args.practice) as (url, server):
        with httpx.Client(base_url=url, trust_env=False, timeout=5) as api:
            mid = seed_demo(api)
            for path in ("evaluation", "evaluation?review=copy", "retrieval", "monitors/history", "optimize",
                         "optimize?review=preview"):
                response = api.get(f"/{path}").raise_for_status()
                if 'id="root"' not in response.text:
                    raise RuntimeError(f"Missing web entry on {path}")
            if len(api.get("/api/research/cases").raise_for_status().json()["cases"]) < 5:
                raise RuntimeError("Case library not ready")
            if args.practice:
                batches = api.get("/api/monitoring/paired", params={"merchant_id": PRACTICE_ID}).raise_for_status().json()
                if len(batches) != 4 or any(b["reason"] for b in batches):
                    raise RuntimeError("Missing paired exercise batches")
                workspace = api.get("/api/monitoring/claims", params={"merchant_id": CHART_FIXTURE_ID}).raise_for_status().json()
                if workspace["summary"]["coverage"] != {"n": 0, "d": 6, "rate": 0} or len(workspace["references"]) != 1:
                    raise RuntimeError("Unexpected practice data")
                for merchant in (DINING_ID, MOUSE_ID):
                    review = api.get("/api/monitoring/claims", params={"merchant_id": merchant}).raise_for_status().json()
                    if sorted(row["platform"] for row in review["queue"]) != ["fixture-乙", "fixture-甲"]:
                        raise RuntimeError("Missing fictional review comparison")
        copy_url = f"{url}/evaluation?merchant_id={mid}&review=copy"
        preview_url = f"{url}/optimize?merchant_id={DINING_ID if args.practice else mid}&review=preview"
        print(f"\n见引 · 临时演示库（退出后清除数据）\n"
              f"知识检索  {url}/retrieval?merchant_id={mid}\n"
              f"公开资料复测  {url}/evaluation?merchant_id={mid}\n"
              f"副本录入与同题检索  {copy_url}\n"
              f"单题核对与修改前后对照  {preview_url}\n"
              "演示茶社及作息均为虚构。未加载业务配置或模型密钥。按 Ctrl+C 退出。", flush=True)
        if args.practice:
            print(f"从虚构回答核对餐饮网页  {url}/monitors/history?merchant_id={DINING_ID}\n"
                  f"从虚构回答核对鼠标网页  {url}/monitors/history?merchant_id={MOUSE_ID}\n"
                  "选中练习批次，展开 fixture-甲，点「核查这条回答的事实与引用」。", flush=True)
            print(f"餐饮问题与知识库核对  {url}/optimize?merchant_id={DINING_ID}\n"
                  f"鼠标问题与知识库核对  {url}/optimize?merchant_id={MOUSE_ID}\n"
                  "在练习商家报告中选择「带着问题核对」。两份报告均用本地虚构资料生成。", flush=True)
            print(f"虚构核查练习  {url}/evaluation?merchant_id={CHART_FIXTURE_ID}&review=claims\n"
                  f"两期对照练习  {url}/evaluation?merchant_id={PRACTICE_ID}&review=paired\n"
                  "指标合成测试的所有问答、引用和图表均为界面练习，未发起真实平台请求。", flush=True)
        if not args.check:
            try:
                if args.open_copy or args.open_preview:
                    import webbrowser
                    link = preview_url if args.open_preview else copy_url
                    if not webbrowser.open(link):
                        print(f"请在本机浏览器中打开 {link}", flush=True)
                server.wait()
            except KeyboardInterrupt:
                return
            raise SystemExit(f"演示服务已停止，退出码 {server.returncode}")


if __name__ == "__main__":
    main()
