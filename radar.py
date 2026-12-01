import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

KST = timezone(timedelta(hours=9))
STATE_FILE = "seen.json"
LOG_FILE = "catalysts_log.json"
MAX_PUSH_PER_RUN = 12
MAX_AGE_HOURS = 18

TARGET_STOCKS = {
    "000660": "SK하이닉스",
    "005930": "삼성전자",
    "009150": "삼성전기",
    "402340": "SK스퀘어",
    "007660": "이수페타시스",
    "353200": "대덕전자",
    "042700": "한미반도체",
    "240810": "원익IPS",
    "036930": "주성엔지니어링",
    "058470": "리노공업",
    "319660": "피에스케이",
    "095610": "테스",
    "131290": "티에스이",
    "000990": "DB하이텍",
}
TARGET_NAMES = list(TARGET_STOCKS.values())

DART_TIER1_KW = [
    "자기주식", "소각", "취득", "처분", "단일판매", "공급계약",
    "잠정", "영업실적", "기업가치", "밸류업", "신규시설", "투자판단",
    "배당", "조회공시", "전환사채", "유상증자",
]
DART_BLOCK_KW = ["임원ㆍ주요주주", "주주총회소집", "증권신고서(채무증권)", "일괄신고추가서류"]

KIND_RSS_URL = (
    "https://kind.krx.co.kr/disclosure/rsstodaydistribute.do"
    "?method=searchRssTodayDistribute&repIsuSrtCd=&mktTpCd=0"
    "&searchCorpName=&currentPageSize=50"
)
KIND_MARKET_SUMMARY_KW = [
    "유가증권시장 자기주식매매 신청내역",
    "유가증권시장 자기주식매매 체결내역",
]
KIND_STOCK_KW = [
    "공매도 과열", "조회공시", "풍문", "단일판매", "공급계약",
    "자기주식", "소각", "잠정실적", "신규시설", "기업가치", "투자판단",
]

KR_RSS_FEEDS = [
    ("한국은행", "https://www.bok.or.kr/portal/bbs/P0000559/news.rss?menuNo=200690"),
    ("정책브리핑", "https://www.korea.kr/rss/policy.xml"),
    ("연합경제", "https://www.yna.co.kr/rss/economy.xml"),
    (
        "반도체·자사주",
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(
            '(SK하이닉스 OR 삼성전자 OR 한미반도체 OR 이수페타시스 OR 삼성전기) '
            '(자사주 OR 소각 OR 공시 OR 수주 OR 공급계약 OR 잠정실적 OR HBM4) when:1d'
        )
        + "&hl=ko&gl=KR&ceid=KR:ko",
    ),
    (
        "거시·정책·수급",
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(
            '(증안펀드 OR 공매도 OR 사이드카 OR FOMC OR 수출) '
            '(납입 OR 가동 OR 발동 OR 반도체 OR 금리) when:1d'
        )
        + "&hl=ko&gl=KR&ceid=KR:ko",
    ),
]

MACRO_STANDALONE_KW = [
    "증안펀드 납입", "증안펀드 가동", "증안펀드 투입", "증시안정펀드",
    "사이드카 발동", "서킷브레이커", "공매도 전면", "자사주 매수 한도",
    "금융통화위원회", "통화정책방향", "기준금리", "케빈 워시", "워시 의장",
    "FOMC", "젠슨 황", "반도체 수출",
]

STOCK_ACTION_KW = [
    "자사주", "자기주식", "소각", "단일판매", "공급계약", "수주",
    "신규시설", "증설", "잠정실적", "어닝", "밸류업", "HBM", "HBM4",
    "FC-BGA", "하이브리드 본더", "목표가", "목표주가", "가이던스",
]

NOISE_KW = [
    "[시황]", "[마감]", "[출발]", "[특징주]", "[포토]", "[인사]", "[부고]",
    "[날씨]", "[부음]", "[동정]", "[개장시황]", "[장중시황]", "[마감시황]",
    "[마켓뷰]", "[증시-마감]", "[e마켓클로징]", "[시황발자국]", "[투자360]",
    "코스피 출발", "코스피 마감", "코스닥 출발", "코스닥 마감",
    "초고수", "이벤트", "불법고용", "불법배달", "통행료", "취업·정착",
    "이시각 주요뉴스", "알아야 할", "들썩", "환호", "구원투수", "단비",
]

FED_RSS_FEEDS = [
    ("Fed 연설·증언", "https://www.federalreserve.gov/feeds/speeches_and_testimony.xml"),
    ("Fed 통화정책", "https://www.federalreserve.gov/feeds/press_monetary.xml"),
]

US_TICKERS = ["MU", "AVGO", "NVDA", "MRVL", "AMD", "TSM", "AMAT", "LRCX", "KLAC", "ASML"]
US_TIER1_KW = [
    "guidance", "hbm", "buyback", "repurchase", "upgrade", "downgrade",
    "beats", "misses", "8-k", "capex", "warsh", "fomc",
    "export control", "subpoena", "hearing", "tariff", "earnings",
]


