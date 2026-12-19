"""在本机按事实编号并排核对两份无线鼠标复核笔记。仅输出新 HTML 和匿名汇总。"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.research.mouse_notes import NotesError, compare


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "参数不符合要求。请运行 compare_mouse_notes.py --help 查看用法。\n")


def main(argv=None):
    parser = Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("left", help="第一人的 v1 JSON 文件名")
    parser.add_argument("right", help="第二人的 v1 JSON 文件名")
    parser.add_argument("--out", required=True, help="新 HTML 文件名，不能覆盖已有文件")
    parser.add_argument("--private-dir", help="三份文件所在的受控目录，默认 .local/goal/review")
    args = parser.parse_args(argv)
    try:
        summary = compare(args.left, args.right, args.out, folder=args.private_dir)
    except NotesError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except (OSError, ValueError, RecursionError, OverflowError, RuntimeError):
        print("未能生成核对报告，请核实目录、权限、笔记格式和候选版本。", file=sys.stderr)
        return 2
    print(json.dumps(summary, sort_keys=True))
    return 1 if summary["nonstandard_files"] else 0


if __name__ == "__main__":
    sys.exit(main())
