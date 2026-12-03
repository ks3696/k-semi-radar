import json
import os
import re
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
MAX_RSS_AGE_HOURS = 1.0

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
}

US_TRUSTED_DOMAINS = (
    "house.gov", "senate.gov", "bis.gov", "commerce.gov",
    "whitehouse.gov", "sec.gov", "federalreserve.gov",
    "reuters.com", "bloomberg.com", "cnbc.com", "wsj.com",
    "ft.com", "apnews.com", "semafor.com",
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
KIND_STOCK_KW = [
    "공매도 과열", "시장경보", "투자경고", "조회공시", "풍문",
    "단일판매", "공급계약", "자기주식", "주식소각", "잠정실적", "신규시설",
]

KR_DIRECT_FEEDS = [
    ("한국은행", "https://www.bok.or.kr/portal/bbs/P0000559/news.rss?menuNo=200690"),
    ("연합마켓", "https://www.yna.co.kr/rss/market.xml"),
    ("연합경제", "https://www.yna.co.kr/rss/economy.xml"),
    ("연합산업", "https://www.yna.co.kr/rss/industry.xml"),
    ("매경속보", "https://www.mk.co.kr/rss/40300001/"),
    ("매경증권", "https://www.mk.co.kr/rss/50200011/"),
    ("한경증권", "https://www.hankyung.com/feed/finance"),
    ("한경경제", "https://www.hankyung.com/feed/economy"),
    ("조선비즈", "https://biz.chosun.com/arc/outboundfeeds/rss/?outputType=xml"),
    ("동아경제", "https://rss.donga.com/economy.xml"),
]

KR_SUBJECT_KW = TARGET_NAMES + [
    "엔비디아", "젠슨 황", "마이크론", "브로드컴", "마벨", "TSMC",
    "미 하원", "미 상원", "상무부", "법무부", "FOMC", "파월",
    "한국은행", "금통위", "증안펀드", "증시안정펀드", "HBM4",
]

KR_BREAKING_TAG_KW = ["[속보]", "[단독]", "[긴급]", "(속보)", "(단독)"]

KR_HARD_EVENT_KW = [
    "공급계약", "단일판매", "주식소각", "자사주 소각", "자기주식 취득",
    "잠정실적", "어닝 서프라이즈", "어닝 쇼크", "가이던스 상향", "가이던스 하향",
    "수출통제 발표", "제재 발표", "소환장", "성명 발표", "지분 인수",
    "관세 부과", "사이드카 발동", "서킷브레이커", "기준금리", "고정거래가격",
    "증안펀드 투입", "증안펀드 가동",
]

NOISE_KW = [
    "[시황]", "[마감]", "[출발]", "[특징주]", "[포토]", "[인사]", "[부고]",
    "[날씨]", "[부음]", "[동정]", "[이슈]", "[기획]", "[해설]", "[분석]",
    "[칼럼]", "[사설]", "[기자수첩]", "[데스크]", "[운세]", "[영상]",
    "뉴스픽", "매일경제TV", "한경TV", "서울경제TV", "트럼프 NOW",
    "스톡옵션", "주식매수선택권", "우리사주", "쏠린 눈", "앞두고", "선다",
    "바닥 지났나", "언제?", "고심", "관심 집중", "주목", "전망은",
    "코스피 출발", "코스피 마감", "코스닥 출발", "코스닥 마감",
    "장중 시황", "마감 시황", "출발 시황",
]

US_PRIMARY_RSS_FEEDS = [
    (
        "US의회·정부원문",
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(
            "(site:house.gov OR site:senate.gov OR site:bis.gov OR site:commerce.gov OR site:whitehouse.gov) "
            '(Nvidia OR "Jensen Huang" OR HBM OR "export control") when:1h'
        )
        + "&hl=en-US&gl=US&ceid=US:en",
    ),
    (
        "US1군외신속보",
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(
            "(site:reuters.com OR site:bloomberg.com OR site:cnbc.com OR site:wsj.com OR site:ft.com OR site:semafor.com) "
            '(Nvidia OR "Jensen Huang" OR Micron OR Broadcom) '
            '(subpoena OR "export control" OR sanction OR tariff OR stake OR guidance OR buyback) when:1h'
        )
        + "&hl=en-US&gl=US&ceid=US:en",
    ),
]

FED_RSS_FEEDS = [
    ("Fed 통화정책", "https://www.federalreserve.gov/feeds/press_monetary.xml"),
]

US_TICKERS = ["NVDA", "MU", "AVGO", "MRVL"]
US_URGENT_KW = [
    "subpoena", "export control", "export ban", "sanction", "entity list",
    "tariff", "equity stake", "guidance", "beats", "misses",
    "buyback", "acquisition", "8-k", "fomc",
]
US_NOISE_KW = [
    "why nvidia", "why micron", "why broadcom", "better ai stock", "stocks to buy",
    "motley fool", "zacks", "should you buy", "where will nvidia", "what to watch",
    "ahead of", "awaits", "await", "preview", "here's what", "what i'm doing",
    "opinion:", "commentary:", "podcast", "video:",
]

STOPWORDS = {
    "속보", "단독", "종합", "반도체", "코스피", "코스닥", "삼성전자", "sk하이닉스",
    "엔비디아", "젠슨", "주가", "장중", "오늘", "상승", "하락", "시장",
    "stock", "shares", "nvidia", "chip", "chips", "market", "update", "news",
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
    trimmed = seen_list[-4000:]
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


def tokenize_headline(text):
    words = re.findall(r"[가-힣a-zA-Z0-9]{2,}", text.lower())
    return {w for w in words if w not in STOPWORDS}


def is_duplicate_recent(headline, logs, now_kst, hours=8.0):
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
        old_hl = entry.get("headline", "")
        tokens_old = tokenize_headline(old_hl)
        if len(tokens_old) < 3:
            continue
        overlap = len(tokens_new & tokens_old) / float(min(len(tokens_new), len(tokens_old)))
        if overlap >= 0.45:
            return True
    return False


def parse_item_age_ok(item, now_kst, max_hours=MAX_RSS_AGE_HOURS):
    pub_text = (item.findtext("pubDate") or item.findtext("{http://purl.org/dc/elements/1.1/}date") or "").strip()
    if not pub_text:
        return False
    try:
        dt = parsedate_to_datetime(pub_text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        age_hours = (now_kst - dt.astimezone(KST)).total_seconds() / 3600.0
        return -0.5 <= age_hours <= max_hours
    except Exception:
        try:
            dt = datetime.fromisoformat(pub_text.replace("Z", "+00:00"))
            age_hours = (now_kst - dt.astimezone(KST)).total_seconds() / 3600.0
            return -0.5 <= age_hours <= max_hours
        except Exception:
            return False


def is_trusted_google_item(item, allowed_domains):
    src_el = item.find("source")
    if src_el is None:
        return False, ""
    src_url = (src_el.get("url") or "").lower()
    src_name = (src_el.text or "").strip()
    if any(dom in src_url for dom in allowed_domains):
        return True, src_name
    return False, src_name


def fetch_xml(url):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
    )
    with urllib.request.urlopen(req, timeout=12) as resp:
        raw = resp.read()
    for enc in ("utf-8", "euc-kr", "cp949"):
        try:
            return ET.fromstring(raw.decode(enc))
        except Exception:
            continue
    return ET.fromstring(raw)


def ai_triage_headline(source, headline):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return True, ""
    url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
    prompt = (
        "한국 반도체(삼성전자·SK하이닉스) 스윙 트레이더용 필터다. "
        "예고 기사, 시황 해설, 의견 칼럼, 재탕 뉴스면 무조건 pass=false로 답하라. "
        "방금 발생한 신규 1차 팩트(공식 성명, 청문회 돌발 발언, 수출통제, 소환장, 실적, 대형수주, 자사주 소각·취득 결정, 금리 결정)일 때만 "
        "pass=true와 한국어 1줄 핵심 요약을 JSON으로 반환하라.\n"
        f"출처: {source}\n제목: {headline}\n"
        '형식: {"pass": true, "type": "핵심팩트", "ko_summary": "..."}'
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.0},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            res = json.loads(resp.read().decode("utf-8"))
        txt = res["candidates"][0]["content"]["parts"][0]["text"]
        parsed = json.loads(txt)
        if not parsed.get("pass", True):
            return False, ""
        tag_type = parsed.get("type", "").strip()
        ko_sum = parsed.get("ko_summary", "").strip()
        note = f"[{tag_type}] {ko_sum}" if (tag_type or ko_sum) else ""
        return True, note
    except Exception as e:
        print(f"[AI_TRIAGE_WARN] {e}")
        return True, ""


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


def check_dart(seen_list, seen_set, logs, now_kst):
    api_key = os.environ.get("DART_API_KEY", "").strip()
    if not api_key:
        return
    bgn_de = (now_kst - timedelta(days=1)).strftime("%Y%m%d")
    url = f"https://opendart.fss.or.kr/api/list.json?crtfc_key={api_key}&bgn_de={bgn_de}&page_count=100"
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
        mark_seen(uid, seen_list, seen_set)
        report_nm = item.get("report_nm", "").strip()
        if any(b in report_nm for b in DART_BLOCK_KW):
            continue
        clean_nm = report_nm.replace(" ", "")
        if any(k.replace(" ", "") in clean_nm for k in DART_TIER1_KW):
            corp = TARGET_STOCKS[stock_code]
            link = f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rcept_no}"
            push_ntfy(
                title=f"[DART 공시] {corp}",
                body=f"{report_nm} (터치 시 원문 이동)",
                link=link,
                priority="5",
                tags="rotating_light",
                logs=logs,
            )


def check_kind(seen_list, seen_set, logs):
    try:
        root = fetch_xml(KIND_RSS_URL)
    except Exception:
        return

    for item in root.findall(".//item")[:50]:
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        uid = f"KIND:{link or title}"
        if uid in seen_set:
            continue
        mark_seen(uid, seen_list, seen_set)

        if any(b in title for b in ("스톡옵션", "주식매수선택권")):
            continue
        is_kospi_buyback_sheet = "유가증권시장 자기주식매매 신청내역" in title
        is_target_stock = any(name in title for name in TARGET_NAMES) and any(
            sk in title for sk in KIND_STOCK_KW
        )
        if is_kospi_buyback_sheet:
            push_ntfy(
                title="[KIND 자사주내역]",
                body=f"{title} (터치해 신청 수량 확인)",
                link=link,
                priority="3",
                tags="clipboard",
                logs=logs,
            )
        elif is_target_stock:
            push_ntfy(
                title="[KIND 반도체공시]",
                body=f"{title} (터치 시 공시 이동)",
                link=link,
                priority="5",
                tags="rotating_light",
                logs=logs,
            )


def check_sec_edgar(seen_list, seen_set, logs, now_kst):
    min_date = (now_kst.astimezone(UTC) - timedelta(days=1)).strftime("%Y-%m-%d")
    headers = {
        "User-Agent": "KSemiRadar/3.0 (alert@ksemiradar.org)",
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
                title=f"[SEC 8-K 공시] {ticker}",
                body=f"{ticker} 8-K 제출 (항목: {item_codes or '원문확인'} / 공시일 {dates[i]})",
                link=doc_url,
                priority="5",
                tags="rotating_light",
                logs=logs,
            )


def check_kr_direct(seen_list, seen_set, logs, now_kst):
    for press_name, feed_url in KR_DIRECT_FEEDS:
        try:
            root = fetch_xml(feed_url)
        except Exception:
            continue

        for item in root.findall(".//item")[:25]:
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            if not title:
                continue
            uid = f"KR:{title}"
            if uid in seen_set:
                continue
            mark_seen(uid, seen_list, seen_set)

            if not parse_item_age_ok(item, now_kst):
                continue
            if any(n in title for n in NOISE_KW):
                continue

            has_subj = any(s in title for s in KR_SUBJECT_KW)
            if not has_subj and press_name != "한국은행":
                continue

            has_breaking_tag = any(bt in title for bt in KR_BREAKING_TAG_KW)
            has_hard_event = any(he in title for he in KR_HARD_EVENT_KW)
            if not (press_name == "한국은행" or has_breaking_tag or has_hard_event):
                continue
            if is_duplicate_recent(title, logs, now_kst):
                continue

            ok, ai_note = ai_triage_headline(press_name, title)
            if not ok:
                continue
            prio = "5" if (has_breaking_tag or press_name == "한국은행") else "4"
            msg_body = f"{title}\n{ai_note}" if ai_note else title
            push_ntfy(
                title=f"[{press_name}] 핵심속보",
                body=msg_body,
                link=link,
                priority=prio,
                tags="rotating_light" if prio == "5" else "newspaper",
                logs=logs,
            )


def check_us_primary_rss(seen_list, seen_set, logs, now_kst):
    for source_name, feed_url in US_PRIMARY_RSS_FEEDS:
        try:
            root = fetch_xml(feed_url)
        except Exception:
            continue

        for item in root.findall(".//item")[:20]:
            trusted, src_name = is_trusted_google_item(item, US_TRUSTED_DOMAINS)
            if not trusted:
                continue
            raw_title = (item.findtext("title") or "").strip()
            title = raw_title.rsplit(" - ", 1)[0].strip() if " - " in raw_title else raw_title
            link = (item.findtext("link") or "").strip()
            uid = f"USRSS:{title}"
            if uid in seen_set:
                continue
            mark_seen(uid, seen_list, seen_set)

            if not parse_item_age_ok(item, now_kst, max_hours=1.5):
                continue
            low_t = title.lower()
            if any(nk in low_t for nk in US_NOISE_KW):
                continue
            if source_name != "US의회·정부원문" and not any(uk in low_t for uk in US_URGENT_KW):
                continue
            if is_duplicate_recent(title, logs, now_kst):
                continue

            label = src_name or source_name
            ok, ai_note = ai_triage_headline(label, title)
            if not ok:
                continue
            msg_body = f"{title}\n{ai_note}" if ai_note else title
            push_ntfy(
                title=f"[외신1차] {label}",
                body=msg_body,
                link=link,
                priority="5",
                tags="rotating_light",
                logs=logs,
            )


def check_fed_warsh(seen_list, seen_set, logs):
    for source_name, feed_url in FED_RSS_FEEDS:
        try:
            root = fetch_xml(feed_url)
        except Exception:
            continue

        for item in root.findall(".//item")[:15]:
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


def check_finnhub(seen_list, seen_set, logs, now_kst):
    api_key = os.environ.get("FINNHUB_API_KEY", "").strip()
    if not api_key:
        return
    now_utc = now_kst.astimezone(UTC)
    date_from = (now_utc - timedelta(days=1)).strftime("%Y-%m-%d")
    date_to = now_utc.strftime("%Y-%m-%d")
    cutoff_ts = (now_utc - timedelta(hours=1.5)).timestamp()
    allowed_sources = {"reuters", "bloomberg", "cnbc", "dowjones", "marketwatch", "wsj"}

    for ticker in US_TICKERS:
        url = (
            f"https://finnhub.io/api/v1/company-news?symbol={ticker}"
            f"&from={date_from}&to={date_to}&token={api_key}"
        )
        try:
            with urllib.request.urlopen(url, timeout=12) as resp:
                articles = json.loads(resp.read().decode("utf-8"))
        except Exception:
            continue

        for art in articles[:15]:
            art_id = f"US:{art.get('id')}"
            if art_id in seen_set:
                continue
            mark_seen(art_id, seen_list, seen_set)

            art_ts = art.get("datetime", 0)
            if art_ts and art_ts < cutoff_ts:
                continue
            src_name = (art.get("source") or "").strip()
            if src_name.lower() not in allowed_sources:
                continue
            headline = (art.get("headline") or "").strip()
            link = art.get("url", "")
            low_h = headline.lower()
            if any(nk in low_h for nk in US_NOISE_KW):
                continue
            if not any(uk in low_h for uk in US_URGENT_KW):
                continue
            if is_duplicate_recent(headline, logs, now_kst):
                continue

            ok, ai_note = ai_triage_headline(f"{src_name} {ticker}", headline)
            if not ok:
                continue
            msg_body = f"{headline}\n{ai_note}" if ai_note else headline
            push_ntfy(
                title=f"[US속보] {ticker} ({src_name})",
                body=msg_body,
                link=link,
                priority="5",
                tags="rotating_light",
                logs=logs,
            )


def fetch_yahoo_accurate_quote(symbol):
    enc_sym = urllib.parse.quote(symbol)
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

    url_intraday = f"https://query1.finance.yahoo.com/v8/finance/chart/{enc_sym}?interval=5m&range=1d&includePrePost=true"
    req_in = urllib.request.Request(url_intraday, headers=headers)
    with urllib.request.urlopen(req_in, timeout=10) as resp:
        data_in = json.loads(resp.read().decode("utf-8"))
    res_in = data_in["chart"]["result"][0]
    meta_in = res_in.get("meta", {})
    closes_in = [
        c for c in res_in.get("indicators", {}).get("quote", [{}])[0].get("close", [])
        if c is not None
    ]
    live_price = closes_in[-1] if closes_in else meta_in.get("regularMarketPrice")

    url_daily = f"https://query1.finance.yahoo.com/v8/finance/chart/{enc_sym}?interval=1d&range=5d"
    req_d = urllib.request.Request(url_daily, headers=headers)
    with urllib.request.urlopen(req_d, timeout=10) as resp:
        data_d = json.loads(resp.read().decode("utf-8"))
    res_d = data_d["chart"]["result"][0]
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
        return None, None
    return float(live_price), float(prev_close)


def check_market_shock(seen_list, seen_set, logs, now_kst):
    day_key = now_kst.strftime("%Y%m%d")
    watch_targets = [
        ("NQ=F", "나스닥100선물", 1.2, 0.8),
        ("NVDA", "엔비디아", 3.0, 2.0),
        ("MU", "마이크론", 3.5, 2.0),
        ("AVGO", "브로드컴", 3.5, 2.0),
        ("KRW=X", "원/달러환율", 0.8, 0.5),
    ]
    for sym, label, base_th, step in watch_targets:
        try:
            last_p, prev_p = fetch_yahoo_accurate_quote(sym)
            if last_p is None:
                continue
            pct = ((last_p - prev_p) / prev_p) * 100.0
            if abs(pct) < base_th:
                continue
            tier = int((abs(pct) - base_th) // step) + 1
            direction = "UP" if pct > 0 else "DN"
            uid = f"SHOCK:{day_key}:{sym}:{direction}:{tier}"
            if uid in seen_set:
                continue
            mark_seen(uid, seen_list, seen_set)
            headline = f"{label} ({sym}) {pct:+.2f}% 급변 (현재 {last_p:,.2f} / 직전종가 {prev_p:,.2f})"
            push_ntfy(
                title=f"[시세급변] {sym}",
                body=headline,
                link=f"https://finance.yahoo.com/quote/{urllib.parse.quote(sym)}",
                priority="5",
                tags="warning",
                logs=logs,
            )
        except Exception:
            continue


if __name__ == "__main__":
    is_test = os.environ.get("TEST_PING", "") == "true"
    if is_test:
        push_ntfy(
            title="[K-Semi Radar v3.0] 스나이퍼 모드 가동",
            body="타종목 공시·예고성 시황·긴 링크 제거 및 직전종가 기준 교정 완료",
            link="https://github.com/ks3696/k-semi-radar",
            priority="5",
            tags="white_check_mark",
            record=False,
        )
    now_kst = datetime.now(KST)
    seen_list, seen_set = load_seen()
    logs_list = load_log()

    check_market_shock(seen_list, seen_set, logs_list, now_kst)
    check_sec_edgar(seen_list, seen_set, logs_list, now_kst)
    check_us_primary_rss(seen_list, seen_set, logs_list, now_kst)
    check_dart(seen_list, seen_set, logs_list, now_kst)
    check_kind(seen_list, seen_set, logs_list)
    check_kr_direct(seen_list, seen_set, logs_list, now_kst)
    check_fed_warsh(seen_list, seen_set, logs_list)
    check_finnhub(seen_list, seen_set, logs_list, now_kst)

    save_seen(seen_list)
    save_log(logs_list)
