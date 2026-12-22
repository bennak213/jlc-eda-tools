"""Find candidate schematic pages, keeping page numbers and evidence for visual review."""
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unicodedata

ROOT = Path(__file__).resolve().parents[3]
CACHE = ROOT / "tmp/new-design-cache"
APP = re.compile(r'\b(?:typical|reference|simplified)\s+(?:network\s+)?applications?\b|'
                 r'application\s+(?:schematic|circuit|diagram)|reference (?:schematic|circuit)|'
                 r'(?:典型|参考|简化)?应用(?:原理图|电路|线路|图)|典型电路|参考(?:设计|电路|原理图)|典型应用')
HEADING = re.compile(r'^(?:\d+(?:\.\d+)*[.、]?\s*)?(?:typical applications?(?: schematic| circuit)?|'
                     r'(?:(?:typical|reference) )?(?:application circuit|schematic)(?: diagram)?|'
                     r'(?:典型|参考)?应用(?:原理图|电路|线路|图)|典型应用|参考电路|原理图)$')
TAG = re.compile(r'(?:\bfig(?:ure)?[. ]*|图\s*)(\d+(?:[.-]\d+)*)(?![\d-])')
TOC = re.compile(r'(?:\.\s*){3,}|…{2,}|[·•]{3,}')
NEGATIVE = re.compile(r'\b(?:package (?:outline|dimensions)|land pattern|pin configuration|'
                      r'timing diagram|waveforms?|test circuits?|pcb layout|block diagram|typical characteristics)\b|'
                      r'封装尺寸|测试电路|引脚排列|典型特性|时序图|功能框图|内部框图')
SIGNALS = re.compile(r'\b(?:vin|vout|vcc|vdd|gnd|pgnd|agnd|sda|scl|fb|sw[12]?|en|bat)\b')
PARTS = re.compile(r'\b[rcdqlu]\d{1,3}\b')
DESIGN = re.compile(r'design (?:requirements|parameters)|bill of materials|设计要求|设计参数|物料清单')
FIGURE_CIRCUIT = re.compile(r'schematic|原理图|供电电路|power supply|application circuit')
SECTIONS = {
    "pins": ["引脚定义", "管脚定义", "pin definition", "pin description", "pin configuration"],
    "electrical": ["电气特性", "电气参数", "推荐工作条件", "electrical characteristics", "recommended operating"],
    "settings": ["设置充电电流", "充电电流设置", "设置电池端充电电流", "ichg=", "计算公式", "charge current setting", "selection of inductor"],
    "bom": ["bom", "物料清单", "bill of materials"],
}


def normalize(line):
    s = " ".join(unicodedata.normalize("NFKC", line).casefold().split())
    s = re.sub(r'(?<=[一-鿿])\s+(?=[一-鿿])', '', s)
    # Windows OCR often exchanges lowercase L with uppercase I.
    return (s.replace('typicai', 'typical').replace('appiication', 'application')
            .replace('sim ified schematic', 'simplified schematic')
            .replace('applicatlon', 'application').replace('flgure', 'figure'))


def caption(line):
    m = TAG.match(line)
    if m and not re.match(r'\s+(?:shows|illustrates|depicts)\b', line[m.end():]):
        return m[1]


