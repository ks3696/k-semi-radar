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
    ("연합경제", "https://www.yna.co.kr/rss/economy.xml"),
    ("연합산업", "https://www.yna.co.kr/rss/industry.xml"),
    ("연합국제", "https://www.yna.co.kr/rss/international.xml"),
    ("매경속보", "https://www.mk.co.kr/rss/40300001/"),
    ("매경경제", "https://www.mk.co.kr/rss/30100041/"),
    ("매경기업", "https://www.mk.co.kr/rss/50100032/"),
    ("매경증권", "https://www.mk.co.kr/rss/50200011/"),
    ("한경증권", "https://www.hankyung.com/feed/finance"),
    ("한경경제", "https://www.hankyung.com/feed/economy"),
    ("한경IT", "https://www.hankyung.com/feed/it"),
    ("한경국제", "https://www.hankyung.com/feed/international"),
    ("조선비즈", "https://biz.chosun.com/arc/outboundfeeds/rss/?outputType=xml"),
    ("조선경제", "https://www.chosun.com/arc/outboundfeeds/rss/category/economy/?outputType=xml"),
    ("동아경제", "https://rss.donga.com/economy.xml"),
    ("SBS속보", "https://news.sbs.co.kr/news/newsflashRssFeed.do"),
]

KR_DOMAIN_GOOGLE_FEEDS = [
    (
        "중앙·SBS비즈·조중동",
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(
            "(site:biz.sbs.co.kr OR site:joongang.co.kr OR site:chosun.com OR site:donga.com) "
            "(삼성전자 OR SK하이닉스 OR 엔비디아 OR 마이크론 OR 브로드컴 OR HBM OR 반도체 OR 관세 OR 환율 OR 금리 OR 수출) when:1h"
        )
        + "&hl=ko&gl=KR&ceid=KR:ko",
    ),
    (
        "연합·매경·한경보완",
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(
            "(site:yna.co.kr OR site:mk.co.kr OR site:hankyung.com) "
            '(삼성전자 OR SK하이닉스 OR 마이크론 OR 엔비디아 OR 브로드컴 OR 골드만삭스 OR 모건스탠리) '
            "(투자의견 OR 목표주가 OR 공급부족 OR 수율 OR 양산 OR 수주 OR 수출 OR 관세 OR 잠정실적) when:1h"
        )
        + "&hl=ko&gl=KR&ceid=KR:ko",
    ),
]

KR_SUBJECT_KW = TARGET_NAMES + [
    "반도체", "메모리", "D램", "낸드", "HBM", "HBM4", "파운드리", "패키징",
    "엔비디아", "젠슨 황", "마이크론", "브로드컴", "마벨", "AMD", "TSMC", "ASML",
    "골드만삭스", "모건스탠리", "JP모건", "씨티", "뱅크오브아메리카", "UBS",
    "필라델피아", "FOMC", "연준", "파월", "한국은행", "금통위",
    "미 상무부", "미 재무부", "수출입", "무역수지", "환율", "국채금리", "증안펀드",
]

KR_CANDIDATE_KW = [
    "[속보]", "[단독]", "[긴급]",
    "공급계약", "단일판매", "수주", "납품", "양산", "퀄테스트", "품질인증", "수율",
    "공급 부족", "공급부족", "고정거래가격", "가격 인상", "감산", "증설", "설비투자",
    "잠정실적", "어닝", "서프라이즈", "쇼크", "가이던스",
    "투자의견", "목표주가 상향", "목표주가 하향", "매수 상향", "비중확대", "비중축소",
    "자사주", "주식소각", "밸류업", "인수", "합병", "지분",
    "수출통제", "관세", "제재", "보조금", "소환장", "국방수권법", "NDAA",
    "기준금리", "비농업", "고용", "물가", "CPI", "수출", "환율 급등", "환율 급락",
    "청문회", "성명",
]

NOISE_KW = [
    "[시황]", "[마감]", "[출발]", "[포토]", "[인사]", "[부고]", "[날씨]",
    "[부음]", "[동정]", "[칼럼]", "[사설]", "[기자수첩]", "[데스크]",
    "[운세]", "[영상]", "뉴스픽", "매일경제TV", "한경TV", "서울경제TV",
    "트럼프 NOW", "스톡옵션", "주식매수선택권", "우리사주",
    "쏠린 눈", "바닥 지났나", "언제?", "고심", "관심 집중", "전망은",
    "코스피 출발", "코스피 마감", "코스닥 출발", "코스닥 마감",
    "장중 시황", "마감 시황", "출발 시황", "프리마켓서",
]

