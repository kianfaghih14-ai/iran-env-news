# ==============================================================================
#  🌿 سامانه هوشمند رصد استراتژیک اخبار محیط زیست ایران
#  ویژه: ریاست و مدیران ارشد سازمان حفاظت محیط زیست (doe.ir)
#
#  نسخه   : ۵.۰
#  تاریخ  : ۲۲ آذر ۱۴۰۵  |  13 December 2026
#  پایتون : 3.12+
#  معماری : Serverless — GitHub Actions + GitHub Pages
# ==============================================================================
#
#  جریان اجرا:
#  ① دریافت فیدهای RSS از ۸ خبرگزاری معتبر ایران
#  ② نرمال‌سازی فارسی (ي/ك عربی → ی/ک فارسی)
#  ③ فیلتر سه‌مرحله‌ای (Blacklist → Whitelist → تأیید)
#  ④ دسته‌بندی موضوعی (۵ حوزه معاونت‌های سازمان)
#  ⑤ تشخیص سطح بحران و هشدار فوری
#  ⑥ تولید متادیتای آماری برای داشبورد و نمودارها
#  ⑦ ذخیره خروجی نهایی در news_data.json
# ==============================================================================

from __future__ import annotations

import feedparser          # پارس فیدهای RSS/Atom
import requests            # ارسال درخواست HTTP
import json                # خواندن/نوشتن فایل JSON
import hashlib             # تولید شناسه MD5 برای جلوگیری از تکرار
import re                  # عبارات منظم (Regex)
import time                # زمان‌سنجی و timestamp یونیکس
import jdatetime           # تبدیل تاریخ میلادی به شمسی

from datetime              import datetime, timezone
from bs4                   import BeautifulSoup
from collections           import defaultdict
from requests.adapters     import HTTPAdapter
from urllib3.util.retry    import Retry
from typing                import TypedDict

# ══════════════════════════════════════════════════════════════════════════════
#  §۱  ثابت‌های پیکربندی سراسری
# ══════════════════════════════════════════════════════════════════════════════

OUTPUT_FILE     : str = "news_data.json"
MAX_NEWS_COUNT  : int = 150     # حداکثر تعداد اخبار ذخیره‌شده
REQUEST_TIMEOUT : int = 20      # حداکثر زمان انتظار هر درخواست (ثانیه)
SUMMARY_MAX_LEN : int = 600     # حداکثر طول خلاصه هر خبر (کاراکتر)

# ══════════════════════════════════════════════════════════════════════════════
#  §۲  هدر مرورگر واقعی برای دور زدن فیلترهای سرور خبرگزاری‌ها
#      (سرورهای GitHub خارج از ایران هستند؛ بدون این هدر درخواست رد می‌شود)
# ══════════════════════════════════════════════════════════════════════════════

