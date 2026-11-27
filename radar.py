import base64
import json
import os
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
STATE_FILE = "seen.json"

TARGET_STOCKS = {
    "000660": "SK하이닉스",
    "005930": "삼성전자",
    "009150": "삼성전기",
    "402340": "SK스퀘어",
    "042700": "한미반도체",
    "240810": "원익IPS",
    "036930": "주성엔지니어링",
    "058470": "리노공업",
}
TARGET_NAMES = list(TARGET_STOCKS.values())

DART_TIER1_KW = [
    "자기주식", "소각", "취득", "처분", "단일판매", "공급계약",
    "잠정", "영업실적", "기업가치", "밸류업", "신규시설", "투자판단", "배당", "조회공시"
]
DART_BLOCK_KW = ["임원ㆍ주요주주", "주주총회소집", "증권신고서(채무증권)"]

KIND_RSS_URL = (
    "https://kind.krx.co.kr/disclosure/rsstodaydistribute.do"
    "?method=searchRssTodayDistribute&repIsuSrtCd=&mktTpCd=0"
    "&searchCorpName=¤tPageSize=50"
)
KIND_MARKET_KW = ["유가증권시장 자기주식매매 신청내역"]
KIND_STOCK_KW = [
    "공매도 과열", "조회공시", "풍문", "단일판매", "공급계약",
    "자기주식", "소각", "잠정실적", "신규시설", "기업가치"
]

KR_RSS_FEEDS = [
    ("한국은행", "https://www.bok.or.kr/portal/bbs/P0000559/news.rss?menuNo=200690"),
    ("정책브리핑", "https://www.korea.kr/rss/policy.xml"),
    ("연합경제", "https://www.yna.co.kr/rss/economy.xml"),
]
KR_CATALYST_KW = [
    "증안펀드", "증시안정", "자사주", "공매도", "케빈 워시", "워시 의장",
    "금융통화위원회", "통화정책방향", "기준금리", "외환시장", "외환보유액",
    "SK하이닉스", "삼성전자", "삼성전기", "HBM", "FC-BGA", "MLCC", "마이크론", "브로드컴"
]
NOISE_KW = ["[시황]", "[마감]", "[출발]", "[특징주]", "[포토]", "[인사]", "[부고]", "코스피 출발", "코스피 마감"]

FED_RSS_FEEDS = [
    ("Fed 연설·증언", "https://www.federalreserve.gov/feeds/speeches_and_testimony.xml"),
    ("Fed 통화정책", "https://www.federalreserve.gov/feeds/press_monetary.xml"),
]

US_TICKERS = ["MU", "AVGO", "NVDA", "MRVL"]
US_TIER1_KW = ["guidance", "hbm", "buyback", "upgrade", "downgrade", "beats", "misses", "8-k", "capex", "warsh"]


def load_seen():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return set(json.load(f))
    return set()


def save_seen(seen):
    trimmed = sorted(list(seen))[-2000:]
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(trimmed, f, ensure_ascii=False, indent=2)


