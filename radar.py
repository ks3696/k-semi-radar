import html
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
UTC = timezone.utc
STATE_FILE = "seen.json"
LOG_FILE = "catalysts_log.json"
SNAP_FILE = "price_snapshots.json"
MAX_RSS_AGE_HOURS = 1.8

GEMINI_MODELS = (
    "gemini-3.5-flash-lite",
    "gemini-3.6-flash",
    "gemini-3.1-flash-lite",
)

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
}
TARGET_NAMES = list(TARGET_STOCKS.values())

SEC_CIKS = {
    "NVDA": "0001045810",
    "MU": "0000723125",
    "AVGO": "0001730168",
    "MRVL": "0001058057",
    "MSFT": "0000789019",
    "META": "0001326801",
    "ORCL": "0001341439",
}

KR_TRUSTED_DOMAINS = (
    "yna.co.kr", "yonhapnews.co.kr",
    "biz.chosun.com", "www.chosun.com",
    "joongang.co.kr", "donga.com",
    "mk.co.kr", "hankyung.com",
    "biz.sbs.co.kr", "news.sbs.co.kr", "bok.or.kr",
)
BLOCKED_DOMAINS = (
    "it.chosun.com", "health.chosun.com", "weekly.chosun.com",
    "topclass.chosun.com", "san.chosun.com",
)

US_TRUSTED_DOMAINS = (
    "wsj.com", "reuters.com", "bloomberg.com", "ft.com",
    "cnbc.com", "barrons.com", "apnews.com", "theinformation.com",
    "bis.gov", "commerce.gov", "whitehouse.gov", "sec.gov", "federalreserve.gov",
)

DART_TIER1_KW = [
    "자기주식취득결정", "자기주식처분결정", "주식소각결정", "자기주식신탁",
    "단일판매", "공급계약", "잠정", "영업(잠정)실적", "기업가치제고",
    "신규시설투자", "조회공시", "전환사채", "유상증자",
]
DART_BLOCK_KW = [
    "임원ㆍ주요주주", "주주총회소집", "증권신고서(채무증권)",
    "주식매수선택권", "스톡옵션",
]

KIND_RSS_URL = (
    "https://kind.krx.co.kr/disclosure/rsstodaydistribute.do"
    "?method=searchRssTodayDistribute&repIsuSrtCd=&mktTpCd=0"
    "&searchCorpName=&currentPageSize=50"
)
KIND_MARKET_KW = ["사이드카", "매매거래중단", "서킷브레이커"]
KIND_STOCK_KW = [
    "공매도 과열", "시장경보", "투자경고", "조회공시", "풍문",
    "단일판매", "공급계약", "자기주식", "주식소각", "잠정실적", "신규시설",
]

US_PRIMARY_RSS_FEEDS = [
    (
        "US_AI수요·CAPEX",
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(
            "(site:wsj.com OR site:reuters.com OR site:bloomberg.com OR site:ft.com OR site:cnbc.com) "
            "(OpenAI OR Anthropic OR Microsoft OR Meta OR Google OR Oracle OR SoftBank OR CoreWeave) "
            "(revenue OR capex OR spending OR stalls OR short OR datacenter OR delay) when:2h"
        )
        + "&hl=en-US&gl=US&ceid=US:en",
    ),
    (
        "US_반도체·실적·IB",
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(
            "(site:wsj.com OR site:reuters.com OR site:bloomberg.com OR site:cnbc.com OR site:barrons.com) "
            "(Nvidia OR Micron OR Broadcom OR TSMC OR HBM OR DRAM) "
            "(guidance OR upgrade OR downgrade OR shortage OR cut OR beats OR misses) when:2h"
        )
        + "&hl=en-US&gl=US&ceid=US:en",
    ),
    (
        "US_통상·매크로",
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(
            "(site:wsj.com OR site:reuters.com OR site:bloomberg.com OR site:cnbc.com OR site:apnews.com) "
            '(Nvidia OR semiconductor OR tariff OR "export control" OR payrolls OR CPI OR FOMC) when:2h'
        )
        + "&hl=en-US&gl=US&ceid=US:en",
    ),
]

KR_DOMAIN_GOOGLE_FEEDS = [
    (
        "KR_AI충격·긴급속보",
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(
            "(site:yna.co.kr OR site:mk.co.kr OR site:hankyung.com OR site:biz.chosun.com OR site:joongang.co.kr OR site:donga.com OR site:biz.sbs.co.kr) "
            "(오픈AI OR 앤트로픽 OR 소프트뱅크 OR 데이터센터 OR HBM4) when:2h"
        )
        + "&hl=ko&gl=KR&ceid=KR:ko",
    ),
    (
        "KR_조중동·SBS비즈",
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(
            "(site:biz.sbs.co.kr OR site:joongang.co.kr OR site:biz.chosun.com OR site:donga.com) "
            "(삼성전자 OR SK하이닉스 OR 엔비디아 OR 마이크론 OR 브로드컴 OR HBM) when:2h"
        )
        + "&hl=ko&gl=KR&ceid=KR:ko",
    ),
    (
        "KR_연합·매경·한경",
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(
            "(site:yna.co.kr OR site:mk.co.kr OR site:hankyung.com) "
            "(삼성전자 OR SK하이닉스 OR 엔비디아 OR 마이크론 OR 브로드컴 OR HBM) when:2h"
        )
        + "&hl=ko&gl=KR&ceid=KR:ko",
    ),
]

