"""Rank local search results per designator. Never change the BOM."""
from decimal import Decimal
import re
import unicodedata

import common_parts

FIELDS = {
    "minVoltage": (r"额定电压|直流反向耐压|反向耐压", "V"),
    "minCurrent": (r"额定电流|整流电流|输出电流", "A"),
    "minSaturation": (r"饱和电流", "A"),
    "minRipple": (r"纹波电流", "A"),
    "minPower": (r"额定功率|功率", "W"),
}
SCALE = {"p": -12, "n": -9, "u": -6, "m": -3, "": 0, "k": 3, "K": 3, "M": 6}
NUMBER = re.compile(r"(\d+(?:\.\d+)?)\s*([pnumkKM]?)([FHVAWΩ])", re.ASCII)


def clean(value):
    return unicodedata.normalize("NFKC", value or "").replace("μ", "u").strip()


def quantity(value):
    match = NUMBER.fullmatch(clean(value))
    if not match:
        raise ValueError("使用带单位的数值，例如 100nF、68uH、10kΩ、500mA")
    return Decimal(match[1]).scaleb(SCALE[match[2]]), match[3]


def field(desc, pattern):
    m = re.search(r"(?:^|;)\s*(?:" + pattern + r")(?:\([^;:]*\))?\s*:\s*([^;@]+)", desc)
    return m[1].strip() if m else ""


def preferences(requirements, parts, unavailable):
    result = {}
    for ref, req in requirements.items():
        if not isinstance(req.get("terms"), list) or not req["terms"] or any(
                not isinstance(t, str) or not t.strip() or len(t) > 100 for t in req["terms"]):
            raise ValueError("请提供非空的器件检索词数组 " + ref)
        unknown = set(req) - {"terms", "value", "model", "modelPrefix", "package", "code",
                              "description", "query", "limit", "dielectric", "maxTolerance", *FIELDS}
        if unknown:
            raise ValueError(f"{ref} 未知筛选条件 {sorted(unknown)}")
        if "value" in req and quantity(req["value"])[1] not in ("F", "H", "Ω"):
            raise ValueError("value 仅支持容值、感值、阻值")
        if "maxTolerance" in req and not re.fullmatch(r"\d+(?:\.\d+)?%", req["maxTolerance"]):
            raise ValueError("maxTolerance 使用百分数，例如 10%")
        for key, (_, unit) in FIELDS.items():
            if key in req and quantity(req[key])[1] != unit:
                raise ValueError(f"{key} 应使用 {unit}")
        if "code" in req and not re.fullmatch("C[0-9]+", req["code"]):
            raise ValueError("立创编号无效 " + ref)
        query = req.get("query") or req.get("value") or req.get("model", "")
        if not req.get("query") and query.endswith("F"):
            query += " " + " ".join(req.get(k, "") for k in
                                    ("minVoltage", "package", "description", "dielectric", "maxTolerance"))
        pick = common_parts.pick(parts, query, {code:"out" for code in unavailable})
        result[ref] = pick
    return result


def terms(req, preference):
    codes = [req.get("code"), preference.get("preferred", {}).get("code")]
    codes += [a["code"] for a in preference.get("alternatives", [])]
    return list(dict.fromkeys([c for c in codes if c] + req["terms"]))


def assess(row, req):
    desc = clean(row.get("desc"))
    name, package = clean(row.get("n")).upper(), clean(row.get("p")).upper()
    missing, conflicts = [], []
    for key, actual in (("model", name), ("modelPrefix", name), ("package", package)):
        if key not in req:
            continue
        needed = clean(req[key]).upper()
        if not actual:
            missing.append(key)
        elif key == "package":
            if not re.match(re.escape(needed) + r"(?:$|[_-])", actual):
                conflicts.append(key)
        elif not (actual.startswith(needed) if key == "modelPrefix" else actual == needed):
            conflicts.append(key)
    if req.get("description") and clean(req["description"]).lower() not in desc.lower():
        missing.append("description")
    if req.get("dielectric"):
        actual = field(desc, "温度系数|介质|材质")
        if not actual:
            missing.append("dielectric")
        elif actual.upper() != req["dielectric"].upper():
            conflicts.append("dielectric")
    if req.get("maxTolerance"):
        percent = re.fullmatch(r"±?\s*(\d+(?:\.\d+)?)%", field(desc, "精度|容差"))
        if not percent:
            missing.append("maxTolerance")
        elif Decimal(percent[1]) > Decimal(req["maxTolerance"][:-1]):
            conflicts.append("maxTolerance")
    for key, (pattern, _) in {"value": (r"容值|电容值|电感值|阻值|电阻值", ""), **FIELDS}.items():
        if key not in req:
            continue
        raw = field(desc, pattern)
        if not NUMBER.fullmatch(raw):
            missing.append(key)
            continue
        n, unit = quantity(raw)
        target, expected = quantity(req[key])
        if unit != expected or (n != target if key == "value" else n < target):
            conflicts.append(key)
    return conflicts, missing


def select(requirements, responses, prefs, unavailable=()):
    raw = {}
    for response in responses:
        if "ok" in response:
            if not response["ok"]:
                raise ValueError("检索失败，不能按无候选处理")
            response = response["value"]
        for t, result in response["res"].items():
            raw.setdefault(t, []).extend(result["rows"])
    summary, details = {}, {}
    for ref, req in requirements.items():
        pref = prefs[ref]
        preferred = pref.get("preferred", {}).get("code")
        seen, accepted, unknown, excluded = set(), [], [], {}
        for t in terms(req, pref):
            for row in raw.get(t, []):
                code = row.get("code")
                if not code or code in seen:
                    continue
                seen.add(code)
                conflict, missing = assess(row, req)
                if code in unavailable:
                    conflict.append("缺货")
                if conflict:
                    excluded[code] = conflict
                    continue
                item = {k:row.get(k) for k in ("code", "n", "p", "desc", "brand")}
                if missing:
                    unknown.append(dict(item, missing=missing))
                else:
                    accepted.append(item)
        def rank(item):
            desc = clean(item.get("desc"))
            return (item["code"] != req.get("code"), item["code"] != preferred,
                    not bool(NUMBER.fullmatch(field(desc, "纹波电流"))))
        accepted.sort(key=rank)
        limit = req.get("limit", 5)
        if type(limit) is not int or not 1 <= limit <= 30:
            raise ValueError("每个位号保留 1 到 30 条")
        summary[ref] = [r["code"] for r in accepted[:limit]]
        details[ref] = dict(shortlist=accepted[:limit], extra=accepted[limit:], unverified=unknown,
                            excluded=excluded, preference=pref, missingTerms=[t for t in req["terms"] if t not in raw])
    return dict(raw=sum(map(len, raw.values())), kept=sum(map(len, summary.values())), codes=summary,
                unverified=sum(len(d["unverified"]) for d in details.values()), details=details)
