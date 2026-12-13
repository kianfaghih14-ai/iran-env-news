# ==============================================================================
#  🌿 سامانه هوشمند رصد استراتژیک اخبار محیط زیست ایران
#  ویژه ریاست سازمان حفاظت محیط زیست کشور (doe.ir)
#  نسخه: ۴.۰ | Python 3.12
#  معماری: Serverless on GitHub Actions
# ==============================================================================

import feedparser
import requests
import json
import hashlib
import re
import time
import jdatetime
from datetime import datetime, timezone
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from collections import defaultdict

# ==============================================================================
# ⚙️  بخش ۱: تنظیمات سراسری
# ==============================================================================

OUTPUT_FILE      = "news_data.json"
MAX_NEWS_COUNT   = 150
REQUEST_TIMEOUT  = 20

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0.0.0 Safari/537.36"
    ),
    "Accept":          "application/rss+xml, application/xml, text/xml, */*",
    "Accept-Language": "fa-IR,fa;q=0.9,en-US;q=0.8",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection":      "keep-alive",
}

# ==============================================================================
# 📰  بخش ۲: منابع خبری RSS
# ✏️  برای افزودن منبع جدید، یک دیکشنری به این لیست اضافه کنید.
# ==============================================================================

RSS_FEEDS = [
    # ─── ایرنا (IRNA) ────────────────────────────────────────────────────────
    {"name": "ایرنا",        "url": "https://www.irna.ir/rss/tp/8",   "color": "#1565C0"},  # علمی
    {"name": "ایرنا",        "url": "https://www.irna.ir/rss/tp/7",   "color": "#1565C0"},  # اجتماعی
    {"name": "ایرنا",        "url": "https://www.irna.ir/rss/tp/13",  "color": "#1565C0"},  # استان‌ها
    # ─── ایسنا (ISNA) ────────────────────────────────────────────────────────
    {"name": "ایسنا",        "url": "https://www.isna.ir/rss/tp/8",   "color": "#1a6b3a"},  # علمی
    {"name": "ایسنا",        "url": "https://www.isna.ir/rss/tp/6",   "color": "#1a6b3a"},  # اجتماعی
    {"name": "ایسنا",        "url": "https://www.isna.ir/rss/tp/14",  "color": "#1a6b3a"},  # استان‌ها
    # ─── مهر (Mehr) ──────────────────────────────────────────────────────────
    {"name": "مهر",          "url": "https://www.mehrnews.com/rss/tp/64", "color": "#b71c1c"},  # محیط‌زیست
    {"name": "مهر",          "url": "https://www.mehrnews.com/rss/tp/3",  "color": "#b71c1c"},  # اجتماعی
    {"name": "مهر",          "url": "https://www.mehrnews.com/rss/tp/8",  "color": "#b71c1c"},  # علمی
    # ─── تسنیم (Tasnim) ──────────────────────────────────────────────────────
    {"name": "تسنیم",        "url": "https://www.tasnimnews.com/fa/rss/service/23", "color": "#e65100"},  # محیط‌زیست
    {"name": "تسنیم",        "url": "https://www.tasnimnews.com/fa/rss/feed/0/8/0/%D9%85%D9%87%D9%85%D8%AA%D8%B1%DB%8C%D9%86-%D8%A7%D8%AE%D8%A8%D8%A7%D8%B1-%D8%AA%D8%B3%D9%86%DB%8C%D9%85", "color": "#e65100"},
    # ─── فارس (Fars) ─────────────────────────────────────────────────────────
    {"name": "فارس",         "url": "https://www.farsnews.ir/rss/tp/6",  "color": "#4a148c"},  # اجتماعی
    {"name": "فارس",         "url": "https://www.farsnews.ir/rss/tp/13", "color": "#4a148c"},  # علمی
    # ─── خبرآنلاین (KhabarOnline) ────────────────────────────────────────────
    {"name": "خبرآنلاین",    "url": "https://www.khabaronline.ir/rss/tp/13", "color": "#006064"},  # محیط‌زیست
    {"name": "خبرآنلاین",    "url": "https://www.khabaronline.ir/rss/tp/2",  "color": "#006064"},  # آخرین
    # ─── ایلنا (ILNA) ────────────────────────────────────────────────────────
    {"name": "ایلنا",        "url": "https://www.ilna.news/rss/tp/6",   "color": "#37474f"},  # اجتماعی
    {"name": "ایلنا",        "url": "https://www.ilna.news/rss/tp/14",  "color": "#37474f"},  # محیط‌زیست
    # ─── همشهری آنلاین ───────────────────────────────────────────────────────
    {"name": "همشهری",       "url": "https://www.hamshahrionline.ir/rss/tp/584", "color": "#33691e"},
    # ─── صداوسیما ────────────────────────────────────────────────────────────
    {"name": "صداوسیما",     "url": "https://www.iribnews.ir/fa/rss/7/39", "color": "#37474f"},
]