def fetch_xml(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        raw = resp.read()
    for enc in ("utf-8", "euc-kr", "cp949"):
        try:
            return ET.fromstring(raw.decode(enc))
        except Exception:
            continue
    return ET.fromstring(raw)


def push_ntfy(title, body, link="", priority="4", tags="loudspeaker"):
    raw_topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not raw_topic:
        raise RuntimeError("Secrets에 NTFY_TOPIC이 비어 있습니다. 이름을 확인해 주세요.")
    topic = raw_topic.replace("https://ntfy.sh/", "").replace("http://ntfy.sh/", "").strip("/")

    encoded_title = "=?UTF-8?B?" + base64.b64encode(title.encode("utf-8")).decode("ascii") + "?="

    req = urllib.request.Request(
        f"https://ntfy.sh/{topic}",
        data=body.encode("utf-8"),
        method="POST",
    )
    req.add_header("Title", encoded_title)
    req.add_header("Priority", str(priority))
    req.add_header("Tags", tags)
    if link and all(ord(c) < 128 for c in link):
        req.add_header("Click", link)

    with urllib.request.urlopen(req, timeout=10):
        pass


def check_dart(seen, now_kst):
    api_key = os.environ.get("DART_API_KEY", "").strip()
    if not api_key:
        return
    bgn_de = (now_kst - timedelta(days=1)).strftime("%Y%m%d")
    url = (
        f"https://opendart.fss.or.kr/api/list.json?crtfc_key={api_key}"
        f"&bgn_de={bgn_de}&page_count=100"
    )
    try:
        with urllib.request.urlopen(url, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return

    for item in reversed(data.get("list", [])):
        stock_code = item.get("stock_code", "").strip()
        if stock_code not in TARGET_STOCKS:
            continue
        rcept_no = item.get("rcept_no", "")
        uid = f"DART:{rcept_no}"
        if uid in seen:
            continue
        report_nm = item.get("report_nm", "")
        if any(b in report_nm for b in DART_BLOCK_KW):
            seen.add(uid)
            continue
        if any(k in report_nm for k in DART_TIER1_KW):
            corp = TARGET_STOCKS[stock_code]
            link = f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rcept_no}"
            push_ntfy(
                title=f"[DART Tier1] {corp}",
                body=f"{report_nm}\n접수번호: {rcept_no}\n{link}",
                link=link,
                priority="5",
                tags="rotating_light",
            )
        seen.add(uid)


def check_kind(seen):
    try:
        root = fetch_xml(KIND_RSS_URL)
    except Exception:
        return

    for item in root.findall(".//item")[:50]:
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        uid = f"KIND:{link or title}"
        if uid in seen:
            continue

        is_market_buyback = any(mk in title for mk in KIND_MARKET_KW)
        is_target_stock = any(name in title for name in TARGET_NAMES) and any(
            sk in title for sk in KIND_STOCK_KW
        )
        if is_market_buyback or is_target_stock:
            push_ntfy(
                title="[KIND 거래소공시]",
                body=f"{title}\n{link}",
                link=link,
                priority="5",
                tags="rotating_light",
            )
        seen.add(uid)


def check_kr_rss(seen):
    for source_name, feed_url in KR_RSS_FEEDS:
        try:
            root = fetch_xml(feed_url)
        except Exception:
            continue

        for item in root.findall(".//item")[:30]:
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            uid = f"KR:{link or title}"
            if uid in seen:
                continue
            if any(n in title for n in NOISE_KW):
                seen.add(uid)
                continue
            if any(k in title for k in KR_CATALYST_KW):
                prio = "5" if source_name == "한국은행" or "케빈 워시" in title else "4"
                push_ntfy(
                    title=f"[촉매 속보] {source_name}",
                    body=f"{title}\n{link}",
                    link=link,
                    priority=prio,
                    tags="newspaper",
                )
            seen.add(uid)


def check_fed_warsh(seen):
    for source_name, feed_url in FED_RSS_FEEDS:
        try:
            root = fetch_xml(feed_url)
        except Exception:
            continue

        for item in root.findall(".//item")[:15]:
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            desc = (item.findtext("description") or "").strip()
            uid = f"FED:{link or title}"
            if uid in seen:
                continue
            combined = f"{title} {desc}".lower()
            if "warsh" in combined or source_name == "Fed 통화정책":
                tag_label = "[케빈 워시 직수신]" if "warsh" in combined else f"[{source_name}]"
                push_ntfy(
                    title=tag_label,
                    body=f"{title}\n{link}",
                    link=link,
                    priority="5",
                    tags="bank",
                )
            seen.add(uid)


def check_finnhub(seen, now_kst):
    api_key = os.environ.get("FINNHUB_API_KEY", "").strip()
    if not api_key:
        return
    if 0 <= now_kst.hour < 6 or (now_kst.hour == 6 and now_kst.minute < 20):
        return
    date_from = (now_kst - timedelta(days=1)).strftime("%Y-%m-%d")
    date_to = now_kst.strftime("%Y-%m-%d")
    for ticker in US_TICKERS:
        url = (
            f"https://finnhub.io/api/v1/company-news?symbol={ticker}"
            f"&from={date_from}&to={date_to}&token={api_key}"
        )
        try:
            with urllib.request.urlopen(url, timeout=15) as resp:
                articles = json.loads(resp.read().decode("utf-8"))
        except Exception:
            continue

        for art in articles[:10]:
            art_id = f"US:{art.get('id')}"
            if art_id in seen:
                continue
            headline = art.get("headline", "")
            link = art.get("url", "")
            if any(k in headline.lower() for k in US_TIER1_KW):
                push_ntfy(
                    title=f"[US Tier1] {ticker}",
                    body=f"{headline}\n{link}",
                    link=link,
                    priority="4",
                    tags="chart_with_upwards_trend",
                )
            seen.add(art_id)


if __name__ == "__main__":
    is_test = os.environ.get("TEST_PING", "") == "true"
    if is_test:
        push_ntfy(
            title="[K-Semi Radar] 연결 성공",
            body="독립 촉매 레이더(DART·KIND·BOK·Warsh·US) 가동 준비 완료!",
            link="https://github.com/ks3696/k-semi-radar",
            priority="5",
            tags="white_check_mark",
        )
    now_kst = datetime.now(KST)
    seen_set = load_seen()
    check_dart(seen_set, now_kst)
    check_kind(seen_set)
    check_kr_rss(seen_set)
    check_fed_warsh(seen_set)
    check_finnhub(seen_set, now_kst)
    save_seen(seen_set)import base64
import json
import os
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
STATE_FILE = "seen.json"

TARGET_STOCKS = {
    "000660": "SK하이닉스",
    "005930": "삼성전자",
    "009150": "삼성전기",
    "402340": "SK스퀘어",
    "042700": "한미반도체",
    "240810": "원익IPS",
    "036930": "주성엔지니어링",
    "058470": "리노공업",
}
TARGET_NAMES = list(TARGET_STOCKS.values())

DART_TIER1_KW = [
    "자기주식", "소각", "취득", "처분", "단일판매", "공급계약",
    "잠정", "영업실적", "기업가치", "밸류업", "신규시설", "투자판단", "배당", "조회공시"
]
DART_BLOCK_KW = ["임원ㆍ주요주주", "주주총회소집", "증권신고서(채무증권)"]

KIND_RSS_URL = (
    "https://kind.krx.co.kr/disclosure/rsstodaydistribute.do"
    "?method=searchRssTodayDistribute&repIsuSrtCd=&mktTpCd=0"
    "&searchCorpName=¤tPageSize=50"
)
KIND_MARKET_KW = ["유가증권시장 자기주식매매 신청내역"]
KIND_STOCK_KW = [
    "공매도 과열", "조회공시", "풍문", "단일판매", "공급계약",
    "자기주식", "소각", "잠정실적", "신규시설", "기업가치"
]

KR_RSS_FEEDS = [
    ("한국은행", "https://www.bok.or.kr/portal/bbs/P0000559/news.rss?menuNo=200690"),
    ("정책브리핑", "https://www.korea.kr/rss/policy.xml"),
    ("연합경제", "https://www.yna.co.kr/rss/economy.xml"),
]
KR_CATALYST_KW = [
    "증안펀드", "증시안정", "자사주", "공매도", "케빈 워시", "워시 의장",
    "금융통화위원회", "통화정책방향", "기준금리", "외환시장", "외환보유액",
    "SK하이닉스", "삼성전자", "삼성전기", "HBM", "FC-BGA", "MLCC", "마이크론", "브로드컴"
]
NOISE_KW = ["[시황]", "[마감]", "[출발]", "[특징주]", "[포토]", "[인사]", "[부고]", "코스피 출발", "코스피 마감"]

FED_RSS_FEEDS = [
    ("Fed 연설·증언", "https://www.federalreserve.gov/feeds/speeches_and_testimony.xml"),
    ("Fed 통화정책", "https://www.federalreserve.gov/feeds/press_monetary.xml"),
]

US_TICKERS = ["MU", "AVGO", "NVDA", "MRVL"]
US_TIER1_KW = ["guidance", "hbm", "buyback", "upgrade", "downgrade", "beats", "misses", "8-k", "capex", "warsh"]


def load_seen():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return set(json.load(f))
    return set()


def save_seen(seen):
    trimmed = sorted(list(seen))[-2000:]
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(trimmed, f, ensure_ascii=False, indent=2)


def fetch_xml(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        raw = resp.read()
    for enc in ("utf-8", "euc-kr", "cp949"):
        try:
            return ET.fromstring(raw.decode(enc))
        except Exception:
            continue
    return ET.fromstring(raw)


def push_ntfy(title, body, link="", priority="4", tags="loudspeaker"):
    raw_topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not raw_topic:
        raise RuntimeError("Secrets에 NTFY_TOPIC이 비어 있습니다. 이름을 확인해 주세요.")
    topic = raw_topic.replace("https://ntfy.sh/", "").replace("http://ntfy.sh/", "").strip("/")

    encoded_title = "=?UTF-8?B?" + base64.b64encode(title.encode("utf-8")).decode("ascii") + "?="

    req = urllib.request.Request(
        f"https://ntfy.sh/{topic}",
        data=body.encode("utf-8"),
        method="POST",
    )
    req.add_header("Title", encoded_title)
    req.add_header("Priority", str(priority))
    req.add_header("Tags", tags)
    if link and all(ord(c) < 128 for c in link):
        req.add_header("Click", link)

    with urllib.request.urlopen(req, timeout=10):
        pass


def check_dart(seen, now_kst):
    api_key = os.environ.get("DART_API_KEY", "").strip()
    if not api_key:
        return
    bgn_de = (now_kst - timedelta(days=1)).strftime("%Y%m%d")
    url = (
        f"https://opendart.fss.or.kr/api/list.json?crtfc_key={api_key}"
        f"&bgn_de={bgn_de}&page_count=100"
    )
    try:
        with urllib.request.urlopen(url, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return

    for item in reversed(data.get("list", [])):
        stock_code = item.get("stock_code", "").strip()
        if stock_code not in TARGET_STOCKS:
            continue
        rcept_no = item.get("rcept_no", "")
        uid = f"DART:{rcept_no}"
        if uid in seen:
            continue
        report_nm = item.get("report_nm", "")
        if any(b in report_nm for b in DART_BLOCK_KW):
            seen.add(uid)
            continue
        if any(k in report_nm for k in DART_TIER1_KW):
            corp = TARGET_STOCKS[stock_code]
            link = f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rcept_no}"
            push_ntfy(
                title=f"[DART Tier1] {corp}",
                body=f"{report_nm}\n접수번호: {rcept_no}\n{link}",
                link=link,
                priority="5",
                tags="rotating_light",
            )
        seen.add(uid)


def check_kind(seen):
    try:
        root = fetch_xml(KIND_RSS_URL)
    except Exception:
        return

    for item in root.findall(".//item")[:50]:
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        uid = f"KIND:{link or title}"
        if uid in seen:
            continue

        is_market_buyback = any(mk in title for mk in KIND_MARKET_KW)
        is_target_stock = any(name in title for name in TARGET_NAMES) and any(
            sk in title for sk in KIND_STOCK_KW
        )
        if is_market_buyback or is_target_stock:
            push_ntfy(
                title="[KIND 거래소공시]",
                body=f"{title}\n{link}",
                link=link,
                priority="5",
                tags="rotating_light",
            )
        seen.add(uid)


def check_kr_rss(seen):
    for source_name, feed_url in KR_RSS_FEEDS:
        try:
            root = fetch_xml(feed_url)
        except Exception:
            continue

        for item in root.findall(".//item")[:30]:
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            uid = f"KR:{link or title}"
            if uid in seen:
                continue
            if any(n in title for n in NOISE_KW):
                seen.add(uid)
                continue
            if any(k in title for k in KR_CATALYST_KW):
                prio = "5" if source_name == "한국은행" or "케빈 워시" in title else "4"
                push_ntfy(
                    title=f"[촉매 속보] {source_name}",
                    body=f"{title}\n{link}",
                    link=link,
                    priority=prio,
                    tags="newspaper",
                )
            seen.add(uid)


def check_fed_warsh(seen):
    for source_name, feed_url in FED_RSS_FEEDS:
        try:
            root = fetch_xml(feed_url)
        except Exception:
            continue

        for item in root.findall(".//item")[:15]:
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            desc = (item.findtext("description") or "").strip()
            uid = f"FED:{link or title}"
            if uid in seen:
                continue
            combined = f"{title} {desc}".lower()
            if "warsh" in combined or source_name == "Fed 통화정책":
                tag_label = "[케빈 워시 직수신]" if "warsh" in combined else f"[{source_name}]"
                push_ntfy(
                    title=tag_label,
                    body=f"{title}\n{link}",
                    link=link,
                    priority="5",
                    tags="bank",
                )
            seen.add(uid)


def check_finnhub(seen, now_kst):
    api_key = os.environ.get("FINNHUB_API_KEY", "").strip()
    if not api_key:
        return
    if 0 <= now_kst.hour < 6 or (now_kst.hour == 6 and now_kst.minute < 20):
        return
    date_from = (now_kst - timedelta(days=1)).strftime("%Y-%m-%d")
    date_to = now_kst.strftime("%Y-%m-%d")
    for ticker in US_TICKERS:
        url = (
            f"https://finnhub.io/api/v1/company-news?symbol={ticker}"
            f"&from={date_from}&to={date_to}&token={api_key}"
        )
        try:
            with urllib.request.urlopen(url, timeout=15) as resp:
                articles = json.loads(resp.read().decode("utf-8"))
        except Exception:
            continue

        for art in articles[:10]:
            art_id = f"US:{art.get('id')}"
            if art_id in seen:
                continue
            headline = art.get("headline", "")
            link = art.get("url", "")
            if any(k in headline.lower() for k in US_TIER1_KW):
                push_ntfy(
                    title=f"[US Tier1] {ticker}",
                    body=f"{headline}\n{link}",
                    link=link,
                    priority="4",
                    tags="chart_with_upwards_trend",
                )
            seen.add(art_id)


if __name__ == "__main__":
    is_test = os.environ.get("TEST_PING", "") == "true"
    if is_test:
        push_ntfy(
            title="[K-Semi Radar] 연결 성공",
            body="독립 촉매 레이더(DART·KIND·BOK·Warsh·US) 가동 준비 완료!",
            link="https://github.com/ks3696/k-semi-radar",
            priority="5",
            tags="white_check_mark",
        )
    now_kst = datetime.now(KST)
    seen_set = load_seen()
    check_dart(seen_set, now_kst)
    check_kind(seen_set)
    check_kr_rss(seen_set)
    check_fed_warsh(seen_set)
    check_finnhub(seen_set, now_kst)
    save_seen(seen_set)
