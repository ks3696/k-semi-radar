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
MAX_RSS_AGE_HOURS = 1.5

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

KR_TRUSTED_DOMAINS = (
    "yna.co.kr", "yonhapnews.co.kr", "hankyung.com", "mk.co.kr",
    "chosun.com", "joongang.co.kr", "joins.com", "donga.com",
    "sedaily.com", "edaily.co.kr", "mt.co.kr", "sbs.co.kr",
    "bok.or.kr", "korea.kr",
)

US_TRUSTED_DOMAINS = (
    "house.gov", "senate.gov", "bis.gov", "commerce.gov",
    "whitehouse.gov", "sec.gov", "federalreserve.gov",
    "reuters.com", "bloomberg.com", "cnbc.com", "wsj.com",
    "ft.com", "apnews.com", "semafor.com", "barrons.com",
)

DART_TIER1_KW = [
    "자기주식", "소각", "취득", "처분", "단일판매", "공급계약",
    "잠정", "영업실적", "기업가치", "밸류업", "신규시설", "투자판단",
    "배당", "조회공시", "전환사채", "유상증자",
]
DART_BLOCK_KW = ["임원ㆍ주요주주", "주주총회소집", "증권신고서(채무증권)"]

KIND_RSS_URL = (
    "https://kind.krx.co.kr/disclosure/rsstodaydistribute.do"
    "?method=searchRssTodayDistribute&repIsuSrtCd=&mktTpCd=0"
    "&searchCorpName=&currentPageSize=50"
)
KIND_MARKET_KW = [
    "유가증권시장 자기주식매매 신청내역",
    "공매도 과열",
    "시장경보",
]
KIND_STOCK_KW = [
    "공매도 과열", "조회공시", "풍문", "단일판매", "공급계약",
    "자기주식", "소각", "잠정실적", "신규시설", "기업가치", "투자판단",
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
    ("조선경제", "https://www.chosun.com/arc/outboundfeeds/rss/category/economy/?outputType=xml"),
    ("동아경제", "https://rss.donga.com/economy.xml"),
]

KR_MAJOR_GOOGLE_FEEDS = [
    (
        "메이저종합",
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(
            "(site:joongang.co.kr OR site:sedaily.com OR site:edaily.co.kr OR site:sbs.co.kr OR site:yna.co.kr OR site:hankyung.com OR site:mk.co.kr) "
            '(엔비디아 OR "젠슨 황" OR SK하이닉스 OR 삼성전자 OR 마이크론 OR 브로드컴) '
            "(청문회 OR 수출통제 OR 관세 OR 지분 OR 자사주 OR 공급계약 OR 잠정실적) when:1h"
        )
        + "&hl=ko&gl=KR&ceid=KR:ko",
    ),
]

KR_SUBJECT_KW = TARGET_NAMES + [
    "엔비디아", "젠슨 황", "마이크론", "브로드컴", "마벨", "TSMC",
    "하원", "상원", "상무부", "FOMC", "파월", "케빈 워시",
    "한국은행", "금통위", "국채금리", "증안펀드", "증시안정펀드", "HBM", "HBM4",
]
KR_URGENT_ACTION_KW = [
    "속보", "단독", "청문회", "성명", "수출통제", "제재", "소환", "지분",
    "관세", "자사주", "소각", "단일판매", "공급계약", "잠정실적",
    "어닝", "서프라이즈", "쇼크", "고정거래가격", "사이드카", "기준금리",
]
KR_NORMAL_ACTION_KW = [
    "증안펀드", "증시안정펀드", "공매도", "수주", "인수", "합병",
    "가이던스", "목표주가 상향", "목표주가 하향", "전환사채", "유상증자",
]

NOISE_KW = [
    "[시황]", "[마감]", "[출발]", "[특징주]", "[포토]", "[인사]", "[부고]",
    "[날씨]", "[부음]", "[동정]", "[이슈]", "[기획]", "[해설]", "[분석]",
    "[칼럼]", "[사설]", "[기자수첩]", "[데스크]", "[운세]", "뉴스픽",
    "코스피 출발", "코스피 마감", "코스닥 출발", "코스닥 마감",
    "장중 시황", "마감 시황", "출발 시황",
]

US_PRIMARY_RSS_FEEDS = [
    (
        "US의회·정부원문",
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(
            "(site:house.gov OR site:senate.gov OR site:bis.gov OR site:commerce.gov OR site:whitehouse.gov) "
            '(Nvidia OR "Jensen Huang" OR semiconductor OR HBM OR "export control") when:2h'
        )
        + "&hl=en-US&gl=US&ceid=US:en",
    ),
    (
        "US1군외신속보",
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(
            "(site:reuters.com OR site:bloomberg.com OR site:cnbc.com OR site:wsj.com OR site:ft.com OR site:semafor.com) "
            '(Nvidia OR "Jensen Huang" OR Micron OR Broadcom OR Marvell) '
            '(stake OR Trump OR "House Foreign Affairs" OR "Senate Banking" OR subpoena '
            'OR smuggling OR Megaspeed OR "export control" OR guidance OR tariff) when:2h'
        )
        + "&hl=en-US&gl=US&ceid=US:en",
    ),
]