def rank(pages):
    """Collect captions first, then resolve unambiguous cross-page figure references."""
    rows = []
    captions = {}
    for page, raw in enumerate(pages, 1):
        lines = [(v.strip(), normalize(v)) for v in raw.splitlines() if v.strip() and not TOC.search(v)]
        rows.append(lines)
        for source, s in lines:
            num = caption(s)
            if num:
                captions.setdefault(num, []).append((page, source))
    found = {}

    def offer(page, score, titles, signals, tag=None):
        if score >= 4 and score > found.get(page, {}).get("score", -1):
            found[page] = dict(page=page, score=score, evidence=[s[:160] for s in titles[:3]],
                               signals=signals, figure=tag)

    for page, lines in enumerate(rows, 1):
        text = "\n".join(s for _, s in lines)
        heads = [v for v, s in lines if HEADING.fullmatch(s)]
        figs = [(v, caption(s)) for v, s in lines if caption(s)]
        descriptions = [v for v, s in lines if APP.search(s)]
        caps = [(v, k) for v, k in figs if FIGURE_CIRCUIT.search(normalize(v)) or APP.search(normalize(v))]
        parts = len(set(PARTS.findall(text)))
        nets = len(set(SIGNALS.findall(text)))
        drawing = (len(pages) == 1 and parts >= 4 and nets >= 1 and
                   re.search(r'\b(?:title|sheet)\s*:|图名|图号', text))
        dense = parts >= 5 and nets >= 2 or drawing
        if dense and not (heads or caps or descriptions) and (figs or NEGATIVE.search(text)):
            continue
        if not (heads or descriptions or caps or dense):
            continue
        indicators = dict(designators=parts, networks=nets)
        score = (7 * bool(heads) + 3 * bool(descriptions) + 7 * bool(caps)
                 + 2 * bool(figs) + min(6, parts) + min(4, nets)
                 - 5 * bool(re.search(r'简化|simplified', text))
                 - 5 * bool(re.search(r'目录|table of contents', text))
                 - 2 * (page == 1))
        if not heads and not caps and NEGATIVE.search(text):
            score -= 7
        if figs and heads and DESIGN.search(text):
            score += 4
        if not caps and re.search(r'output current \(a\)|efficiency vs|test condition', text):
            score -= 4
        if not heads and not caps and re.search(r'\b(?:bom|parts list|bill of materials|bo m)\b', text):
            score -= 6
        if page < len(rows) and DESIGN.search(normalize(pages[page])):
            score += 3
        if not (heads or descriptions or caps):
            score = min(score, 6)
        useful = caps or (figs if heads and len(figs) == 1 else [])
        titles = list(dict.fromkeys([s for s, _ in useful] + heads + descriptions))
        if drawing and not titles:
            titles = ["单页图纸含标题栏、元件位号及网络名"]
            score = max(4, score)
        offer(page, score, titles, indicators, useful[0][1] if len(useful) == 1 else None)
        for raw, s in lines:
            if caption(s) or not (APP.search(s) or FIGURE_CIRCUIT.search(s)):
                continue
            for number in TAG.findall(s):
                matches = captions.get(number, [])
                if len(matches) != 1:
                    continue
                dest, label = matches[0]
                if dest != page and not NEGATIVE.search(normalize(label)):
                    offer(dest, score + 3, [label, raw], {"referencedFrom": page}, number)
    return sorted(found.values(), key=lambda r: (-r["score"], r["page"]))


def store_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf8") as fp:
        json.dump(obj, fp, ensure_ascii=False)
    os.replace(fp.name, path)


def load_json(path):
    try:
        return json.loads(path.read_bytes())
    except (OSError, ValueError):
        return None


def ocr_engine(mode):
    if mode == 'off':
        return None
    if mode in ('auto', 'windows') and os.name == 'nt' and shutil.which('powershell.exe'):
        return "windows"
    if mode in ('auto', 'tesseract') and shutil.which('tesseract'):
        return "tesseract"


def windows_ocr(folder, size):
    cmd = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
           "-File", str(Path(__file__).with_name("reference_ocr.ps1")), "-Folder", str(folder.resolve())]
    proc = subprocess.run(cmd, capture_output=True, timeout=30+size*12)
    if proc.returncode:
        raise ValueError("Windows OCR 不可用，请检查系统语言包")
    for raw in proc.stdout.decode("utf-8-sig").splitlines():
        entry = json.loads(raw)
        yield int(entry["page"]), entry


def tess_ocr(folder, lang):
    for file in sorted(folder.glob("*.png")):
        result = subprocess.run(["tesseract", str(file), "stdout", "-l", lang, "tsv"],
                                timeout=35, capture_output=True)
        if result.returncode:
            yield int(file.stem), {"error": result.stderr.decode('utf8', 'replace')[:160]}
            continue
        lines = []
        for row in csv.DictReader(result.stdout.decode("utf8").splitlines(), delimiter="\t",
                                  quoting=csv.QUOTE_NONE):
            if row["level"] == "4":
                lines.append(dict(text="", y=int(row["top"]), h=int(row["height"])))
            if row["level"] == "5" and lines:
                lines[-1]["text"] += " " + row["text"]
        yield int(file.stem), dict(lines=lines, language=lang)


