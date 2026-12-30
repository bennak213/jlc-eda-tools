"""Read LCSC's public product metadata for one exact supplier code."""
import json
import re
from urllib.parse import parse_qs, urlsplit

import reference_sources as web


def product(code):
    if not isinstance(code,str) or not re.fullmatch(r"C[1-9][0-9]{0,11}",code):
        raise ValueError("请填写立创编号，如 C181692")
    _,blob=web.download("https://www.lcsc.com/product-detail/"+code+".html",("lcsc.com",),pdf=False)
    nodes=[]
    for raw in re.findall(r"""<script\b[^>]*type=["']application/ld\+json["'][^>]*>(.*?)</script>""",
                           blob.decode("utf8","replace"),re.I|re.S):
        try:
            parsed=json.loads(raw)
        except ValueError:
            continue
        for obj in parsed if isinstance(parsed,list) else [parsed]:
            if isinstance(obj,dict):
                nodes.extend(n for n in obj.get("@graph",[obj]) if isinstance(n,dict)
                             and n.get("@type")=="Product" and n.get("sku")==code)
    if len(nodes)!=1:
        raise ValueError("商城未返回唯一匹配的立创编号，请核对或手动填写")
    node=nodes[0]
    part=web.model_key(node.get("mpn") or "")
    brand=node.get("brand") or {}
    maker=str(brand.get("name","") if isinstance(brand,dict) else brand).strip()[:100]
    package=next((str(x.get("value","")) for x in node.get("additionalProperty",[])
                  if isinstance(x,dict) and x.get("name")=="Package"),"")
    doc=node.get("subjectOf") or {}
    url=doc.get("url","") if isinstance(doc,dict) and doc.get("name")=="Datasheet" else ""
    link=urlsplit(url)
    if (link.scheme!="https" or link.netloc!="datasheet.lcsc.com"
            or parse_qs(link.query).get("productCode")!=[code] or not link.path.lower().endswith(".pdf")):
        url=""
    description=" ".join(str(node.get(k) or "")[:300] for k in ("category","description"))
    return dict(code=code,part=part,maker=maker,supplierPackage=package,url=url,classification=description)


def datasheet(part):
    info=product(part["code"])
    if info["part"]!=part["part"]:
        raise ValueError("商城料号对应 "+info["part"]+"，与记录中的完整型号不符")
    if not info["url"]:
        raise ValueError("未找到能验证立创编号的手册链接，请提供 PDF")
    return web.search(part["model"],"",domain="datasheet.lcsc.com",urls=[web.Link("datasheet",info["url"])])
