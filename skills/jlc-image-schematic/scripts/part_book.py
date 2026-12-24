"""Move verified LCSC entries from 常用清单 to four persistent category tables."""
import argparse
import concurrent.futures
import datetime as dt
from decimal import Decimal, InvalidOperation
import hashlib
import json
import os
from pathlib import Path
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
BOOK = HERE.parents[2] / "local-library/常用器件库.xlsx"
CODE = re.compile(r"C[1-9][0-9]{0,11}")
INBOX = "常用清单"
PRICE, DATE, NOTE = "参考单价 (元)", "查询日期", "备注"
TAIL = ["封装","厂商",PRICE,DATE,"选用规则",NOTE,"来源"]
HEADERS = {
    INBOX:["立创编号","备注（选填）","整理状态"],
    "电阻":["立创编号","阻值","精度","额定功率","温度系数",*TAIL],
    "电容":["立创编号","容值","耐压 (V)","精度","介质",*TAIL],
    "电感":["立创编号","感值","额定电流","饱和电流","直流电阻","精度",*TAIL],
    "其他器件":["立创编号","类别","主参数","性能与参数",*TAIL],
}
SHEETS = tuple(HEADERS)
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
ITEM = re.compile(r"https://item\.szlcsc\.com/([1-9][0-9]*)\.html")
EXCEL_EPOCH = dt.date(1899,12,30)


def classify(d):
    """Match on the function and catalog fields, never on the supplier ID prefix."""
    desc, pkg = d.get("spec") or "", d.get("package") or ""
    model = d["model"].upper()
    fields = {k.strip():v.strip() for item in desc.split(";") if ":" in item
              for k,v in [item.split(":",1)] if v.strip() not in ("", "-")}
    def first(keys):
        return next((fields[k] for k in keys.split() if k in fields), "")
    def result(kind, keys):
        return kind, first(keys) or "见参数"
    if "CPU内核" in fields or re.match("ESP32|STM32|GD32|CH32|ATMEGA|AT89", model):
        return result("无线单片机" if model.startswith("ESP32") else "单片机","CPU最大主频 频率范围 CPU内核")
    if "发光颜色" in fields or pkg.startswith("LED"):
        return result("发光二极管","发光颜色 正向压降(Vf)")
    if re.match("DS1302|DS3231|PCF8563",model) or "实时时钟" in desc:
        return result("实时时钟","接口类型")
    if "容值" in fields or re.fullmatch(r"C\d{4,5}",pkg):
        return result("贴片陶瓷电容" if re.fullmatch(r"C\d{4,5}",pkg) and "温度系数" in fields else "电容","容值")
    if "电感值" in fields or re.fullmatch(r"L\d{4,5}",pkg):
        return result("电感","电感值")
    if "阻值" in fields or re.fullmatch(r"R\d{4,5}",pkg):
        return result("电位器" if model.startswith("3296") else "电阻","阻值")
    for pattern,kind,keys in [
        ("最大充电电流|^TP4056|^IP2326","电池充电","最大充电电流"),
        ("升压|降压|DC-DC|^TPS55288|^XL1509","开关稳压器","输出电流 输出电压"),
        ("线性稳压|低压差|^AMS1117|^ME6211","线性稳压器","输出电压 输出电流"),
        ("^IP5306|电源管理","电源管理","输出电流 工作电压"),
        ("存储容量|^W25Q","存储器","存储容量"),
        ("^HX711|^ADS1|采样率","模数转换器","分辨率(位) 采样率"),
        ("^MCP47|数模转换","数模转换器","分辨率(位)"),
        ("^INA21|电流监测","电流监测","共模电压"),
        ("比较器数","比较器","比较器数"),
        ("功放类型|扬声器通道数","音频功放","输出功率"),
        ("放大器数|运算放大器","运算放大器","增益带宽积(GBW) 放大器数"),
        ("常温频差|负载电容|^XTAL","晶振","频率"),
        ("以太网|^W5500","以太网控制器","数据速率"),
        ("收发器|^MAX232|^CH34","接口芯片","数据速率"),
        ("位驱动电流|段驱动电流|^TM1637","显示驱动","位驱动电流"),
        ("^DRV88|电机驱动","电机驱动","输出电流"),
        ("^ULN2","晶体管阵列","通道数"),
        ("^NE555|定时器","定时器","工作电压"),
        ("^S8550|^S8050|三极管|晶体管极性","三极管","集电极电流(Ic)"),
        ("栅极|漏源|MOSFET","MOS 管","漏源电压(Vds)"),
        ("二极管配置|整流电流","二极管","整流电流 直流反向耐压(Vr)"),
        ("按钮形状|按键|开关长度","开关按键","电路结构"),
        ("插针结构|总PIN位数|连接器|^USB","连接器","插针结构 间距"),
    ]:
        if re.search(pattern, model+" "+desc, re.I):
            return result(kind, keys)
    return "待分类", "待核对"