US_PRIMARY_RSS_FEEDS = [
    (
        "US반도체·IB·실적",
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(
            "(site:reuters.com OR site:bloomberg.com OR site:cnbc.com OR site:wsj.com OR site:barrons.com) "
            "(Nvidia OR Micron OR Broadcom OR Marvell OR TSMC OR SK Hynix OR Samsung) "
            '(upgrade OR downgrade OR "Goldman Sachs" OR "Morgan Stanley" OR DRAM OR HBM OR guidance OR beats OR misses OR buyback OR supply OR deal) when:1h'
        )
        + "&hl=en-US&gl=US&ceid=US:en",
    ),
    (
        "US정책·매크로·통제",
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(
            "(site:reuters.com OR site:bloomberg.com OR site:cnbc.com OR site:wsj.com OR site:apnews.com OR site:ft.com OR site:bis.gov OR site:commerce.gov OR site:whitehouse.gov) "
            '(Nvidia OR semiconductor OR "export control" OR tariff OR NDAA OR payrolls OR CPI OR FOMC) when:1h'
        )
        + "&hl=en-US&gl=US&ceid=US:en",
    ),
]

FED_RSS_FEEDS = [
    ("Fed 통화정책", "https://www.federalreserve.gov/feeds/press_monetary.xml"),
]

US_CANDIDATE_KW = [
    "upgrade", "downgrade", "price target", "goldman", "morgan stanley", "jpmorgan",
    "dram", "hbm", "nand", "shortage", "supply", "yield", "guidance", "beats", "misses",
    "buyback", "acquisition", "stake", "tariff", "export control", "sanction",
    "entity list", "subpoena", "ndaa", "payrolls", "cpi", "fomc", "rate cut",
]

