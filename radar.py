import html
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

US_TRUSTED_DOMAINS = (
    "senate.gov", "house.gov", "bis.gov", "commerce.gov",
    "whitehouse.gov", "sec.gov", "federalreserve.gov",
    "reuters.com", "bloomberg.com", "cnbc.com", "wsj.com",
    "ft.com", "apnews.com", "semafor.com", "politico.com",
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

SENATE_BANKING_URLS = [
    "https://www.banking.senate.gov/hearings",
    "https://www.banking.senate.gov/newsroom/majority-press-releases",
    "https://www.banking.senate.gov/newsroom/minority-press-releases",
]

KR_DIRECT_FEEDS = [
    ("한국은행", "https://www.bok.or.kr/portal/bbs/P0000559/news.rss?menuNo=200690"),
    ("연합마켓", "https://www.yna.co.kr/rss/market.xml"),
    ("연합경제", "https://www.yna.co.kr/rss/economy.xml"),
    ("연합국제", "https://www.yna.co.kr/rss/international.xml"),
    ("매경속보", "https://www.mk.co.kr/rss/40300001/"),
    ("매경증권", "https://www.mk.co.kr/rss/50200011/"),
    ("한경증권", "https://www.hankyung.com/feed/finance"),
    ("한경국제", "https://www.hankyung.com/feed/international"),
    ("조선비즈", "https://biz.chosun.com/arc/outboundfeeds/rss/?outputType=xml"),
    ("동아경제", "https://rss.donga.com/economy.xml"),
]

KR_SUBJECT_KW = TARGET_NAMES + [
    "엔비디아", "젠슨 황", "러트닉", "워런", "마이크론", "브로드컴", "마벨", "TSMC",
    "미 상원", "미 하원", "상무부", "법무부", "국방수권법", "NDAA", "FOMC", "파월",
    "한국은행", "금통위", "고정거래가격", "HBM4",
]

KR_CANDIDATE_KW = [
    "[속보]", "[단독]", "[긴급]", "청문회", "증언", "답변", "추궁", "질타", "반박",
    "사과", "서면", "소환장", "수출통제", "제재", "밀수", "우회", "위치추적",
    "국방수권법", "NDAA", "지분", "관세", "공급계약", "단일판매", "자사주",
    "주식소각", "잠정실적", "가이던스", "서프라이즈", "쇼크", "기준금리", "고정거래가격",
]

KR_FALLBACK_STRICT_KW = [
    "[속보]", "[단독]", "[긴급]", "공급계약", "단일판매", "주식소각", "자기주식 취득",
    "잠정실적", "소환장", "수출통제 발표", "관세 부과", "증언", "추궁", "답변",
]

NOISE_KW = [
    "[시황]", "[마감]", "[출발]", "[특징주]", "[포토]", "[인사]", "[부고]",
    "[날씨]", "[부음]", "[동정]", "[이슈]", "[기획]", "[해설]", "[칼럼]",
    "[사설]", "[기자수첩]", "[데스크]", "[운세]", "[영상]", "뉴스픽",
    "매일경제TV", "한경TV", "서울경제TV", "트럼프 NOW", "스톡옵션",
    "주식매수선택권", "우리사주", "쏠린 눈", "앞두고", "선다", "바닥 지났나",
    "언제?", "고심", "관심 집중", "전망은", "코스피 출발", "코스피 마감",
    "코스닥 출발", "코스닥 마감", "장중 시황", "마감 시황",
]

US_PRIMARY_RSS_FEEDS = [
    (
        "청문회실시간문답",
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(
            "(site:reuters.com OR site:bloomberg.com OR site:cnbc.com OR site:apnews.com OR site:wsj.com OR site:ft.com OR site:semafor.com OR site:politico.com) "
            '("Jensen Huang" OR Nvidia OR Lutnick) '
            '(Senate OR hearing OR testifies OR testimony OR Warren OR Scott OR Kennedy OR smuggling OR Megaspeed OR NDAA OR "export control") when:1h'
        )
        + "&hl=en-US&gl=US&ceid=US:en",
    ),
    (
        "US정부·의회원문",
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(
            "(site:senate.gov OR site:house.gov OR site:bis.gov OR site:commerce.gov OR site:whitehouse.gov) "
            '(Nvidia OR "Jensen Huang" OR HBM OR "export control" OR NDAA) when:2h'
        )
        + "&hl=en-US&gl=US&ceid=US:en",
    ),
    (
        "US반도체1급촉매",
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(
            "(site:reuters.com OR site:bloomberg.com OR site:cnbc.com OR site:wsj.com) "
            "(Nvidia OR Micron OR Broadcom OR Marvell) "
            '(subpoena OR sanction OR "entity list" OR tariff OR stake OR guidance OR buyback OR "8-K") when:1h'
        )
        + "&hl=en-US&gl=US&ceid=US:en",
    ),
]

FED_RSS_FEEDS = [
    ("Fed 통화정책", "https://www.federalreserve.gov/feeds/press_monetary.xml"),
]

US_CANDIDATE_KW = [
    "testif", "hearing", "senate", "warren", "lutnick", "scott", "kennedy",
    "megaspeed", "smuggl", "ndaa", "overwatch", "subpoena", "export control",
    "export ban", "sanction", "entity list", "tariff", "stake", "guidance",
    "beats", "misses", "buyback", "8-k", "fomc",
]
US_FALLBACK_STRICT_KW = [
    "testifies", "testified", "tells senators", "senate hearing", "warren",
    "lutnick", "subpoena", "export control", "sanction", "entity list",
    "guidance", "beats", "misses", "buyback", "ndaa",
]
US_NOISE_KW = [
    "why nvidia", "why micron", "why broadcom", "better ai stock", "stocks to buy",
    "motley fool", "zacks", "should you buy", "where will nvidia", "what to watch",
    "ahead of", "awaits", "preview", "here's what", "what i'm doing",
    "opinion:", "podcast", "export-import bank",
]

STOPWORDS = {
    "속보", "단독", "종합", "반도체", "코스피", "코스닥", "삼성전자", "sk하이닉스",
    "엔비디아", "젠슨", "청문회", "상원", "주가", "장중", "오늘", "시장",
    "stock", "shares", "nvidia", "jensen", "huang", "senate", "hearing", "market", "news",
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
    trimmed = seen_list[-4500:]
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
        if overlap >= 0.50:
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

    recent_str = "\n".join(f"- {h}" for h in (recent_headlines or [])[-8:]) or "없음"
    prompt = (
        "당신은 월가 반도체 데스크의 속보 게이트키퍼다.\n"
        "삼성전자·SK하이닉스·엔비디아 매매에 즉각 유의미한 '신규 팩트' 또는 '미 의회 청문회 실시간 문답'인지 판별하라.\n\n"
        "[차단 -> pass: false]\n"
        "- 단순 예고·관망('앞두고', '쏠린 눈', '바닥 지났나', '언제?')\n"
        "- 이미 알려진 사안의 재탕·해설·칼럼·방송 클립·중복 보도\n"
        "- 임원 스톡옵션 행사, 무관한 일반 시황, 수출입은행(Export-Import Bank) 등 무관 상원 안건\n\n"
        "[통과 -> pass: true]\n"
        "- 미 상원/하원 청문회 생중계 실제 발언·질의응답·충돌·신규 폭로·법안(NDAA 등) 합의 속보\n"
        "- 미 정부·상무부·법무부·의회의 수출통제·관세·소환장·지분 관련 공식 조치 및 단독 보도\n"
        "- 엔비디아·마이크론·브로드컴·삼성전자·SK하이닉스 실적·가이던스·공급계약·HBM4·자사주 매입/소각 확정 팩트\n"
        "- 연준(FOMC)·한국은행 통화정책 결정 및 메모리 고정거래가격 발표\n\n"
        f"[최근 발송 제목]\n{recent_str}\n\n"
        f"[심사 대상]\n출처: {source}\n제목: {headline}\n요약문: {snippet}\n\n"
        'JSON 응답 형식(ko_summary는 한국어 핵심 팩트 1~2문장 90자 이내):\n'
        '{"pass": true, "tag": "청문회문답|규제팩트|실적수주|매크로", "impact": "호재|악재|중립팩트", "ko_summary": "..."}'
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
            try:
                msg = json.loads(err_detail).get("error", {}).get("message", err_detail)
            except Exception:
                msg = err_detail
            last_err = f"{model_name} HTTP {e.code}: {msg[:110]}"
        except Exception as e:
            last_err = f"{model_name} 오류: {str(e)[:90]}"

    print(f"[AI_ALL_MODELS_FAILED] {last_err}")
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


def check_senate_banking_direct(seen_list, seen_set, logs):
    kw_re = re.compile(r"(nvidia|jensen huang|export control|chip smuggling|megaspeed)", re.I)
    block_re = re.compile(r"(export-import bank|resignation|reinstatement)", re.I)
    link_re = re.compile(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', re.I | re.S)
    recent_hls = [x.get("headline", "") for x in logs[-15:]]

    for page_url in SENATE_BANKING_URLS:
        try:
            page_html = fetch_text(page_url, timeout=12)
        except Exception:
            continue

        unseen_matches = []
        for href, inner in link_re.findall(page_html):
            title = clean_html_text(inner)
            if len(title) < 15 or block_re.search(title) or not kw_re.search(title):
                continue
            full_url = urllib.parse.urljoin("https://www.banking.senate.gov", href)
            uid = f"SENATE_WEB:{full_url}"
            if uid not in seen_set:
                unseen_matches.append((uid, title, full_url))

        if len(unseen_matches) > 2:
            for uid, _, _ in unseen_matches:
                mark_seen(uid, seen_list, seen_set)
            continue

        for uid, title, full_url in unseen_matches:
            mark_seen(uid, seen_list, seen_set)
            status, badge, ko_sum, _ = ai_strict_gate(
                "미 상원 은행위 공식웹", title, "상원 은행위원회 신규 게시 문건", recent_hls
            )
            if status == "BLOCK":
                continue
            msg = f"{ko_sum}\n원문: {title}" if status == "PASS" else title
            push_ntfy(
                title=f"[미상원 공식원문] {badge}".strip(),
                body=msg,
                link=full_url,
                priority="5",
                tags="rotating_light",
                logs=logs,
            )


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
        "User-Agent": "KSemiRadar/4.1 (alert@ksemiradar.org)",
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


def check_us_primary_rss(seen_list, seen_set, logs, now_kst):
    ai_calls = 0
    for source_name, feed_url in US_PRIMARY_RSS_FEEDS:
        try:
            root = fetch_xml(feed_url)
        except Exception:
            continue

        for item in root.findall(".//item")[:20]:
            if ai_calls >= 8:
                return
            trusted, src_name = is_trusted_google_item(item, US_TRUSTED_DOMAINS)
            if not trusted:
                continue
            raw_title = (item.findtext("title") or "").strip()
            title = raw_title.rsplit(" - ", 1)[0].strip() if " - " in raw_title else raw_title
            desc = clean_html_text(item.findtext("description") or "")
            link = (item.findtext("link") or "").strip()
            uid = f"USRSS:{title}"
            if uid in seen_set:
                continue
            mark_seen(uid, seen_list, seen_set)

            if not parse_item_age_ok(item, now_kst, max_hours=1.5):
                continue
            low_t = f"{title} {desc}".lower()
            if any(nk in low_t for nk in US_NOISE_KW):
                continue
            if not any(ck in low_t for ck in US_CANDIDATE_KW):
                continue
            if is_duplicate_recent(title, logs, now_kst):
                continue

            ai_calls += 1
            label = src_name or source_name
            recent_hls = [x.get("headline", "") for x in logs[-12:]]
            status, badge, ko_sum, _ = ai_strict_gate(label, title, desc, recent_hls)
            if status == "BLOCK":
                continue
            if status == "ERROR":
                if not any(fk in low_t for fk in US_FALLBACK_STRICT_KW):
                    continue
                push_ntfy(
                    title=f"[외신1차속보] {label}",
                    body=title,
                    link=link,
                    priority="5",
                    tags="rotating_light",
                    logs=logs,
                )
                continue

            push_ntfy(
                title=f"{badge} {label}",
                body=f"{ko_sum}\n원제: {title}",
                link=link,
                priority="5",
                tags="rotating_light",
                logs=logs,
            )


def check_kr_direct(seen_list, seen_set, logs, now_kst):
    ai_calls = 0
    for press_name, feed_url in KR_DIRECT_FEEDS:
        try:
            root = fetch_xml(feed_url)
        except Exception:
            continue

        for item in root.findall(".//item")[:25]:
            if ai_calls >= 8:
                return
            title = (item.findtext("title") or "").strip()
            desc = clean_html_text(item.findtext("description") or "")
            link = (item.findtext("link") or "").strip()
            if not title:
                continue
            uid = f"KR:{title}"
            if uid in seen_set:
                continue
            mark_seen(uid, seen_list, seen_set)

            if not parse_item_age_ok(item, now_kst, max_hours=1.0):
                continue
            if any(n in title for n in NOISE_KW):
                continue

            combined = f"{title} {desc}"
            has_subj = any(s in combined for s in KR_SUBJECT_KW)
            if not has_subj and press_name != "한국은행":
                continue
            if press_name != "한국은행" and not any(ck in combined for ck in KR_CANDIDATE_KW):
                continue
            if is_duplicate_recent(title, logs, now_kst):
                continue

            ai_calls += 1
            recent_hls = [x.get("headline", "") for x in logs[-12:]]
            status, badge, ko_sum, _ = ai_strict_gate(press_name, title, desc, recent_hls)
            if status == "BLOCK":
                continue
            if status == "ERROR":
                if press_name != "한국은행" and not any(fk in title for fk in KR_FALLBACK_STRICT_KW):
                    continue
                push_ntfy(
                    title=f"[{press_name}] 핵심속보",
                    body=title,
                    link=link,
                    priority="5",
                    tags="rotating_light",
                    logs=logs,
                )
                continue

            push_ntfy(
                title=f"{badge} {press_name}",
                body=f"{title}\n핵심: {ko_sum}",
                link=link,
                priority="5",
                tags="rotating_light",
                logs=logs,
            )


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
    if is_test:
        st, bdg, ko_s, detail = ai_strict_gate(
            "Reuters",
            "Nvidia CEO Jensen Huang testifies at Senate Banking Committee hearing on export controls",
            "Huang answers sharp questions from Senators Warren and Scott over China AI chip diversion.",
            [],
        )
        if st == "PASS":
            ai_status = f"AI 개통 완료 ({detail})\n테스트 판독: {bdg} {ko_s}"
        else:
            ai_status = f"AI 상태: {detail} (청문회 문답 정밀규칙 백업 자동 가동 중)"
        push_ntfy(
            title="[K-Semi Radar v4.1] 최종 점검 완료",
            body=ai_status,
            link="https://ntfy.sh",
            priority="5",
            tags="white_check_mark",
            record=False,
        )

    now_kst = datetime.now(KST)
    seen_list, seen_set = load_seen()
    logs_list = load_log()

    check_market_shock(seen_list, seen_set, logs_list, now_kst)
    check_sec_edgar(seen_list, seen_set, logs_list, now_kst)
    check_senate_banking_direct(seen_list, seen_set, logs_list)
    check_us_primary_rss(seen_list, seen_set, logs_list, now_kst)
    check_dart(seen_list, seen_set, logs_list, now_kst)
    check_kind(seen_list, seen_set, logs_list)
    check_kr_direct(seen_list, seen_set, logs_list, now_kst)
    check_fed_monetary(seen_list, seen_set, logs_list)

    save_seen(seen_list)
    save_log(logs_list)
