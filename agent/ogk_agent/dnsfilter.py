"""Quyết định lọc DNS (logic thuần, không đụng mạng): miễn chặn, DoH, SafeSearch, danh sách, phân loại."""
import re
from dataclasses import dataclass

# NT6: miễn chặn vĩnh viễn, ghi cứng trong agent để không chính sách nào chặn được.
PERMANENT_EXEMPT = ("tongdai111.vn", "treem.gov.vn", "moet.gov.vn")

# Tên miền canary: trả NXDOMAIN để Firefox tự tắt DNS-over-HTTPS.
CANARY_DOMAINS = ("use-application-dns.net",)

# Điểm cuối DoH/DoT phổ biến: chặn để trình duyệt quay về DNS hệ thống (tức DNS proxy của agent).
DOH_ENDPOINTS = (
    "dns.google", "dns.google.com", "cloudflare-dns.com", "one.one.one.one", "dns.cloudflare.com",
    "dns.quad9.net", "doh.opendns.com", "dns.adguard.com", "dns.adguard-dns.com", "dns.nextdns.io",
    "doh.cleanbrowsing.org", "doh.dns.sb", "dns.mullvad.net", "freedns.controld.com", "doh.pub",
    "dns.alidns.com", "doh.libredns.gr", "dns.switch.ch", "doh.xfinity.com", "dns.sb",
)

_GOOGLE_RE = re.compile(r"^(www\.)?google\.(com|[a-z]{2}|com?\.[a-z]{2})$")
_SAFESEARCH_EXACT = {
    "bing.com": "strict.bing.com", "www.bing.com": "strict.bing.com",
    "duckduckgo.com": "safe.duckduckgo.com", "www.duckduckgo.com": "safe.duckduckgo.com",
    "www.youtube.com": "restrict.youtube.com", "m.youtube.com": "restrict.youtube.com",
    "youtubei.googleapis.com": "restrict.youtube.com", "youtube.googleapis.com": "restrict.youtube.com",
    "www.youtube-nocookie.com": "restrict.youtube.com",
}

# Hậu tố công cộng nhiều tầng thường gặp, để rút về "tên miền cấp hai" (eTLD+1) khi ghi sự kiện.
_MULTI_SUFFIXES = {
    "com.vn", "edu.vn", "gov.vn", "net.vn", "org.vn", "ac.vn", "info.vn", "name.vn", "biz.vn", "pro.vn",
    "health.vn", "int.vn", "co.uk", "org.uk", "ac.uk", "gov.uk", "com.au", "edu.au", "co.jp", "ne.jp",
    "or.jp", "co.kr", "com.cn", "com.sg", "edu.sg", "com.tw", "co.in", "com.br", "co.nz", "com.hk",
}

CATEGORY_TEXT = {
    "education": "Giáo dục", "entertainment": "Giải trí", "social": "Mạng xã hội", "games": "Trò chơi",
    "age_inappropriate": "Không phù hợp lứa tuổi", "uncategorized": "Chưa phân loại",
}


@dataclass
class Decision:
    action: str          # allow | block | nxdomain | rewrite
    reason: str = ""     # exempt | doh | canary | list | category | uncategorized | safesearch | ...
    category: str = ""
    target: str = ""     # tên miền đích khi rewrite (SafeSearch)


def normalize(qname: str) -> str:
    return qname.rstrip(".").lower()


def registrable(domain: str) -> str:
    """Rút về tên miền cấp hai, ví dụ a.b.vnexpress.net -> vnexpress.net; x.hcmus.edu.vn -> hcmus.edu.vn."""
    parts = normalize(domain).split(".")
    if len(parts) <= 2:
        return ".".join(parts)
    if ".".join(parts[-2:]) in _MULTI_SUFFIXES:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def _suffixes(name: str):
    """a.b.c -> a.b.c, b.c, c — để một luật chặn áp dụng cho toàn bộ tên miền con."""
    parts = name.split(".")
    for i in range(len(parts)):
        yield ".".join(parts[i:])


def in_list(name: str, domains) -> bool:
    if not domains:
        return False
    table = domains if isinstance(domains, (set, frozenset, dict)) else set(domains)
    return any(s in table for s in _suffixes(name))


def category_of(name: str, categories: dict) -> str:
    for s in _suffixes(name):
        cat = categories.get(s)
        if cat:
            return cat
    return "uncategorized"


def safesearch_target(name: str) -> str:
    if _GOOGLE_RE.match(name):
        return "forcesafesearch.google.com"
    return _SAFESEARCH_EXACT.get(name, "")


def decide(qname: str, policy: dict | None) -> Decision:
    name = normalize(qname)
    pol = policy or {}
    # 1. An toàn có ưu tiên tuyệt đối
    if in_list(name, PERMANENT_EXEMPT) or in_list(name, pol.get("school_domains")):
        return Decision("allow", "exempt")
    if not policy:
        return Decision("allow", "no_policy")
    # 2. Chống DNS-over-HTTPS
    if pol.get("block_doh", True):
        if in_list(name, CANARY_DOMAINS):
            return Decision("nxdomain", "canary")
        if in_list(name, DOH_ENDPOINTS):
            return Decision("nxdomain", "doh")
    dom = pol.get("domains", {})
    safe = safesearch_target(name) if pol.get("safesearch", True) else ""
    # 3. Danh sách riêng của phụ huynh (cho phép thắng chặn)
    if in_list(name, dom.get("allow")):
        return Decision("rewrite", "safesearch", target=safe) if safe else Decision("allow", "allow_list")
    if in_list(name, dom.get("block")):
        return Decision("block", "list")
    # 4. Phân loại theo nhóm
    cat = category_of(name, pol.get("categories", {}))
    if cat == "uncategorized":
        if dom.get("block_uncategorized"):
            return Decision("block", "uncategorized", cat)
    elif cat in dom.get("blocked_categories", ()):
        return Decision("block", "category", cat)
    # 5. Cưỡng chế SafeSearch bằng bản ghi DNS
    if safe:
        return Decision("rewrite", "safesearch", cat, safe)
    return Decision("allow", "", cat)


def reason_text(decision: Decision, set_by: str = "ba mẹ") -> str:
    """Giải thích bằng lời cho trẻ (NT4): vì sao bị chặn và ai đặt luật."""
    if decision.reason == "list":
        why = "trang này nằm trong danh sách chặn"
    elif decision.reason == "category":
        why = f"trang này thuộc nhóm “{CATEGORY_TEXT.get(decision.category, decision.category)}”, chưa phù hợp với tuổi của em"
    elif decision.reason == "uncategorized":
        why = "trang này chưa được phân loại nên tạm thời chưa mở được"
    elif decision.reason in ("doh", "canary"):
        why = "đây là dịch vụ DNS riêng dùng để vượt qua bộ lọc"
    else:
        why = "luật hiện tại chưa cho phép"
    return f"Bị chặn vì {why}. Luật do {set_by} đặt."
