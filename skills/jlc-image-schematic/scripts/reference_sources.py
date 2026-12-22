"""Bounded, opt-in manufacturer discovery. Do not send drawings or preferences."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from html.parser import HTMLParser
import http.client
import re
import socket
import ipaddress
from urllib.parse import quote, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


MAX_PDF = 48 * 1024 * 1024
MAX_INDEX = 5 * 1024 * 1024
TI = ("ti.com", "ti.com.cn")
VENDORS = {"TI": TI, "ST": ("st.com",), "ADI": ("analog.com",), "NXP": ("nxp.com",),
           "ON": ("onsemi.com",), "INFINEON": ("infineon.com",), "MICROCHIP": ("microchip.com",),
           "INJOINIC": ("injoinic.com", "injoinic.com.cn"), "MPS": ("monolithicpower.com",)}
KINDS = ("datasheet", "evm", "design")
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+/-]{0,79}")


def model_key(value):
    value = value.strip().upper()
    if not MODEL.fullmatch(value) or '..' in value:
        raise ValueError("请提供一个具体型号")
    return value


def queries(model, vendor="", domain=""):
    key = model_key(model)
    domain = domain or next(iter(VENDORS.get(vendor.upper(), ())), "")
    prefix = f"site:{domain} " if domain else ""
    return [prefix + term for term in (
        f'"{key}" datasheet filetype:pdf', f'"{key}" "typical application" schematic',
        f'"{key}" evaluation board schematic BOM', f'"{key}" EVM user guide filetype:pdf',
        f'"{key}" reference design', f'"{key}" 典型应用 原理图 评估板')]


def check_url(url, hosts):
    parsed = urlsplit(url)
    h = parsed.hostname or ""
    if (parsed.scheme != "https" or parsed.port not in (443, None) or parsed.username is not None or
            "\\" in url or any(c.isspace() for c in url) or
            not any(h == domain or h.endswith("." + domain) for domain in hosts)):
        raise ValueError("仅允许指定厂商域下的 HTTPS 资料链接")
    if not all(ipaddress.ip_address(item[4][0]).is_global for item in socket.getaddrinfo(h, 443)):
        raise ValueError("资料站点必须解析到公网地址")


class VendorRedirect(HTTPRedirectHandler):
    def __init__(self, hosts):
        self.hosts = hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl, self.hosts)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url, hosts, *, pdf=True):
    check_url(url, hosts)
    limit = MAX_PDF if pdf else MAX_INDEX
    opener = build_opener(VendorRedirect(hosts))
    request = Request(url, headers={"User-Agent": "SchematicReference/1.0", "Accept-Encoding": "identity"})
    for attempt in range(2):
        with opener.open(request, timeout=16) as response:
            final = response.geturl()
            data = response.read(limit + 1)
        if len(data) > limit or not data:
            raise ValueError("资料为空或超过下载上限")
        if pdf and b"%PDF-" not in data[:1024]:
            raise ValueError("返回内容不是 PDF")
        if not pdf or b"%%EOF" in data[-4096:]:
            return final, data
    raise ValueError("PDF 下载不完整，重试后仍然缺少文件尾")


@dataclass(frozen=True)
class Link:
    kind: str
    url: str
    board: str = ""


class ProductLinks(HTMLParser):
    """Only read anchors. Never evaluate scripts or follow arbitrary page instructions."""
    def __init__(self):
        super().__init__()
        self.links = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        if tag == "a" and attr.get("href"):
            self.current = [attr["href"], " ".join(attr.get(k) or "" for k in ("title","data-navtitle"))]
            self.links.append(self.current)

    def handle_data(self, data):
        if self.current:
            self.current[1] += " " + data

    def handle_endtag(self, tag):
        if tag == "a":
            self.current = None


def product_links(model, url, html, *, ti=False, board="", hosts=()):
    parser = ProductLinks()
    parser.feed(html)
    current_board = ""
    output = []
    for href, title in parser.links:
        link = urljoin(url, href)
        parsed = urlsplit(link)
        host = parsed.hostname or ""
        if parsed.scheme != 'https' or (hosts and not any(host == h or host.endswith('.'+h) for h in hosts)):
            continue
        path = parsed.path
        info = (title + " " + path).lower()
        if ti and path.startswith("/tool/"):
            current_board = path.rstrip("/").split("/")[-1].upper()
            continue
        if not re.search(r'\.pdf$|/lit/pdf/[\w-]+$|/lit/ug/', path, re.I):
            continue
        if ti:
            if (current_board.startswith(model) and "evm" in current_board.lower()
                    and re.search(r'evaluation board\|user guide|evm user|/lit/ug/', info)
                    and (not board or current_board == board)):
                output.append(Link("evm", link, current_board))
            continue
        if re.search(r'layout|gerber|mechanical drawing|pcb artwork|布局图|机械图', info):
            continue
        if re.search(r'eval|evm|demo board|user guide|user-guides|用户指南|评估板', info):
            kind = "evm"
        elif re.search(r'datasheet|data.sheet|数据手册', info):
            kind = "datasheet"
        elif re.search(r'schematic|reference design|application note|参考设计|原理图', info):
            kind = "design"
        else:
            continue
        if board and kind != "datasheet" and board.casefold() not in info:
            continue
        # Do not follow incidental links to third-party sites or neighbouring products.
        if kind == "datasheet" and model.casefold() not in info and "download datasheet" not in info:
            continue
        if kind == "datasheet" and re.search(re.escape(model.casefold())+r"[-_][a-z0-9]+\.pdf",path.lower()):
            continue
        output.append(Link(kind, link, board if kind == "evm" else ""))
    items = list(dict.fromkeys(output))
    items.sort(key=lambda item: (model.casefold() not in item.url.lower(), KINDS.index(item.kind)))
    return items[:6]


def search(model, vendor, *, board="", product="", domain="", urls=(), fetch=download):
    """Run direct PDF requests and product-page discovery concurrently. Keep partial results."""
    model = model_key(model)
    vendor = vendor.upper()
    if board:
        board = model_key(board)
    hosts = VENDORS.get(vendor, ())
    if domain:
        domain = domain.lower()
        if not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}", domain):
            raise ValueError("厂商域名格式错误")
        hosts = (*hosts, domain)
    if not hosts:
        raise ValueError("需要厂商域名 --domain 或受支持的 --vendor")
    direct = list(urls)
    if len(direct) > 8:
        raise ValueError("每次最多指定 8 个链接")
    if vendor == 'TI' and not product and not direct:
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9-]*", model):
            raise ValueError("请使用 TI 产品页基础型号，完整订货号放在 --part")
        product = "https://www.ti.com/product/" + quote(model)
        direct.append(Link("datasheet", f"https://www.ti.com/lit/ds/symlink/{model.lower()}.pdf"))
    if vendor == 'ADI' and not product and not direct:
        slug = quote(model.lower(),safe="")
        product = f"https://www.analog.com/en/products/{slug}.html"
        direct.append(Link("datasheet", f"https://www.analog.com/media/en/technical-documentation/data-sheets/{slug}.pdf"))
    if not product and not direct:
        raise ValueError("请用 queries 生成并行检索词，再提供 --product 或 --url 类型 PDF网址")
    success, errors, pending = [], [], {}
    seen = set()
    with ThreadPoolExecutor(max_workers=4) as pool:
        def submit(item):
            if item.url not in seen:
                seen.add(item.url)
                pending[pool.submit(fetch, item.url, hosts, pdf=item.kind != "index")] = item
        if product:
            submit(Link("index", product))
        for link in direct:
            submit(link)
        while pending:
            done = next(as_completed(pending))
            link = pending.pop(done)
            try:
                final, blob = done.result()
                if link.kind == "index":
                    extra = product_links(model, final, blob.decode('utf8', 'replace'),
                                          ti=vendor == 'TI', board=board, hosts=hosts)
                    for new in extra:
                        submit(new)
                    if not extra:
                        errors.append(dict(url=link.url, error="产品页未找到合适的指南链接，请补充原厂 PDF"))
                else:
                    success.append((link, final, blob))
            except (ValueError, OSError, http.client.HTTPException) as exc:
                errors.append(dict(url=link.url, error=str(exc)[:180]))
    return sorted(success, key=lambda r: (KINDS.index(r[0].kind),r[0].url)), errors
