"""Self-contained, printable comparison report. Only selected diagrams are embedded."""
import base64
import csv
from html import escape
from io import BytesIO, StringIO
import zipfile
from urllib.parse import urlsplit
from .categories import CATEGORIES


def build(store,ids,archive=False):
    parts=[store.details(pid) for pid in ids]
    if not parts:
        raise ValueError("没有可导出的元件")
    fragments=["""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
    <title>参考原理图汇总</title><style>
    body{max-width:1030px;margin:50px auto;padding:0 28px;color:#172637;font:15px/1.7 "Microsoft YaHei",sans-serif}
    h1,h2{letter-spacing:-.03em}h2{margin-top:42px;border-top:2px solid #196961;padding-top:20px}
    b,a{color:#126a64}a{overflow-wrap:anywhere}figure{margin:28px 0;break-inside:avoid}
    img{display:block;max-width:100%;margin:10px auto;max-height:75vh}
    table{width:100%;border-collapse:collapse}th,td{padding:10px 12px;border-bottom:1px solid #dfe6ec;text-align:left}
    th{background:#edf3f5}small{color:#52606e}.note{white-space:pre-wrap}
    @media print{body{margin:0;font-size:11px}section{break-before:page}img{max-height:62vh}}
    </style><h1>参考原理图汇总</h1>"""]
    selected=sum(f["selected"] for p in parts for f in p["figures"])
    fragments += [f"<p>{len(parts)} 个元件 · {selected} 张参考图</p>",
                  "<small>原厂资料与用户选图仅供方案核对。自动定位结果、订货后缀及适用条件仍需核实。</small>",
                  "<table><tr><th>型号</th><th>板块</th><th>厂商</th><th>立创编号</th><th>封装</th><th>关键参数</th><th>选图</th></tr>"]
    for p in parts:
        fragments.append(f'<tr><td><a href="#p{p["id"]}">{escape(p["part"])}</a></td>'+
            "<td>"+escape(CATEGORIES[p["category"]])+"</td>"+
            "".join("<td>"+escape(p[k] or "—")+"</td>" for k in ("vendor","code"))+
            "<td>"+escape(p["package"] or (p["supplier_package"]+"（商城）" if p["supplier_package"] else "—"))+"</td>"+
            "<td>"+escape(p["specs"] or "—")+"</td>"+
            f'<td>{sum(f["selected"] for f in p["figures"])}</td></tr>')
    fragments.append("</table>")
    contents={}
    rows=StringIO()
    writer=csv.writer(rows)
    writer.writerow(["厂商型号","厂商","立创编号","嘉立创封装","资料类型","版本","PDF 页码","图题","来源","截图","手册 SHA256","商城封装","元件板块","关键参数"])
    for p in parts:
        fragments.append(f'<section id="p{p["id"]}"><h2>{escape(p["part"])}</h2><b>'+
                         escape(" · ".join(p[k] for k in ("vendor","code","package") if p[k]))+
                         '</b><p class="note">'+escape(p["note"])+'</p>')
        if p["specs"]:
            fragments.append('<p class="note"><b>关键参数</b>　'+escape(p["specs"])+'</p>')
        for d in p["docs"]:
            figs=[f for f in p["figures"] if f["ref"]==d["id"] and f["selected"]]
            url=d["source"]
            link=escape(url.rsplit("/",1)[-1])
            if urlsplit(url).scheme=="https":
                link=f'<a href="{escape(url)}" rel="noopener noreferrer">{escape(url)}</a>'
            title=" · ".join(str(x) for x in (d["kind"],d["revision"],d["board"],f'{d["pages"]} 页') if x)
            fragments.append("<h3>"+escape(title)+"</h3><p>"+link+"</p>")
            if not d["exact"]:
                fragments.append("<p>资料按基础型号关联，需核对完整订货号。</p>")
            for f in figs:
                blob=store.image(f["id"])
                path=f'part-{p["id"]}/doc-{d["id"]}-page-{f["page"]}-{f["id"]}.png'
                if archive:
                    contents[path]=blob
                source=base64.b64encode(blob).decode("ascii")
                title=f["title"]+(" · 图中另有型号 "+f["variant"] if f["variant"] else "")
                fragments.append(f'<figure><figcaption><b>PDF 第 {f["page"]} 页</b>　{escape(title)}</figcaption>'+
                                 f'<img alt="参考原理图" src="data:image/png;base64,{source}"></figure>')
                values=[p["part"],p["vendor"],p["code"],p["package"],d["kind"],d["revision"],
                        str(f["page"]),title,url,path,d["sha"],p["supplier_package"],CATEGORIES[p["category"]],p["specs"]]
                writer.writerow([("'"+v if v.lstrip().startswith(("=","+","-","@")) else v) for v in values])
        if not any(f["selected"] for f in p["figures"]):
            fragments.append("<p>尚未选图</p>")
        fragments.append("</section>")
    html=("\n".join(fragments)+"</html>").encode("utf8")
    if not archive:
        return html
    result=BytesIO()
    with zipfile.ZipFile(result,"w",compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("参考原理图汇总.html",html)
        z.writestr("原图索引.csv",rows.getvalue().encode("utf-8-sig"))
        for name,data in contents.items():
            z.writestr(name,data)
    return result.getvalue()