FED_RSS_FEEDS = [
    ("Fed 연설·증언", "https://www.federalreserve.gov/feeds/speeches_and_testimony.xml"),
    ("Fed 통화정책", "https://www.federalreserve.gov/feeds/press_monetary.xml"),
]

US_TICKERS = ["NVDA", "MU", "AVGO", "MRVL", "AMD", "TSM", "AMAT", "LRCX", "ASML"]
US_URGENT_KW = [
    "stake", "trump", "white house", "foreign affairs", "senate banking", "house committee",
    "subpoena", "smuggling", "megaspeed", "export control", "export ban",
    "sanction", "bis", "tariff", "guidance", "beats", "misses",
    "buyback", "acquisition", "merger", "8-k", "hbm4", "warsh", "fomc",
]
US_NOISE_KW = [
    "why nvidia", "why micron", "why broadcom", "better ai stock", "3 stocks",
    "2 ai stocks", "motley fool", "zacks", "should you buy", "where will nvidia",
    "millionaire-maker", "prediction:", "here's why", "opinion:", "commentary:",
]

STOPWORDS = {
    "속보", "단독", "종합", "반도체", "코스피", "코스닥", "삼성전자", "sk하이닉스",
    "엔비디아", "주가", "장중", "오늘", "상승", "하락", "강세", "약세", "시장",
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


def is_duplicate_recent(headline, logs, now_kst, hours=6.0):
    tokens_new = tokenize_headline(headline)
    if len(tokens_new) < 3:
        return False
    cutoff = now_kst - timedelta(hours=hours)
    for entry in reversed(logs[-100:]):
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
        if overlap >= 0.50:
            return True
    return False


def parse_item_age_ok(item, now_kst, max_hours=MAX_RSS_AGE_HOURS):
    pub_text = (item.findtext("pubDate") or item.findtext("{http://purl.org/dc/elements/1.1/}date") or "").strip()
    if not pub_text:
        return True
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
            return True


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
        "당신은 한국 반도체(삼성전자·SK하이닉스) 스윙 트레이더의 속보 필터다. "
        "이미 알려진 이슈 재탕, 단순 시황, 의견 칼럼, 일반 정책 원론 발언이면 pass=false로 차단하라. "
        "주가를 즉각 움직일 신규 1차 팩트(공식 성명, 청문회 돌발 발언, 수출통제, 지분, 실적, 대형수주, 자사주, 금리 급변)일 때만 "
        "pass=true로 통과시키고 성격(확정호재/루머호재-추격주의/공식악재-리스크관리/중립팩트)과 한국어 1줄 요약을 JSON으로 반환하라.\n"
        f"출처: {source}\n제목: {headline}\n"
        '응답 형식: {"pass": true, "type": "공식악재-리스크관리", "ko_summary": "..."}'
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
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
    except Exception:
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
        report_nm = item.get("report_nm", "")
        if any(b in report_nm for b in DART_BLOCK_KW):
            mark_seen(uid, seen_list, seen_set)
            continue
        if any(k in report_nm for k in DART_TIER1_KW):
            corp = TARGET_STOCKS[stock_code]
            link = f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rcept_no}"
            push_ntfy(
                title=f"[DART 공시] {corp}",
                body=f"{report_nm}\n접수번호: {rcept_no}\n{link}",
                link=link,
                priority="5",
                tags="rotating_light",
                logs=logs,
            )
        mark_seen(uid, seen_list, seen_set)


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
        is_market_buyback = any(mk in title for mk in KIND_MARKET_KW)
        is_target_stock = any(name in title for name in TARGET_NAMES) and any(
            sk in title for sk in KIND_STOCK_KW
        )
        if is_market_buyback or is_target_stock:
            push_ntfy(
                title="[KIND 핵심공시]",
                body=f"{title}\n{link}",
                link=link,
                priority="5",
                tags="rotating_light",
                logs=logs,
            )
        mark_seen(uid, seen_list, seen_set)


