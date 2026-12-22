"""Export the synthetic QA comparison with an offline standard-library verifier."""
import argparse
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts import qa_path_view as view

ROOT = view.audit.ROOT.parents[2]
SCRIPTS = ("benchmark_local_llm", "check_scoped_qa", "isolated_check", "qa_path_view",
           "run_qa_fresh", "run_qa_generation", "run_qa_path", "run_qa_transfer",
           "score_qa_generation", "score_qa_path", "score_qa_transfer")
ENTRY = "01-见引问答证据回放.html"
README = """# 见引问答对照

解压后直接打开 01-见引问答证据回放.html。默认题来自虚构的雨榫小铺。对照 i02 和 i04 可以看到，蓝牙切换键与网页前进键并非同一个按键。再点“答对却引错”检查另一类问题。

冻结后的新题共 12 个资料齐全的意图，每个有两种问法。旧版和冻结版各有 1 个意图在两种问法下都引齐。之后根据这些题改进了程序，原题回归另列。资料均为虚构，未验证真实平台推荐率。两次 AI 判读仅覆盖冻结对照中的新题，不含事后复测。正式回答数为 0。

## 可选的独立复算

在解压目录打开 PowerShell，用已安装的 Python 3.14 运行下面两行。无需安装其他库，不联网，不连接数据库，不启动模型。第一行核对两版共 192 条记录，第二行另核对事后 96 条并写出一份新页面。已有同名文件时请换新文件名。

```powershell
py -3.14 -I -B -S -X utf8 apps/api/scripts/score_qa_path.py --verify
py -3.14 -I -B -S -X utf8 apps/api/scripts/qa_path_view.py --output replay.html
```

复算使用包内固定输入与保存的回答，检查每步原文、引用编号、用量、回读摘要、两份 AI 判读与汇总。文件哈希可帮助发现变化，不能证明记录从未被人改写。原始计划在 research/fixtures/qa_path/protocol.md。归档不含真实商家资料、数据库、模型、运行时或应用完整 Git 历史。重新生成回答需要原开发环境。

"""


def files():
    for name in SCRIPTS:
        yield Path("apps/api/scripts")/(name+".py")
    base = Path("research/fixtures")
    for group,names in (("qa_transfer",("dining.json","mouse.json","protocol.md")),
                        ("qa_fresh",("food.json","retail.json","protocol.md")),
                        ("qa_path",("dining.json","devices.json","protocol.md","order.json",
                                    "review_A.json","review_B.json","summary.json"))):
        for name in names:
            yield base/group/name
    for group in view.audit.run.GROUPS:
        for sub in ("observed/"+group+"/before","observed/"+group+"/after","regression/"+group):
            for name in ("plan.json","answers.jsonl"):
                yield base/"qa_path"/sub/name


def export(folder):
    frozen,repeat,data = view.build()
    contents = {ENTRY:(view.render(frozen,repeat,data)+"\n").encode(),
                "02-复算说明.md":(README+"冻结汇总摘要为 `"+view.BASE_DIGEST+
                          "`。回归摘要为 `"+view.audit.digest(repeat)+"`。\n").encode()}
    for relative in files():
        path = ROOT/relative
        if path.resolve()!=path or not path.is_file():
            raise ValueError("expected checked-in replay sources")
        contents[relative.as_posix()] = path.read_bytes().replace(b"\r\n",b"\n")
    contents["checksums.sha256"] = "".join(
        f"{sha256(buf).hexdigest()}  {name}\n" for name,buf in contents.items()).encode()
    folder.mkdir(parents=True,exist_ok=False)
    archive=folder/"见引-问答对照与复算.zip"
    with ZipFile(archive,"x",compression=ZIP_DEFLATED) as z:
        for name,buf in contents.items():
            z.writestr(name,buf)
    with tempfile.TemporaryDirectory(prefix="qa-bundle-") as temp:
        with ZipFile(archive) as z:
            if z.namelist()!=list(contents) or any(z.read(k)!=v for k,v in contents.items()):
                raise ValueError("unexpected bundle content")
            z.extractall(temp)
        for argv in (["score_qa_path.py","--verify"],["qa_path_view.py","--output","replay.html"]):
            subprocess.run([sys.executable,"-I","-B","-S","-X","utf8","apps/api/scripts/"+argv[0],*argv[1:]],
                           cwd=temp,check=True)
        if (Path(temp)/"replay.html").read_bytes()!=contents[ENTRY]:
            raise ValueError("extracted replay mismatch")
    (folder/ENTRY).write_bytes(contents[ENTRY])
    print(f"{len(contents)} files, {archive.stat().st_size} bytes, sha256={sha256(archive.read_bytes()).hexdigest()}")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",required=True,type=Path)
    export(parser.parse_args().out)