US_NOISE_KW = [
    "why nvidia", "why micron", "why broadcom", "better ai stock", "stocks to buy",
    "motley fool", "zacks", "should you buy", "where will nvidia", "what to watch",
    "ahead of", "awaits", "preview", "here's what", "what i'm doing",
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
        if overlap >= 0.42:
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

    recent_str = "\n".join(f"- {h}" for h in (recent_headlines or [])[-12:]) or "없음"
    prompt = (
        "당신은 한국 반도체(삼성전자·SK하이닉스·소부장) 및 거시 시장 수석 뉴스 데스크다.\n"
        "특정 정치 이벤트 하나에만 매몰되지 말고, 실제 주가와 업황을 움직이는 다양한 알짜 팩트를 균형 있게 선별하라.\n\n"
        "[절대 차단 -> pass: false]\n"
        "1. 최근 발송 제목과 동일한 이슈(예: 이미 여러 번 발송된 젠슨 황 청문회 질타)의 단순 재탕·의원별 반복 성명\n"
        "2. 단순 장출발/장마감 시황('프리마켓서 상승', '코스피 출발'), 예고 기사, 칼럼, 방송 클립, 임원 스톡옵션\n\n"
        "[즉시 통과 -> pass: true]\n"
        "1. [업황·기업] 삼성전자·SK하이닉스·마이크론·엔비디아·브로드컴·TSMC의 HBM/D램/낸드 가격·수급·수율·퀄테스트·양산·설비투자·대형수주·자사주\n"
        "2. [월가IB·실적] 골드만삭스·모건스탠리·JP모건 등 주요 기관의 투자의견/목표주가 상·하향 및 기업 실적·가이던스 발표\n"
        "3. [매크로·수출] 한국 수출입 지표, 미 고용(NFP)·물가(CPI)·연준(FOMC)/한은 금리·국채금리·환율 급변\n"
        "4. [통상·규제] 미 정부·의회의 실제 관세·수출통제·법안(NDAA) 확정 조치 (단순 말싸움 재탕 제외)\n\n"
        f"[최근 이미 발송한 제목 (중복 주제 엄격 차단)]\n{recent_str}\n\n"
        f"[심사 대상]\n출처: {source}\n제목: {headline}\n요약문: {snippet}\n\n"
        'JSON 응답 형식(ko_summary는 핵심 팩트 한국어 1~2문장 90자 이내):\n'
        '{"pass": true, "tag": "업황기업|월가IB실적|매크로수출|통상규제", "impact": "호재|악재|중립팩트", "ko_summary": "..."}'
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
            last_err = f"{model_name} HTTP {e.code}: {err_detail[:90]}"
        except Exception as e:
            last_err = f"{model_name} 오류: {str(e)[:90]}"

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
        "User-Agent": "KSemiRadar/5.0 (alert@ksemiradar.org)",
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


def evaluate_and_push_kr(press_label, title, desc, link, seen_list, seen_set, logs, now_kst):
    uid = f"KR:{title}"
    if uid in seen_set:
        return False
    mark_seen(uid, seen_list, seen_set)

    if any(n in title for n in NOISE_KW):
        return False

    combined = f"{title} {desc}"
    has_subj = any(s in combined for s in KR_SUBJECT_KW)
    if not has_subj and press_label != "한국은행":
        return False
    if press_label != "한국은행" and not any(ck in combined for ck in KR_CANDIDATE_KW):
        return False
    if is_duplicate_recent(title, logs, now_kst):
        return False

    recent_hls = [x.get("headline", "") for x in logs[-15:]]
    status, badge, ko_sum, _ = ai_strict_gate(press_label, title, desc, recent_hls)
    if status != "PASS":
        return True
    push_ntfy(
        title=f"{badge} {press_label}",
        body=f"{title}\n핵심: {ko_sum}",
        link=link,
        priority="5",
        tags="newspaper",
        logs=logs,
    )
    return True


def check_kr_all_majors(seen_list, seen_set, logs, now_kst):
    ai_calls = 0
    for press_name, feed_url in KR_DIRECT_FEEDS:
        try:
            root = fetch_xml(feed_url)
        except Exception:
            continue

        for item in root.findall(".//item")[:25]:
            if ai_calls >= 12:
                break
            if not parse_item_age_ok(item, now_kst, max_hours=1.5):
                continue
            title = (item.findtext("title") or "").strip()
            desc = clean_html_text(item.findtext("description") or "")
            link = (item.findtext("link") or "").strip()
            if not title:
                continue
            if evaluate_and_push_kr(press_name, title, desc, link, seen_list, seen_set, logs, now_kst):
                ai_calls += 1

    for group_name, feed_url in KR_DOMAIN_GOOGLE_FEEDS:
        try:
            root = fetch_xml(feed_url)
        except Exception:
            continue

        for item in root.findall(".//item")[:25]:
            if ai_calls >= 16:
                return
            trusted, src_name = is_trusted_google_item(item, KR_TRUSTED_DOMAINS)
            if not trusted:
                continue
            if not parse_item_age_ok(item, now_kst, max_hours=1.5):
                continue
            raw_title = (item.findtext("title") or "").strip()
            title = raw_title.rsplit(" - ", 1)[0].strip() if " - " in raw_title else raw_title
            desc = clean_html_text(item.findtext("description") or "")
            link = (item.findtext("link") or "").strip()
            if not title:
                continue
            label = src_name or group_name
            if evaluate_and_push_kr(label, title, desc, link, seen_list, seen_set, logs, now_kst):
                ai_calls += 1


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
            recent_hls = [x.get("headline", "") for x in logs[-15:]]
            status, badge, ko_sum, _ = ai_strict_gate(label, title, desc, recent_hls)
            if status != "PASS":
                continue
            push_ntfy(
                title=f"{badge} {label}",
                body=f"{ko_sum}\n원제: {title}",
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
        push_ntfy(
            title="[K-Semi Radar v5.0] 국내 7대 언론 전채널 개통",
            body="연합·조중동·매경·한경·SBS비즈 + 업황·월가IB·매크로 균형 수집 가동",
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
    check_dart(seen_list, seen_set, logs_list, now_kst)
    check_kind(seen_list, seen_set, logs_list)
    check_kr_all_majors(seen_list, seen_set, logs_list, now_kst)
    check_us_primary_rss(seen_list, seen_set, logs_list, now_kst)
    check_fed_monetary(seen_list, seen_set, logs_list)

    save_seen(seen_list)
    save_log(logs_list)