BROWSER_HEADERS: dict[str, str] = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept":          "application/rss+xml, application/xml, text/xml, */*;q=0.8",
    "Accept-Language": "fa-IR,fa;q=0.9,en-US;q=0.8,en;q=0.7",
    "Accept-Encoding": "gzip, deflate, br",
    "Cache-Control":   "no-cache",
    "Connection":      "keep-alive",
}

# ══════════════════════════════════════════════════════════════════════════════
#  §۳  تعریف TypedDict برای ساختار هر خبر (Type Safety)
# ══════════════════════════════════════════════════════════════════════════════

class NewsItem(TypedDict):
    """ساختار دقیق هر خبر ذخیره‌شده در news_data.json"""
    id           : str         # شناسه MD5 یکتا (برای جلوگیری از تکرار)
    title        : str         # عنوان خبر (نرمال‌سازی‌شده)
    link         : str         # لینک کامل به منبع اصلی خبر
    summary      : str         # خلاصه تمیز بدون تگ HTML
    source       : str         # نام خبرگزاری (ایرنا، ایسنا، ...)
    source_color : str         # رنگ hex برای UI داشبورد
    published    : str         # تاریخ شمسی انتشار (نمایشی)
    timestamp    : int         # زمان یونیکس (برای فیلتر ۲۴ ساعته AI)
    categories   : list[str]   # دسته‌بندی موضوعی (۵ حوزه سازمان)
    is_critical  : bool        # آیا خبر بحرانی/فوری است؟

# ══════════════════════════════════════════════════════════════════════════════
#  §۴  فیدهای RSS منابع خبری
#      ✏️ برای افزودن منبع جدید، یک dict به این لیست اضافه کنید.
#         کلیدهای اجباری: name، url، color
# ══════════════════════════════════════════════════════════════════════════════

RSS_SOURCES: list[dict[str, str]] = [

    # ── ایرنا (IRNA) — خبرگزاری جمهوری اسلامی ───────────────────────────
    {"name": "ایرنا",      "url": "https://www.irna.ir/rss/tp/8",     "color": "#1565C0"},  # علمی
    {"name": "ایرنا",      "url": "https://www.irna.ir/rss/tp/7",     "color": "#1565C0"},  # اجتماعی
    {"name": "ایرنا",      "url": "https://www.irna.ir/rss/tp/13",    "color": "#1565C0"},  # استان‌ها

    # ── ایسنا (ISNA) — خبرگزاری دانشجویان ایران ─────────────────────────
    {"name": "ایسنا",      "url": "https://www.isna.ir/rss/tp/8",     "color": "#1a6b3a"},  # علمی
    {"name": "ایسنا",      "url": "https://www.isna.ir/rss/tp/6",     "color": "#1a6b3a"},  # اجتماعی
    {"name": "ایسنا",      "url": "https://www.isna.ir/rss/tp/14",    "color": "#1a6b3a"},  # استان‌ها

    # ── مهر (Mehr) ───────────────────────────────────────────────────────
    {"name": "مهر",        "url": "https://www.mehrnews.com/rss/tp/64","color": "#b71c1c"},  # محیط‌زیست (اختصاصی)
    {"name": "مهر",        "url": "https://www.mehrnews.com/rss/tp/3", "color": "#b71c1c"},  # اجتماعی
    {"name": "مهر",        "url": "https://www.mehrnews.com/rss/tp/8", "color": "#b71c1c"},  # علمی

    # ── تسنیم (Tasnim) ───────────────────────────────────────────────────
    {"name": "تسنیم",      "url": "https://www.tasnimnews.com/fa/rss/service/23",    "color": "#e65100"},  # محیط‌زیست
    {"name": "تسنیم",      "url": "https://www.tasnimnews.com/fa/rss/feed/0/8/0/%D9%85%D9%87%D9%85%D8%AA%D8%B1%DB%8C%D9%86-%D8%A7%D8%AE%D8%A8%D8%A7%D8%B1-%D8%AA%D8%B3%D9%86%DB%8C%D9%85", "color": "#e65100"},

    # ── فارس (Fars) ──────────────────────────────────────────────────────
    {"name": "فارس",       "url": "https://www.farsnews.ir/rss/tp/6",  "color": "#4a148c"},  # اجتماعی
    {"name": "فارس",       "url": "https://www.farsnews.ir/rss/tp/13", "color": "#4a148c"},  # علمی

    # ── خبرآنلاین (KhabarOnline) ─────────────────────────────────────────
    {"name": "خبرآنلاین",  "url": "https://www.khabaronline.ir/rss/tp/13","color": "#006064"},  # محیط‌زیست
    {"name": "خبرآنلاین",  "url": "https://www.khabaronline.ir/rss/tp/2", "color": "#006064"},  # آخرین

    # ── ایلنا (ILNA) ─────────────────────────────────────────────────────
    {"name": "ایلنا",      "url": "https://www.ilna.news/rss/tp/6",    "color": "#37474f"},  # اجتماعی
    {"name": "ایلنا",      "url": "https://www.ilna.news/rss/tp/14",   "color": "#37474f"},  # محیط‌زیست

    # ── همشهری آنلاین ─────────────────────────────────────────────────────
    {"name": "همشهری",     "url": "https://www.hamshahrionline.ir/rss/tp/584","color": "#33691e"},  # محیط‌زیست

    # ── صداوسیما (IRIB News) ─────────────────────────────────────────────
    {"name": "صداوسیما",   "url": "https://www.iribnews.ir/fa/rss/7/39","color": "#78350f"},  # محیط‌زیست

    # ── خبرگزاری محیط زیست ایران (محیط‌بان) ─────────────────────────────
    {"name": "محیط‌بان",   "url": "https://www.mohitban.com/fa/rss",    "color": "#064e3b"},

]

# ══════════════════════════════════════════════════════════════════════════════
#  §۵  فیلتر منفی سخت‌گیرانه (BLACKLIST)
#
#  ⚠️  قانون: اگر هر یک از این عبارات در عنوان یا خلاصه خبر یافت شد،
#      خبر بلافاصله و بدون بررسی بیشتر حذف می‌شود.
#
#  ✏️  برای افزودن عبارت ممنوع جدید، آن را به این لیست اضافه کنید.
#      عبارات باید دقیق و کامل باشند (substring matching).
# ══════════════════════════════════════════════════════════════════════════════

BLACKLIST_PHRASES: list[str] = [
    # ── محیط کار و کسب‌وکار (بیشترین خطای مثبت False Positive) ───────────
    "محیط زیست کسب و کار",
    "محیط زیست کسب‌وکار",
    "محیط کار",
    "محیط کاری",
    "محیط شغلی",
    "فضای کسب و کار",
    "اکوسیستم استارتاپی",
    "اکوسیستم فناوری",
    "اکوسیستم کسب‌وکار",
    "اکوسیستم نوآوری",
    "اکوسیستم دیجیتال",
    # ── فضای مجازی و دیجیتال ────────────────────────────────────────────
    "محیط مجازی",
    "فضای مجازی",
    "فضای سایبری",
    "جنگل دیجیتال",
    # ── عبارات سیاسی نامرتبط ────────────────────────────────────────────
    "جنگل موشک",
    "جنگل بتن",
    "طوفان سیاسی",
    "توفان انتخاباتی",
    "حیات وحش بازار",
    "حیات وحش سیاسی",
    "شکارچی گل",
    "شکارچی فرصت",
    # ── ورزش و سرگرمی ───────────────────────────────────────────────────
    "جنگل استادیوم",
    "محیط فوتبال",
    "اکوسیستم ورزش",
    # ── اقتصاد نامرتبط ──────────────────────────────────────────────────
    "محیط رقابتی",
    "محیط اقتصادی",
    "بازار سبز بورس",
    "سهام سبز",
    "رشد سبز بازار",
    # ── پزشکی نامرتبط ───────────────────────────────────────────────────
    "محیط بیمارستانی",
    "محیط درمانی",
    "فضای درمان",
]

# ══════════════════════════════════════════════════════════════════════════════
#  §۶  دسته‌بندی موضوعی تخصصی (بر اساس ۵ معاونت سازمان محیط زیست)
#
#  ساختار: dict با کلید = شناسه دسته
#  هر دسته شامل:
#    - keywords   : کلیدواژه‌های تگ‌گذاری (Whitelist تخصصی)
#    - label      : نام کامل فارسی
#    - short      : نام کوتاه (برای UI)
#    - icon       : آیکون ایموجی
#    - color      : رنگ اصلی (hex)
#    - bg         : رنگ پس‌زمینه (hex)
#
#  ✏️  برای افزودن کلیدواژه جدید به هر حوزه،
#      آن را به لیست keywords آن دسته اضافه کنید.
# ══════════════════════════════════════════════════════════════════════════════

TOPIC_CATEGORIES: dict[str, dict] = {

    # ── الف) محیط زیست انسانی و صنعت ────────────────────────────────────
    "human_industrial": {
        "label": "محیط زیست انسانی و صنعت",
        "short": "هوا و صنعت",
        "icon":  "🏭",
        "color": "#6366f1",
        "bg":    "#eef2ff",
        "keywords": [
            # آلودگی هوا
            "آلودگی هوا", "کیفیت هوا", "شاخص کیفیت هوا", "شاخص آلودگی",
            "AQI", "هوای ناسالم", "هوای آلوده", "معیار آلودگی",
            # سوخت‌های آلاینده
            "مازوت", "مازوت‌سوزی", "سوخت مازوت", "سوخت کثیف", "نفت کوره",
            "گازوئیل آلوده", "بنزین بی‌کیفیت", "سوخت غیراستاندارد",
            # آلاینده‌های صنعتی
            "آلایندگی صنایع", "آلاینده صنعتی", "دودکش کارخانه",
            "فاضلاب صنعتی", "پساب صنعتی", "دفع پسماند صنعتی",
            "پالایشگاه", "پتروشیمی", "ذوب‌آهن",
            # پسماند
            "پسماند", "زباله", "زباله‌سوز", "لندفیل", "دفن زباله",
            "بازیافت", "تفکیک زباله", "جمع‌آوری زباله", "زباله‌گاه",
            "دپوی زباله", "آلودگی پسماند",
            # ارزیابی زیست‌محیطی
            "ارزیابی اثرات زیست‌محیطی", "EIA", "ارزیابی محیط زیستی",
            "گزارش زیست‌محیطی", "مجوز زیست‌محیطی",
            # حمل‌ونقل
            "خودروهای فرسوده", "معاینه فنی", "خودروی آلاینده",
            "موتورسیکلت آلاینده", "حمل‌ونقل سبز", "خودروی برقی",
            "عوارض سبز", "کاهش آلایندگی خودرو",
            # آلودگی‌های دیگر
            "آلودگی صوتی", "آلودگی نوری", "آلودگی الکترومغناطیسی",
            # انرژی (غیر تجدیدپذیر)
            "نیروگاه آلاینده", "نیروگاه ذغال‌سنگ", "انتشار آلاینده نیروگاه",
            # مناطق شهری
            "آلودگی شهری", "آلودگی تهران", "آلودگی اصفهان",
            "آلودگی اراک", "آلودگی خوزستان",
        ],
    },

    # ── ب) تنوع زیستی و حیات وحش ─────────────────────────────────────────
    "biodiversity": {
        "label": "تنوع زیستی و حیات وحش",
        "short": "حیات وحش",
        "icon":  "🐆",
        "color": "#059669",
        "bg":    "#ecfdf5",
        "keywords": [
            # گونه‌های در معرض خطر
            "حیات وحش", "یوزپلنگ", "یوزپلنگ ایرانی", "cheetah",
            "پلنگ", "پلنگ ایرانی", "ببر", "ببر مازندران",
            "گورخر", "گور", "گورخر ایرانی",
            "میش‌مرغ", "خرس قهوه‌ای", "گرگ", "روباه",
            "هوبره", "پرنده هوبره", "عقاب", "لاشخور",
            "کرکس", "فلامینگو", "پلیکان", "حواصیل",
            "سمور", "گربه وحشی", "جبیر",
            # مناطق حفاظتی
            "مناطق چهارگانه", "پارک ملی", "پناهگاه حیات وحش",
            "منطقه حفاظت‌شده", "ذخیره‌گاه زیست‌کره",
            "منطقه ممنوعه شکار", "زیستگاه گونه",
            "کریدور حیات وحش",
            # تهدیدها
            "شکارچی", "شکار غیرمجاز", "صید غیرمجاز",
            "قاچاق حیوانات", "قاچاق گونه", "تاکسیدرمی",
            "گونه مهاجم", "گونه مهاجم بیگانه",
            "مسمومیت حیوانات", "طعمه‌گذاری", "سم‌پاشی غیرمجاز",
            # بیماری‌ها
            "آنفلوانزا پرندگان", "آنفلوانزای فوق حاد پرندگان",
            "بیماری حیوانات وحشی", "وبای پرندگان",
            # تنوع زیستی
            "تنوع زیستی", "گونه در معرض خطر", "گونه انقراض‌یافته",
            "انقراض", "نزدیک به انقراض", "فهرست قرمز",
            "زیستگاه", "اکوسیستم جنگلی", "اکوسیستم مرتعی",
            "جنگل هیرکانی", "جنگل زاگرس", "جنگل گلستان",
            # گیاهان
            "گیاهان دارویی", "گیاه بومی", "گیاه در معرض خطر",
            "جنگل‌های بلوط", "درختان کهنسال",
            # محیط‌بان
            "محیط‌بان", "محیط بان", "یگان حفاظت",
            "گشت محیط زیست", "پاسدار طبیعت",
        ],
    },

    # ── ج) تالاب‌ها، دریا و منابع آب ─────────────────────────────────────
    "wetlands_marine": {
        "label": "تالاب‌ها، دریا و منابع آب",
        "short": "آب و تالاب",
        "icon":  "💧",
        "color": "#0284c7",
        "bg":    "#e0f2fe",
        "keywords": [
            # تالاب‌ها (اسامی دقیق تالاب‌های ایران)
            "تالاب", "تالاب‌ها", "حقابه",
            "دریاچه ارومیه", "ارومیه",
            "تالاب انزلی", "انزلی",
            "هورالعظیم", "هور العظیم",
            "هامون", "هامون هیرمند",
            "شادگان", "تالاب شادگان",
            "گاوخونی", "تالاب گاوخونی",
            "میانکاله", "تالاب میانکاله",
            "پریشان", "تالاب پریشان",
            "بختگان", "تالاب بختگان",
            "امیرکلایه", "لپوی", "چغاخور",
            # دریاها و خلیج
            "دریای خزر", "خزر", "بحر خزر",
            "خلیج فارس", "دریای عمان",
            "آبسنگ مرجانی", "مرجان", "صخره مرجانی",
            # آلودگی دریا
            "کشند قرمز", "جلبک سمی",
            "آلودگی نفتی دریا", "نشت نفت دریا",
            "آلودگی دریا", "زباله دریایی",
            # بحران آب
            "خشکسالی", "بحران آب", "کمبود آب", "کم‌آبی",
            "تنش آبی", "فشار آبی",
            "آب زیرزمینی", "سفره آب زیرزمینی", "آبخوان",
            "افت سطح آب", "بهره‌برداری بیش از حد آب",
            # آب‌های سطحی
            "رودخانه", "دبی رودخانه", "خشک شدن رودخانه",
            "سد", "رهاسازی آب", "آب پشت سد",
            "احیای رودخانه", "آبدهی رودخانه",
            # مصرف آب
            "آب شرب", "آب آشامیدنی", "کیفیت آب",
            "فاضلاب شهری", "تصفیه‌خانه", "تصفیه فاضلاب",
            "بازچرخانی آب", "صرفه‌جویی آب",
            # صیادی
            "صید ماهی", "صیادی", "ذخایر ماهی",
            "مدیریت شیلات", "دام‌گستری دریایی",
        ],
    },

    # ── د) تغییر اقلیم، خاک و مخاطرات ───────────────────────────────────
    "climate_soil": {
        "label": "تغییر اقلیم، خاک و مخاطرات",
        "short": "اقلیم و خاک",
        "icon":  "🌡️",
        "color": "#d97706",
        "bg":    "#fffbeb",
        "keywords": [
            # تغییر اقلیم
            "تغییرات اقلیمی", "تغییر اقلیم", "گرمایش جهانی",
            "بحران اقلیمی", "فاجعه اقلیمی", "گرمای زمین",
            "دمای کره زمین", "افزایش دما",
            # گازهای گلخانه‌ای
            "گازهای گلخانه‌ای", "انتشار کربن", "ردپای کربن",
            "دی اکسید کربن", "CO2", "متان", "لایه ازن",
            "پروتکل کیوتو", "توافق پاریس", "COP",
            # فرونشست
            "فرونشست", "فرونشست زمین", "نشست زمین",
            "فرونشست تهران", "فرونشست دشت",
            # ریزگرد و گردوغبار
            "ریزگرد", "گردوغبار", "طوفان گرد و خاک",
            "کانون گردوغبار", "بادهای ۱۲۰ روزه",
            "گرد و خاک خوزستان", "گرد و خاک سیستان",
            # آتش‌سوزی
            "آتش‌سوزی جنگل", "حریق جنگل", "آتش جنگل",
            "آتش‌سوزی مراتع", "آتش مراتع",
            "آتش‌سوزی اهواز", "آتش‌سوزی هورالعظیم",
            # جنگل‌های ملی
            "جنگل‌های زاگرس", "جنگل‌های هیرکانی",
            "جنگل‌های شمال", "بلوط‌های زاگرس",
            "خشکیدگی جنگل", "زوال بلوط",
            # خاک و بیابان
            "بیابان‌زایی", "فرسایش خاک", "کویر",
            "شن روان", "ریگ روان", "بیابان",
            "تثبیت ریگ", "تثبیت شن",
            # انرژی تجدیدپذیر
            "انرژی تجدیدپذیر", "انرژی خورشیدی", "پنل خورشیدی",
            "توربین بادی", "نیروگاه بادی", "نیروگاه خورشیدی",
            "انرژی پاک", "انرژی سبز",
            # توسعه پایدار
            "توسعه پایدار", "اقتصاد سبز", "اقتصاد چرخشی",
            "کاهش کربن", "خنثی‌سازی کربن", "جنگلکاری",
            # مخاطرات طبیعی
            "سیل", "توفان", "بارش غیرعادی", "خشک‌سالی شدید",
            # کاشت درخت
            "کاشت درخت", "درختکاری", "جنگلداری",
        ],
    },

    # ── هـ) حکمرانی، حقوقی و محیط‌بانی ───────────────────────────────────
    "governance": {
        "label": "حکمرانی، حقوقی و محیط‌بانی",
        "short": "حکمرانی",
        "icon":  "⚖️",
        "color": "#7c3aed",
        "bg":    "#f5f3ff",
        "keywords": [
            # سازمان حفاظت محیط زیست
            "سازمان حفاظت محیط زیست", "سازمان محیط زیست",
            "رئیس سازمان محیط زیست", "معاون محیط زیست",
            "اداره کل محیط زیست", "دفتر محیط زیست",
            "سازمان جنگل‌ها", "سازمان منابع طبیعی",
            # محیط‌بان و یگان حفاظت
            "محیط‌بان", "محیط بان", "یگان حفاظت",
            "شهادت محیط‌بان", "کشته شدن محیط‌بان",
            "مجروح شدن محیط‌بان", "درگیری محیط‌بان",
            "گشت محیط زیست", "عملیات یگان",
            # جرایم زیست‌محیطی
            "جرایم زیست‌محیطی", "جریمه زیست‌محیطی",
            "دادگاه محیط زیست", "محکومیت زیست‌محیطی",
            "پرونده زیست‌محیطی", "شکایت زیست‌محیطی",
            # تخلفات ساخت‌وساز
            "جنگل‌خواری", "کوه‌خواری", "دریاخواری",
            "ساحل‌خواری", "تخریب جنگل",
            "تغییر کاربری اراضی", "تصرف اراضی",
            "قلع و قمع درختان", "قطع درخت غیرمجاز",
            # قانون‌گذاری
            "قوانین محیط زیست", "قانون هوای پاک",
            "لایحه محیط زیست", "طرح محیط زیست",
            "فراکسیون محیط زیست", "کمیسیون محیط زیست",
            "مجلس محیط زیست",
            # سازمان‌های مردم‌نهاد
            "سمن‌های محیط زیستی", "NGO محیط زیست",
            "فعالان محیط زیست", "جامعه مدنی زیست‌محیطی",
            # دیپلماسی
            "دیپلماسی محیط زیست", "توافق بین‌المللی",
            "کنوانسیون محیط زیست", "پروتکل بین‌المللی",
            "همکاری منطقه‌ای محیط زیست",
            # بودجه
            "بودجه محیط زیست", "اعتبارات محیط زیست",
            "صندوق محیط زیست", "منابع مالی محیط زیست",
            # ممنوعیت‌ها
            "ممنوعیت شکار", "فصل شکار", "فصل صید",
            "توقف عملیات معدنی", "تعلیق مجوز",
        ],
    },
}

# ══════════════════════════════════════════════════════════════════════════════
#  §۷  کلیدواژه‌های سراسری (Global Whitelist)
#      فیلتر اولیه قبل از دسته‌بندی تخصصی.
#      خبر باید حداقل یکی از این کلیدواژه‌ها را داشته باشد.
# ══════════════════════════════════════════════════════════════════════════════

# این لیست به صورت خودکار از TOPIC_CATEGORIES ساخته می‌شود
# + کلیدواژه‌های عمومی تکمیلی
_AUTO_WHITELIST: list[str] = [
    kw
    for cat_data in TOPIC_CATEGORIES.values()
    for kw in cat_data["keywords"]
]

GLOBAL_WHITELIST: list[str] = _AUTO_WHITELIST + [
    # ── کلیدواژه‌های عمومی تکمیلی (همه حوزه‌ها) ─────────────────────────
    "محیط زیست",
    "محیط‌زیست",
    "زیست‌محیطی",
    "زیست محیطی",
    "طبیعت",
    "منابع طبیعی",
    "اقلیم",
    "آب و هوا",
    "حفاظت از طبیعت",
    "حفظ محیط زیست",
    "حفاظت محیط زیست",
    "سبز",        # در ترکیباتی مثل «فناوری سبز»
    "اکو",        # در ترکیباتی مثل «اکوتوریسم»
    "اکوتوریسم",
    "طبیعت‌گردی",
]

# ══════════════════════════════════════════════════════════════════════════════
#  §۸  کلیدواژه‌های تشخیص بحران و هشدار فوری (CRITICAL DETECTION)
#
#  ⚠️  اگر هر یک از این کلیدواژه‌ها در عنوان یا خلاصه خبر یافت شد،
#      فیلد is_critical = True ثبت می‌شود.
#      این اخبار در داشبورد با بج قرمز و انیمیشن ضربان نمایش داده می‌شوند.
#
#  ✏️  برای افزودن کلیدواژه بحرانی جدید، آن را به این لیست اضافه کنید.
# ══════════════════════════════════════════════════════════════════════════════

CRITICAL_TRIGGERS: list[str] = [
    # ── وضعیت اضطراری ────────────────────────────────────────────────────
    "بحران",
    "فوق‌العاده",
    "اورژانسی",
    "اضطراری",
    "فوری",
    "اورژانس زیست‌محیطی",
    # ── تهدید جانی ───────────────────────────────────────────────────────
    "شهادت",
    "شهادت محیط‌بان",
    "کشته شدن محیط‌بان",
    "مجروح شدن محیط‌بان",
    "درگیری مسلحانه",
    "تیراندازی",
    # ── آلودگی شدید ──────────────────────────────────────────────────────
    "خطرناک",
    "خطر جدی",
    "وضعیت خطرناک",
    "هشدار قرمز",
    "وضعیت قرمز",
    "کد قرمز",
    "هوای خطرناک",
    "آلودگی شدید",
    "مازوت",           # مازوت‌سوزی یک هشدار فوری است
    # ── بلایای طبیعی ─────────────────────────────────────────────────────
    "آتش‌سوزی گسترده",
    "حریق گسترده",
    "سیل ویرانگر",
    "سیل بزرگ",
    # ── تعطیلی‌ها ─────────────────────────────────────────────────────────
    "تعطیلی مدارس",
    "تعطیلی اضطراری",
    "تعطیلی به خاطر آلودگی",
    # ── مرگ حیوانات ──────────────────────────────────────────────────────
    "تلف شدن",
    "مرگ دسته‌جمعی",
    "تلفات انبوه",
    "کشتار",
    # ── نشت‌ها ───────────────────────────────────────────────────────────
    "نشت نفت",
    "نشت مواد شیمیایی",
    "نشت گاز سمی",
    "آلودگی اضطراری",
    # ── خشکیدگی کامل ──────────────────────────────────────────────────────
    "خشک شدن کامل",
    "خشکی کامل تالاب",
    "خشکی دریاچه",
    # ── انقراض قریب‌الوقوع ───────────────────────────────────────────────
    "انقراض قریب‌الوقوع",
    "آخرین نمونه",
    "آخرین فرد",
]

# ══════════════════════════════════════════════════════════════════════════════
#  §۹  متادیتای دسته‌بندی (بدون keywords — برای JSON خروجی و UI)
# ══════════════════════════════════════════════════════════════════════════════

CATEGORY_META_FOR_JSON: list[dict] = [
    {
        "id":    cat_id,
        "label": cat_data["label"],
        "short": cat_data["short"],
        "icon":  cat_data["icon"],
        "color": cat_data["color"],
        "bg":    cat_data["bg"],
    }
    for cat_id, cat_data in TOPIC_CATEGORIES.items()
]

# ══════════════════════════════════════════════════════════════════════════════
#  §۱۰  توابع کمکی (Utilities)
# ══════════════════════════════════════════════════════════════════════════════

def normalize_persian(text: str) -> str:
    """
    نرمال‌سازی کامل متن فارسی برای یکپارچه‌سازی جستجوی کلیدواژه.

    عملیات انجام‌شده:
    ۱. تبدیل 'ي' عربی  ←  'ی' فارسی
    ۲. تبدیل 'ك' عربی  ←  'ک' فارسی
    ۳. حذف کاراکترهای کنترلی نامرئی (Zero-Width Non-Joiner و مشابه)
    ۴. یکپارچه‌سازی نیم‌فاصله‌های مضاعف
    ۵. حذف فاصله‌های اضافی

    این تابع مهم‌ترین تضمین دقت فیلتر است زیرا برخی خبرگزاری‌ها
    از کیبورد عربی و برخی از فارسی استفاده می‌کنند.
    """
    if not text:
        return ""

    # تبدیل حروف عربی به فارسی
    text = text.replace("ي", "ی")
    text = text.replace("ك", "ک")
    text = text.replace("ة", "ه")    # تاء مربوطه → ه
    text = text.replace("ؤ", "و")    # واو عربی
    text = text.replace("إ", "ا")    # الف با زیر
    text = text.replace("أ", "ا")    # الف با بالا
    text = text.replace("آ", "آ")    # یکپارچه‌سازی آ

    # حذف کاراکترهای نامرئی (به جز نیم‌فاصله استاندارد U+200C)
    text = re.sub(r"[\u200b\u200d\u200e\u200f\ufeff\u00ad]", "", text)

    # یکپارچه‌سازی نیم‌فاصله‌های مضاعف
    text = re.sub(r"\u200c{2,}", "\u200c", text)

    # حذف فاصله‌های اضافی
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = text.strip()

    return text


def clean_html_to_text(raw_html: str) -> str:
    """
    حذف کامل تگ‌های HTML و برگرداندن متن خالص.
    حداکثر SUMMARY_MAX_LEN کاراکتر برمی‌گرداند.
    """
    if not raw_html:
        return ""
    soup = BeautifulSoup(raw_html, "lxml")
    # حذف تگ‌های اسکریپت و استایل
    for tag in soup(["script", "style", "meta", "link"]):
        tag.decompose()
    text = soup.get_text(separator=" ", strip=True)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:SUMMARY_MAX_LEN]


def unix_now() -> int:
    """زمان فعلی (UTC) به صورت Unix timestamp بر حسب ثانیه."""
    return int(time.time())


def gregorian_to_shamsi(dt: datetime) -> str:
    """
    تبدیل datetime میلادی (UTC) به رشته تاریخ شمسی فارسی.
    خروجی نمونه: «۱۴۰۵/۰۹/۲۲ ۱۴:۳۰»
    """
    jdt    = jdatetime.datetime.fromgregorian(datetime=dt)
    result = jdt.strftime("%Y/%m/%d %H:%M")
    # تبدیل اعداد لاتین به فارسی
    return result.translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))


def get_shamsi_now() -> str:
    """تاریخ و ساعت شمسی لحظه اجرا (UTC)."""
    return gregorian_to_shamsi(datetime.now(timezone.utc))


def build_unique_id(url: str, title: str) -> str:
    """
    ساخت شناسه MD5 یکتا برای جلوگیری از ثبت خبر تکراری.
    اولویت: URL → عنوان
    """
    key = url.strip() if url.strip() else title.strip()
    return hashlib.md5(key.encode("utf-8")).hexdigest()


def build_http_session() -> requests.Session:
    """
    ساخت Session با Retry خودکار (۳ بار) و backoff تصاعدی.
    مقاوم در برابر خطاهای موقت شبکه و سرور.
    """
    session = requests.Session()
    retry = Retry(
        total              = 3,
        backoff_factor     = 2.0,          # ۲، ۴، ۸ ثانیه صبر
        status_forcelist   = [429, 500, 502, 503, 504],
        allowed_methods    = ["GET"],
        raise_on_status    = False,
    )
    adapter = HTTPAdapter(max_retries=retry, pool_maxsize=20)
    session.mount("https://", adapter)
    session.mount("http://",  adapter)
    return session

# ══════════════════════════════════════════════════════════════════════════════
#  §۱۱  موتور فیلترینگ سه‌مرحله‌ای
# ══════════════════════════════════════════════════════════════════════════════

def _check_blacklist(combined: str) -> bool:
    """
    مرحله ۱: بررسی فیلتر منفی.
    اگر هر عبارت ممنوع یافت شد → False (خبر باید حذف شود).
    combined باید از قبل normalize_persian شده باشد.
    """
    for phrase in BLACKLIST_PHRASES:
        if normalize_persian(phrase) in combined:
            return False    # ← خبر ممنوع است
    return True             # ← پاک است


def _check_global_whitelist(combined: str) -> bool:
    """
    مرحله ۲: بررسی فیلتر مثبت کلی.
    باید حداقل ۱ کلیدواژه کلی داشته باشد.
    combined باید از قبل normalize_persian شده باشد.
    """
    for kw in GLOBAL_WHITELIST:
        if normalize_persian(kw) in combined:
            return True     # ← خبر مرتبط است
    return False            # ← خبر نامرتبط است


def classify_topics(title: str, summary: str) -> list[str]:
    """
    مرحله ۳: دسته‌بندی موضوعی خودکار.
    یک خبر می‌تواند به چند دسته تعلق داشته باشد.
    اگر هیچ دسته‌ای تشخیص داده نشد، به «حکمرانی» نسبت داده می‌شود.
    """
    combined = normalize_persian(f"{title} {summary}")
    detected: list[str] = []

    for cat_id, cat_data in TOPIC_CATEGORIES.items():
        for kw in cat_data["keywords"]:
            if normalize_persian(kw) in combined:
                detected.append(cat_id)
                break           # هر دسته حداکثر یک بار اضافه می‌شود

    return detected if detected else ["governance"]


def detect_critical(title: str, summary: str) -> bool:
    """
    مرحله ۴: تشخیص بحران و هشدار فوری.
    True اگر خبر شامل حداقل یک کلیدواژه اورژانسی باشد.
    """
    combined = normalize_persian(f"{title} {summary}")
    return any(
        normalize_persian(trigger) in combined
        for trigger in CRITICAL_TRIGGERS
    )


def is_valid_news(title: str, summary: str) -> bool:
    """
    تابع کمکی ترکیبی: بررسی کامل اعتبار خبر (Blacklist + Whitelist).
    True اگر خبر معتبر و مرتبط با محیط زیست باشد.
    """
    combined = normalize_persian(f"{title} {summary}")
    return _check_blacklist(combined) and _check_global_whitelist(combined)

# ══════════════════════════════════════════════════════════════════════════════
#  §۱۲  دریافت و پردازش هر فید RSS
# ══════════════════════════════════════════════════════════════════════════════

def fetch_single_feed(
    session    : requests.Session,
    source_cfg : dict[str, str],
) -> list[NewsItem]:
    """
    دریافت یک فید RSS، فیلتر کردن اخبار و برگرداندن لیست NewsItem.

    هر فید در یک try-except مجزا پردازش می‌شود:
    قطع بودن یک خبرگزاری باعث توقف کل برنامه نمی‌شود.

    پارامترها:
      session    : Session دارای Retry خودکار
      source_cfg : دیکشنری حاوی name، url، color
    """
    source_name  = source_cfg["name"]
    source_url   = source_cfg["url"]
    source_color = source_cfg.get("color", "#064e3b")
    results      : list[NewsItem] = []

    try:
        print(f"  🔄 [{source_name}] ← {source_url}")

        response = session.get(
            source_url,
            headers = BROWSER_HEADERS,
            timeout = REQUEST_TIMEOUT,
        )
        response.raise_for_status()

        # ── پارس فید ───────────────────────────────────────────────────────
        feed = feedparser.parse(response.content)

        if not feed.entries:
            print(f"  ⚠️  [{source_name}] فید خالی یا غیرقابل پارس.")
            return []

        # ── پردازش هر entry ─────────────────────────────────────────────────
        for entry in feed.entries:
            try:
                # ── استخراج عنوان ──────────────────────────────────────────
                raw_title = getattr(entry, "title", "") or ""
                title     = normalize_persian(raw_title)
                if not title:
                    continue    # ← خبر بدون عنوان رد می‌شود

                # ── استخراج خلاصه ──────────────────────────────────────────
                raw_summary = ""
                if hasattr(entry, "summary") and entry.summary:
                    raw_summary = entry.summary
                elif hasattr(entry, "description") and entry.description:
                    raw_summary = entry.description
                elif hasattr(entry, "content") and entry.content:
                    raw_summary = entry.content[0].get("value", "")

                summary = normalize_persian(clean_html_to_text(raw_summary))

                # ── فیلترینگ سه‌مرحله‌ای ────────────────────────────────────
                if not is_valid_news(title, summary):
                    continue    # ← خبر نامرتبط یا ممنوع رد می‌شود

                # ── استخراج لینک ───────────────────────────────────────────
                link = getattr(entry, "link", "") or ""

                # ── استخراج تاریخ انتشار ───────────────────────────────────
                pub_timestamp = unix_now()          # پیش‌فرض: زمان فعلی
                pub_shamsi    = get_shamsi_now()

                if hasattr(entry, "published_parsed") and entry.published_parsed:
                    try:
                        pub_dt        = datetime(
                            *entry.published_parsed[:6],
                            tzinfo=timezone.utc
                        )
                        pub_timestamp = int(pub_dt.timestamp())
                        pub_shamsi    = gregorian_to_shamsi(pub_dt)
                    except (ValueError, TypeError, OverflowError):
                        pass    # در صورت خطا از مقادیر پیش‌فرض استفاده می‌شود

                # ── دسته‌بندی موضوعی ────────────────────────────────────────
                categories  = classify_topics(title, summary)
                is_critical = detect_critical(title, summary)

                # ── ساخت NewsItem نهایی ─────────────────────────────────────
                news_item: NewsItem = {
                    "id":           build_unique_id(link, title),
                    "title":        title,
                    "link":         link,
                    "summary":      summary,
                    "source":       source_name,
                    "source_color": source_color,
                    "published":    pub_shamsi,
                    "timestamp":    pub_timestamp,
                    "categories":   categories,
                    "is_critical":  is_critical,
                }
                results.append(news_item)

            except Exception as item_error:
                # خطای یک آیتم باعث توقف بقیه نمی‌شود
                print(f"  ⚠️  [{source_name}] خطا در آیتم: {item_error}")
                continue

        success_count = len(results)
        emoji = "✅" if success_count > 0 else "📭"
        print(f"  {emoji} [{source_name}] → {success_count} خبر مرتبط")

    # ── مدیریت انواع خطاهای شبکه ───────────────────────────────────────────
    except requests.exceptions.Timeout:
        print(f"  ⏱️  [{source_name}] Timeout ({REQUEST_TIMEOUT}s) — رد شد.")

    except requests.exceptions.ConnectionError as e:
        print(f"  🔌 [{source_name}] خطای اتصال: {type(e).__name__} — رد شد.")

    except requests.exceptions.HTTPError as e:
        status = e.response.status_code if e.response else "N/A"
        print(f"  🚫 [{source_name}] HTTP {status} — رد شد.")

    except requests.exceptions.TooManyRedirects:
        print(f"  🔄 [{source_name}] تعداد بازارسال بیش از حد — رد شد.")

    except Exception as unknown_error:
        print(f"  ❌ [{source_name}] خطای ناشناخته: "
              f"{type(unknown_error).__name__}: {unknown_error}")

    return results

# ══════════════════════════════════════════════════════════════════════════════
#  §۱۳  تولید متادیتای آماری برای داشبورد و نمودارها
# ══════════════════════════════════════════════════════════════════════════════

def compute_statistics(articles: list[NewsItem]) -> dict:
    """
    محاسبه آمار جامع برای KPI Cards، نمودار دونات و نمودار ستونی داشبورد.

    خروجی:
      total_count           : کل اخبار در پایگاه داده
      critical_count        : اخبار بحرانی/فوری
      last24h_count         : اخبار ۲۴ ساعت گذشته
      top_category_24h      : پرتکرارترین حوزه در ۲۴ ساعت اخیر
      category_distribution : توزیع موضوعی (برای نمودار دونات)
      source_distribution   : سهم خبرگزاری‌ها (برای نمودار ستونی)
    """
    now_ts   = unix_now()
    cutoff24 = now_ts - 86_400          # ۲۴ ساعت = ۸۶۴۰۰ ثانیه

    # ── شمارش‌های اصلی ─────────────────────────────────────────────────────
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
            "label": TOPIC_CATEGORIES[cat_id]["label"],
            "short": TOPIC_CATEGORIES[cat_id]["short"],
            "icon":  TOPIC_CATEGORIES[cat_id]["icon"],
            "color": TOPIC_CATEGORIES[cat_id]["color"],
            "bg":    TOPIC_CATEGORIES[cat_id]["bg"],
            "count": cat_counts.get(cat_id, 0),
        }
        for cat_id in TOPIC_CATEGORIES
    ]
    # مرتب‌سازی نزولی بر اساس تعداد
    category_distribution.sort(key=lambda x: x["count"], reverse=True)

    # ── توزیع منابع ────────────────────────────────────────────────────────
    src_counts : dict[str, int] = defaultdict(int)
    src_colors : dict[str, str] = {}
    for art in articles:
        src_counts[art["source"]] += 1
        src_colors[art["source"]]  = art.get("source_color", "#064e3b")

    source_distribution = sorted(
        [
            {
                "name":  name,
                "count": count,
                "color": src_colors[name],
            }
            for name, count in src_counts.items()
        ],
        key=lambda x: x["count"],
        reverse=True,
    )

    # ── پرتکرارترین حوزه در ۲۴ ساعت ───────────────────────────────────────
    cat_counts_24: dict[str, int] = defaultdict(int)
    for art in articles:
        if art["timestamp"] >= cutoff24:
            for cat in art["categories"]:
                cat_counts_24[cat] += 1

    top_category_24h = "اطلاعات کافی نیست"
    if cat_counts_24:
        top_id           = max(cat_counts_24, key=lambda k: cat_counts_24[k])
        top_category_24h = (
            f"{TOPIC_CATEGORIES[top_id]['icon']} "
            f"{TOPIC_CATEGORIES[top_id]['short']} "
            f"({cat_counts_24[top_id]} خبر)"
        )

    return {
        "total_count":           total_count,
        "critical_count":        critical_count,
        "last24h_count":         last24_count,
        "top_category_24h":      top_category_24h,
        "category_distribution": category_distribution,
        "source_distribution":   source_distribution,
    }

# ══════════════════════════════════════════════════════════════════════════════
#  §۱۴  ذخیره‌سازی نهایی در news_data.json
# ══════════════════════════════════════════════════════════════════════════════

def persist_to_json(articles: list[NewsItem]) -> None:
    """
    مراحل نهایی:
    ① حذف اخبار تکراری (بر اساس شناسه MD5)
    ② مرتب‌سازی نزولی بر اساس timestamp (جدیدترین اول)
    ③ کوتاه کردن به MAX_NEWS_COUNT
    ④ محاسبه آمار
    ⑤ نوشتن در news_data.json با encoding UTF-8
    """
    # ① حذف تکراری‌ها
    seen     : set[str]        = set()
    unique   : list[NewsItem]  = []
    for art in articles:
        if art["id"] not in seen:
            seen.add(art["id"])
            unique.append(art)

    # ② مرتب‌سازی
    unique.sort(key=lambda x: x.get("timestamp", 0), reverse=True)

    # ③ کوتاه کردن
    unique = unique[:MAX_NEWS_COUNT]

    # ④ آمار
    stats = compute_statistics(unique)

    # ⑤ ساخت خروجی نهایی
    output = {
        "schema_version" : "5.0",
        "last_updated"   : get_shamsi_now(),
        "generated_at"   : unix_now(),
        "statistics"     : stats,
        "category_meta"  : CATEGORY_META_FOR_JSON,
        "news"           : unique,
    }

    with open(OUTPUT_FILE, "w", encoding="utf-8") as fp:
        json.dump(output, fp, ensure_ascii=False, indent=2)

    print(
        f"\n  ✅ ذخیره موفق: {len(unique)} خبر → {OUTPUT_FILE}\n"
        f"  📊 بحرانی: {stats['critical_count']} | "
        f"۲۴ ساعته: {stats['last24h_count']} | "
        f"پرتکرار: {stats['top_category_24h']}"
    )

# ══════════════════════════════════════════════════════════════════════════════
#  §۱۵  نقطه شروع برنامه (Entry Point)
# ══════════════════════════════════════════════════════════════════════════════

def main() -> None:
    """
    جریان اصلی اجرا:
    ① نمایش اطلاعات اجرا
    ② ساخت Session HTTP
    ③ حلقه دریافت همه فیدها
    ④ ذخیره‌سازی نهایی
    """
    separator = "═" * 70

    print(separator)
    print("🌿  سامانه هوشمند رصد استراتژیک محیط زیست ایران")
    print(f"📋  نسخه: ۵.۰  |  تاریخ: ۲۲ آذر ۱۴۰۵  |  Python 3.12+")
    print(f"⏰  زمان شروع: {get_shamsi_now()}")
    print(f"📡  تعداد منابع خبری: {len(RSS_SOURCES)} فید")
    print(f"🔑  حوزه‌های تخصصی: {len(TOPIC_CATEGORIES)} حوزه")
    print(f"🚫  کلیدواژه‌های ممنوع: {len(BLACKLIST_PHRASES)}")
    print(f"✅  کلیدواژه‌های مثبت: {len(GLOBAL_WHITELIST)}")
    print(f"🚨  کلیدواژه‌های بحران: {len(CRITICAL_TRIGGERS)}")
    print(separator)

    session      : requests.Session = build_http_session()
    all_articles : list[NewsItem]   = []

    # ── حلقه اصلی دریافت فیدها ───────────────────────────────────────────
    for idx, source_config in enumerate(RSS_SOURCES, start=1):
        print(f"\n[{idx:02d}/{len(RSS_SOURCES):02d}] {source_config['name']}")
        fetched = fetch_single_feed(session, source_config)
        all_articles.extend(fetched)

    # ── گزارش میانی ───────────────────────────────────────────────────────
    print(f"\n{separator}")
    print(f"📰 کل اخبار پیش از پاکسازی: {len(all_articles)}")

    # ── ذخیره‌سازی ────────────────────────────────────────────────────────
    persist_to_json(all_articles)

    print(f"\n🎉  عملیات با موفقیت پایان یافت — {get_shamsi_now()}")
    print(separator)


if __name__ == "__main__":
    main()
