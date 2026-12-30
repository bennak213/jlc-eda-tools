"""Versioned local documentation and read-only schematic previews."""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import usage

HERE = Path(__file__).resolve().parent
PREVIEW_API = (
    "DMT_SelectControl.getCurrentDocumentInfo", "DMT_Schematic.getAllSchematicsInfo",
    "SCH_Document.waitForAllDocsConsistent", "SCH_Document.getElementsInRegion",
    "ISCH_DocumentGetElementsInRegionOptions", "ISCH_DocumentRegionElement",
    "SCH_Document.renderRegion", "ISCH_DocumentRenderRegionOptions", "ISCH_SourceRegion",
    "SCH_PrimitiveComponent.getAll", "SCH_PrimitiveComponent.getAllPinsByPrimitiveId",
    "SCH_PrimitiveAttribute.getAll", "SCH_PrimitiveWire.getAll", "SCH_PrimitiveText.getAll",
)


def workspace():
    cwd = Path.cwd()
    if ((cwd / "skills/jlc-module-library/SKILL.md").is_file()
            and (cwd / "local-library/modules.sqlite3").is_file()):
        return cwd
    return None


def api_folder(edition, build):
    root = workspace()
    cache = root / "tmp/eda-tools" if root else usage.ROOT
    return cache / "api" / (edition + "-" + build)


def run(exe, *args, timeout=30):
    proc = subprocess.run([exe, *args], capture_output=True, timeout=timeout)
    if proc.returncode:
        raise ValueError((proc.stderr or proc.stdout).decode("utf8", "replace")[:500])
    return proc.stdout.decode("utf-8-sig").strip()


def query(exe, *args, timeout=30):
    response = json.loads(run(exe, *args, timeout=timeout))
    if not response.get("ok") or "value" not in response:
        raise ValueError(str(response.get("error", "CLI 未返回结果"))[:500])
    return response["value"]


def detect(exe):
    banner = run(exe, "--help")
    match = re.search(r"(?im)^\s*(JLCEDA|EasyEDA) Pro\s+([0-9]+(?:\.[\w-]+)+)", banner)
    if not match:
        raise ValueError("无法识别客户端版本")
    return match[1].lower(), match[2]


