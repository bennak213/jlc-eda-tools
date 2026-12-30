"""Preview a functional schematic symbol, then optionally create a reviewed personal copy."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

import auto_layout
import batch
import design_check
import eda_tools
from layout_preview import render

HERE = Path(__file__).resolve().parent


def script(name):
    return (HERE / name).read_text(encoding="utf8")


def load(path):
    return design_check.load(path)


def version(review):
    return eda_tools.digest([review, script("symbol_edit.js"), script("symbol_copy.js"),
                             script("catalog.js")])[:10].upper()


def invoke(args, code, *, creating=False):
    exe = batch.checked_client(args)
    with tempfile.TemporaryDirectory(dir=args.out) as folder:
        file = Path(folder)/"symbol.js"
        file.write_text(code, encoding="utf8")
        if creating:
            # Keep this guard on timeout too. Changes may already be persisted.
            (args.out/"copy-started.txt").open("x").close()
        return eda_tools.query(exe, "invoke", "--session", args.session, "--code-file",
                               file.resolve().as_posix(), "--timeout", "60000", timeout=75)


def preview(args):
    profile = load(args.profile)
    code = script("symbol_edit.js") + "\nconst profile=" + json.dumps(profile) + ";\n"
    if args.snapshot:
        # Snapshots are data. Offline previews can never authorize a library change.
        code += """const snapshot=JSON.parse(require('node:fs').readFileSync(0,'utf8'));
        const {before,after,types}=reflow(snapshot,profile);
        console.log(JSON.stringify({device:snapshot.device,before,after,types,target:null}));"""
        result = subprocess.run(["node","-e",code],input=args.snapshot.read_bytes(),
                                capture_output=True,timeout=15)
        if result.returncode:
            raise ValueError(result.stderr.decode("utf8","replace")[:800])
        review = json.loads(result.stdout)
    else:
        review = invoke(args,code+"""
        const snapshot=await symbolSnapshot(profile);
        const {before,after,types}=reflow(snapshot,profile);
        const target=await eda.lib_LibrariesList.getPersonalLibraryUuid();
        return {device:snapshot.device,before,after,types,target};""")
    review.update(profile=profile,ref=args.ref)
    tag = version(review)
    parts = []
    for key in ("before","after"):
        geom = review[key]
        part = auto_layout.Part(args.ref,geom,{n:"preview" for n in geom["pins"]},0,"",False)
        part.dot = geom.get("dot")
        parts.append(part)
    parts[1].shift(parts[0].extent[2]-parts[1].extent[0]+55,0)
    top = max(part.extent[3] for part in parts)+15
    for part in parts:
        left = part.body[0]
        part.text = (left,top,left+auto_layout.width(part.caption),top+22)
    svg = render(parts,dict(routes=[],terminals=[]))
    (args.out/"comparison.svg").write_text(svg,encoding="utf8")
    batch.write_json(args.out/"review.json",review)
    # No raw editable document with a real source UUID is exported.
    notes = [f"# {profile['name']}　{profile['code']}　{tag}", "",
             f"原封装 {profile['footprint']}。左为原符号，右为候选。", "",
             "![符号对照](comparison.svg)", "", "|脚号|原脚名|电气类型|原位置|新位置|",
             "|---|---|---|---|---|"]
    for num,(x,y,side,name) in review["after"]["pins"].items():
        u,v,old,_ = review["before"]["pins"][num]
        notes.append(f"|{num}|{name}|{review['types'][num]}|{old} ({u},{v})|{side} ({x},{y})|")
    same = review["after"] == review["before"]
    if same:
        notes.extend(["","原符号一致，直接使用。"])
    elif review.get("target"):
        notes.extend(["",f"个人库将新增符号和器件 {profile['name']}_FUNC_{tag}。不改原件或图页。",
                      f"本人核对后可回复「确认符号 {tag}」。绘图另行核对。"])
    else:
        notes.extend(["","离线预览。创建副本前须读取实际器件和个人库并重新核对。"])
    (args.out/"review.md").write_text("\n".join(notes)+"\n",encoding="utf8")
    print(tag, args.out/"review.md")


def create(args):
    review = load(args.out/"review.json")
    tag = version(review)
    if not review.get("target") or review["before"]==review["after"] or args.reply!="确认符号 "+tag:
        raise ValueError("缺少本版个人库副本确认，或符号无需修改")
    code = "\n".join(script(k) for k in ("catalog.js","symbol_edit.js","symbol_copy.js"))
    code += "\nreturn await createStyle(" + json.dumps(review) + "," + json.dumps(tag) + ");"
    binding = invoke(args,code,creating=True)
    batch.write_json(args.out/"binding.json",{"symbolCopies":{review["ref"]:binding}})
    print(args.out/"binding.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile",type=Path)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--ref",default="U1")
    parser.add_argument("--cli",default="lceda-pro")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--session")
    source.add_argument("--snapshot",type=Path)
    parser.add_argument("--reply")
    args = parser.parse_args()
    if args.reply:
        if not args.session or args.profile:
            parser.error("创建时仅指定 --session、原 --out 及本人 --reply")
        create(args)
    else:
        if not args.profile:
            parser.error("预览需要 --profile")
        args.out.mkdir(parents=True,exist_ok=False)
        preview(args)


if __name__ == "__main__":
    main()