def extract(doc, sha, cache, mode="auto", limit=40, lang="eng"):
    """Serial PDF access only. PyMuPDF documents must not cross worker threads."""
    key = cache / f"pdf-v1-{sha}.json"
    pages = load_json(key)
    hit = isinstance(pages, list) and len(pages) == len(doc) and all(isinstance(x, str) for x in pages)
    if not hit:
        pages = [p.get_text() for p in doc]
        store_json(key, pages)
    def sparse_layer(i, text):
        count = len(re.sub(r'\s+', '', text))
        if count < 64:
            return True
        if count > 350 or APP.search(normalize(text)):
            return False
        page = doc[i-1]
        return any(abs((r["bbox"][2]-r["bbox"][0])*(r["bbox"][3]-r["bbox"][1])) >=
                   .55 * page.rect.get_area() for r in page.get_image_info())
    sparse = [i for i, t in enumerate(pages, 1) if sparse_layer(i, t)]
    engine = ocr_engine(mode)
    info = dict(engine=engine, sparse=sparse, pages=[], cached=[], skipped=[], errors={})
    boxes = {}
    if not sparse or not engine:
        info["skipped"] = sparse
        if sparse and mode != "off" and not engine:
            info["error"] = "未找到可用的本地 OCR 引擎"
        return pages, boxes, info, hit
    suffix = hashlib.sha256((engine + lang).encode()).hexdigest()[:12]
    def path(i):
        return cache / "ocr-v1" / sha / f"{suffix}-{i}.json"

    def use(i, result):
        lines = result["lines"]
        boxes[i] = [(r['y']/result["scale"], (r['y']+r['h'])/result["scale"], r['text']) for r in lines]
        pages[i-1] += "\n" + "\n".join(r["text"] for r in lines)
        info["pages"].append(i)

    pending = []
    for i in sparse:
        result = load_json(path(i))
        if isinstance(result, dict) and result.get("lines") and result.get("scale"):
            try:
                use(i, result)
                info["cached"].append(i)
                continue
            except (KeyError, TypeError, ValueError, ZeroDivisionError):
                pass
        pending.append(i)
    info["skipped"] = pending[limit:]
    if not pending[:limit]:
        return pages, boxes, info, hit
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)
        scales = {}
        for i in pending[:limit]:
            p = doc[i-1]
            scale = min(2.3, 1780 / max(p.rect.width, p.rect.height))
            scales[i] = scale
            p.get_pixmap(matrix=matrix(scale), alpha=False).save(folder / f"{i}.png")
        try:
            results = windows_ocr(folder, len(scales)) if engine == 'windows' else tess_ocr(folder, lang)
            for i, result in results:
                if not result.get("lines"):
                    info["errors"][i] = result.get("error", "未识别到文字")
                    continue
                result["scale"] = scales[i]
                use(i, result)
                store_json(path(i), result)
        except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError) as e:
            info["error"] = str(e)[:180]
    return pages, boxes, info, hit


def matrix(scale):
    import pymupdf
    return pymupdf.Matrix(scale, scale)


def lines_for(page):
    # Use page coordinates after rotation, matching renderRegion and clip.
    import pymupdf
    for b in page.get_text("dict", flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES)["blocks"]:
        for line in b.get("lines", ()):
            rect = pymupdf.Rect(line["bbox"]) * page.rotation_matrix
            yield rect.y0, rect.y1, "".join(s["text"] for s in line["spans"])


