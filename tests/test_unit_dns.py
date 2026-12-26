"""Unit test: lọc DNS, phân loại tên miền, SafeSearch, DoH."""
import csv
from pathlib import Path

from dnslib import QTYPE, RCODE, DNSRecord

from ogk_agent.dnsfilter import decide, registrable
from ogk_agent.dnsproxy import DnsProxy

ROOT = Path(__file__).resolve().parent.parent


def load_categories() -> dict:
    with open(ROOT / "data" / "domain_categories.csv", encoding="utf-8") as f:
        return {r["domain"]: r["category"] for r in csv.DictReader(f)}


def make_policy(**over) -> dict:
    pol = {
        "categories": load_categories(),
        "domains": {"block": ["ogk-block-01.example.com", "ogk-block-02.example.org", "ogk-block-03.example.net"],
                    "allow": [], "blocked_categories": ["social", "games", "age_inappropriate"],
                    "block_uncategorized": False},
        "school_domains": [], "safesearch": True, "block_doh": True,
    }
    pol.update(over)
    return pol


def test_registrable_returns_second_level_domain():
    assert registrable("a.b.vnexpress.net.") == "vnexpress.net"
    assert registrable("lms.hcmus.edu.vn") == "hcmus.edu.vn"
    assert registrable("WWW.Google.com") == "google.com"
    assert registrable("bbc.co.uk") == "bbc.co.uk"


def test_category_table_has_200_entries_in_six_groups():
    cats = load_categories()
    assert len(cats) >= 200
    assert set(cats.values()) == {"education", "entertainment", "social", "games", "age_inappropriate",
                                  "uncategorized"}


def test_block_list_covers_all_subdomains():
    pol = make_policy()
    for name in ("ogk-block-01.example.com", "www.ogk-block-01.example.com", "a.b.c.ogk-block-01.example.com"):
        assert decide(name, pol).action == "block"
    assert decide("example.com", pol).action == "allow"            # miền cha không bị ảnh hưởng
    assert decide("notogk-block-01.example.com", pol).action == "allow"  # không khớp nhầm theo chuỗi con


def test_default_policy_blocks_social_and_games_but_not_education():
    pol = make_policy()
    assert decide("www.facebook.com", pol).reason == "category"
    assert decide("roblox.com", pol).category == "games"
    assert decide("olm.vn", pol).action == "allow"
    assert decide("lms.truongtieuhoc.edu.vn", pol).category == "education"


def test_permanent_exempt_cannot_be_blocked():
    pol = make_policy()
    pol["domains"]["block"] += ["tongdai111.vn", "truong.example.org"]
    pol["domains"]["block_uncategorized"] = True
    pol["school_domains"] = ["truong.example.org"]
    assert decide("tongdai111.vn", pol).reason == "exempt"
    assert decide("www.tongdai111.vn", pol).action == "allow"
    assert decide("lms.truong.example.org", pol).action == "allow"


def test_doh_endpoints_and_canary_return_nxdomain():
    pol = make_policy()
    assert decide("use-application-dns.net", pol).action == "nxdomain"
    assert decide("mozilla.cloudflare-dns.com", pol).reason == "doh"
    assert decide("dns.google", make_policy(block_doh=False)).action == "allow"


def test_safesearch_rewrites_search_engines():
    pol = make_policy()
    assert decide("www.google.com", pol).target == "forcesafesearch.google.com"
    assert decide("google.com.vn", pol).target == "forcesafesearch.google.com"
    assert decide("www.bing.com", pol).target == "strict.bing.com"
    assert decide("www.youtube.com", pol).target == "restrict.youtube.com"
    assert decide("www.google.com", make_policy(safesearch=False)).action == "allow"
    assert decide("mail.google.com", pol).action == "allow"  # chỉ ép trang tìm kiếm


def test_parent_allow_list_overrides_category():
    pol = make_policy()
    pol["domains"]["allow"] = ["scratch-games.poki.com", "discord.com"]
    assert decide("discord.com", pol).action == "allow"
    assert decide("poki.com", pol).action == "block"


def test_block_uncategorized_is_optional():
    assert decide("mot-trang-la.example.org", make_policy()).action == "allow"
    pol = make_policy()
    pol["domains"]["block_uncategorized"] = True
    assert decide("mot-trang-la.example.org", pol).reason == "uncategorized"


def test_acceptance_set_blocks_95_percent_with_zero_false_positives():
    """Tiêu chí nghiệm thu F2: chặn >= 95% miền cần chặn; 0 dương tính giả trên 20 miền giáo dục."""
    pol = make_policy()
    with open(ROOT / "tests" / "data" / "test_domains.csv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) >= 50
    must_block = [r for r in rows if r["expected"] == "block"]
    blocked = [r for r in must_block if decide(r["domain"], pol).action in ("block", "nxdomain")]
    education = [r for r in rows if r["group"] == "education"]
    assert len(education) == 20
    assert len(blocked) / len(must_block) >= 0.95
    assert [r["domain"] for r in rows if r["expected"] == "allow"
            and decide(r["domain"], pol).action in ("block", "nxdomain")] == []


class _Proxy(DnsProxy):
    """DNS proxy không ra mạng: upstream trả cố định 93.184.216.34."""

    def _forward(self, data, qname, qtype):
        reply = DNSRecord.parse(data).reply()
        from dnslib import RR, A
        reply.add_answer(RR(qname, QTYPE.A, rdata=A("93.184.216.34"), ttl=60))
        return reply.pack()


def test_proxy_answers_blocked_rewritten_and_forwarded_queries():
    seen = []
    proxy = _Proxy(lambda: make_policy(), ["192.0.2.1"], lambda name, d: seen.append((name, d.action)))
    ask = lambda name: DNSRecord.parse(proxy.resolve(DNSRecord.question(name, "A").pack()))  # noqa: E731

    blocked = ask("www.facebook.com")
    assert str(blocked.rr[0].rdata) == "127.0.0.1"          # trỏ về trang giải thích, không giả lỗi mạng
    assert ask("dns.google").header.rcode == RCODE.NXDOMAIN
    safe = ask("www.google.com")
    assert safe.rr[0].rtype == QTYPE.CNAME and "forcesafesearch.google.com" in str(safe.rr[0].rdata)
    assert str(safe.rr[1].rdata) == "93.184.216.34"
    assert str(ask("olm.vn").rr[0].rdata) == "93.184.216.34"
    assert ("www.facebook.com", "block") in seen and ("olm.vn", "allow") in seen
    assert proxy.stats["blocked"] == 2 and proxy.stats["rewritten"] == 1


def test_firewall_blocks_direct_dns_from_the_person_at_the_pc(monkeypatch):
    """Trẻ hỏi thẳng upstream (kể cả 8.8.8.8 hay IPv6) phải bị chặn; loopback và agent thì không."""
    from ogk_agent import winutil
    scripts = []
    monkeypatch.setattr(winutil, "_run", lambda args: True)
    monkeypatch.setattr(winutil, "_ps", lambda script: scripts.append(script) or "")
    winutil.firewall_apply(["192.168.1.1", "8.8.8.8"])
    assert len(scripts) == 1
    assert "'0.0.0.1-126.255.255.255','128.0.0.0-255.255.255.254','::2-ffff:" in scripts[0]
    assert "-LocalUser 'D:(A;;CC;;;IU)'" in scripts[0] and "-RemotePort 53" in scripts[0]
    assert "OGK-Block-DNS-User" in winutil.FIREWALL_RULES  # để gỡ cài đặt xóa được luật này
