# ==============================================================================
#  🌿 ایجنت هوشمند رصد اخبار محیط زیست ایران
#  نسخه: ۲.۰ | Python 3.12
#  توضیح: این اسکریپت فیدهای RSS خبرگزاری‌های ایران را پردازش کرده،
#           اخبار مرتبط با محیط زیست را فیلتر نموده و در news_data.json ذخیره می‌کند.
# ==============================================================================

import feedparser
import requests
import json
import hashlib
import re
import jdatetime
from datetime import datetime, timezone
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# ==============================================================================
# ⚙️ بخش ۱: تنظیمات اصلی
# ==============================================================================

# هدر مرورگر واقعی برای دور زدن فیلترهای سمت سرور خبرگزاری‌ها
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/rss+xml, application/xml, text/xml, */*",
    "Accept-Language": "fa-IR,fa;q=0.9,en-US;q=0.8,en;q=0.7",
}

# حداکثر تعداد اخبار ذخیره‌شده در فایل JSON
MAX_NEWS_COUNT = 100

# تایم‌اوت درخواست‌های HTTP (ثانیه)
REQUEST_TIMEOUT = 20

# ==============================================================================
# 📰 بخش ۲: لیست فیدهای RSS خبرگزاری‌ها
# ✏️ برای افزودن منبع جدید، یک آیتم دیکشنری به این لیست اضافه کنید.
# ==============================================================================

RSS_FEEDS = [
    # --- ایسنا (ISNA) ---
    {
        "name": "ایسنا",
        "url": "https://www.isna.ir/rss/tp/8",   # سرویس علمی-اجتماعی
        "color": "#1a6b3a",
    },
    {
        "name": "ایسنا",
        "url": "https://www.isna.ir/rss/tp/6",   # سرویس اجتماعی
        "color": "#1a6b3a",
    },
    # --- ایرنا (IRNA) ---
    {
        "name": "ایرنا",
        "url": "https://www.irna.ir/rss/tp/8",   # سرویس علمی و آموزشی
        "color": "#0d47a1",
    },
    {
        "name": "ایرنا",
        "url": "https://www.irna.ir/rss/tp/7",   # سرویس اجتماعی
        "color": "#0d47a1",
    },
    # --- خبرگزاری مهر (Mehr) - فید اختصاصی محیط زیست ---
    {
        "name": "مهر",
        "url": "https://www.mehrnews.com/rss/tp/64",  # سرویس محیط زیست
        "color": "#b71c1c",
    },
    {
        "name": "مهر",
        "url": "https://www.mehrnews.com/rss/tp/3",   # سرویس اجتماعی
        "color": "#b71c1c",
    },
    # --- تسنیم (Tasnim) - فید محیط زیست ---
    {
        "name": "تسنیم",
        "url": "https://www.tasnimnews.com/fa/rss/service/23",  # سرویس محیط زیست
        "color": "#e65100",
    },
    {
        "name": "تسنیم",
        "url": "https://www.tasnimnews.com/fa/rss/feed/0/8/0/%D9%85%D9%87%D9%85%D8%AA%D8%B1%DB%8C%D9%86-%D8%A7%D8%AE%D8%A8%D8%A7%D8%B1-%D8%AA%D8%B3%D9%86%DB%8C%D9%85",
        "color": "#e65100",
    },
    # --- فارس (Fars) ---
    {
        "name": "فارس",
        "url": "https://www.farsnews.ir/rss/tp/6",   # سرویس اجتماعی
        "color": "#4a148c",
    },
    # --- خبرآنلاین (KhabarOnline) ---
    {
        "name": "خبرآنلاین",
        "url": "https://www.khabaronline.ir/rss/tp/2",  # آخرین اخبار
        "color": "#006064",
    },
    # --- همشهری آنلاین - فید اختصاصی محیط زیست ---
    {
        "name": "همشهری",
        "url": "https://www.hamshahrionline.ir/rss/tp/584",  # محیط زیست
        "color": "#33691e",
    },
    # --- صداوسیما - فید محیط زیست ---
    {
        "name": "صداوسیما",
        "url": "https://www.iribnews.ir/fa/rss/7/39",  # سرویس محیط زیست
        "color": "#37474f",
    },
]

# ==============================================================================
# 🟢 بخش ۳: کلمات کلیدی فیلترینگ
# ✏️ برای افزودن کلیدواژه جدید به لیست سفید، آن را به WHITELIST_KEYWORDS اضافه کنید.
# ✏️ برای حذف اخبار غیرمرتبط، کلیدواژه را به BLACKLIST_PHRASES اضافه کنید.
# ==============================================================================

WHITELIST_KEYWORDS = [
    # کلمات اصلی محیط زیست
    "محیط زیست",
    "محیط‌زیست",
    "تغییرات اقلیمی",
    "تغییر اقلیم",
    "آلودگی هوا",
    "آلودگی آب",
    "آلودگی خاک",
    "تالاب",
    "خشکسالی",
    "فرونشست",
    "پسماند",
    "زباله",
    "جنگل‌خواری",
    "جنگل خواری",
    "حیات وحش",
    "یوزپلنگ",
    "سازمان حفاظت",
    "ریزگرد",
    "گردوغبار",
    "مازوت",
    "گرمایش جهانی",
    "منابع طبیعی",
    "شکارچی",
    "شکار غیرمجاز",
    "محیط‌بان",
    "محیط بان",
    "تصفیه فاضلاب",
    "فاضلاب",
    "بحران آب",
    "کم‌آبی",
    "کمبود آب",
    "دریاچه ارومیه",
    "هورالعظیم",
    "هامون",
    "گاوخونی",
    "انرژی تجدیدپذیر",
    "انرژی خورشیدی",
    "پنل خورشیدی",
    "توفان",
    "سیل",
    "آتش‌سوزی جنگل",
    "آتش‌سوزی مراتع",
    "فضای سبز",
    "درختکاری",
    "کاشت درخت",
    "کربن",
    "گازهای گلخانه‌ای",
    "لایه ازن",
    "زیستگاه",
    "گونه در معرض خطر",
    "انقراض",
    "بیابان‌زایی",
    "فرسایش خاک",
    "پارک ملی",
    "منطقه حفاظت‌شده",
    "دام",
    "چرای مفرط",
    "ماهی‌گیری",
    "صید غیرمجاز",
    "آب زیرزمینی",
    "سفره آب زیرزمینی",
    "رودخانه",
    "سد",
    "اکوسیستم",
    "تنوع زیستی",
    "زیست‌محیطی",
    "حفاظت از طبیعت",
    "طبیعت‌گردی پایدار",
    "توسعه پایدار",
    "اقلیم",
    "هوای پاک",
    "بازیافت",
    "آلاینده",
]

# ✏️ عبارات کامل که باعث حذف خبر می‌شوند (بلک‌لیست دقیق):
BLACKLIST_PHRASES = [
    "محیط زیست کسب و کار",
    "محیط کار",
    "حیات وحش سیاسی",
    "جنگل موشک",
    "جنگل بتن",
    "محیط مجازی",
    "فضای مجازی",
]

# ==============================================================================
# 🛠️ بخش ۴: توابع کمکی
# ==============================================================================

def normalize_persian_text(text: str) -> str:
    """
    نرمال‌سازی متن فارسی:
    - تبدیل حروف عربی 'ي' و 'ك' به فارسی 'ی' و 'ک'
    - تبدیل اعداد عربی/انگلیسی به فارسی (اختیاری)
    - استانداردسازی نیم‌فاصله
    این کار باعث می‌شود هیچ خبری به خاطر تفاوت keyboard خبرگزاری‌ها از دست نرود.
    """
    if not text:
        return ""
    # تبدیل 'ي' عربی به 'ی' فارسی
    text = text.replace("ي", "ی")
    # تبدیل 'ك' عربی به 'ک' فارسی
    text = text.replace("ك", "ک")
    # حذف کاراکترهای کنترلی و whitespace اضافی
    text = re.sub(r"[\u200b\u200c\u200d\u200e\u200f\ufeff]", "\u200c", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def clean_html(raw_html: str) -> str:
    """
    حذف تگ‌های HTML از متن و برگرداندن متن خالص.
    """
    if not raw_html:
        return ""
    soup = BeautifulSoup(raw_html, "lxml")
    text = soup.get_text(separator=" ")
    text = re.sub(r"\s+", " ", text).strip()
    return text[:500]  # حداکثر ۵۰۰ کاراکتر برای خلاصه


def get_now_shamsi() -> str:
    """
    تبدیل زمان فعلی (UTC) به تاریخ و ساعت شمسی.
    خروجی: مثلاً «۱۴۰۳/۰۳/۱۵ | ۱۴:۳۰»
    """
    now_utc = datetime.now(timezone.utc)
    jdt = jdatetime.datetime.fromgregorian(datetime=now_utc)
    # تبدیل اعداد لاتین به فارسی برای نمایش زیباتر
    fa_digits = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
    result = jdt.strftime("%Y/%m/%d | %H:%M")
    return result.translate(fa_digits)


def make_unique_id(url: str, title: str) -> str:
    """
    ساخت یک شناسه یکتا برای هر خبر بر اساس URL یا عنوان.
    برای جلوگیری از ذخیره اخبار تکراری استفاده می‌شود.
    """
    key = url if url else title
    return hashlib.md5(key.encode("utf-8")).hexdigest()


def create_session() -> requests.Session:
    """
    ساخت یک Session با قابلیت Retry خودکار.
    در صورت قطعی موقت شبکه، ۳ بار تلاش مجدد می‌کند.
    """
    session = requests.Session()
    retry_strategy = Retry(
        total=3,
        backoff_factor=1,
        status_forcelist=[429, 500, 502, 503, 504],
    )
    adapter = HTTPAdapter(max_retries=retry_strategy)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


# ==============================================================================
# 🔍 بخش ۵: منطق فیلترینگ
# ==============================================================================

def is_environment_related(title: str, summary: str) -> bool:
    """
    فیلتر دو مرحله‌ای:
    مرحله اول: بررسی می‌کند که آیا خبر شامل حداقل یک کلمه کلیدی از Whitelist است.
    مرحله دوم: بررسی می‌کند که آیا خبر شامل عبارت‌های Blacklist هست یا نه.
    خروجی: True اگر خبر مرتبط با محیط زیست باشد.
    """
    full_text = normalize_persian_text(f"{title} {summary}")

    # --- مرحله ۱: بررسی Blacklist (اگر بود، رد کن) ---
    for phrase in BLACKLIST_PHRASES:
        normalized_phrase = normalize_persian_text(phrase)
        if normalized_phrase in full_text:
            return False

    # --- مرحله ۲: بررسی Whitelist (باید حداقل یکی وجود داشته باشد) ---
    for keyword in WHITELIST_KEYWORDS:
        normalized_kw = normalize_persian_text(keyword)
        if normalized_kw in full_text:
            return True

    return False


# ==============================================================================
# 🚀 بخش ۶: دریافت و پردازش فیدها
# ==============================================================================

def fetch_feed(session: requests.Session, feed_config: dict) -> list:
    """
    دریافت یک فید RSS و برگرداندن لیست اخبار فیلترشده.
    هر خبرگزاری در یک try-except مجزا پردازش می‌شود تا
    قطعی یک سایت کل برنامه را متوقف نکند.
    """
    articles = []
    feed_name = feed_config["name"]
    feed_url = feed_config["url"]
    feed_color = feed_config.get("color", "#2d6a4f")

    try:
        print(f"  🔄 دریافت فید: {feed_name} | {feed_url}")
        response = session.get(
            feed_url,
            headers=HEADERS,
            timeout=REQUEST_TIMEOUT,
        )
        response.raise_for_status()

        # feedparser می‌تواند مستقیماً محتوای دریافت‌شده را پردازش کند
        feed = feedparser.parse(response.content)

        if not feed.entries:
            print(f"  ⚠️  فید خالی: {feed_name}")
            return []

        for entry in feed.entries:
            try:
                raw_title = getattr(entry, "title", "") or ""
                raw_summary = ""

                # تلاش برای استخراج خلاصه از فیلدهای مختلف RSS
                if hasattr(entry, "summary"):
                    raw_summary = entry.summary
                elif hasattr(entry, "description"):
                    raw_summary = entry.description
                elif hasattr(entry, "content") and entry.content:
                    raw_summary = entry.content[0].get("value", "")

                # نرمال‌سازی و تمیزکاری
                title = normalize_persian_text(raw_title)
                summary_clean = normalize_persian_text(clean_html(raw_summary))
                link = getattr(entry, "link", "") or ""

                # فیلتر کردن خبر
                if not title:
                    continue

                if not is_environment_related(title, summary_clean):
                    continue

                # استخراج تاریخ انتشار
                published = ""
                if hasattr(entry, "published_parsed") and entry.published_parsed:
                    try:
                        pub_dt = datetime(*entry.published_parsed[:6], tzinfo=timezone.utc)
                        jdt = jdatetime.datetime.fromgregorian(datetime=pub_dt)
                        fa_digits = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
                        published = jdt.strftime("%Y/%m/%d %H:%M").translate(fa_digits)
                    except Exception:
                        published = ""

                if not published:
                    published = get_now_shamsi()

                article = {
                    "id": make_unique_id(link, title),
                    "title": title,
                    "link": link,
                    "summary": summary_clean,
                    "source": feed_name,
                    "color": feed_color,
                    "published": published,
                }
                articles.append(article)

            except Exception as e:
                print(f"  ❌ خطا در پردازش آیتم از {feed_name}: {e}")
                continue

        print(f"  ✅ {feed_name}: {len(articles)} خبر مرتبط یافت شد.")

    except requests.exceptions.Timeout:
        print(f"  ⏱️  Timeout برای {feed_name} | {feed_url}")
    except requests.exceptions.ConnectionError:
        print(f"  🔌 خطای اتصال برای {feed_name} | {feed_url}")
    except requests.exceptions.HTTPError as e:
        print(f"  🚫 خطای HTTP {e.response.status_code} برای {feed_name}")
    except Exception as e:
        print(f"  ❌ خطای ناشناخته برای {feed_name}: {e}")

    return articles


# ==============================================================================
# 📦 بخش ۷: ذخیره‌سازی نهایی
# ==============================================================================

def save_news(all_articles: list) -> None:
    """
    حذف اخبار تکراری، مرتب‌سازی بر اساس تازگی و ذخیره در news_data.json
    """
    # حذف تکراری‌ها بر اساس شناسه یکتا
    seen_ids = set()
    unique_articles = []
    for article in all_articles:
        if article["id"] not in seen_ids:
            seen_ids.add(article["id"])
            unique_articles.append(article)

    # نگه داشتن آخرین MAX_NEWS_COUNT خبر
    unique_articles = unique_articles[:MAX_NEWS_COUNT]

    output = {
        "last_updated": get_now_shamsi(),
        "total_count": len(unique_articles),
        "news": unique_articles,
    }

    with open("news_data.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"\n✅ ذخیره موفق: {len(unique_articles)} خبر در news_data.json")


# ==============================================================================
# 🏁 بخش ۸: نقطه شروع برنامه (Main)
# ==============================================================================

def main():
    print("=" * 60)
    print("🌿 ایجنت رصد اخبار محیط زیست ایران - شروع به کار")
    print(f"⏰ زمان اجرا: {get_now_shamsi()}")
    print("=" * 60)

    session = create_session()
    all_articles = []

    for feed_config in RSS_FEEDS:
        articles = fetch_feed(session, feed_config)
        all_articles.extend(articles)

    print(f"\n📊 مجموع اخبار قبل از حذف تکراری‌ها: {len(all_articles)}")
    save_news(all_articles)
    print("\n🎉 عملیات با موفقیت پایان یافت.")
    print("=" * 60)


if __name__ == "__main__":
    main()
