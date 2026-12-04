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
MAX_RSS_AGE_HOURS = 2.5
MAX_NEWS_PUSH_PER_RUN = 3

GEMINI_MODELS = (
    "gemini-3.5-flash-lite",
    "gemini-2.5-flash-lite",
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
}

KR_TRUSTED_DOMAINS = (
    "yna.co.kr", "yonhapnews.co.kr",
    "chosun.com", "joongang.co.kr", "donga.com",
    "mk.co.kr", "hankyung.com",
    "biz.sbs.co.kr", "sbs.co.kr", "bok.or.kr",
)

US_TRUSTED_DOMAINS = (
    "reuters.com", "bloomberg.com", "cnbc.com", "wsj.com",
    "ft.com", "apnews.com", "barrons.com", "semafor.com",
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
KIND_STOCK_KW = [
    "공매도 과열", "시장경보", "투자경고", "조회공시", "풍문",
    "단일판매", "공급계약", "자기주식", "주식소각", "잠정실적", "신규시설",
]

KR_DIRECT_FEEDS = [
    ("한국은행", "https://www.bok.or.kr/portal/bbs/P0000559/news.rss?menuNo=200690"),
    ("연합마켓", "https://www.yna.co.kr/rss/market.xml"),
    ("연합산업", "https://www.yna.co.kr/rss/industry.xml"),
    ("연합경제", "https://www.yna.co.kr/rss/economy.xml"),
    ("연합국제", "https://www.yna.co.kr/rss/international.xml"),
    ("매경속보", "https://www.mk.co.kr/rss/40300001/"),
    ("매경증권", "https://www.mk.co.kr/rss/50200011/"),
    ("매경경제", "https://www.mk.co.kr/rss/30100041/"),
    ("한경증권", "https://www.hankyung.com/feed/finance"),
    ("한경경제", "https://www.hankyung.com/feed/economy"),
    ("한경IT", "https://www.hankyung.com/feed/it"),
    ("조선비즈", "https://biz.chosun.com/arc/outboundfeeds/rss/?outputType=xml"),
    ("동아경제", "https://rss.donga.com/economy.xml"),
]

KR_DOMAIN_GOOGLE_FEEDS = [
    (
        "SBS비즈·중앙",
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(
            "(site:biz.sbs.co.kr OR site:joongang.co.kr OR site:sbs.co.kr) "
            "(삼성전자 OR SK하이닉스 OR 반도체 OR 엔비디아 OR 마이크론 OR 환율) when:2h"
        )
        + "&hl=ko&gl=KR&ceid=KR:ko",
    ),
    (
        "조중동·연합",
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(
            "(site:chosun.com OR site:donga.com OR site:yna.co.kr) "
            "(삼성전자 OR SK하이닉스 OR 엔비디아 OR 마이크론 OR HBM OR 관세) when:2h"
        )
        + "&hl=ko&gl=KR&ceid=KR:ko",
    ),
    (
        "매경·한경",
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(
            "(site:mk.co.kr OR site:hankyung.com) "
            "(삼성전자 OR SK하이닉스 OR 마이크론 OR 엔비디아 OR HBM OR 목표주가) when:2h"
        )
        + "&hl=ko&gl=KR&ceid=KR:ko",
    ),
]

US_PRIMARY_RSS_FEEDS = [
    (
        "US반도체·IB",
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(
            "(site:reuters.com OR site:bloomberg.com OR site:cnbc.com OR site:wsj.com) "
            "(Nvidia OR Micron OR Broadcom OR HBM OR DRAM) when:2h"
        )
        + "&hl=en-US&gl=US&ceid=US:en",
    ),
    (
        "US정책·매크로",
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(
            "(site:reuters.com OR site:bloomberg.com OR site:cnbc.com OR site:apnews.com) "
            '(Nvidia OR semiconductor OR tariff OR payrolls OR FOMC) when:2h'
        )
        + "&hl=en-US&gl=US&ceid=US:en",
    ),
]

FED_RSS_FEEDS = [
    ("Fed 통화정책", "https://www.federalreserve.gov/feeds/press_monetary.xml"),
]

KR_SUBJECT_KW = TARGET_NAMES + [
    "반도체", "메모리", "D램", "낸드", "HBM", "파운드리", "소부장",
    "엔비디아", "젠슨 황", "마이크론", "브로드컴", "마벨", "AMD", "TSMC", "ASML",
    "골드만삭스", "모건스탠리", "JP모건", "씨티", "필라델피아",
    "FOMC", "연준", "파월", "한국은행", "금통위", "기준금리",
    "관세", "수출통제", "수출", "비농업", "고용", "환율", "국채금리",
]

NOISE_KW = [
    "[포토]", "[인사]", "[부고]", "[날씨]", "[부음]", "[동정]",
    "[칼럼]", "[사설]", "[기자수첩]", "[데스크]", "[운세]", "[영상]",
    "뉴스픽", "매일경제TV", "한경TV", "서울경제TV", "트럼프 NOW",
    "스톡옵션", "주식매수선택권", "우리사주", "코스닥 출발", "코스닥 마감",
]

US_NOISE_KW = [
    "why nvidia", "why micron", "why broadcom", "better ai stock", "stocks to buy",
    "motley fool", "zacks", "should you buy", "where will nvidia", "what to watch",
    "opinion:", "podcast", "export-import bank",
]

STOPWORDS = {
    "속보", "단독", "종합", "반도체", "코스피", "코스닥", "삼성전자", "sk하이닉스",
    "엔비디아", "마이크론", "젠슨", "청문회", "상원", "주가", "장중", "오늘", "시장",
    "stock", "shares", "nvidia", "micron", "jensen", "huang", "senate", "hearing", "market", "news",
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
    trimmed = seen_list[-5000:]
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


def clean_html_text(raw):
    if not raw:
        return ""
    no_tags = re.sub(r"<[^>]+>", " ", raw)
    unescaped = html.unescape(no_tags)
    return re.sub(r"\s+", " ", unescaped).strip()[:350]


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
        old_hl = entry.get("headline", "")
        tokens_old = tokenize_headline(old_hl)
        if len(tokens_old) < 3:
            continue
        overlap = len(tokens_new & tokens_old) / float(min(len(tokens_new), len(tokens_old)))
        if overlap >= 0.45:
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
        return True

    upper_p = pub_text.upper()
    fallback_tz = UTC if ("GMT" in upper_p or "UTC" in upper_p or upper_p.endswith("Z")) else default_tz

    dt = None
    try:
        clean_p = re.sub(r"\bKST\b", "+0900", pub_text, flags=re.I)
        dt = parsedate_to_datetime(clean_p)
    except Exception:
        try:
            iso_p = pub_text.replace("Z", "+00:00")
            dt = datetime.fromisoformat(iso_p)
        except Exception:
            m = re.search(r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})\s+(\d{1,2}):(\d{2})", pub_text)
            if m:
                y, mo, d, hh, mm = map(int, m.groups())
                dt = datetime(y, mo, d, hh, mm, tzinfo=fallback_tz)

    if dt is None:
        return True
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=fallback_tz)
    age_hours = (now_kst - dt.astimezone(KST)).total_seconds() / 3600.0
    return -0.5 <= age_hours <= max_hours