def load_seen():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    return data
        except Exception:
            pass
    return []


def add_seen(seen_list, seen_set, uid):
    if uid not in seen_set:
        seen_set.add(uid)
        seen_list.append(uid)


def save_seen(seen_list):
    trimmed = seen_list[-3000:]
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(trimmed, f, ensure_ascii=False, indent=2)


def load_log():
    if os.path.exists(LOG_FILE):
        try:
            with open(LOG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    return data
        except Exception:
            pass
    return []


def save_log(logs):
    trimmed = logs[-400:]
    with open(LOG_FILE, "w", encoding="utf-8") as f:
        json.dump(trimmed, f, ensure_ascii=False, indent=2)


def fetch_xml(url):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        },
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        raw = resp.read()
    for enc in ("utf-8", "euc-kr", "cp949"):
        try:
            return ET.fromstring(raw.decode(enc))
        except Exception:
            continue
    return ET.fromstring(raw)


def is_recent_pubdate(item, now_kst, max_hours=MAX_AGE_HOURS):
    pub_str = (
        item.findtext("pubDate")
        or item.findtext("{http://purl.org/dc/elements/1.1/}date")
        or ""
    ).strip()
    if not pub_str:
        return True
    try:
        dt = parsedate_to_datetime(pub_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=KST)
        return (now_kst - dt.astimezone(KST)) <= timedelta(hours=max_hours)
    except Exception:
        try:
            dt = datetime.fromisoformat(pub_str.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=KST)
            return (now_kst - dt.astimezone(KST)) <= timedelta(hours=max_hours)
        except Exception:
            return True


def tokenize_headline(text):
    cleaned = re.sub(r"\[[^\]]*\]", " ", text)
    cleaned = re.sub(r"[^0-9A-Za-z가-힣\s]", " ", cleaned)
    stop = {"코스피", "코스닥", "상승", "하락", "급등", "급락", "강세", "약세", "속보", "종합"}
    return {w for w in cleaned.split() if len(w) >= 2 and w not in stop}


def is_similar_duplicate(title, logs, lookback=80, threshold=0.60):
    tokens_new = tokenize_headline(title)
    if len(tokens_new) < 3:
        return False
    for entry in logs[-lookback:]:
        old_title = entry.get("headline", "")
        tokens_old = tokenize_headline(old_title)
        if not tokens_old:
            continue
        overlap = len(tokens_new & tokens_old) / min(len(tokens_new), len(tokens_old))
        if overlap >= threshold:
            return True
    return False


def push_ntfy(title, body, link="", priority="4", tags="loudspeaker", logs=None, record=True, counter=None):
    if counter is not None and counter[0] >= MAX_PUSH_PER_RUN:
        return False

    raw_topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not raw_topic:
        raise RuntimeError("Secrets에 NTFY_TOPIC이 비어 있습니다.")
    topic = raw_topic.replace("https://ntfy.sh/", "").replace("http://ntfy.sh/", "").strip().strip("/")

    payload = {
        "topic": topic,
        "title": title,
        "message": body,
        "priority": int(priority),
        "tags": [t.strip() for t in tags.split(",") if t.strip()],
    }
    if link and link.startswith("http"):
        payload["click"] = link

    req = urllib.request.Request(
        "https://ntfy.sh",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10):
            pass
    except urllib.error.HTTPError as e:
        err_detail = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"ntfy 전송 거절 ({e.code}): {err_detail} / 입력된 토픽 길이={len(topic)}")

    if counter is not None:
        counter[0] += 1
    time.sleep(0.35)

    if record and logs is not None:
        first_line = body.splitlines()[0].strip() if body else ""
        logs.append({
            "time_kst": datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S"),
            "source": title,
            "headline": first_line,
            "link": link,
            "priority": int(priority),
        })
    return True


def check_dart(seen_list, seen_set, logs, now_kst, counter):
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
        if uid in seen_set:
            continue
        report_nm = item.get("report_nm", "")
        if any(b in report_nm for b in DART_BLOCK_KW):
            add_seen(seen_list, seen_set, uid)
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
                logs=logs,
                counter=counter,
            )
        add_seen(seen_list, seen_set, uid)


def check_kind(seen_list, seen_set, logs, now_kst, counter):
    try:
        root = fetch_xml(KIND_RSS_URL)
    except Exception:
        return

    for item in root.findall(".//item")[:50]:
        if not is_recent_pubdate(item, now_kst):
            continue
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        uid = f"KIND:{link or title}"
        if uid in seen_set:
            continue

        is_market_summary = any(mk in title for mk in KIND_MARKET_SUMMARY_KW)
        is_target_stock = any(name in title for name in TARGET_NAMES) and any(
            sk in title for sk in KIND_STOCK_KW
        )
        if is_market_summary or is_target_stock:
            push_ntfy(
                title="[KIND 핵심공시]",
                body=f"{title}\n{link}",
                link=link,
                priority="5",
                tags="rotating_light",
                logs=logs,
                counter=counter,
            )
        add_seen(seen_list, seen_set, uid)