def clip_for(page, card, boxes=()):
    """Crop only at clear section / caption boundaries. Keep whole page if ambiguous."""
    import pymupdf
    full = page.rect
    h = full.height
    lines = sorted((y, z, normalize(t)) for y, z, t in [*lines_for(page), *boxes] if t.strip() and not TOC.search(t))
    heads = [(y, z) for y, z, s in lines if HEADING.fullmatch(s)]
    figs = [(y, z, caption(s)) for y, z, s in lines if caption(s)]
    targets = [(y, z) for y, z, k in figs if k == card.get("figure")]
    top, bottom = 0, h
    if len(targets) == 1 and (heads or targets[0][0] > .3*h):
        y, z = targets[0]
        before = [a for a, b in heads if b < y-0.12*h]
        if before:
            top = max(before)-6
        elif not boxes:
            # Find a gap before a captioned diagram in the absence of a heading.
            pm = page.get_pixmap(matrix=matrix(min(1, 1000/max(full.width, h))), colorspace=pymupdf.csGRAY)
            ink = pm.samples
            occupied = ''.join('x' if min(ink[r*pm.width:(r+1)*pm.width]) < 175 else ' '
                               for r in range(pm.height))
            gaps = [m.end()*h/pm.height for m in re.finditer(' {12,}', occupied)
                    if m.end()*h/pm.height < y-0.2*h]
            if gaps:
                top = max(gaps)-12
        bottom = z+10
    elif heads:
        top = heads[0][0]-6
        # There may be multiple example circuits for suffixes of a family.
        ends = [y for y, _, s in lines if y > top+.22*h and DESIGN.search(s)]
        if ends:
            bottom = min(ends)-5
        elif figs and max(z for _, z, _ in figs) > top + .3*h:
            bottom = max(z for _, z, _ in figs)+18
    rect = pymupdf.Rect(0, max(0, top), full.width, min(h, bottom))
    if rect.height < .2*h or rect.height >= .96*h:
        return full
    return rect


def png(page, clip=None, scale=1.8, max_side=2100):
    r = clip if clip is not None else page.rect
    zoom = min(scale, max_side / max(r.width, r.height))
    return page.get_pixmap(matrix=matrix(zoom), clip=r, alpha=False).tobytes('png')


def analyze(data, *, cache=CACHE, top=3, mode="auto", limit=40, lang="eng", selected=(), full=False):
    import pymupdf
    sha = hashlib.sha256(data).hexdigest()
    images = {}
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        if not doc.is_pdf or doc.needs_pass:
            raise ValueError("需要可直接打开且不要求密码的 PDF")
        if not 1 <= len(doc) <= 1500:
            raise ValueError(f"PDF 页数异常（{len(doc)} 页），支持 1 到 1500 页")
        pages, boxes, ocr, cache_hit = extract(doc, sha, cache, mode, limit, lang)
        ranked = rank(pages)
        if selected:
            if any(n < 1 or n > len(doc) for n in selected):
                raise ValueError("指定页码越界")
            index = {r["page"]: r for r in ranked}
            ranked = [dict(index.get(n, {}), page=n, manual=True) for n in dict.fromkeys(selected)]
        cards = ranked[:top]
        hits = {"application": [r["page"] for r in cards]}
        texts = [normalize(p) for p in pages]
        for k, choices in SECTIONS.items():
            hits[k] = [i for i, s in enumerate(texts, 1) if any(w in s for w in choices)]
        for card in cards:
            n = card["page"]
            page = doc[n-1]
            clip = page.rect if card.get("manual") else clip_for(page, card, boxes.get(n, ()))
            name = f"circuit-{n}.png"
            images[name] = png(page, clip, scale=2.3)
            card.update(image=name, clip=[round(v, 2) for v in clip], cropped=clip != page.rect,
                        ocr=n in boxes, pageSize=[round(page.rect.width, 1),round(page.rect.height, 1)])
        if full:
            for n in sorted(set(hits['application']+hits["pins"]+hits["bom"])):
                images[f"page-{n}.png"] = png(doc[n-1], scale=1.6)
        info = dict(sha256=sha, pages=len(doc), candidates=cards, sections=hits, textAvailable=any(texts),
                    textCacheHit=cache_hit, ocr=ocr, status="review" if cards else
                    ("needs_ocr" if ocr["skipped"] or ocr.get("error") or ocr["errors"] else "check_manually"))
    return info, images, pages