KR_DIRECT_FEEDS = [
    ("한국은행", "https://www.bok.or.kr/portal/bbs/P0000559/news.rss?menuNo=200690"),
    ("연합마켓", "https://www.yna.co.kr/rss/market.xml"),
    ("연합산업", "https://www.yna.co.kr/rss/industry.xml"),
    ("연합국제", "https://www.yna.co.kr/rss/international.xml"),
    ("매경속보", "https://www.mk.co.kr/rss/40300001/"),
    ("매경증권", "https://www.mk.co.kr/rss/50200011/"),
    ("한경증권", "https://www.hankyung.com/feed/finance"),
    ("한경국제", "https://www.hankyung.com/feed/international"),
    ("조선비즈", "https://biz.chosun.com/arc/outboundfeeds/rss/?outputType=xml"),
    ("동아경제", "https://rss.donga.com/economy.xml"),
]

FED_RSS_FEEDS = [
    ("Fed 통화정책", "https://www.federalreserve.gov/feeds/press_monetary.xml"),
]

KR_SUBJECT_KW = TARGET_NAMES + [
    "오픈AI", "OpenAI", "앤트로픽", "소프트뱅크", "마이크로소프트", "오라클", "코어위브",
    "데이터센터", "하이퍼스케일러", "설비투자", "CAPEX", "사이드카", "서킷브레이커",
    "엔비디아", "마이크론", "브로드컴", "마벨", "AMD", "TSMC", "ASML",
    "HBM", "HBM4", "D램", "낸드", "파운드리",
    "골드만삭스", "모건스탠리", "JP모건",
    "FOMC", "연준", "파월", "한국은행", "금통위", "비농업", "CPI", "수출통제", "관세",
]

NOISE_KW = [
    "[숏폼]", "숏폼", "[영상]", "[포토]", "[인사]", "[부고]", "[날씨]", "[부음]", "[동정]",
    "[칼럼]", "[사설]", "[기자수첩]", "[데스크]", "[운세]", "[분석+]", "[특징주]",
    "주식 초고수는 지금", "초고수는 지금", "고수는 지금", "모닝벨", "글로벌 마켓시황",
    "마켓시황", "코스피 출발", "코스피 마감", "코스닥 출발", "코스닥 마감",
    "장중 시황", "마감 시황", "출발 시황", "프리마켓서", "외국인 매수에",
    "바닥 쳤나", "바닥 지났나", "끝났나", "살펴보니", "쏠린 눈", "전망은",
    "뉴스픽", "매일경제TV", "한경TV", "서울경제TV", "트럼프 NOW",
    "스톡옵션", "주식매수선택권", "우리사주", "수출경쟁력", "일본 가계",
]

NOISE_REGEX = re.compile(
    r"(코스피.{0,15}\d+%대\s*(상승|강세|급등)|SK하이닉스.{0,8}\d+%대\s*↑|삼성전자.{0,8}\d+%대\s*↑)"
)

US_NOISE_KW = [
    "why nvidia", "why micron", "why broadcom", "better ai stock", "stocks to buy",
    "motley fool", "zacks", "should you buy", "where will nvidia", "what to watch",
    "opinion:", "podcast", "export-import bank", "japanese households",
    "third bull market", "set for a",
]

STOPWORDS = {
    "속보", "단독", "종합", "반도체", "코스피", "코스닥", "삼성전자", "sk하이닉스",
    "엔비디아", "마이크론", "오픈ai", "주가", "장중", "오늘", "시장",
    "stock", "shares", "nvidia", "micron", "openai", "market", "news",
}


def load_seen():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    return data, set(data)
        except Exception:
            pass
    return [], set()


def mark_seen(uid, seen_list, seen_set):
    if uid not in seen_set:
        seen_set.add(uid)
        seen_list.append(uid)


def save_seen(seen_list):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(seen_list[-5500:], f, ensure_ascii=False, indent=2)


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
    with open(LOG_FILE, "w", encoding="utf-8") as f:
        json.dump(logs[-400:], f, ensure_ascii=False, indent=2)


