import json
import os
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
STATE_FILE = "seen.json"
LOG_FILE = "catalysts_log.json"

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

DART_TIER1_KW = [
    "자기주식", "소각", "취득", "처분", "단일판매", "공급계약",
    "잠정", "영업실적", "기업가치", "밸류업", "신규시설", "투자판단",
    "배당", "조회공시", "전환사채", "유상증자"
]
DART_BLOCK_KW = ["임원ㆍ주요주주", "주주총회소집", "증권신고서(채무증권)"]

KIND_RSS_URL = (
    "https://kind.krx.co.kr/disclosure/rsstodaydistribute.do"
    "?method=searchRssTodayDistribute&repIsuSrtCd=&mktTpCd=0"
    "&searchCorpName=&currentPageSize=50"
)
KIND_MARKET_KW = [
    "유가증권시장 자기주식매매 신청내역",
    "자기주식",
    "공매도 과열",
    "시장경보",
]
KIND_STOCK_KW = [
    "공매도 과열", "조회공시", "풍문", "단일판매", "공급계약",
    "자기주식", "소각", "잠정실적", "신규시설", "기업가치", "투자판단"
]

KR_RSS_FEEDS = [
    ("한국은행", "https://www.bok.or.kr/portal/bbs/P0000559/news.rss?menuNo=200690"),
    ("정책브리핑", "https://www.korea.kr/rss/policy.xml"),
    ("연합경제", "https://www.yna.co.kr/rss/economy.xml"),
    (
        "반도체·자사주",
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote('(SK하이닉스 OR 삼성전자 OR 이수페타시스 OR 대덕전자 OR HBM OR 자사주) (공시 OR 수주 OR 실적 OR 매수 OR 소각 OR 계약)')
        + "&hl=ko&gl=KR&ceid=KR:ko",
    ),
    (
        "소부장·증안펀드·수급",
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote('(피에스케이 OR 테스 OR 티에스이 OR 한미반도체 OR 증안펀드 OR 공매도 OR FOMC) (반도체 OR 코스피 OR 금리 OR 수급)')
        + "&hl=ko&gl=KR&ceid=KR:ko",
    ),
    (
        "수급·판가·매크로",
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote('(외국인 순매수 OR 고정거래가격 OR D램 OR 낸드 OR 반도체 수출 OR 환율) (삼성전자 OR SK하이닉스 OR 코스피 OR 마이크론 OR 브로드컴)')
        + "&hl=ko&gl=KR&ceid=KR:ko",
    ),
]

KR_CATALYST_TIER1_KW = [
    "증안펀드", "증시안정펀드", "자사주", "소각", "공매도",
    "HBM", "HBM4", "FC-BGA", "TSV", "파운드리", "단일판매", "공급계약",
    "어닝", "실적", "고정거래가격"
]
KR_CATALYST_KW = KR_CATALYST_TIER1_KW + [
    "케빈 워시", "워시 의장", "금융통화위원회", "통화정책방향", "기준금리",
    "외환시장", "외환보유액", "FOMC", "파월",
    "SK하이닉스", "삼성전자", "삼성전기", "SK스퀘어",
    "이수페타시스", "대덕전자", "한미반도체", "원익IPS",
    "주성엔지니어링", "리노공업", "피에스케이", "테스", "티에스이",
    "MLCC", "소켓", "낸드", "D램", "반도체 수출",
    "마이크론", "브로드컴", "엔비디아", "마벨",
    "순매수", "선물", "사이드카", "넥스트레이드", "목표주가"
]

NOISE_KW = [
    "[시황]", "[마감]", "[출발]", "[특징주]", "[포토]", "[인사]", "[부고]",
    "[날씨]", "[부음]", "[동정]", "코스피 출발", "코스피 마감", "코스닥 출발", "코스닥 마감"
]

FED_RSS_FEEDS = [
    ("Fed 연설·증언", "https://www.federalreserve.gov/feeds/speeches_and_testimony.xml"),
    ("Fed 통화정책", "https://www.federalreserve.gov/feeds/press_monetary.xml"),
]