def row_for(d):
    code = d["code"]
    if not CODE.fullmatch(code) or not d.get("model"):
        raise ValueError("器件库返回的编号或型号无效")
    category, value = classify(d)
    desc = (d.get("spec") or "").replace("\n"," ").strip(" ;")
    # Keep the original units, ranges and compound fields from the manufacturer.
    detail = "，".join(k.strip().replace(":"," ") for k in desc.split(";") if k.strip() and not k.endswith(":-"))
    maker = d.get("maker") or "待核对"
    pkg = d.get("package") or "待核对"
    policy = "仅备选" if code=="C14663" else "首选"
    if "待核对" in (maker,pkg) or category=="待分类" or not detail:
        policy = "待核对"
        if not detail:
            value = "待核对"
    model = d["model"].removesuffix("_"+code)
    return [code,category,maker,model,pkg,value,detail or "待核对",policy,
            "嘉立创 EDA"]



def item_url(datasheet):
    # Only construct first-party product URLs, never follow a URL provided as a spreadsheet value.
    match = re.fullmatch(r"https://item\.szlcsc\.com/(?:datasheet/[^/?#]+/)?([1-9][0-9]*)\.html(?:\?.*)?",datasheet or "")
    return f"https://item.szlcsc.com/{match[1]}.html" if match else ""


def extract_quote(page,code):
    """Only use a CNY offer on the exact product's public structured data."""
    for raw in re.findall(r'<script\b[^>]*type=["\x27]application/ld\+json["\x27][^>]*>(.*?)</script>',page,re.S|re.I):
        try:
            data=json.loads(raw)
        except ValueError:
            continue
        nodes=data if isinstance(data,list) else [data]
        for node in nodes:
            if not isinstance(node,dict):
                continue
            for product in node.get("@graph",[node]):
                if not isinstance(product,dict) or product.get("@type")!="Product" or product.get("sku")!=code:
                    continue
                offers=product.get("offers",[])
                offers=offers if isinstance(offers,list) else [offers]
                if len(offers)!=1 or not isinstance(offers[0],dict):
                    return True,None
                offer=offers[0]
                if offer.get("priceCurrency")!="CNY":
                    return True,None
                try:
                    amount=Decimal(str(offer.get("price")))
                    if amount.is_finite() and 0<amount<100000000:
                        return True,float(amount)
                except InvalidOperation:
                    pass
                return True,None
    return False,None


def quote(code,url):
    if not ITEM.fullmatch(url) or not CODE.fullmatch(code):
        return "",None
    try:
        with urllib.request.urlopen(url,timeout=10) as response:
            if response.status!=200 or response.url.split("?")[0]!=url:
                return "",None
            verified,price=extract_quote(response.read(2500000).decode("utf8","replace"),code)
            return (url,price) if verified else ("",None)
    except (OSError,ValueError,TimeoutError):
        return "",None