def load_snapshots():
    if os.path.exists(SNAP_FILE):
        try:
            with open(SNAP_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
        except Exception:
            pass
    return {}


def save_snapshots(snaps):
    with open(SNAP_FILE, "w", encoding="utf-8") as f:
        json.dump(snaps, f, ensure_ascii=False, indent=2)


def clean_html_text(raw):
    if not raw:
        return ""
    no_tags = re.sub(r"<[^>]+>", " ", raw)
    return re.sub(r"\s+", " ", html.unescape(no_tags)).strip()[:380]


def tokenize_headline(text):
    words = re.findall(r"[가-힣a-zA-Z0-9]{2,}", text.lower())
    return {w for w in words if w not in STOPWORDS}


def is_duplicate_recent(headline, logs, now_kst, hours=6.0):
    tokens_new = tokenize_headline(headline)
    if len(tokens_new) < 3:
        return False
    cutoff = now_kst - timedelta(hours=hours)
    for entry in reversed(logs[-120:]):
        try:
            t_entry = datetime.strptime(entry.get("time_kst", ""), "%Y-%m-%d %H:%M:%S").replace(tzinfo=KST)
            if t_entry < cutoff:
                continue
        except Exception:
            pass
        tokens_old = tokenize_headline(entry.get("headline", ""))
        if len(tokens_old) < 3:
            continue
        if len(tokens_new & tokens_old) / float(min(len(tokens_new), len(tokens_old))) >= 0.45:
            return True
    return False


def has_stale_url_date(url, now_kst):
    if not url or "news.google.com" in url:
        return False
    valid_days = {
        now_kst.strftime("%Y%m%d"),
        (now_kst - timedelta(days=1)).strftime("%Y%m%d"),
        (now_kst + timedelta(days=1)).strftime("%Y%m%d"),
    }
    for m in re.findall(r"(?:/|AKR|regdate=|ymd=)(202\d[01]\d[0-3]\d)(?:/|&|$|\d)", url):
        if m not in valid_days:
            return True
    for y, mo, d in re.findall(r"/(202\d)/([01]\d)/([0-3]\d)(?:/|$)", url):
        if f"{y}{mo}{d}" not in valid_days:
            return True
    return False


def parse_item_age_ok(item, now_kst, max_hours=MAX_RSS_AGE_HOURS, default_tz=KST):
    pub_text = (
        item.findtext("pubDate")
        or item.findtext("{http://purl.org/dc/elements/1.1/}date")
        or item.findtext("updated")
        or ""
    ).strip()
    if not pub_text:
        return False

    upper_p = pub_text.upper()
    fallback_tz = UTC if ("GMT" in upper_p or "UTC" in upper_p or upper_p.endswith("Z")) else default_tz
    dt = None
    try:
        clean_p = re.sub(r"\bKST\b", "+0900", pub_text, flags=re.I)
        dt = parsedate_to_datetime(clean_p)
    except Exception:
        try:
            dt = datetime.fromisoformat(pub_text.replace("Z", "+00:00"))
        except Exception:
            m = re.search(r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})\s+(\d{1,2}):(\d{2})", pub_text)
            if m:
                y, mo, d, hh, mm = map(int, m.groups())
                dt = datetime(y, mo, d, hh, mm, tzinfo=fallback_tz)

    if dt is None:
        return False
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=fallback_tz)
    age_hours = (now_kst - dt.astimezone(KST)).total_seconds() / 3600.0
    return -0.2 <= age_hours <= max_hours


def is_trusted_google_item(item, allowed_domains):
    src_el = item.find("source")
    if src_el is None:
        return False, ""
    src_url = (src_el.get("url") or "").lower()
    src_name = (src_el.text or "").strip()
    if any(bd in src_url for bd in BLOCKED_DOMAINS):
        return False, src_name
    if any(dom in src_url for dom in allowed_domains):
        return True, src_name
    return False, src_name