# ==============================================================================
# 🏷️  بخش ۳: سیستم دسته‌بندی تخصصی (بر اساس معاونت‌های سازمان)
# ✏️  کلیدواژه‌های جدید را به دیکشنری مربوطه اضافه کنید.
# ==============================================================================

# شناسه دسته‌بندی برای UI
CATEGORY_META = {
    "human_industrial": {
        "id":    "human_industrial",
        "label": "محیط زیست انسانی و صنعت",
        "short": "هوا و صنعت",
        "icon":  "🏭",
        "color": "#6366f1",
        "bg":    "#eef2ff",
    },
    "biodiversity": {
        "id":    "biodiversity",
        "label": "تنوع زیستی و حیات وحش",
        "short": "حیات وحش",
        "icon":  "🐆",
        "color": "#059669",
        "bg":    "#ecfdf5",
    },
    "wetlands_marine": {
        "id":    "wetlands_marine",
        "label": "تالاب‌ها، دریا و منابع آب",
        "short": "آب و تالاب",
        "icon":  "💧",
        "color": "#0284c7",
        "bg":    "#e0f2fe",
    },
    "climate_soil": {
        "id":    "climate_soil",
        "label": "تغییر اقلیم، خاک و مخاطرات",
        "short": "اقلیم و خاک",
        "icon":  "🌡️",
        "color": "#d97706",
        "bg":    "#fffbeb",
    },
    "governance": {
        "id":    "governance",
        "label": "حکمرانی، حقوقی و محیط‌بانی",
        "short": "حکمرانی",
        "icon":  "⚖️",
        "color": "#7c3aed",
        "bg":    "#f5f3ff",
    },
}