def check_kr_rss(seen_list, seen_set, logs, now_kst, counter):
    today_str = now_kst.strftime("%Y.%m.%d")
    yesterday_str = (now_kst - timedelta(days=1)).strftime("%Y.%m.%d")

    for source_name, feed_url in KR_RSS_FEEDS:
        try:
            root = fetch_xml(feed_url)
        except Exception:
            continue

        for item in root.findall(".//item")[:30]:
            if not is_recent_pubdate(item, now_kst):
                continue

            raw_title = (item.findtext("title") or "").strip()
            title = (
                raw_title.rsplit(" - ", 1)[0].strip()
                if " - " in raw_title and "google.com" in feed_url
                else raw_title
            )
            link = (item.findtext("link") or "").strip()
            uid = f"KR:{title}"
            if uid in seen_set:
                continue

            if source_name == "한국은행" and "(202" in title:
                if today_str not in title and yesterday_str not in title:
                    add_seen(seen_list, seen_set, uid)
                    continue

            if any(n in title for n in NOISE_KW):
                add_seen(seen_list, seen_set, uid)
                continue

            has_macro = any(mk in title for mk in MACRO_STANDALONE_KW)
            has_stock_catalyst = any(name in title for name in TARGET_NAMES) and any(
                ak in title for ak in STOCK_ACTION_KW
            )

            if has_macro or has_stock_catalyst:
                if not is_similar_duplicate(title, logs):
                    prio = "5" if (source_name == "한국은행" or has_macro) else "4"
                    push_ntfy(
                        title=f"[촉매 속보] {source_name}",
                        body=f"{title}\n{link}",
                        link=link,
                        priority=prio,
                        tags="newspaper",
                        logs=logs,
                        counter=counter,
                    )
            add_seen(seen_list, seen_set, uid)


def check_fed_warsh(seen_list, seen_set, logs, now_kst, counter):
    for source_name, feed_url in FED_RSS_FEEDS:
        try:
            root = fetch_xml(feed_url)
        except Exception:
            continue

        for item in root.findall(".//item")[:15]:
            if not is_recent_pubdate(item, now_kst, max_hours=36):
                continue
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            desc = (item.findtext("description") or "").strip()
            uid = f"FED:{link or title}"
            if uid in seen_set:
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
                    logs=logs,
                    counter=counter,
                )
            add_seen(seen_list, seen_set, uid)


def check_finnhub(seen_list, seen_set, logs, now_kst, counter):
    api_key = os.environ.get("FINNHUB_API_KEY", "").strip()
    if not api_key:
        return
    date_from = (now_kst - timedelta(days=1)).strftime("%Y-%m-%d")
    date_to = now_kst.strftime("%Y-%m-%d")
    cutoff_ts = (now_kst - timedelta(hours=MAX_AGE_HOURS)).timestamp()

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

        for art in articles[:20]:
            art_ts = art.get("datetime", 0)
            if art_ts and art_ts < cutoff_ts:
                continue
            art_id = f"US:{art.get('id')}"
            if art_id in seen_set:
                continue
            headline = art.get("headline", "")
            link = art.get("url", "")
            hl_lower = headline.lower()
            if any(k in hl_lower for k in US_TIER1_KW):
                if not is_similar_duplicate(headline, logs):
                    prio = "5" if ticker in ("MU", "AVGO", "NVDA", "MRVL") and any(
                        w in hl_lower for w in ("guidance", "buyback", "hbm", "warsh", "fomc", "earnings", "hearing")
                    ) else "4"
                    push_ntfy(
                        title=f"[US Tier1] {ticker}",
                        body=f"{headline}\n{link}",
                        link=link,
                        priority=prio,
                        tags="chart_with_upwards_trend",
                        logs=logs,
                        counter=counter,
                    )
            add_seen(seen_list, seen_set, art_id)


if __name__ == "__main__":
    is_test = os.environ.get("TEST_PING", "") == "true"
    if is_test:
        push_ntfy(
            title="[K-Semi Radar] 연결 성공",
            body="독립 촉매 레이더(DART·KIND·BOK·Warsh·US) 정밀 필터 가동 완료!",
            link="https://github.com/ks3696/k-semi-radar",
            priority="5",
            tags="white_check_mark",
            record=False,
        )

    now_kst = datetime.now(KST)
    seen_list = load_seen()
    seen_set = set(seen_list)
    logs_list = load_log()
    push_counter = [0]

    check_dart(seen_list, seen_set, logs_list, now_kst, push_counter)
    check_kind(seen_list, seen_set, logs_list, now_kst, push_counter)
    check_kr_rss(seen_list, seen_set, logs_list, now_kst, push_counter)
    check_fed_warsh(seen_list, seen_set, logs_list, now_kst, push_counter)
    check_finnhub(seen_list, seen_set, logs_list, now_kst, push_counter)

    save_seen(seen_list)
    save_log(logs_list)