def digest(item):
    return hashlib.sha256(json.dumps(item, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def load_doc(exe, folder, key, refresh=False):
    if not re.fullmatch(r"[A-Za-z]\w*(\.[A-Za-z]\w*)?", key):
        raise ValueError("接口名格式应为 Class.method 或类型名")
    path = folder / (key + ".json")
    if not refresh and path.is_file():
        try:
            record = json.loads(path.read_text(encoding="utf8"))
            if (record["api"] == key and record["build"] == folder.name
                    and record["sha256"] == digest(record["doc"])):
                return record["doc"], True
        except (KeyError, TypeError, ValueError):
            pass
    cls, _, method = key.partition(".")
    params = ["doc", "api", "--class-name", cls]
    if method:
        params += ["--method-name", method]
    doc = query(exe, *params)
    if not isinstance(doc, dict) or not doc or (method and "returns" not in doc):
        raise ValueError("无效的接口定义 " + key)
    record = dict(api=key, build=folder.name, sha256=digest(doc), doc=doc)
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=folder, encoding="utf8", delete=False) as tmp:
        json.dump(record, tmp, ensure_ascii=False, indent=2)
    os.replace(tmp.name, path)
    return doc, False


PROFILES = {
    "preview": PREVIEW_API,
    "pcb": (
        "DMT_SelectControl.getCurrentDocumentInfo", "DMT_Pcb.getAllPcbsInfo",
        "PCB_Layer.getAllLayers", "PCB_Drc.getCurrentRuleConfiguration", "PCB_Drc.check",
        "PCB_Primitive.findPrimitives", "PCB_Primitive.getPrimitivesBBox",
        "PCB_PrimitiveComponent.getAll", "PCB_PrimitiveComponent.getAllPinsByPrimitiveId",
        "IPCB_PrimitivePad.getState_Pad", "PCB_PrimitiveComponent.modify",
        "IPCB_PrimitivePad.getState_Hole", "IPCB_PrimitivePad.getState_SpecialPad",
        "IPCB_PrimitiveComponent.getState_Footprint", "IPCB_PrimitiveComponent.getState_AddIntoBom",
        "PCB_PrimitiveLine.getAll", "PCB_PrimitiveLine.create", "PCB_PrimitiveVia.getAll",
        "PCB_PrimitiveVia.create", "PCB_PrimitiveRegion.getAll", "PCB_PrimitivePour.getAll",
        "PCB_PrimitiveFill.getAll", "PCB_PrimitiveArc.getAll", "PCB_PrimitivePolyline.getAll",
        "PCB_PrimitivePad.getAll", "PCB_Document.getRatlines", "PCB_Document.beginCommandGroup",
        "PCB_Document.commitCommandGroup", "PCB_Document.rollbackCommandGroup", "PCB_Document.save",
    ),
    "library": ("LIB_Device.search", "LIB_Symbol.getGeometry"),
    "page": ("DMT_Project", "DMT_SelectControl", "DMT_Schematic",
             "DMT_Schematic.createSchematicPage", "DMT_Schematic.modifySchematicPageName",
             "DMT_Project.waitForReady", "DMT_EditorControl.openDocument", "DMT_EditorControl.waitForDocumentReady",
             "DMT_EditorControl.activateDocument"),
    "draw": ("SCH_SourcePrimitiveComponent.add", "SCH_SourcePin.getGeometry",
             "SCH_PrimitiveWire.create", "SCH_PrimitiveWire.getAll",
             "SCH_PrimitiveComponent.createNetPort", "SCH_PrimitiveComponent.createNetFlag",
             "SCH_Drc.check", "SCH_Netlist.getNetlist", "SCH_Document.save",
             "SCH_ManufactureData.getExportDocumentFile"),
}
# Map historical spelling errors only. For ambiguous requests show a directory,
# never present a different operation as the requested method.
ALIASES = {
    "DM_Project": "DMT_Project", "DM_SelectControl": "DMT_SelectControl",
    "DM_Schematic": "DMT_Schematic", "DM_SchematicPage": "DMT_Schematic",
    "DMT_SchematicPage": "DMT_Schematic", "DMT_SchematicPage.create": "DMT_Schematic.createSchematicPage",
    "SCH_PrimitiveComponentSource": "SCH_SourcePrimitiveComponent",
    "SCH_PrimitiveComponentAttribute": "SCH_PrimitiveAttribute",
}
DIRECTORIES = {"SCH_Schematic": "DMT_Schematic", "SCH_Document.getDocumentSource": "SCH_SourceDocument"}


def load_docs(exe, folder, names, refresh=False, exact=False):
    keys, aliases, hints = {}, {}, {}
    for name in names:
        if not exact and name in DIRECTORIES:
            key = hints[name] = DIRECTORIES[name]
        elif not exact and name in ALIASES:
            key = aliases[name] = ALIASES[name]
        else:
            key = name
        keys[key] = None
    with ThreadPoolExecutor(max_workers=4) as pool:
        records = list(pool.map(lambda k: load_doc(exe, folder, k, refresh), keys))
    docs = {k: d for k, (d, _) in zip(keys, records)}
    hits = sum(hit for _, hit in records)
    return docs, dict(cacheHits=hits, fetched=len(docs)-hits, aliases=aliases, checkDirectory=hints)


def signature(doc):
    fields = doc.get("params", doc.get("fields", []))
    brief = [f"{p['name']}{'' if p.get('required') else '?'} {p.get('type', '')}" for p in fields]
    if "methods" in doc:
        brief.extend(p["name"] for p in doc["methods"])
    return dict(args=brief, returns=doc.get("returns", {}).get("type"),
                remarks=bool(doc.get("remarks")), deprecated=doc.get("deprecated"))


def write_preview(encoded, path):
    data = base64.b64decode(encoded, validate=True)
    if not data.startswith(b"\x89PNG\r\n\x1a\n") or len(data) < 33:
        raise ValueError("未收到有效 PNG")
    width, height = struct.unpack(">II", data[16:24])
    if not 0 < width * height <= 24_000_000:
        raise ValueError("图像过大，请按功能块拆分")
    # Flatten the editor's transparent canvas for viewers using a dark theme.
    try:
        from PIL import Image
    except ImportError:
        white = False
    else:
        with Image.open(io.BytesIO(data)) as png:
            rgba = png.convert("RGBA")
            background = Image.new("RGB", png.size, "white")
            background.paste(rgba, mask=rgba.getchannel("A"))
            output = io.BytesIO()
            background.save(output, "PNG")
            data = output.getvalue()
        white = True
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(data)
    return dict(file=str(path), pixels=[width, height], whiteBackground=white, bytes=len(data))


def preview(exe, build, args):
    bridge = query(exe, "doctor")
    if not bridge.get("connected") or not bridge.get("versionMatch") or bridge.get("bridgeVersion") != build:
        raise ValueError("未连接 EDA 或 CLI 与运行端版本不匹配")
    if not any(s["sessionId"] == args.session for s in query(exe, "session", "list")):
        raise ValueError("未找到指定的工程会话")
    if not (320 <= args.width <= 2400 and 0 <= args.padding <= 300):
        raise ValueError("宽度需为 320–2400，留白需为 0–300")
    if args.out.exists() or args.out.suffix.lower() != ".png":
        raise ValueError("请指定未占用的 .png 路径")
    options = dict(project=args.project, page=args.page, refs=args.refs, region=args.region,
                   width=args.width, padding=args.padding)
    value = query(exe, "invoke", "--session", args.session, "--code-file",
                  (HERE / "preview.js").as_posix(), "--args", json.dumps(options),
                  "--timeout", "60000", timeout=75)
    if not isinstance(value, dict) or not value.get("png"):
        raise ValueError("区域渲染未返回图像")
    value.update(write_preview(value.pop("png"), args.out))
    try:
        value["usage"] = usage.report()
    except (OSError, ValueError, KeyError) as error:
        value["usageWarning"] = str(error)
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", help="lceda-pro 或 easyeda-pro 的命令或绝对路径")
    parser.add_argument("--refresh", action="store_true", help="重新读取本次使用的本机 API 文档")
    sub = parser.add_subparsers(dest="command", required=True)
    api = sub.add_parser("api")
    api.add_argument("--profile", choices=PROFILES, action="append", default=[])
    api.add_argument("--exact", action="store_true", help="按输入原名查询，禁用旧版拼写修正和目录提示")
    api.add_argument("names", nargs="*", help="Class.method 或接口类型名，默认预热区域预览用到的定义")
    api.add_argument("--full", action="store_true", help="显示完整说明和示例")
    shot = sub.add_parser("preview")
    for key in ("session", "project", "page"):
        shot.add_argument("--" + key, required=True, help="指定目标的实际 ID")
    area = shot.add_mutually_exclusive_group(required=True)
    area.add_argument("--refs", nargs="+", help="一个或多个器件位号")
    area.add_argument("--region", nargs=4, type=float, metavar=("MINX", "MINY", "MAXX", "MAXY"))
    shot.add_argument("--width", type=int, default=800)
    shot.add_argument("--padding", type=int, default=22, help="按位号取景时的额外留白，单位 10 mil")
    shot.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    choices = [shutil.which(s) for s in ([args.cli] if args.cli else ["lceda-pro", "easyeda-pro"])]
    available = [c for c in choices if c]
    if len(available) != 1:
        parser.error("请用 --cli 指定已安装的唯一目标客户端")
    exe = available[0]
    edition, build = detect(exe)
    folder = api_folder(edition, build)
    names = [k for p in getattr(args, "profile", []) for k in PROFILES[p]]
    names.extend(getattr(args, "names", []))
    docs, stats = load_docs(exe, folder, names or PREVIEW_API, args.refresh, getattr(args, "exact", False))
    result = dict(client=edition, build=build, **stats)
    if args.command == "api":
        result["folder"] = str(folder)
        if args.names or args.full:
            result["definitions"] = docs if args.full else {k: signature(v) for k, v in docs.items()}
    else:
        result.update(preview(exe, build, args))
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
        sys.exit(str(error))