# کلیدواژه‌های هر دسته برای تگ‌گذاری خودکار
CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "human_industrial": [
        "آلودگی هوا", "کیفیت هوا", "شاخص آلودگی", "شاخص کیفیت",
        "مازوت", "مازوت‌سوزی", "سوخت مازوت",
        "پسماند", "زباله", "زباله‌سوز", "لندفیل", "دفن زباله",
        "فاضلاب صنعتی", "آلایندگی صنایع", "آلاینده صنعتی",
        "ارزیابی اثرات زیست‌محیطی", "EIA",
        "خودروهای فرسوده", "معاینه فنی", "گاز خودرو",
        "عوارض سبز", "کارخانه", "نیروگاه",
        "آلودگی صوتی", "آلودگی نوری",
        "پالایشگاه", "پتروشیمی", "معدن",
        "بازیافت", "تفکیک زباله",
    ],
    "biodiversity": [
        "حیات وحش", "یوزپلنگ", "یوزپلنگ ایرانی",
        "پلنگ", "پلنگ ایرانی", "ببر مازندران",
        "گورخر", "گور", "میش‌مرغ", "خرس",
        "مناطق چهارگانه", "پارک ملی", "پناهگاه حیات وحش",
        "منطقه حفاظت‌شده", "ذخیره‌گاه زیست‌کره",
        "شکارچی", "شکار غیرمجاز", "صید غیرمجاز",
        "قاچاق حیوانات", "تاکسیدرمی", "گونه مهاجم",
        "آنفلوانزا پرندگان", "بیماری حیوانات",
        "تنوع زیستی", "گونه در معرض خطر", "انقراض",
        "زیستگاه", "اکوسیستم جنگلی", "اکوسیستم مرتعی",
        "جنگل هیرکانی", "جنگل زاگرس",
        "گیاهان دارویی", "گیاه بومی",
        "محیط‌بان", "یگان حفاظت",
    ],
    "wetlands_marine": [
        "تالاب", "حقابه", "دریاچه ارومیه",
        "تالاب انزلی", "هورالعظیم", "هامون",
        "شادگان", "گاوخونی", "میانکاله",
        "دریای خزر", "خلیج فارس", "دریای عمان",
        "آبسنگ مرجانی", "کشند قرمز",
        "آلودگی نفتی دریا", "نشت نفت دریا",
        "خشکسالی", "بحران آب", "کمبود آب",
        "آب زیرزمینی", "سفره آب", "آبخوان",
        "سد", "رهاسازی آب", "دبی رودخانه",
        "صید ماهی", "صیادی", "ذخایر ماهی",
        "آب شرب", "فاضلاب شهری", "تصفیه‌خانه",
        "رودخانه", "دریاچه", "برکه",
    ],
    "climate_soil": [
        "تغییرات اقلیمی", "تغییر اقلیم", "گرمایش جهانی",
        "فرونشست", "فرونشست زمین", "نشست زمین",
        "ریزگرد", "گردوغبار", "کانون گردوغبار",
        "آتش‌سوزی جنگل", "حریق جنگل", "آتش‌سوزی مراتع",
        "جنگل‌های زاگرس", "جنگل‌های هیرکانی",
        "بیابان‌زایی", "فرسایش خاک", "کویر",
        "گازهای گلخانه‌ای", "انتشار کربن", "ردپای کربن",
        "لایه ازن", "گرمای زمین",
        "انرژی تجدیدپذیر", "انرژی خورشیدی", "توربین بادی",
        "کاهش کربن", "توسعه پایدار",
        "پدیده ال‌نینو", "خشکسالی اقلیمی",
        "سیل", "توفان", "بارش غیرعادی",
        "جنگلداری", "کاشت درخت", "درختکاری",
    ],
    "governance": [
        "سازمان حفاظت محیط زیست", "سازمان محیط زیست",
        "رئیس سازمان", "معاون سازمان",
        "محیط‌بان", "شهادت محیط‌بان", "کشته شدن محیط‌بان",
        "یگان حفاظت", "گشت محیط زیست",
        "جرایم زیست‌محیطی", "جریمه زیست‌محیطی",
        "جنگل‌خواری", "کوه‌خواری", "دریاخواری",
        "تغییر کاربری اراضی", "تصرف اراضی",
        "فراکسیون محیط زیست", "کمیسیون محیط زیست",
        "سمن‌های محیط زیستی", "NGO محیط زیست",
        "دیپلماسی محیط زیست", "توافق بین‌المللی",
        "قوانین محیط زیست", "دادگاه محیط زیست",
        "بودجه محیط زیست", "اعتبارات محیط زیست",
        "معاونت محیط زیست", "اداره کل محیط زیست",
        "ممنوعیت شکار", "فصل شکار",
    ],
}

# کلیدواژه کلی برای فیلتر اولیه (حداقل یکی باید باشد)
GLOBAL_WHITELIST: list[str] = [
    kw for kws in CATEGORY_KEYWORDS.values() for kw in kws
] + [
    "محیط زیست", "محیط‌زیست", "زیست‌محیطی", "زیست محیطی",
    "طبیعت", "منابع طبیعی", "اقلیم", "آب و هوا",
]

# ==============================================================================
# 🚨  بخش ۴: تشخیص سطح بحران و هشدارهای فوری
# ✏️  کلیدواژه‌های بحرانی جدید را به این لیست اضافه کنید.
# ==============================================================================

CRITICAL_KEYWORDS: list[str] = [
    "بحران", "فوق‌العاده", "خطرناک", "خطر جدی",
    "شهادت", "شهادت محیط‌بان", "کشته شدن محیط‌بان",
    "درگیری مسلحانه", "تیراندازی",
    "آتش‌سوزی گسترده", "حریق گسترده",
    "تلف شدن", "مرگ دسته‌جمعی", "تلفات",
    "مازوت", "آلودگی شدید",
    "تعطیلی مدارس", "تعطیلی اضطراری",
    "هشدار قرمز", "وضعیت قرمز", "کد قرمز",
    "نشت نفت", "نشت مواد شیمیایی",
    "خشک شدن کامل", "خشک شدن تالاب",
    "انقراض قریب‌الوقوع", "آخرین نمونه",
    "فوری", "اورژانس زیست‌محیطی",
]

