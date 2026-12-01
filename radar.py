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
            