def is_trusted_google_item(item, allowed_domains):
    src_el = item.find("source")
    if src_el is None:
        return False, ""
    src_url = (src_el.get("url") or "").lower()
    src_name = (src_el.text or "").strip()
    if any(dom in src_url for dom in allowed_domains):
        return True, src_name
    return False, src_name


def fetch_text(url, timeout=12):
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


def ai_strict_gate(source, headline, snippet="", recent_headlines=None):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return "ERROR", "", "", "GEMINI_API_KEY 비어 있음"

    time.sleep(0.4)
    recent_str = "\n".join(f"- {h}" for h in (recent_headlines or [])[-12:]) or "없음"
    prompt = (
        "당신은 한국 반도체(삼성전자·SK하이닉스·소부장) 및 거시경제 속보 에디터다.\n"
        "아래 기사가 반도체 투자자가 알아야 할 유의미한 정보인지 판별하라.\n\n"
        "[차단 -> pass: false]\n"
        "1. 최근 발송 제목과 사실상 같은 사안의 중복 재탕(특히 이미 여러 번 보낸 청문회 단순 질타 반복)\n"
        "2. 영양가 없는 단순 나열형 장출발 시황, 가십, 칼럼, 방송 예고, 임원 소액 스톡옵션\n\n"
        "[통과 -> pass: true]\n"
        "1. [업황기업] 삼전·닉스·마이크론·엔비디아·브로드컴·TSMC의 HBM/D램 가격·수급·수율·양산·수주·투자·자사주·실적 핵심 소식\n"
        "2. [월가IB] 골드만삭스·모건스탠리 등 국내외 주요 증권사/IB의 투자의견·목표주가·업황 전망 리포트 핵심\n"
        "3. [수급시장] 외국인·기관의 유의미한 반도체 집중 매수/매도 전환 또는 신고가·주요 가격대 돌파 핵심 배경\n"
        "4. [매크로통상] 수출입·고용·물가·연준/한은 금리·환율·관세·수출통제 확정 팩트\n\n"
        f"[최근 발송 제목]\n{recent_str}\n\n"
        f"[심사 대상]\n출처: {source}\n제목: {headline}\n요약문: {snippet}\n\n"
        'JSON 응답 형식(ko_summary는 핵심 팩트 한국어 1~2문장 90자 이내):\n'
        '{"pass": true, "tag": "업황기업|월가IB|수급시장|매크로통상", "impact": "호재|악재|중립팩트", "ko_summary": "..."}'
    )
    payload_bytes = json.dumps(
        {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.0},
        }
    ).encode("utf-8")

    last_err = ""
    for model_name in GEMINI_MODELS:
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
            txt = res["candidates"][0]["content"]["parts"][0]["text"]
            parsed = json.loads(txt)
            if not parsed.get("pass", False):
                return "BLOCK", "", "", model_name
            tag = parsed.get("tag", "핵심속보").strip()
            impact = parsed.get("impact", "팩트").strip()
            ko_sum = parsed.get("ko_summary", "").strip()
            if not ko_sum:
                return "BLOCK", "", "", model_name
            return "PASS", f"[{tag}·{impact}]", ko_sum, model_name
        except urllib.error.HTTPError as e:
            err_detail = e.read().decode("utf-8", errors="replace")
            last_err = f"{model_name} HTTP {e.code}: {err_detail[:80]}"
        except Exception as e:
            last_err = f"{model_name} 오류: {str(e)[:80]}"

    return "ERROR", "", "", last_err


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
            link = f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rcept_no}"
            push_ntfy(
                title=f"[DART 1급공시] {corp}",
                body=f"{report_nm} (터치 시 공시 원문)",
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
        "User-Agent": "KSemiRadar/5.1 (alert@ksemiradar.org)",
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


def check_kr_all_majors(seen_list, seen_set, logs, now_kst, stats):
    for group_name, feed_url in KR_DOMAIN_GOOGLE_FEEDS:
        if stats["pushed"] >= MAX_NEWS_PUSH_PER_RUN or stats["ai_calls"] >= 10:
            return
        try:
            root = fetch_xml(feed_url)
        except Exception:
            continue

        for item in root.findall(".//item")[:20]:
            if stats["pushed"] >= MAX_NEWS_PUSH_PER_RUN or stats["ai_calls"] >= 10:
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
            evaluate_kr_item(src_name or group_name, title, desc, link, seen_list, seen_set, logs, now_kst, stats)

    for press_name, feed_url in KR_DIRECT_FEEDS:
        if stats["pushed"] >= MAX_NEWS_PUSH_PER_RUN or stats["ai_calls"] >= 10:
            return
        try:
            root = fetch_xml(feed_url)
        except Exception:
            continue

        for item in root.findall(".//item")[:20]:
            if stats["pushed"] >= MAX_NEWS_PUSH_PER_RUN or stats["ai_calls"] >= 10:
                return
            if not parse_item_age_ok(item, now_kst, max_hours=MAX_RSS_AGE_HOURS, default_tz=KST):
                continue
            title = (item.findtext("title") or "").strip()
            desc = clean_html_text(item.findtext("description") or "")
            link = (item.findtext("link") or "").strip()
            if not title:
                continue
            evaluate_kr_item(press_name, title, desc, link, seen_list, seen_set, logs, now_kst, stats)


def evaluate_kr_item(press_label, title, desc, link, seen_list, seen_set, logs, now_kst, stats):
    uid = f"KR51:{title}"
    if uid in seen_set:
        return
    stats["scanned"] += 1

    if any(n in title for n in NOISE_KW):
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
    stats["ai_calls"] += 1
    recent_hls = [x.get("headline", "") for x in logs[-15:]]
    status, badge, ko_sum, detail = ai_strict_gate(press_label, title, desc, recent_hls)
    if status == "PASS":
        push_ntfy(
            title=f"{badge} {press_label}",
            body=f"{title}\n핵심: {ko_sum}",
            link=link,
            priority="5",
            tags="newspaper",
            logs=logs,
        )
        stats["pushed"] += 1
    elif status == "ERROR":
        stats["last_err"] = detail
        if any(k in title for k in ("[속보]", "[단독]", "목표주가", "투자의견", "공급계약", "잠정실적")):
            push_ntfy(
                title=f"[{press_label}] 주요속보",
                body=title,
                link=link,
                priority="5",
                tags="newspaper",
                logs=logs,
            )
            stats["pushed"] += 1


def check_us_primary_rss(seen_list, seen_set, logs, now_kst, stats):
    for source_name, feed_url in US_PRIMARY_RSS_FEEDS:
        if stats["pushed"] >= MAX_NEWS_PUSH_PER_RUN or stats["ai_calls"] >= 12:
            return
        try:
            root = fetch_xml(feed_url)
        except Exception:
            continue

        for item in root.findall(".//item")[:15]:
            if stats["pushed"] >= MAX_NEWS_PUSH_PER_RUN or stats["ai_calls"] >= 12:
                return
            trusted, src_name = is_trusted_google_item(item, US_TRUSTED_DOMAINS)
            if not trusted:
                continue
            if not parse_item_age_ok(item, now_kst, max_hours=MAX_RSS_AGE_HOURS, default_tz=UTC):
                continue
            raw_title = (item.findtext("title") or "").strip()
            title = raw_title.rsplit(" - ", 1)[0].strip() if " - " in raw_title else raw_title
            desc = clean_html_text(item.findtext("description") or "")
            link = (item.findtext("link") or "").strip()
            uid = f"US51:{title}"
            if uid in seen_set:
                continue
            stats["scanned"] += 1

            low_t = f"{title} {desc}".lower()
            if any(nk in low_t for nk in US_NOISE_KW) or is_duplicate_recent(title, logs, now_kst):
                mark_seen(uid, seen_list, seen_set)
                continue

            mark_seen(uid, seen_list, seen_set)
            stats["ai_calls"] += 1
            label = src_name or source_name
            recent_hls = [x.get("headline", "") for x in logs[-15:]]
            status, badge, ko_sum, detail = ai_strict_gate(label, title, desc, recent_hls)
            if status == "PASS":
                push_ntfy(
                    title=f"{badge} {label}",
                    body=f"{ko_sum}\n원제: {title}",
                    link=link,
                    priority="5",
                    tags="rotating_light",
                    logs=logs,
                )
                stats["pushed"] += 1
            elif status == "ERROR":
                stats["last_err"] = detail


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
    now_kst = datetime.now(KST)
    seen_list, seen_set = load_seen()
    logs_list = load_log()
    stats = {"scanned": 0, "ai_calls": 0, "pushed": 0, "last_err": ""}

    check_market_shock(seen_list, seen_set, logs_list, now_kst)
    check_sec_edgar(seen_list, seen_set, logs_list, now_kst)
    check_dart(seen_list, seen_set, logs_list, now_kst)
    check_kind(seen_list, seen_set, logs_list)
    check_kr_all_majors(seen_list, seen_set, logs_list, now_kst, stats)
    check_us_primary_rss(seen_list, seen_set, logs_list, now_kst, stats)
    check_fed_monetary(seen_list, seen_set, logs_list)

    save_seen(seen_list)
    save_log(logs_list)

    if is_test:
        err_note = f"\n참고: {stats['last_err']}" if stats["last_err"] else ""
        push_ntfy(
            title="[K-Semi Radar v5.1] 실전 스캔 리포트",
            body=f"신규 확인 {stats['scanned']}건 → AI 심사 {stats['ai_calls']}건 → 알짜 발송 {stats['pushed']}건 완료{err_note}",
            link="https://ntfy.sh",
            priority="5",
            tags="white_check_mark",
            record=False,
        )