# ==============================================================================
# 🚫  بخش ۵: فیلتر منفی (Blacklist) - سخت‌گیرانه
# ✏️  عبارات نامرتبط جدید را به این لیست اضافه کنید.
# ==============================================================================

BLACKLIST_PHRASES: list[str] = [
    "محیط زیست کسب و کار",
    "محیط کار",
    "اکوسیستم استارتاپی",
    "اکوسیستم فناوری",
    "اکوسیستم کسب‌وکار",
    "جنگل موشک",
    "طوفان سیاسی",
    "حیات وحش بازار",
    "شکارچی گل",
    "محیط مجازی",
    "فضای مجازی",
    "جنگل بتن",
    "محیط رقابتی",
]

# ==============================================================================
# 🛠️  بخش ۶: توابع کمکی
# ==============================================================================

def normalize_persian(text: str) -> str:
    """
    نرمال‌سازی متن فارسی برای یکپارچه‌سازی جستجوی کلیدواژه:
    - تبدیل 'ي' عربی  →  'ی' فارسی
    - تبدیل 'ك' عربی  →  'ک' فارسی
    - حذف کاراکترهای نامرئی و فاصله‌های مضاعف
    """
    if not text:
        return ""
    text = text.replace("ي", "ی").replace("ك", "ک")
    text = re.sub(r"[\u200b\u200d\u200e\u200f\ufeff]", "", text)
    text = re.sub(r"\u200c+", "\u200c", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def clean_html(raw: str, max_len: int = 600) -> str:
    """حذف تگ‌های HTML و برگرداندن متن خالص فارسی."""
    if not raw:
        return ""
    soup = BeautifulSoup(raw, "lxml")
    text = soup.get_text(separator=" ", strip=True)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:max_len]


def unix_now() -> int:
    """زمان فعلی به صورت Unix timestamp (ثانیه)."""
    return int(time.time())


def dt_to_shamsi(dt: datetime) -> str:
    """تبدیل datetime میلادی (UTC) به رشته تاریخ شمسی فارسی."""
    jdt    = jdatetime.datetime.fromgregorian(datetime=dt)
    result = jdt.strftime("%Y/%m/%d %H:%M")
    return result.translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))


def shamsi_now() -> str:
    """تاریخ و ساعت شمسی لحظه اجرا."""
    return dt_to_shamsi(datetime.now(timezone.utc))


def make_id(url: str, title: str) -> str:
    """ساخت شناسه MD5 یکتا برای جلوگیری از ثبت خبر تکراری."""
    key = (url.strip() if url.strip() else title.strip())
    return hashlib.md5(key.encode("utf-8")).hexdigest()


