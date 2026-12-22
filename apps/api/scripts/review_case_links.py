"""Issue two offline citation forms or compare two completed returns, without contacting a service."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.research import link_review as study
from scripts import replay_case_order


def write(path, data):
    text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with path.open("xb") as f:
        f.write(text.encode("utf-8"))


def issue(bundle, folder):
    from app.research.link_review_view import render
    host, packets = study.issue(bundle)
    sheets = [render(p, study.CREDITS) for p in packets]
    folder.mkdir(exist_ok=False, parents=True)
    write(folder / "host.json", host)
    for side, html in zip(("a", "b"), sheets, strict=True):
        write(folder / f"review-{side}.html", html)
    return dict(forms=2, tasks_per_form=len(packets[0]["tasks"]), returns=0, formal_answers=0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    create = actions.add_parser("issue", help="生成新批次的两份空白表格及主持文件")
    create.add_argument("folder", type=Path, help="需使用新目录")
    score = actions.add_parser("compare", help="按表 A、表 B 顺序回收完整判断")
    for name in ("host", "a", "b"):
        score.add_argument(name, type=Path)
    score.add_argument("--out", type=Path, required=True, help="需使用新报告路径")
    args = parser.parse_args()
    try:
        _, bundle = replay_case_order.replay()
        if args.action == "issue":
            result = issue(bundle, args.folder)
        else:
            report = study.compare(bundle, *(study.load(p) for p in (args.host, args.a, args.b)))
            write(args.out, report)
            result = dict(tasks=report["six_labels"]["n"], disagreements=len(report["disagreements"]),
                          identity_verified=False, formal_answers=0)
    except FileExistsError:
        parser.error("输出文件或目录已存在，请保留原件并换一个新名称。")
    except (ValueError, RecursionError, OSError) as exc:
        if type(exc) == ValueError:
            parser.error(str(exc) if len(str(exc)) < 90 and "duplicate JSON" not in str(exc) else "请核对输入格式。")
        parser.error("无法读取或写入，请检查文件、编码和格式。")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