US_TICKERS = ["MU", "AVGO", "NVDA", "MRVL", "AMD", "TSM", "AMAT", "LRCX", "ASML"]
US_TIER1_KW = [
    "guidance", "hbm", "buyback", "upgrade", "downgrade",
    "beats", "misses", "8-k", "capex", "warsh", "fomc",
    "export", "tariff", "earnings", "ai chip", "foundry",
    "memory", "micron", "broadcom", "tsmc", "supply"
]


def load_seen():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return set(json.load(f))
    return set()


def save_seen(seen):
    trimmed = sorted(list(seen))[-2500:]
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


def push_ntfy(title, body, link="", priority="4", tags="loudspeaker", logs=None, record=True):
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

    if record and logs is not None:
        first_line = body.splitlines()[0].strip() if body else ""
        logs.append({
            "time_kst": datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S"),
            "source": title,
            "headline": first_line,
            "link": link,
            "priority": int(priority),
        })


def check_dart(seen, logs, now_kst):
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
                logs=logs,
            )
        seen.add(uid)


def check_kind(seen, logs):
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
                logs=logs,
            )
        seen.add(uid)


def check_kr_rss(seen, logs):
    for source_name, feed_url in KR_RSS_FEEDS:
        try:
            root = fetch_xml(feed_url)
        except Exception:
            continue

        for item in root.findall(".//item")[:35]:
            raw_title = (item.findtext("title") or "").strip()
            title = raw_title.rsplit(" - ", 1)[0].strip() if " - " in raw_title and "google.com" in feed_url else raw_title
            link = (item.findtext("link") or "").strip()
            uid = f"KR:{title}"
            if uid in seen:
                continue
            if any(n in title for n in NOISE_KW):
                seen.add(uid)
                continue
            if any(k in title for k in KR_CATALYST_KW):
                is_tier1 = (
                    source_name == "한국은행"
                    or any(tk in title for tk in KR_CATALYST_TIER1_KW)
                )
                prio = "5" if is_tier1 else "4"
                push_ntfy(
                    title=f"[촉매 속보] {source_name}",
                    body=f"{title}\n{link}",
                    link=link,
                    priority=prio,
                    tags="newspaper",
                    logs=logs,
                )
            seen.add(uid)


def check_fed_warsh(seen, logs):
    for source_name, feed_url in FED_RSS_FEEDS:
        try:
            root = fetch_xml(feed_url)
        except Exception:
            continue

        for item in root.findall(".//item")[:20]:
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
                    logs=logs,
                )
            seen.add(uid)


def check_finnhub(seen, logs, now_kst):
    api_key = os.environ.get("FINNHUB_API_KEY", "").strip()
    if not api_key:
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

        for art in articles[:20]:
            art_id = f"US:{art.get('id')}"
            if art_id in seen:
                continue
            headline = art.get("headline", "")
            link = art.get("url", "")
            if any(k in headline.lower() for k in US_TIER1_KW):
                prio = "5" if ticker in ("MU", "AVGO", "NVDA") and any(
                    w in headline.lower() for w in ("guidance", "buyback", "hbm", "warsh", "fomc", "earnings")
                ) else "4"
                push_ntfy(
                    title=f"[US Tier1] {ticker}",
                    body=f"{headline}\n{link}",
                    link=link,
                    priority=prio,
                    tags="chart_with_upwards_trend",
                    logs=logs,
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
            record=False,
        )
    now_kst = datetime.now(KST)
    seen_set = load_seen()
    logs_list = load_log()
    check_dart(seen_set, logs_list, now_kst)
    check_kind(seen_set, logs_list)
    check_kr_rss(seen_set, logs_list)
    check_fed_warsh(seen_set, logs_list)
    check_finnhub(seen_set, logs_list, now_kst)
    save_seen(seen_set)
    save_log(logs_list)