def check_sec_edgar(seen_list, seen_set, logs, now_kst):
    min_date = (now_kst.astimezone(UTC) - timedelta(days=1)).strftime("%Y-%m-%d")
    headers = {
        "User-Agent": "KSemiRadar/2.1 (alert@ksemiradar.org)",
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
            doc_url = (
                f"https://www.sec.gov/ix?doc=/Archives/edgar/data/"
                f"{int(cik)}/{acc_no.replace('-', '')}/{docs[i]}"
            )
            item_codes = ",".join(items_arr[i]) if i < len(items_arr) and isinstance(items_arr[i], list) else ""
            headline = f"{ticker} SEC 8-K 긴급공시 제출 (Items: {item_codes or '확인필수'})"
            push_ntfy(
                title=f"[SEC 8-K 직통] {ticker}",
                body=f"{headline}\n공시일: {dates[i]}\n{doc_url}",
                link=doc_url,
                priority="5",
                tags="rotating_light",
                logs=logs,
            )
            mark_seen(uid, seen_list, seen_set)


def process_kr_items(items, default_press, is_google, seen_list, seen_set, logs, now_kst):
    for item in items:
        raw_title = (item.findtext("title") or "").strip()
        if not raw_title:
            continue
        press_label = default_press
        if is_google:
            trusted, src_name = is_trusted_google_item(item, KR_TRUSTED_DOMAINS)
            if not trusted:
                continue
            press_label = src_name or default_press
            title = raw_title.rsplit(" - ", 1)[0].strip() if " - " in raw_title else raw_title
        else:
            title = raw_title

        link = (item.findtext("link") or "").strip()
        uid = f"KR:{title}"
        if uid in seen_set:
            continue
        mark_seen(uid, seen_list, seen_set)

        if not parse_item_age_ok(item, now_kst):
            continue
        if any(n in title for n in NOISE_KW):
            continue

        has_subj = any(s in title for s in KR_SUBJECT_KW)
        is_urgent = press_label == "한국은행" or (
            has_subj and any(ak in title for ak in KR_URGENT_ACTION_KW)
        )
        is_normal = has_subj and any(nk in title for nk in KR_NORMAL_ACTION_KW)
        if not (is_urgent or is_normal):
            continue
        if is_duplicate_recent(title, logs, now_kst):
            continue

        prio = "5" if is_urgent else "3"
        ai_note = ""
        if is_urgent:
            ok, ai_note = ai_triage_headline(press_label, title)
            if not ok:
                continue
        msg_body = f"{title}\n{ai_note}\n{link}".strip() if ai_note else f"{title}\n{link}"
        push_ntfy(
            title=f"[{press_label}] 주요속보",
            body=msg_body,
            link=link,
            priority=prio,
            tags="rotating_light" if prio == "5" else "newspaper",
            logs=logs,
        )


def check_kr_all(seen_list, seen_set, logs, now_kst):
    for press_name, feed_url in KR_DIRECT_FEEDS:
        try:
            root = fetch_xml(feed_url)
            process_kr_items(root.findall(".//item")[:30], press_name, False, seen_list, seen_set, logs, now_kst)
        except Exception:
            continue

    for press_name, feed_url in KR_MAJOR_GOOGLE_FEEDS:
        try:
            root = fetch_xml(feed_url)
            process_kr_items(root.findall(".//item")[:25], press_name, True, seen_list, seen_set, logs, now_kst)
        except Exception:
            continue


def check_us_primary_rss(seen_list, seen_set, logs, now_kst):
    for source_name, feed_url in US_PRIMARY_RSS_FEEDS:
        try:
            root = fetch_xml(feed_url)
        except Exception:
            continue

        for item in root.findall(".//item")[:25]:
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

            if not parse_item_age_ok(item, now_kst, max_hours=2.0):
                continue
            low_t = title.lower()
            if any(nk in low_t for nk in US_NOISE_KW):
                continue
            if not any(uk in low_t for uk in US_URGENT_KW):
                continue
            if is_duplicate_recent(title, logs, now_kst):
                continue

            label = src_name or source_name
            ok, ai_note = ai_triage_headline(label, title)
            if not ok:
                continue
            msg_body = f"{title}\n{ai_note}\n{link}".strip() if ai_note else f"{title}\n{link}"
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

        for item in root.findall(".//item")[:20]:
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            desc = (item.findtext("description") or "").strip()
            uid = f"FED:{link or title}"
            if uid in seen_set:
                continue
            mark_seen(uid, seen_list, seen_set)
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


def check_finnhub(seen_list, seen_set, logs, now_kst):
    api_key = os.environ.get("FINNHUB_API_KEY", "").strip()
    if not api_key:
        return
    now_utc = now_kst.astimezone(UTC)
    date_from = (now_utc - timedelta(days=1)).strftime("%Y-%m-%d")
    date_to = now_utc.strftime("%Y-%m-%d")
    cutoff_ts = (now_utc - timedelta(hours=2)).timestamp()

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

        for art in articles[:20]:
            art_id = f"US:{art.get('id')}"
            if art_id in seen_set:
                continue
            mark_seen(art_id, seen_list, seen_set)

            art_ts = art.get("datetime", 0)
            if art_ts and art_ts < cutoff_ts:
                continue
            src_name = (art.get("source") or "").strip()
            if src_name.lower() in ("yahoo", "seekingalpha", "motley fool", "zacks", "benzinga", "guru focus"):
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

            prio = "5" if ticker in ("NVDA", "MU", "AVGO", "MRVL") else "3"
            ai_note = ""
            if prio == "5":
                ok, ai_note = ai_triage_headline(f"{src_name} {ticker}", headline)
                if not ok:
                    continue
            msg_body = f"{headline}\n{ai_note}\n{link}".strip() if ai_note else f"{headline}\n{link}"
            push_ntfy(
                title=f"[US속보] {ticker} ({src_name})",
                body=msg_body,
                link=link,
                priority=prio,
                tags="rotating_light" if prio == "5" else "chart_with_upwards_trend",
                logs=logs,
            )


def fetch_yahoo_quote(symbol):
    enc_sym = urllib.parse.quote(symbol)
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{enc_sym}?interval=5m&range=1d&includePrePost=true"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    res = data["chart"]["result"][0]
    meta = res.get("meta", {})
    prev_close = meta.get("chartPreviousClose") or meta.get("previousClose")
    closes = [
        c for c in res.get("indicators", {}).get("quote", [{}])[0].get("close", [])
        if c is not None
    ]
    last_price = closes[-1] if closes else meta.get("regularMarketPrice")
    if not prev_close or not last_price:
        return None, None
    return float(last_price), float(prev_close)


def check_market_shock(seen_list, seen_set, logs, now_kst):
    day_key = now_kst.strftime("%Y%m%d")
    watch_targets = [
        ("NQ=F", "나스닥100선물", 1.0, 1.0),
        ("NVDA", "엔비디아(프리·본장·애프터)", 3.0, 2.0),
        ("MU", "마이크론(프리·본장·애프터)", 3.0, 2.0),
        ("AVGO", "브로드컴(프리·본장·애프터)", 3.0, 2.0),
        ("MRVL", "마벨(프리·본장·애프터)", 3.5, 2.0),
        ("KRW=X", "원/달러환율", 0.8, 0.5),
    ]
    for sym, label, base_th, step in watch_targets:
        try:
            last_p, prev_p = fetch_yahoo_quote(sym)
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
            headline = f"{label} ({sym}) {pct:+.2f}% 급변 (현재 {last_p:,.2f} / 기준 {prev_p:,.2f})"
            push_ntfy(
                title=f"[시세급변 경보] {sym}",
                body=f"{headline}\n원문 뉴스·수급 즉시 점검 요망",
                link=f"https://finance.yahoo.com/quote/{urllib.parse.quote(sym)}",
                priority="5",
                tags="warning",
                logs=logs,
            )
        except Exception:
            continue

    try:
        tnx_last, tnx_prev = fetch_yahoo_quote("^TNX")
        if tnx_last is not None:
            y_now = tnx_last / 10.0 if tnx_last > 15.0 else tnx_last
            y_prev = tnx_prev / 10.0 if tnx_prev > 15.0 else tnx_prev
            bp_diff = (y_now - y_prev) * 100.0
            if y_now >= 5.05 or abs(bp_diff) >= 7.0:
                tag_bucket = "505PLUS" if y_now >= 5.05 else f"BP{int(abs(bp_diff) // 5)}"
                uid = f"SHOCK:{day_key}:US10Y:{tag_bucket}"
                if uid not in seen_set:
                    mark_seen(uid, seen_list, seen_set)
                    headline = f"미 10년물 국채금리 {y_now:.2f}% ({bp_diff:+.1f}bp) 경계선 도달"
                    push_ntfy(
                        title="[금리경보] US 10Y",
                        body=f"{headline}\n성장주·레버리지 상단 압박 주의",
                        link="https://finance.yahoo.com/quote/%5ETNX",
                        priority="5",
                        tags="warning",
                        logs=logs,
                    )
    except Exception:
        pass


if __name__ == "__main__":
    is_test = os.environ.get("TEST_PING", "") == "true"
    if is_test:
        push_ntfy(
            title="[K-Semi Radar v2.1] 메이저 직통 가동",
            body="연합·매경·한경·조선·동아 직통 RSS + 잡매체 도메인 차단 완료!",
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
    check_kr_all(seen_list, seen_set, logs_list, now_kst)
    check_fed_warsh(seen_list, seen_set, logs_list)
    check_finnhub(seen_list, seen_set, logs_list, now_kst)

    save_seen(seen_list)
    save_log(logs_list)