def category_row(item):
    code,kind,maker,_,pkg,value,_,rule,_=row_for(item)
    spec=(item.get("spec") or "").strip(" ;")
    attrs={}
    for token in spec.split(";"):
        k,sep,v=token.replace("：",":").partition(":")
        if sep and v.strip() not in ("","-"):
            attrs[k.strip()]=v.strip()
    def attr(*names):
        return next((attrs[k] for k in names if k in attrs),"未提供")
    tolerance=attr("精度","容差")
    if kind=="电阻":
        sheet="电阻"
        values=[value,tolerance,attr("功率","额定功率"),attr("温度系数")]
    elif kind in ("贴片陶瓷电容","电容"):
        sheet="电容"
        voltage=attr("额定电压","耐压","额定耐压")
        m=re.fullmatch(r"(\d+(?:\.\d+)?)\s*([kKm]?)V",voltage)
        if m:
            voltage=float(m[1])*{"":1,"k":1000,"K":1000,"m":.001}[m[2]]
        values=[value,voltage,tolerance,attr("温度系数","材质(温度系数)","介质")]
    elif kind=="电感":
        sheet="电感"
        values=[value,attr("额定电流"),attr("饱和电流(Isat)","饱和电流"),attr("直流电阻(DCR)","直流电阻"),tolerance]
    else:
        sheet="其他器件"
        labels=item.get("categories")
        if kind=="待分类" and isinstance(labels,list) and labels and isinstance(labels[-1],str):
            kind=labels[-1] or kind
        values=[kind,value,row_for(item)[6]]
    cells=[code,*values,pkg,maker,"待查",None,rule,"","嘉立创 EDA"]
    return {"sheet":sheet,"fields":dict(zip(HEADERS[sheet],cells,strict=True)),"url":""}