def fetch_text(url, timeout=10):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    for enc in ("utf-8", "euc-kr", "cp949"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", errors="replace")


def fetch_xml(url):
    return ET.fromstring(fetch_text(url))


def ai_strict_gate(source, headline, snippet="", recent_headlines=None, now_kst=None):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return "ERROR", "", "", "GEMINI_API_KEY 비어 있음"

    now_str = (now_kst or datetime.now(KST)).strftime("%Y-%m-%d %H:%M KST")
    recent_str = "\n".join(f"- {h}" for h in (recent_headlines or [])[-12:]) or "없음"
    prompt = (
        f"현재 시각은 {now_str}이다. 당신은 한국 반도체(삼성전자·SK하이닉스) 스윙 트레이더 전용 초엄격 화재경보 게이트키퍼다.\n"
        "사후 시황 중계나 과거 재노출 구기사는 100% 폐기하고, 주가 변곡점을 만드는 '방금 발생한 1차 핵심 촉매'만 통과시켜라.\n\n"
        "[무조건 폐기 -> pass: false]\n"
        "1. 과거 날짜 기사가 재색인된 유령 기사(예: 8300선 등 현재 지수 5200~5600선과 동떨어진 수치나 한국 장 종료 후 밤에 뜬 장중 사이드카 기사)\n"
        "2. 이미 움직인 주가를 사후 중계하는 시황('코스피 상승/급등', '외국인 매수에 강세', '강세장 진입')\n"
        "3. 방송 클립·숏폼('[숏폼]', '모닝벨'), 고객 매매 통계('초고수는 지금'), 무관 거시 기사(일본 가계, 수출경쟁력), 중복 보도\n\n"
        "[즉시 통과 -> pass: true]\n"
        "1. [AI수요충격] OpenAI·Anthropic·MS·Meta·Google·Amazon·Oracle·SoftBank의 매출 정체/미달, CAPEX 축소/지연, 데이터센터·자금조달 이상 징후\n"
        "2. [업황실적] 엔비디아·마이크론·브로드컴·TSMC·삼전·닉스의 실적·가이던스·수율·HBM/D램 가격·대형 수주·자사주 신규 팩트 및 메이저 IB 투자의견 변경\n"
        "3. [매크로규제] 미 고용(NFP)·CPI·FOMC/한은 금리 발표치 확정 및 미 정부·의회의 실제 수출통제·관세 확정 조치\n\n"
        f"[최근 이미 발송한 제목]\n{recent_str}\n\n"
        f"[심사 대상]\n출처: {source}\n제목: {headline}\n요약문: {snippet}\n\n"
        'JSON 응답 형식(ko_summary는 주가 영향 핵심만 한국어 1~2문장 90자 이내):\n'
        '{"pass": true, "tag": "AI수요충격|업황실적|매크로규제", "impact": "긴급악재|긴급호재|핵심팩트", "ko_summary": "..."}'
    )
    payload_bytes = json.dumps(
        {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.0},
        }
    ).encode("utf-8")

    last_err = ""
    for idx, model_name in enumerate(GEMINI_MODELS):
        time.sleep(0.7 if idx > 0 else 0.3)
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
        req = urllib.request.Request(
            url,
            data=payload_bytes,
            headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                res = json.loads(resp.read().decode("utf-8"))
            parsed = json.loads(res["candidates"][0]["content"]["parts"][0]["text"])
            if not parsed.get("pass", False):
                return "BLOCK", "", "", model_name
            tag = parsed.get("tag", "핵심속보").strip()
            impact = parsed.get("impact", "핵심팩트").strip()
            ko_sum = parsed.get("ko_summary", "").strip()
            if not ko_sum:
                return "BLOCK", "", "", model_name
            return "PASS", f"[{tag}·{impact}]", ko_sum, model_name
        except urllib.error.HTTPError as e:
            last_err = f"{model_name} HTTP {e.code}"
            continue
        except Exception as e:
            last_err = f"{model_name}: {str(e)[:50]}"
            continue

    return "ERROR", "", "", last_err


def push_ntfy(title, body, link="", priority="5", tags="rotating_light", logs=None, record=True):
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
    with urllib.request.urlopen(req, timeout=10):
        pass

    if record and logs is not None:
        first_line = body.splitlines()[0].strip() if body else ""
        logs.append({
            "time_kst": datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S"),
            "source": title,
            "headline": first_line,
            "link": link,
            "priority": int(priority),
        })


def parse_naver_float(val):
    if val is None:
        return None
    try:
        return float(str(val).replace(",", "").strip())
    except Exception:
        return None


def check_krx_algo_and_drawdown(seen_list, seen_set, logs, snaps, now_kst):
    if now_kst.weekday() >= 5:
        return
    hhmm = now_kst.hour * 100 + now_kst.minute
    if not (905 <= hhmm <= 1532):
        return

    now_ts = now_kst.timestamp()
    day_key = now_kst.strftime("%Y%m%d")
    bucket_15m = int(now_ts // 900)

    targets = [
        ("INDEX", "KOSPI", "코스피", 0.55, 1.2, 0.8, "https://m.stock.naver.com/domestic/index/KOSPI/total"),
        ("STOCK", "000660", "SK하이닉스", 1.40, 2.5, 1.5, "https://m.stock.naver.com/domestic/stock/000660/total"),
        ("STOCK", "005930", "삼성전자", 1.40, 2.5, 1.5, "https://m.stock.naver.com/domestic/stock/005930/total"),
        ("STOCK", "0193T0", "KODEX 하이닉스2배(0193T0)", 2.80, 4.5, 2.5, "https://m.stock.naver.com/domestic/stock/0193T0/total"),
        ("STOCK", "488080", "TIGER 반도체TOP10레버(488080)", 2.80, 4.5, 2.5, "https://m.stock.naver.com/domestic/stock/488080/total"),
    ]

    vel_hits = []

    for kind, code, label, vel_drop_th, base_drop, step_drop, page_url in targets:
        api_url = (
            f"https://polling.finance.naver.com/api/realtime/domestic/index/{code}"
            if kind == "INDEX"
            else f"https://polling.finance.naver.com/api/realtime/domestic/stock/{code}"
        )
        try:
            data = json.loads(fetch_text(api_url, timeout=7))
            row = (data.get("datas") or [None])[0]
            if not row:
                continue
            cur_p = parse_naver_float(row.get("closePrice"))
            high_p = parse_naver_float(row.get("highPrice"))
            chg_pct = parse_naver_float(row.get("fluctuationsRatio")) or 0.0
            if not cur_p or not high_p or high_p <= 0:
                continue

            hist = snaps.get(code, [])
            hist = [pt for pt in hist if 0 <= (now_ts - pt.get("ts", 0)) <= 720 and pt.get("day") == day_key]

            window_pts = [pt for pt in hist if 40 <= (now_ts - pt["ts"]) <= 420]
            if window_pts:
                ref_pt = max(window_pts, key=lambda x: x["p"])
                ref_p = ref_pt["p"]
                elapsed_min = max(1, round((now_ts - ref_pt["ts"]) / 60.0))
                vel_pct = ((cur_p - ref_p) / ref_p) * 100.0
                if vel_pct <= -vel_drop_th:
                    uid_vel = f"KRX_VEL:{day_key}:{code}:{bucket_15m}"
                    if uid_vel not in seen_set:
                        mark_seen(uid_vel, seen_list, seen_set)
                        fmt = ",.2f" if kind == "INDEX" else ",.0f"
                        vel_hits.append((
                            label,
                            page_url,
                            f"{label} {elapsed_min}분 만에 {vel_pct:.2f}% 수직낙하 "
                            f"({format(ref_p, fmt)} → {format(cur_p, fmt)} / 전일대비 {chg_pct:+.2f}%)",
                        ))

            hist.append({"ts": now_ts, "p": cur_p, "day": day_key})
            snaps[code] = hist[-20:]

            drop_from_high = ((cur_p - high_p) / high_p) * 100.0
            if drop_from_high <= -base_drop:
                tier = int((abs(drop_from_high) - base_drop) // step_drop) + 1
                uid_pk = f"KRX_PEAKDN:{day_key}:{code}:{tier}"
                if uid_pk not in seen_set:
                    mark_seen(uid_pk, seen_list, seen_set)
                    fmt = ",.2f" if kind == "INDEX" else ",.0f"
                    msg = (
                        f"{label} 당일고점 대비 {drop_from_high:.2f}% 이탈 "
                        f"(현재 {format(cur_p, fmt)} / 장중고점 {format(high_p, fmt)} / 전일대비 {chg_pct:+.2f}%)"
                    )
                    push_ntfy(
                        title=f"[장중고점붕괴] {label}",
                        body=msg,
                        link=page_url,
                        priority="5",
                        tags="warning",
                        logs=logs,
                    )
        except Exception:
            continue

    if len(vel_hits) >= 2:
        joined = "\n".join(f"• {h[2]}" for h in vel_hits)
        push_ntfy(
            title="[알고리즘 바스켓 투매 경보] 동시다발 수직낙하",
            body=f"프로그램 투매 시작 징후 포착 (즉시 호가·스탑 점검):\n{joined}",
            link=vel_hits[0][1],
            priority="5",
            tags="rotating_light,warning",
            logs=logs,
        )
    elif len(vel_hits) == 1:
        lbl, purl, txt = vel_hits[0]
        push_ntfy(
            title=f"[순간급락 트리거] {lbl}",
            body=txt,
            link=purl,
            priority="5",
            tags="rotating_light",
            logs=logs,
        )


def fetch_yahoo_quote_with_velocity(symbol, lookback_bars=36):
    enc_sym = urllib.parse.quote(symbol)
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

    url_in = f"https://query1.finance.yahoo.com/v8/finance/chart/{enc_sym}?interval=5m&range=1d&includePrePost=true"
    req_in = urllib.request.Request(url_in, headers=headers)
    with urllib.request.urlopen(req_in, timeout=10) as resp:
        res_in = json.loads(resp.read().decode("utf-8"))["chart"]["result"][0]
    meta_in = res_in.get("meta", {})
    q_obj = res_in.get("indicators", {}).get("quote", [{}])[0]
    closes_in = [c for c in q_obj.get("close", []) if c is not None]
    highs_in = [h for h in q_obj.get("high", []) if h is not None]
    live_price = closes_in[-1] if closes_in else meta_in.get("regularMarketPrice")
    recent_peak = max(highs_in[-lookback_bars:]) if highs_in else live_price
    recent_10m_high = max(highs_in[-3:]) if len(highs_in) >= 2 else live_price

    url_d = f"https://query1.finance.yahoo.com/v8/finance/chart/{enc_sym}?interval=1d&range=5d"
    req_d = urllib.request.Request(url_d, headers=headers)
    with urllib.request.urlopen(req_d, timeout=10) as resp:
        res_d = json.loads(resp.read().decode("utf-8"))["chart"]["result"][0]
    daily_closes = [
        c for c in res_d.get("indicators", {}).get("quote", [{}])[0].get("close", [])
        if c is not None
    ]
    reg_state = meta_in.get("marketState", "")
    if reg_state == "REGULAR" and len(daily_closes) >= 2:
        prev_close = daily_closes[-2]
    elif daily_closes:
        prev_close = daily_closes[-1]
    else:
        prev_close = meta_in.get("previousClose") or meta_in.get("chartPreviousClose")

    if not live_price or not prev_close:
        return None, None, None, None
    return float(live_price), float(prev_close), float(recent_peak or live_price), float(recent_10m_high or live_price)


def check_global_market_shock(seen_list, seen_set, logs, now_kst):
    day_key = now_kst.strftime("%Y%m%d")
    bucket_15m = int(now_kst.timestamp() // 900)
    watch_targets = [
        ("NQ=F", "나스닥100선물", 1.1, 0.7, 0.8, 0.45),
        ("NVDA", "엔비디아", 2.8, 1.8, 2.5, 1.50),
        ("MU", "마이크론", 3.2, 2.0, 3.0, 1.80),
        ("AVGO", "브로드컴", 3.2, 2.0, 3.0, 1.80),
        ("9984.T", "소프트뱅크(OpenAI풍향)", 4.0, 2.5, 3.5, 2.20),
        ("KRW=X", "원/달러환율", 0.7, 0.5, 99.0, 99.0),
    ]
    for sym, label, base_th, step, peak_drop_th, vel_10m_th in watch_targets:
        try:
            last_p, prev_p, peak_p, hi_10m = fetch_yahoo_quote_with_velocity(sym)
            if last_p is None:
                continue

            if hi_10m and hi_10m > 0:
                vel_10m = ((last_p - hi_10m) / hi_10m) * 100.0
                if vel_10m <= -vel_10m_th:
                    uid_v = f"GLB_VEL:{day_key}:{sym}:{bucket_15m}"
                    if uid_v not in seen_set:
                        mark_seen(uid_v, seen_list, seen_set)
                        push_ntfy(
                            title=f"[글로벌 순간투매] {label}",
                            body=f"{label} ({sym}) 10분 내 {vel_10m:.2f}% 수직급락 ({hi_10m:,.2f} → {last_p:,.2f})",
                            link=f"https://finance.yahoo.com/quote/{urllib.parse.quote(sym)}",
                            priority="5",
                            tags="rotating_light",
                            logs=logs,
                        )

            pct = ((last_p - prev_p) / prev_p) * 100.0
            if abs(pct) >= base_th:
                tier = int((abs(pct) - base_th) // step) + 1
                direction = "UP" if pct > 0 else "DN"
                uid = f"SHOCK:{day_key}:{sym}:{direction}:{tier}"
                if uid not in seen_set:
                    mark_seen(uid, seen_list, seen_set)
                    push_ntfy(
                        title=f"[글로벌급변] {label}",
                        body=f"{label} ({sym}) 전일대비 {pct:+.2f}% (현재 {last_p:,.2f} / 기준 {prev_p:,.2f})",
                        link=f"https://finance.yahoo.com/quote/{urllib.parse.quote(sym)}",
                        priority="5",
                        tags="warning",
                        logs=logs,
                    )

            if peak_p and peak_p > 0:
                drop_pk = ((last_p - peak_p) / peak_p) * 100.0
                if drop_pk <= -peak_drop_th:
                    pk_tier = int((abs(drop_pk) - peak_drop_th) // step) + 1
                    uid_pk = f"GLB_PEAKDN:{day_key}:{sym}:{pk_tier}"
                    if uid_pk not in seen_set:
                        mark_seen(uid_pk, seen_list, seen_set)
                        push_ntfy(
                            title=f"[선물·피어 고점이탈] {label}",
                            body=f"{label} 최근고점 대비 {drop_pk:.2f}% 급락 (현재 {last_p:,.2f} / 고점 {peak_p:,.2f})",
                            link=f"https://finance.yahoo.com/quote/{urllib.parse.quote(sym)}",
                            priority="5",
                            tags="warning",
                            logs=logs,
                        )
        except Exception:
            continue


def check_dart(seen_list, seen_set, logs, now_kst):
    api_key = os.environ.get("DART_API_KEY", "").strip()
    if not api_key:
        return
    bgn_de = (now_kst - timedelta(days=1)).strftime("%Y%m%d")
    url = f"https://opendart.fss.or.kr/api/list.json?crtfc_key={api_key}&bgn_de={bgn_de}&page_count=100"
    try:
        data = json.loads(fetch_text(url, timeout=15))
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
        mark_seen(uid, seen_list, seen_set)
        report_nm = item.get("report_nm", "").strip()
        if any(b in report_nm for b in DART_BLOCK_KW):
            continue
        clean_nm = report_nm.replace(" ", "")
        if any(k.replace(" ", "") in clean_nm for k in DART_TIER1_KW):
            corp = TARGET_STOCKS[stock_code]
            push_ntfy(
                title=f"[DART 1급공시] {corp}",
                body=f"{report_nm} (터치 시 공시 원문)",
                link=f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rcept_no}",
                priority="5",
                tags="rotating_light",
                logs=logs,
            )


def check_kind(seen_list, seen_set, logs, now_kst):
    try:
        root = fetch_xml(KIND_RSS_URL)
    except Exception:
        return

    hhmm = now_kst.hour * 100 + now_kst.minute
    in_krx_hours = (now_kst.weekday() < 5) and (850 <= hhmm <= 1600)

    for item in root.findall(".//item")[:50]:
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        uid = f"KIND:{link or title}"
        if uid in seen_set:
            continue
        mark_seen(uid, seen_list, seen_set)

        if in_krx_hours and any(mk in title for mk in KIND_MARKET_KW):
            push_ntfy(
                title="[KRX 시장비상공시]",
                body=title,
                link=link,
                priority="5",
                tags="rotating_light",
                logs=logs,
            )
            continue

        if any(b in title for b in ("스톡옵션", "주식매수선택권")):
            continue
        if any(name in title for name in TARGET_NAMES) and any(sk in title for sk in KIND_STOCK_KW):
            push_ntfy(
                title="[KIND 반도체공시]",
                body=f"{title} (터치 시 원문)",
                link=link,
                priority="5",
                tags="rotating_light",
                logs=logs,
            )


def check_sec_edgar(seen_list, seen_set, logs, now_kst):
    min_date = (now_kst.astimezone(UTC) - timedelta(days=1)).strftime("%Y-%m-%d")
    headers = {
        "User-Agent": "KSemiRadar/6.3 (alert@ksemiradar.org)",
        "Accept": "application/json",
    }
    for ticker, cik in SEC_CIKS.items():
        url = f"https://data.sec.gov/submissions/CIK{cik}.json"
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except Exception:
            continue

        recent = data.get("filings", {}).get("recent", {})
        forms = recent.get("form", [])
        accs = recent.get("accessionNumber", [])
        dates = recent.get("filingDate", [])
        docs = recent.get("primaryDocument", [])
        items_arr = recent.get("items", [])

        for i in range(min(5, len(forms))):
            if forms[i] != "8-K" or dates[i] < min_date:
                continue
            acc_no = accs[i]
            uid = f"SEC:{ticker}:{acc_no}"
            if uid in seen_set:
                continue
            mark_seen(uid, seen_list, seen_set)
            doc_url = (
                f"https://www.sec.gov/ix?doc=/Archives/edgar/data/"
                f"{int(cik)}/{acc_no.replace('-', '')}/{docs[i]}"
            )
            item_codes = ",".join(items_arr[i]) if i < len(items_arr) and isinstance(items_arr[i], list) else ""
            push_ntfy(
                title=f"[SEC 8-K 직통] {ticker}",
                body=f"{ticker} 8-K 긴급공시 (항목: {item_codes or '원문확인'} / {dates[i]})",
                link=doc_url,
                priority="5",
                tags="rotating_light",
                logs=logs,
            )


def check_us_primary_rss(seen_list, seen_set, logs, now_kst, stats):
    us_ai_calls = 0
    us_pushed = 0
    for source_name, feed_url in US_PRIMARY_RSS_FEEDS:
        if us_ai_calls >= 8 or us_pushed >= 3:
            return
        try:
            root = fetch_xml(feed_url)
        except Exception:
            continue

        for item in root.findall(".//item")[:15]:
            if us_ai_calls >= 8 or us_pushed >= 3:
                return
            trusted, src_name = is_trusted_google_item(item, US_TRUSTED_DOMAINS)
            if not trusted:
                continue
            link = (item.findtext("link") or "").strip()
            if has_stale_url_date(link, now_kst):
                continue
            if not parse_item_age_ok(item, now_kst, max_hours=MAX_RSS_AGE_HOURS, default_tz=UTC):
                continue
            raw_title = (item.findtext("title") or "").strip()
            title = raw_title.rsplit(" - ", 1)[0].strip() if " - " in raw_title else raw_title
            desc = clean_html_text(item.findtext("description") or "")
            uid = f"US62:{title}"
            if uid in seen_set:
                continue
            stats["scanned"] += 1

            low_t = f"{title} {desc}".lower()
            if any(nk in low_t for nk in US_NOISE_KW) or is_duplicate_recent(title, logs, now_kst):
                mark_seen(uid, seen_list, seen_set)
                continue

            mark_seen(uid, seen_list, seen_set)
            us_ai_calls += 1
            stats["ai_calls"] += 1
            label = src_name or source_name
            recent_hls = [x.get("headline", "") for x in logs[-15:]]
            status, badge, ko_sum, detail = ai_strict_gate(label, title, desc, recent_hls, now_kst)
            if status == "PASS":
                push_ntfy(
                    title=f"{badge} {label}",
                    body=f"{ko_sum}\n원제: {title}",
                    link=link,
                    priority="5",
                    tags="rotating_light",
                    logs=logs,
                )
                us_pushed += 1
                stats["pushed"] += 1
            elif status == "ERROR":
                stats["last_err"] = detail


def evaluate_kr_item(press_label, title, desc, link, seen_list, seen_set, logs, now_kst, stats, kr_budget):
    uid = f"KR62:{title}"
    if uid in seen_set:
        return
    if has_stale_url_date(link, now_kst):
        mark_seen(uid, seen_list, seen_set)
        return

    hhmm = now_kst.hour * 100 + now_kst.minute
    in_krx_hours = (now_kst.weekday() < 5) and (850 <= hhmm <= 1600)
    if not in_krx_hours and any(k in title for k in ("사이드카 발동", "매수 사이드카", "서킷브레이커 발동")):
        mark_seen(uid, seen_list, seen_set)
        return

    stats["scanned"] += 1
    if any(n in title for n in NOISE_KW) or NOISE_REGEX.search(title):
        mark_seen(uid, seen_list, seen_set)
        return

    combined = f"{title} {desc}"
    if press_label != "한국은행" and not any(s in combined for s in KR_SUBJECT_KW):
        mark_seen(uid, seen_list, seen_set)
        return
    if is_duplicate_recent(title, logs, now_kst):
        mark_seen(uid, seen_list, seen_set)
        return

    mark_seen(uid, seen_list, seen_set)
    kr_budget["ai"] += 1
    stats["ai_calls"] += 1
    recent_hls = [x.get("headline", "") for x in logs[-15:]]
    status, badge, ko_sum, detail = ai_strict_gate(press_label, title, desc, recent_hls, now_kst)
    if status == "PASS":
        push_ntfy(
            title=f"{badge} {press_label}",
            body=f"{title}\n핵심: {ko_sum}",
            link=link,
            priority="5",
            tags="newspaper",
            logs=logs,
        )
        kr_budget["pushed"] += 1
        stats["pushed"] += 1
    elif status == "ERROR":
        stats["last_err"] = detail


def check_kr_all_majors(seen_list, seen_set, logs, now_kst, stats):
    kr_budget = {"ai": 0, "pushed": 0}
    for group_name, feed_url in KR_DOMAIN_GOOGLE_FEEDS:
        if kr_budget["pushed"] >= 3 or kr_budget["ai"] >= 8:
            return
        try:
            root = fetch_xml(feed_url)
        except Exception:
            continue

        for item in root.findall(".//item")[:20]:
            if kr_budget["pushed"] >= 3 or kr_budget["ai"] >= 8:
                return
            trusted, src_name = is_trusted_google_item(item, KR_TRUSTED_DOMAINS)
            if not trusted:
                continue
            if not parse_item_age_ok(item, now_kst, max_hours=MAX_RSS_AGE_HOURS, default_tz=UTC):
                continue
            raw_title = (item.findtext("title") or "").strip()
            title = raw_title.rsplit(" - ", 1)[0].strip() if " - " in raw_title else raw_title
            desc = clean_html_text(item.findtext("description") or "")
            link = (item.findtext("link") or "").strip()
            if not title:
                continue
            evaluate_kr_item(src_name or group_name, title, desc, link, seen_list, seen_set, logs, now_kst, stats, kr_budget)

    for press_name, feed_url in KR_DIRECT_FEEDS:
        if kr_budget["pushed"] >= 3 or kr_budget["ai"] >= 10:
            return
        try:
            root = fetch_xml(feed_url)
        except Exception:
            continue

        for item in root.findall(".//item")[:20]:
            if kr_budget["pushed"] >= 3 or kr_budget["ai"] >= 10:
                return
            if not parse_item_age_ok(item, now_kst, max_hours=MAX_RSS_AGE_HOURS, default_tz=KST):
                continue
            title = (item.findtext("title") or "").strip()
            desc = clean_html_text(item.findtext("description") or "")
            link = (item.findtext("link") or "").strip()
            if not title:
                continue
            evaluate_kr_item(press_name, title, desc, link, seen_list, seen_set, logs, now_kst, stats, kr_budget)


def check_fed_monetary(seen_list, seen_set, logs):
    for source_name, feed_url in FED_RSS_FEEDS:
        try:
            root = fetch_xml(feed_url)
        except Exception:
            continue
        for item in root.findall(".//item")[:10]:
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            uid = f"FED:{link or title}"
            if uid in seen_set:
                continue
            mark_seen(uid, seen_list, seen_set)
            push_ntfy(
                title=f"[{source_name}]",
                body=title,
                link=link,
                priority="5",
                tags="bank",
                logs=logs,
            )


if __name__ == "__main__":
    is_test = os.environ.get("TEST_PING", "") == "true"
    now_kst = datetime.now(KST)
    seen_list, seen_set = load_seen()
    logs_list = load_log()
    snaps = load_snapshots()
    stats = {"scanned": 0, "ai_calls": 0, "pushed": 0, "last_err": ""}

    check_krx_algo_and_drawdown(seen_list, seen_set, logs_list, snaps, now_kst)
    check_global_market_shock(seen_list, seen_set, logs_list, now_kst)
    check_sec_edgar(seen_list, seen_set, logs_list, now_kst)
    check_dart(seen_list, seen_set, logs_list, now_kst)
    check_kind(seen_list, seen_set, logs_list, now_kst)
    check_us_primary_rss(seen_list, seen_set, logs_list, now_kst, stats)
    check_kr_all_majors(seen_list, seen_set, logs_list, now_kst, stats)
    check_fed_monetary(seen_list, seen_set, logs_list)

    hhmm = now_kst.hour * 100 + now_kst.minute
    if not is_test and (now_kst.weekday() < 5) and (905 <= hhmm <= 1528):
        for _ in range(3):
            time.sleep(45)
            pulse_now = datetime.now(KST)
            check_krx_algo_and_drawdown(seen_list, seen_set, logs_list, snaps, pulse_now)

    save_snapshots(snaps)
    save_seen(seen_list)
    save_log(logs_list)

    if is_test:
        err_note = f"\n오류참고: {stats['last_err']}" if stats["last_err"] else "\n45초 고속펄스 · 5분 순간투매 가속도 감지기 정상 가동"
        push_ntfy(
            title="[K-Semi Radar v6.3] 알고리즘 투매 트리거 감지기 개통",
            body=f"스캔 {stats['scanned']}건 → AI심사 {stats['ai_calls']}건 → 발송 {stats['pushed']}건{err_note}",
            link="https://ntfy.sh",
            priority="5",
            tags="white_check_mark",
            record=False,
        )

