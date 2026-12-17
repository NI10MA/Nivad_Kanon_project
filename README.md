# سامانه مدیریت کانون دانش‌آموزی (Nivad Kanon)

سامانه یکپارچه مدیریت دوره‌های آموزشی، مربیان، رزرو سالن‌ها، رزرو خوابگاه، قراردادهای آنلاین، درگاه پرداخت و پوز محلی، اقساط، تخفیف‌ها، پیامک و گزارش‌گیری شمسی (توسعه‌یافته با Django 5، Python، MySQL و HTML/CSS/JS).

---

## ۱. پیش‌نیازها
- Python 3.10 یا بالاتر
- MySQL 8.0+ (یا MariaDB 10.6+)
- مرورگر مدرن (Chrome / Edge / Firefox)

---

## ۲. راهنمای نصب و اجرا در Windows PowerShell

```powershell
# ۱) ورود به پوشه بک‌اند
cd backend

# ۲) ساخت و فعال‌سازی محیط مجازی
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# ۳) نصب وابستگی‌ها
pip install -r requirements.txt

# ۴) ساخت فایل تنظیمات محیطی از روی نمونه
Copy-Item .env.example .env
# سپس فایل backend\.env را باز کرده و DB_PASSWORD و سایر مقادیر را تنظیم کنید.

# ۵) اجرای Migrationهای دیتابیس
python manage.py check
python manage.py migrate

# ۶) ساخت کاربر ارشد (Superuser / مدیر کل سامانه)
python manage.py createsuperuser

# ۷) اجرای سرور محلی
python manage.py runserver 127.0.0.1:8000
```

پس از اجرا:
- پرتال اصلی: `http://127.0.0.1:8000/`
- سایت کانون: `http://127.0.0.1:8000/kanon/`
- پنل مدیریت سازمانی: `http://127.0.0.1:8000/dashboard/`
- پنل ادمین جنگو: `http://127.0.0.1:8000/admin/`

---

## ۳. تنظیم MySQL و امنیت رمز دیتابیس

- رمز دیتابیس به‌هیچ‌وجه در سورس کد قرار ندارد و صرفاً از متغیر محیطی `DB_PASSWORD` در `backend/.env` خوانده می‌شود.
- اگر `DB_ENGINE=mysql` باشد و `DB_PASSWORD` تنظیم نشده باشد، برنامه با خطای صریح متوقف می‌شود.
- برای ساخت دیتابیس و کاربر در MySQL:

```sql
CREATE DATABASE nivad_kanon CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'nivad_user'@'127.0.0.1' IDENTIFIED BY 'STRONG_PASSWORD_HERE';
GRANT ALL PRIVILEGES ON nivad_kanon.* TO 'nivad_user'@'127.0.0.1';
FLUSH PRIVILEGES;
```

- برای اجرای سریع تست‌های محلی بدون MySQL می‌توانید موقتاً `DB_ENGINE=sqlite` را در محیط تست تنظیم کنید.

---

## ۴. تنظیم درگاه پرداخت و فعال/غیرفعال‌کردن Sandbox

- **حالت توسعه (Sandbox):** صرفاً زمانی فعال است که هم‌زمان `DJANGO_DEBUG=1` و `PAYMENT_SANDBOX=1` باشد.
- **حالت عملیاتی (Production):** با تنظیم `DJANGO_DEBUG=0` یا `PAYMENT_SANDBOX=0`، مسیر پرداخت آزمایشی (`/api/payments/sandbox/...`) به‌صورت قطعی با خطای `403` مسدود می‌شود و هیچ تراکنش آزمایشی قابل تکمیل نیست.
- برای اتصال به درگاه واقعی (زرین‌پال، زیبال یا آیدی‌پی)، مقادیر زیر را در `backend/.env` تنظیم کنید:

```env
DJANGO_DEBUG=0
DJANGO_SECRET_KEY=<کلید-تصادفی-طولانی>
DJANGO_ALLOWED_HOSTS=yourdomain.ir,www.yourdomain.ir
DJANGO_CSRF_TRUSTED_ORIGINS=https://yourdomain.ir,https://www.yourdomain.ir

PAYMENT_GATEWAY_PROVIDER=zarinpal
PAYMENT_MERCHANT_ID=<کد-مرچنت-واقعی>
PAYMENT_CALLBACK_BASE_URL=https://yourdomain.ir
PAYMENT_SANDBOX=0
```

---

## ۵. ساختار نقش‌ها و مجوزها (RBAC)

| نقش (`access_level`) | عنوان فارسی | سطح اختیارات کلیدی |
|---|---|---|
| `kanon_manager` | مدیر کانون | تأیید نهایی رزروها و قراردادها، مدیریت کامل مالی و پوز محلی، قسط‌بندی، تأیید تخفیف مستقیم **حداکثر تا ۲۰٪**، قرارداد مربیان، مدیریت نقش کاربران، حذف سوابق |
| `district1_admin_expert` | کارشناس اداری ناحیه ۱ | دسترسی نظارتی (فقط خواندنی) بر بخش‌های عملیاتی و مالی، دسترسی کامل به تمام گزارشات عملکردی و مالی (CSV/PDF) و عملکرد مربیان، **تنها نقش مجاز برای تأیید تخفیف‌های بیش از ۲۰٪** |
| `expert` | کارشناس کانون | عملیات اجرایی روزمره (دوره‌ها، ثبت‌نام، حضور و غیاب، مربیان، ثبت/ارجاع تخفیف، پیامک، خلاصه مالی محدود)؛ بدون دسترسی به تعیین نقش کاربران، عملیات مالی/پوز و تأیید نهایی |
| `student` | دانش‌آموز / کاربر عمومی | دسترسی به پرتال عمومی و پنل دانش‌آموزی؛ بدون هرگونه دسترسی به پنل مدیریت |

- در پنل ادمین جنگو (`ProfileAdmin`)، تغییر `access_level` و حذف پروفایل صرفاً برای `Superuser` مجاز است و امکان ارتقای غیرمجاز سطح دسترسی وجود ندارد.

---

## ۶. اجرای تست‌ها و بررسی سلامت کد

```powershell
cd backend
.\.venv\Scripts\Activate.ps1

# بررسی پیکربندی جنگو
python manage.py check

# بررسی هماهنگی مدل‌ها و Migrationها
python manage.py makemigrations --check --dry-run

# اجرای تست‌های امنیتی و عملکردی (با SQLite برای سرعت و ایزوله‌بودن)
$env:DB_ENGINE="sqlite"
python manage.py test core -v 2

# بررسی تمیزی تغییرات Git
cd ..
git diff --check
```