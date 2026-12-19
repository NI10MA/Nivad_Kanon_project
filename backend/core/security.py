"""لایه امنیتی سامانه کانون فرهنگی و تربیتی مهدیه:
- هدرهای امنیتی HTTP (CSP, HSTS, X-Frame-Options, nosniff, Referrer-Policy, Permissions-Policy)
- پروتکل امن تولید و اعتبارسنجی کد یک‌بارمصرف (OTP) با Hash + مقایسه امن زمانی
- اعتبارسنجی رمز عبور قوی
- اعتبارسنجی و ذخیره‌سازی امن فایل قرارداد مربیان (بررسی Magic Bytes + مسیر خصوصی خارج از وب)
"""
import hashlib
import hmac
import os
import re
import secrets
import uuid
from pathlib import Path
from django.conf import settings


ALLOWED_CONTRACT_EXTS = {".pdf", ".jpg", ".jpeg", ".png"}
MAX_CONTRACT_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB

MAGIC_SIGNATURES = {
    ".pdf": (b"%PDF-",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
    ".png": (b"\x89PNG\r\n\x1a\n",),
}


def get_client_ip(request) -> str:
    xff = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if xff:
        return xff.split(",")[0].strip()[:45]
    return (request.META.get("REMOTE_ADDR") or "")[:45]


def generate_otp_code() -> str:
    """تولید کد ۶ رقمی رمزنگاری‌شده با CSPRNG."""
    return f"{secrets.randbelow(900000) + 100000:06d}"


def generate_otp_salt() -> str:
    return secrets.token_hex(16)


def hash_otp(salt: str, code: str) -> str:
    payload = f"{salt}:{code}:{settings.SECRET_KEY}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def verify_otp_hash(salt: str, code: str, expected_hash: str) -> bool:
    if not salt or not code or not expected_hash:
        return False
    computed = hash_otp(salt, str(code).strip())
    return hmac.compare_digest(computed, expected_hash)


def validate_strong_password(password: str):
    """اعتبارسنجی قدرت رمز عبور (حداقل ۸ کاراکتر شامل حرف و عدد)."""
    if not password or len(password) < 8:
        return "رمز عبور باید حداقل ۸ کاراکتر باشد."
    if len(password) > 128:
        return "طول رمز عبور نباید بیشتر از ۱۲۸ کاراکتر باشد."
    if not re.search(r"[A-Za-zآ-ی]", password) or not re.search(r"[0-9۰-۹]", password):
        return "رمز عبور باید حداقل شامل یک حرف و یک عدد باشد."
    return None


def get_private_contracts_dir() -> Path:
    base = Path(getattr(settings, "PRIVATE_MEDIA_ROOT", settings.BASE_DIR / "private_uploads"))
    target = base / "instructor_contracts"
    target.mkdir(parents=True, exist_ok=True)
    return target


def validate_and_save_instructor_contract(uploaded_file):
    """اعتبارسنجی پسوند، حجم و امضای باینری (Magic Bytes) فایل قرارداد مربی و ذخیره در مسیر خصوصی."""
    if not uploaded_file:
        raise ValueError("فایلی برای بارگذاری ارسال نشده است.")
    if uploaded_file.size > MAX_CONTRACT_SIZE_BYTES:
        raise ValueError("حجم فایل قرارداد نباید بیشتر از ۵ مگابایت باشد.")
    if uploaded_file.size < 16:
        raise ValueError("فایل ارسال‌شده خالی یا نامعتبر است.")

    orig_name = os.path.basename(getattr(uploaded_file, "name", "") or "contract")
    ext = Path(orig_name).suffix.lower()
    if ext not in ALLOWED_CONTRACT_EXTS:
        raise ValueError("فرمت فایل مجاز نیست. فقط فایل‌های PDF، JPG و PNG پذیرفته می‌شوند.")

    header = uploaded_file.read(16)
    uploaded_file.seek(0)
    valid_sigs = MAGIC_SIGNATURES.get(ext, ())
    if not any(header.startswith(sig) for sig in valid_sigs):
        raise ValueError("محتوای واقعی فایل با پسوند آن مطابقت ندارد (فایل نامعتبر یا ناامن).")

    safe_stored_name = f"inst_{uuid.uuid4().hex}{ext}"
    dest_dir = get_private_contracts_dir()
    dest_path = dest_dir / safe_stored_name
    with open(dest_path, "wb") as out:
        for chunk in uploaded_file.chunks():
            out.write(chunk)

    clean_orig = re.sub(r"[^\w\u0600-\u06FF.\- ]+", "_", orig_name)[:180]
    return safe_stored_name, clean_orig


def remove_private_contract_file(stored_name: str):
    if not stored_name:
        return
    safe_name = os.path.basename(stored_name)
    path = get_private_contracts_dir() / safe_name
    try:
        if path.exists() and path.is_file():
            path.unlink()
    except OSError:
        pass


class SecurityHeadersMiddleware:
    """تزریق هدرهای امنیتی استاندارد روی تمام پاسخ‌های سامانه."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response["X-Content-Type-Options"] = "nosniff"
        response["X-Frame-Options"] = "DENY"
        response["Referrer-Policy"] = "same-origin"
        response["Permissions-Policy"] = "geolocation=(), microphone=(), camera=(), payment=()"
        response.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdnjs.cloudflare.com; "
            "font-src 'self' https://fonts.gstatic.com https://cdnjs.cloudflare.com data:; "
            "img-src 'self' data: blob:; "
            "connect-src 'self'; "
            "frame-ancestors 'none'; "
            "base-uri 'self'; "
            "form-action 'self'",
        )
        if request.path.startswith("/api/"):
            response["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response["Pragma"] = "no-cache"
        if not settings.DEBUG:
            response["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response