def read_state(path):
    """Read saved input, comments and recorded values, with no dependence on cached formulas."""
    with zipfile.ZipFile(path) as z:
        workbook=ET.fromstring(z.read("xl/workbook.xml"))
        names=[e.get("name") for e in workbook.find(NS+"sheets")]
        if names!=list(SHEETS):
            raise ValueError("请使用五表新版模板，保留工作表名称与顺序")
        def string(e):
            return "".join(x.text or "" for x in e.iter(NS+"t"))
        shared=[string(i) for i in ET.fromstring(z.read("xl/sharedStrings.xml"))] if "xl/sharedStrings.xml" in z.namelist() else []
        sheetrels={e.get("Id"):posixpath.normpath(posixpath.join("xl",e.get("Target"))).lstrip("/")
                   for e in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
        inbox,items={},{}
        for node in workbook.find(NS+"sheets"):
            name=node.get("name")
            part=sheetrels[node.get("{"+REL+"}id")]
            root=ET.fromstring(z.read(part))
            rel=posixpath.join(posixpath.dirname(part),"_rels",posixpath.basename(part)+".rels")
            targets={e.get("Id"):e.get("Target") for e in ET.fromstring(z.read(rel))} if rel in z.namelist() else {}
            links={e.get("ref"):targets.get(e.get("{"+REL+"}id"),"") for e in root.iter(NS+"hyperlink")}
            header=HEADERS[name]
            cells={}
            for cell in root.iter(NS+"c"):
                addr=cell.get("r")
                col=addr[0]
                if not addr[1:].isdecimal() or int(addr[1:])<5:
                    continue
                if name==INBOX and col=="D" and int(addr[1:])>=6:
                    continue
                if cell.find(NS+"f") is not None or cell.get("t")=="e":
                    raise ValueError(f"{name} {addr} 应填写原始数据，未改动原表")
                val=cell.findtext(NS+"v") or ""
                t=cell.get("t","n")
                if t=="s":
                    val=shared[int(val)]
                elif t=="inlineStr":
                    val=string(cell)
                elif t=="n" and val:
                    val=float(val)
                if val!="":
                    cells[addr]=val
            if [cells.get(chr(66+i)+"5") for i in range(len(header))]!=header:
                raise ValueError(name+" 表头已变化，未覆盖原表")
            for n in sorted({int(k[1:]) for k in cells if int(k[1:])>=6}):
                vals=[cells.get(chr(66+i)+str(n),"") for i in range(len(header))]
                code=str(vals[0]).strip().upper()
                if name==INBOX:
                    if n>205:
                        raise ValueError("常用清单请填 B6 至 B205")
                    inbox[n]=[vals[0],vals[1]]
                    continue
                if not CODE.fullmatch(code) or code in items:
                    raise ValueError(f"{name} 第 {n} 行有重复编号或漏填编号，已保留原表")
                fields=dict(zip(header,vals))
                fields["立创编号"]=code
                if fields[DATE]=="":
                    fields[DATE]=None
                url=links.get(chr(65+len(header))+str(n),"")
                items[code]={"sheet":name,"fields":fields,"url":url if ITEM.fullmatch(url) else ""}
        return inbox,items


def read_book(path):
    """Expose only successfully filed parts to the design assistant. Ignore inbox drafts."""
    _,entries=read_state(path)
    data={}
    for code,entry in entries.items():
        name,fields=entry["sheet"],entry["fields"]
        kind=fields.get("类别",name)
        if name=="电容" and re.fullmatch("C[0-9]{4,5}",str(fields["封装"])) and fields["介质"]!="未提供":
            kind="贴片陶瓷电容"
        value=fields[{"电阻":"阻值","电容":"容值","电感":"感值","其他器件":"主参数"}[name]]
        detail=[]
        for k in HEADERS[name][1:-len(TAIL)]:
            v=fields[k]
            if v not in ("未提供","","待核对"):
                detail.append((f"{v:g}V" if k=="耐压 (V)" and isinstance(v,(int,float)) else str(v)))
        data[code]=[code,kind,fields["厂商"],"",fields["封装"],str(value)," ".join(detail),fields["选用规则"],entry["url"] or fields["来源"]]
    return dict(enumerate(data,6)),data


def lookup(codes):
    import eda_tools
    client = shutil.which("lceda-pro")
    if not client:
        raise ValueError("未找到 lceda-pro，请启动嘉立创 EDA 专业版")
    bridge = eda_tools.query(client,"doctor")
    if not bridge.get("connected") or not bridge.get("versionMatch"):
        raise ValueError("EDA 连接或版本不匹配")
    session = next((s["sessionId"] for s in eda_tools.query(client,"session","list") if s.get("status")=="alive"),None)
    if not session:
        raise ValueError("请打开嘉立创 EDA 专业版后再更新，无需打开工程")
    result = {}
    for i in range(0,len(codes),60):
        group = codes[i:i+60]
        response = eda_tools.query(client,"invoke","--session",session,"--code-file",(HERE/"part_lookup.js").as_posix(),
                                   "--args",json.dumps(dict(codes=group)),"--timeout","150000",timeout=165)
        for code in group:
            item = response.get(code,{})
            if item.get("code")==code and item.get("model"):
                result[code] = item
            else:
                print(code, item.get("error","未返回唯一结果"))
    return result


def sort_key(entry):
    name=entry["sheet"]
    v=str(entry["fields"][HEADERS[name][1]])
    match=re.fullmatch(r"(\d+(?:\.\d+)?)\s*([pnuμµmkKMG]?)(?:Ω|F|H|ohm)",v)
    factors={"p":1e-12,"n":1e-9,"u":1e-6,"μ":1e-6,"µ":1e-6,"m":.001,"":1,"k":1e3,"K":1e3,"M":1e6,"G":1e9}
    return (float(match[1])*factors[match[2]] if match else float("inf"),v,entry["fields"]["立创编号"])


def organize(inbox,entries,fetch=lookup,pricing=quote,reprice=False):
    """Resolve unique IDs once. Only an exact, archived match consumes an inbox row."""
    import copy
    items=copy.deepcopy(entries)
    pending={}
    errors={}
    codes={str(v[0]).strip().upper() for v in inbox.values()}
    missing=sorted(code for code in codes if CODE.fullmatch(code) and code not in items)
    requests={}
    if missing:
        for code,item in fetch(missing).items():
            if code not in missing or item.get("code")!=code or not item.get("model"):
                continue
            items[code]=category_row(item)
            requests[code]=item_url(item.get("datasheet"))
    for n,vals in inbox.items():
        code=str(vals[0]).strip().upper()
        if not CODE.fullmatch(code) or code not in items:
            pending[n]=vals
            errors[n]="未匹配，保留待查" if CODE.fullmatch(code) else "请核对编号"
            continue
        note=vals[1]
        prior=items[code]["fields"][NOTE]
        if note!="" and str(note) not in str(prior).split("\n"):
            items[code]["fields"][NOTE]=str(prior)+"\n"+str(note) if prior else str(note)
        if code in entries:
            requests[code]=entries[code]["url"]
    if reprice:
        requests.update({c:v["url"] for c,v in entries.items()})
    unresolved=[c for c,url in requests.items() if c in entries and not url]
    if unresolved:
        for code,d in fetch(unresolved).items():
            if code in unresolved and d.get("code")==code:
                requests[code]=item_url(d.get("datasheet"))
    today=(dt.date.today()-EXCEL_EPOCH).days
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        jobs={c:pool.submit(pricing,c,url) for c,url in requests.items() if url}
        for code,job in jobs.items():
            url,amount=job.result()
            fields=items[code]["fields"]
            if url:
                items[code]["url"]=url
                fields["来源"]="立创商城"
            if url and amount is not None and amount>0:
                fields[PRICE],fields[DATE]=amount,today
            elif code in entries:
                print(code,"未获取新报价，保留原价格和查询日期")
    return pending,items,errors


def finalize(draft,target,tables):
    """Attach verified first-party product URLs and configure the saved Excel file."""
    ET.register_namespace("x",NS[1:-1])
    ET.register_namespace("r",REL)
    ET.register_namespace("",PKG)
    with zipfile.ZipFile(draft) as src, zipfile.ZipFile(target,"w",zipfile.ZIP_DEFLATED) as dest:
        book="xl/workbook.xml"
        w=ET.fromstring(src.read(book))
        calc=w.find(NS+"calcPr")
        if calc is None:
            calc=ET.SubElement(w,NS+"calcPr")
        calc.attrib.update(calcMode="autoNoTable",iterate="1",iterateCount="100",iterateDelta="0.001",fullCalcOnLoad="1")
        changes={book:w}
        for index,name in enumerate(SHEETS[1:],2):
            sheet=f"xl/worksheets/sheet{index}.xml"
            rel=f"xl/worksheets/_rels/sheet{index}.xml.rels"
            tree,links=ET.fromstring(src.read(sheet)),ET.fromstring(src.read(rel))
            old=tree.find(NS+"hyperlinks")
            if old is not None:
                tree.remove(old)
            for link in list(links):
                if link.get("Type")==REL+"/hyperlink":
                    links.remove(link)
            group=ET.Element(NS+"hyperlinks")
            for n,item in enumerate(tables[name],6):
                url=item["url"]
                if not ITEM.fullmatch(url):
                    continue
                key="product"+str(n)
                ET.SubElement(group,NS+"hyperlink",{"ref":chr(65+len(HEADERS[name]))+str(n),"{"+REL+"}id":key})
                ET.SubElement(links,"{"+PKG+"}Relationship",Id=key,Type=REL+"/hyperlink",Target=url,TargetMode="External")
            if len(group):
                before=next((i for i,x in enumerate(tree) if x.tag[len(NS):] in
                         ("printOptions","pageMargins","pageSetup","headerFooter","drawing","tableParts")),len(tree))
                tree.insert(before,group)
            changes[sheet],changes[rel]=tree,links
        for file in src.namelist():
            dest.writestr(file,ET.tostring(changes[file],encoding="utf-8",xml_declaration=True) if file in changes else src.read(file))


def build(target,inbox,items,errors=None,source=None,preview=None):
    runtime=Path.home()/".cache/codex-runtimes/codex-primary-runtime/dependencies/node"
    node=runtime/"bin/node.exe"
    if not node.exists():
        raise ValueError("缺少 Codex 表格运行环境，请通过 Codex 整理")
    tables={name:sorted([e for e in items.values() if e["sheet"]==name],key=sort_key) for name in SHEETS[1:]}
    depths={}
    if source:
        with zipfile.ZipFile(source) as z:
            for i,name in enumerate(SHEETS,1):
                bounds=ET.fromstring(z.read(f"xl/tables/table{i}.xml")).get("ref","")
                m=re.fullmatch(r"B5:[A-Z]+(\d+)",bounds)
                if not m or int(m[1])<=5:
                    raise ValueError(f"{name} 表格范围已变化，请保留表头")
                depths[name]=int(m[1])-5
    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
        config,draft=Path(folder)/"parts.json",Path(folder)/"draft.xlsx"
        cfg=dict(headers=HEADERS,tables=tables,inbox=inbox,depths=depths,errors=errors or {},source=str(source) if source else None,
                 preview=str(preview) if preview else None)
        config.write_text(json.dumps(cfg,ensure_ascii=False,allow_nan=False),encoding="utf8")
        proc=subprocess.run([node,HERE/"part_book.mjs",config,draft,runtime],capture_output=True,timeout=120)
        if proc.returncode:
            raise ValueError(proc.stderr.decode("utf8","replace")[-1000:])
        if preview:
            print(proc.stdout.decode("utf8","replace")[:900])
        finalize(draft,target,tables)
        if read_state(target)!=(inbox,items):
            raise ValueError("编号、备注、价格或分类与计划不符，已保留原表")


def refresh(book,fetch=lookup,pricing=quote,reprice=False):
    book=book.resolve()
    def snapshot():
        if book.with_name("~$"+book.name).exists():
            raise ValueError("请保存并关闭表格后整理")
        return hashlib.sha256(book.read_bytes()).hexdigest()
    before=snapshot()
    inbox,entries=read_state(book)
    if not inbox and not (reprice and entries):
        print("常用清单为空，无需整理")
        return []
    pending,items,errors=organize(inbox,entries,fetch,pricing,reprice)
    with tempfile.TemporaryDirectory(dir=book.parent) as folder:
        ready=Path(folder)/"ready.xlsx"
        build(ready,pending,items,errors,source=book)
        if snapshot()!=before:
            raise ValueError("整理期间表格被修改，已保留原表")
        backup=book.with_suffix(".xlsx.bak")
        shutil.copy2(book,Path(folder)/"backup")
        os.replace(Path(folder)/"backup",backup)
        os.replace(ready,book)
    print(f"新增 {len(items)-len(entries)} 个，合并 {len(inbox)-len(pending)-(len(items)-len(entries))} 条，保留 {len(pending)} 条待核对。")
    for n,msg in errors.items():
        print(f"B{n}",msg)
    unknown=[code for code,entry in items.items() if entry["fields"][PRICE]=="待查"]
    if unknown:
        print("价格待查",*unknown)
    return list(pending)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--book",type=Path,default=BOOK)
    parser.add_argument("--prices",action="store_true",help="同时刷新所有已归类器件的参考单价")
    args=parser.parse_args()
    try:
        refresh(args.book,reprice=args.prices)
    except (OSError,ValueError,KeyError,zipfile.BadZipFile,subprocess.SubprocessError,ET.ParseError) as exc:
        sys.exit("未更新原表。"+str(exc))