def create_session() -> requests.Session:
    """ساخت Session با Retry خودکار (۳ بار) روی کدهای شبکه‌ای."""
    session = requests.Session()
    retry   = Retry(
        total=3,
        backoff_factor=1.5,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET"],
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://",  adapter)
    return session


# ==============================================================================
# 🔍  بخش ۷: موتور فیلترینگ و دسته‌بندی هوشمند
# ==============================================================================

def detect_categories(title: str, summary: str) -> list[str]:
    """
    تشخیص خودکار دسته‌بندی موضوعی بر اساس کلیدواژه‌های معاونت‌های سازمان.
    یک خبر می‌تواند چند دسته داشته باشد.
    """
    combined = normalize_persian(f"{title} {summary}")
    detected = []
    for cat_id, keywords in CATEGORY_KEYWORDS.items():
        for kw in keywords:
            if normalize_persian(kw) in combined:
                detected.append(cat_id)
                break
    return detected if detected else ["governance"]   # پیش‌فرض: حکمرانی


def detect_critical(title: str, summary: str) -> bool:
    """تشخیص وضعیت بحرانی بر اساس کلیدواژه‌های هشدار فوری."""
    combined = normalize_persian(f"{title} {summary}")
    return any(normalize_persian(kw) in combined for kw in CRITICAL_KEYWORDS)


def passes_blacklist(title: str, summary: str) -> bool:
    """بررسی فیلتر منفی — True یعنی خبر تمیز است و باید نگه داشته شود."""
    combined = normalize_persian(f"{title} {summary}")
    return not any(normalize_persian(phrase) in combined for phrase in BLACKLIST_PHRASES)


def passes_whitelist(title: str, summary: str) -> bool:
    """بررسی فیلتر مثبت — باید حداقل یک کلیدواژه کلی داشته باشد."""
    combined = normalize_persian(f"{title} {summary}")
    return any(normalize_persian(kw) in combined for kw in GLOBAL_WHITELIST)


# ==============================================================================
# 🚀  بخش ۸: دریافت و پردازش فیدهای RSS
# ==============================================================================

def fetch_feed(session: requests.Session, feed: dict) -> list[dict]:
    """
    دریافت یک فید RSS، فیلتر کردن و برگرداندن اخبار مرتبط با محیط زیست.
    هر فید در یک try-except مجزا پردازش می‌شود.
    """
    name    = feed["name"]
    url     = feed["url"]
    color   = feed.get("color", "#064e3b")
    results = []

    try:
        print(f"  🔄 [{name}] ← {url}")
        resp = session.get(url, headers=HEADERS, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()

        parsed = feedparser.parse(resp.content)
        if not parsed.entries:
            print(f"  ⚠️  [{name}] فید خالی.")
            return []

        for entry in parsed.entries:
            try:
                # ── عنوان ──────────────────────────────────────────────────
                raw_title = getattr(entry, "title", "") or ""
                title     = normalize_persian(raw_title)
                if not title:
                    continue

                # ── خلاصه ──────────────────────────────────────────────────
                raw_sum = ""
                if hasattr(entry, "summary"):
                    raw_sum = entry.summary
                elif hasattr(entry, "description"):
                    raw_sum = entry.description
                elif hasattr(entry, "content") and entry.content:
                    raw_sum = entry.content[0].get("value", "")
                summary = normalize_persian(clean_html(raw_sum))

                # ── فیلترهای سه‌گانه ───────────────────────────────────────
                if not passes_blacklist(title, summary):
                    continue
                if not passes_whitelist(title, summary):
                    continue

                # ── لینک ───────────────────────────────────────────────────
                link = getattr(entry, "link", "") or ""

                # ── تاریخ انتشار + timestamp ────────────────────────────────
                pub_ts     = unix_now()
                pub_shamsi = shamsi_now()
                if hasattr(entry, "published_parsed") and entry.published_parsed:
                    try:
                        pub_dt     = datetime(*entry.published_parsed[:6], tzinfo=timezone.utc)
                        pub_ts     = int(pub_dt.timestamp())
                        pub_shamsi = dt_to_shamsi(pub_dt)
                    except Exception:
                        pass

                # ── دسته‌بندی موضوعی ────────────────────────────────────────
                categories  = detect_categories(title, summary)
                is_critical = detect_critical(title, summary)

                results.append({
                    "id":          make_id(link, title),
                    "title":       title,
                    "link":        link,
                    "summary":     summary,
                    "source":      name,
                    "source_color": color,
                    "published":   pub_shamsi,
                    "timestamp":   pub_ts,
                    "categories":  categories,
                    "is_critical": is_critical,
                })

            except Exception as item_err:
                print(f"  ❌ [{name}] خطا در پردازش آیتم: {item_err}")
                continue

        print(f"  ✅ [{name}] → {len(results)} خبر مرتبط")

    except requests.exceptions.Timeout:
        print(f"  ⏱️  [{name}] Timeout — رد شد.")
    except requests.exceptions.ConnectionError:
        print(f"  🔌 [{name}] خطای اتصال — رد شد.")
    except requests.exceptions.HTTPError as e:
        print(f"  🚫 [{name}] HTTP {e.response.status_code} — رد شد.")
    except Exception as e:
        print(f"  ❌ [{name}] خطای ناشناخته: {type(e).__name__}: {e}")

    return results


# ==============================================================================
# 📊  بخش ۹: تولید متادیتای آماری برای داشبورد
# ==============================================================================

def build_statistics(articles: list[dict]) -> dict:
    """
    محاسبه آمار تجمیعی برای KPI Cards و نمودارهای داشبورد.
    خروجی مستقیماً توسط Chart.js در index.html مصرف می‌شود.
    """
    now_ts   = unix_now()
    cutoff24 = now_ts - (24 * 3600)

    # ── شمارش کلی ──────────────────────────────────────────────────────────
    total_count    = len(articles)
    critical_count = sum(1 for a in articles if a["is_critical"])
    last24_count   = sum(1 for a in articles if a["timestamp"] >= cutoff24)

    # ── توزیع موضوعی ───────────────────────────────────────────────────────
    cat_counts: dict[str, int] = defaultdict(int)
    for art in articles:
        for cat in art["categories"]:
            cat_counts[cat] += 1

    category_distribution = [
        {
            "id":    cat_id,
            "label": CATEGORY_META[cat_id]["label"],
            "short": CATEGORY_META[cat_id]["short"],
            "icon":  CATEGORY_META[cat_id]["icon"],
            "color": CATEGORY_META[cat_id]["color"],
            "bg":    CATEGORY_META[cat_id]["bg"],
            "count": cat_counts.get(cat_id, 0),
        }
        for cat_id in CATEGORY_META
    ]
    category_distribution.sort(key=lambda x: x["count"], reverse=True)

    # ── توزیع منابع ────────────────────────────────────────────────────────
    source_counts: dict[str, int] = defaultdict(int)
    source_colors: dict[str, str] = {}
    for art in articles:
        source_counts[art["source"]] += 1
        source_colors[art["source"]] = art.get("source_color", "#064e3b")

    source_distribution = sorted(
        [{"name": name, "count": cnt, "color": source_colors[name]}
         for name, cnt in source_counts.items()],
        key=lambda x: x["count"],
        reverse=True,
    )

    # ── پرتکرارترین حوزه ۲۴ ساعته ─────────────────────────────────────────
    cat24: dict[str, int] = defaultdict(int)
    for art in articles:
        if art["timestamp"] >= cutoff24:
            for cat in art["categories"]:
                cat24[cat] += 1

    top_category_24h = ""
    if cat24:
        top_cat_id       = max(cat24, key=lambda k: cat24[k])
        top_category_24h = (
            f"{CATEGORY_META[top_cat_id]['icon']} "
            f"{CATEGORY_META[top_cat_id]['short']}"
            f" ({cat24[top_cat_id]} خبر)"
        )

    return {
        "total_count":            total_count,
        "critical_count":         critical_count,
        "last24h_count":          last24_count,
        "top_category_24h":       top_category_24h,
        "category_distribution":  category_distribution,
        "source_distribution":    source_distribution,
    }


# ==============================================================================
# 💾  بخش ۱۰: ذخیره‌سازی نهایی در JSON
# ==============================================================================

def save_to_json(articles: list[dict]) -> None:
    """
    حذف اخبار تکراری، مرتب‌سازی نزولی بر اساس timestamp،
    محاسبه آمار و ذخیره در news_data.json.
    """
    # حذف تکراری‌ها بر اساس شناسه MD5
    seen    : set[str]  = set()
    unique  : list[dict] = []
    for art in articles:
        if art["id"] not in seen:
            seen.add(art["id"])
            unique.append(art)

    # مرتب‌سازی: جدیدترین اول
    unique.sort(key=lambda x: x.get("timestamp", 0), reverse=True)
    unique = unique[:MAX_NEWS_COUNT]

    stats = build_statistics(unique)

    output = {
        "schema_version": "4.0",
        "last_updated":   shamsi_now(),
        "generated_at":   unix_now(),
        "statistics":     stats,
        "category_meta":  list(CATEGORY_META.values()),
        "news":           unique,
    }

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"\n✅ ذخیره موفق: {len(unique)} خبر → {OUTPUT_FILE}")
    print(f"   📊 بحرانی: {stats['critical_count']} | ۲۴ ساعته: {stats['last24h_count']}")


# ==============================================================================
# 🏁  بخش ۱۱: نقطه شروع (Main)
# ==============================================================================

def main() -> None:
    print("=" * 70)
    print("🌿  سامانه هوشمند رصد استراتژیک محیط زیست  |  نسخه ۴.۰")
    print(f"⏰  زمان شروع: {shamsi_now()}")
    print("=" * 70)

    session      = create_session()
    all_articles : list[dict] = []

    for feed_config in RSS_FEEDS:
        articles = fetch_feed(session, feed_config)
        all_articles.extend(articles)

    print(f"\n📰 کل اخبار پیش از حذف تکراری: {len(all_articles)}")
    save_to_json(all_articles)

    print("\n🎉  عملیات با موفقیت پایان یافت.")
    print("=" * 70)


if __name__ == "__main__":
    main()
