"""
لایه یکپارچه‌سازی درگاه پرداخت آنلاین (Payment Gateway Service Layer)

این ماژول زیرساخت آماده اتصال به درگاه‌های پرداخت ایرانی را فراهم می‌کند:
  - sandbox     : حالت آزمایشی داخلی (بدون نیاز به کلید API، برای تست کامل فرآیند قرارداد تا پرداخت)
  - zarinpal    : زرین‌پال (Zarinpal v4)
  - zibal       : زیبال (Zibal)
  - idpay       : آیدی‌پی (IDPay)
  - behpardakht : به‌پرداخت ملت (آماده اتصال)
  - sep         : پرداخت الکترونیک سامان (آماده اتصال)

برای اتصال در محیط واقعی، کافی است متغیرهای محیطی زیر را در فایل backend/.env تنظیم کنید:
  PAYMENT_GATEWAY_PROVIDER=zarinpal   # یا zibal / idpay / sandbox
  PAYMENT_MERCHANT_ID=xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx
  PAYMENT_CALLBACK_BASE_URL=https://yourdomain.ir
  PAYMENT_SANDBOX=0
"""
import json
import os
import uuid
from urllib import request as urlrequest
from urllib.error import URLError, HTTPError


def _post_json(url: str, payload: dict, headers: dict = None, timeout: int = 12):
    body = json.dumps(payload).encode("utf-8")
    req_headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    req = urlrequest.Request(url, data=body, headers=req_headers, method="POST")
    try:
        with urlrequest.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw or "{}")
    except HTTPError as e:
        try:
            err_body = json.loads(e.read().decode("utf-8") or "{}")
        except Exception:
            err_body = {"error": str(e)}
        return e.code, err_body
    except URLError as e:
        return 0, {"error": f"خطا در اتصال به درگاه پرداخت: {e.reason}"}


def is_sandbox_allowed() -> bool:
    """حالت پرداخت آزمایشی (Sandbox) صرفاً در محیط توسعه (DEBUG=True) و با PAYMENT_SANDBOX=1 مجاز است."""
    try:
        from django.conf import settings
        debug_on = bool(getattr(settings, "DEBUG", False))
    except Exception:
        debug_on = os.environ.get("DJANGO_DEBUG", "0").strip() == "1"
    return debug_on and os.environ.get("PAYMENT_SANDBOX", "0").strip() == "1"


def get_gateway_config():
    provider = os.environ.get("PAYMENT_GATEWAY_PROVIDER", "sandbox").strip().lower()
    merchant_id = os.environ.get("PAYMENT_MERCHANT_ID", "").strip()
    api_key = os.environ.get("PAYMENT_API_KEY", "").strip()
    callback_base = os.environ.get("PAYMENT_CALLBACK_BASE_URL", "").strip().rstrip("/")
    sandbox_flag = is_sandbox_allowed()
    return {
        "provider": provider or "sandbox",
        "merchant_id": merchant_id,
        "api_key": api_key,
        "callback_base": callback_base,
        "sandbox": sandbox_flag,
    }


def initiate_payment(amount: int, description: str, callback_url: str, mobile: str = "", email: str = "", order_id: str = ""):
    """
    درخواست ایجاد تراکنش در درگاه پرداخت.
    خروجی استاندارد:
      {
        "ok": True/False,
        "provider": "sandbox" | "zarinpal" | "zibal" | "idpay",
        "authority": "...",
        "payment_url": "https://...",
        "error": "..."
      }
    """
    cfg = get_gateway_config()
    provider = cfg["provider"]
    amount_int = int(amount or 0)
    if amount_int <= 0:
        return {"ok": False, "provider": provider, "error": "مبلغ پرداخت باید بیشتر از صفر باشد."}

    # ۱) حالت آزمایشی داخلی (Sandbox) — مطلقاً ممنوع در محیط عملیاتی
    if provider == "sandbox":
        if not is_sandbox_allowed():
            return {
                "ok": False,
                "provider": "sandbox",
                "error": "درگاه آزمایشی (Sandbox) در محیط عملیاتی غیرفعال است. لطفاً درگاه واقعی را تنظیم کنید.",
            }
        authority = f"SBX-{uuid.uuid4().hex[:16].upper()}"
        return {
            "ok": True,
            "provider": "sandbox",
            "authority": authority,
            "payment_url": f"/payment-result.html?mode=sandbox&authority={authority}",
            "note": "درگاه در حالت آزمایشی (Sandbox) است؛ پس از تنظیم کلید API در فایل .env به درگاه واقعی متصل می‌شود.",
        }
    if not cfg["merchant_id"] and not cfg["api_key"]:
        return {
            "ok": False,
            "provider": provider,
            "error": "کلید یا کد مرچنت درگاه پرداخت در فایل .env تنظیم نشده است.",
        }

    # ۲) زرین‌پال (Zarinpal API v4)
    if provider == "zarinpal":
        base = "https://sandbox.zarinpal.com" if cfg["sandbox"] else "https://api.zarinpal.com"
        pay_base = "https://sandbox.zarinpal.com/pg/StartPay/" if cfg["sandbox"] else "https://www.zarinpal.com/pg/StartPay/"
        payload = {
            "merchant_id": cfg["merchant_id"],
            "amount": amount_int,  # ریال (یا مطابق تنظیمات پنل زرین‌پال)
            "callback_url": callback_url,
            "description": description[:255],
            "metadata": {"mobile": mobile, "email": email, "order_id": str(order_id)},
        }
        status, resp = _post_json(f"{base}/pg/v4/payment/request.json", payload)
        data = resp.get("data") or {}
        if status == 200 and data.get("code") == 100 and data.get("authority"):
            auth = data["authority"]
            return {"ok": True, "provider": "zarinpal", "authority": auth, "payment_url": pay_base + auth}
        return {"ok": False, "provider": "zarinpal", "error": str(resp.get("errors") or "خطا در اتصال به زرین‌پال")}

    # ۳) زیبال (Zibal)
    if provider == "zibal":
        merchant = "zibal" if cfg["sandbox"] else cfg["merchant_id"]
        payload = {
            "merchant": merchant,
            "amount": amount_int,
            "callbackUrl": callback_url,
            "description": description[:255],
            "orderId": str(order_id),
            "mobile": mobile,
        }
        status, resp = _post_json("https://gateway.zibal.ir/v1/request", payload)
        if status == 200 and resp.get("result") == 100 and resp.get("trackId"):
            tid = str(resp["trackId"])
            return {"ok": True, "provider": "zibal", "authority": tid, "payment_url": f"https://gateway.zibal.ir/start/{tid}"}
        return {"ok": False, "provider": "zibal", "error": resp.get("message") or "خطا در اتصال به زیبال"}

    # ۴) آیدی‌پی (IDPay)
    if provider == "idpay":
        headers = {"X-API-KEY": cfg["api_key"] or cfg["merchant_id"]}
        if cfg["sandbox"]:
            headers["X-SANDBOX"] = "1"
        payload = {
            "order_id": str(order_id or uuid.uuid4().hex[:10]),
            "amount": amount_int,
            "phone": mobile,
            "desc": description[:255],
            "callback": callback_url,
        }
        status, resp = _post_json("https://api.idpay.ir/v1.1/payment", payload, headers=headers)
        if status in (200, 201) and resp.get("id") and resp.get("link"):
            return {"ok": True, "provider": "idpay", "authority": str(resp["id"]), "payment_url": resp["link"]}
        return {"ok": False, "provider": "idpay", "error": resp.get("error_message") or "خطا در اتصال به آیدی‌پی"}

    return {
        "ok": False,
        "provider": provider,
        "error": f"ارائه‌دهنده درگاه «{provider}» پشتیبانی نمی‌شود یا کلید آن تنظیم نشده است.",
    }


def verify_payment(provider: str, authority: str, amount: int, order_id: str = ""):
    """
    تأیید (Verify) تراکنش پس از بازگشت کاربر از درگاه پرداخت.
    خروجی استاندارد:
      {"ok": True/False, "ref_id": "...", "error": "..."}
    """
    cfg = get_gateway_config()
    provider = (provider or cfg["provider"]).strip().lower()
    amount_int = int(amount or 0)

    if provider == "sandbox":
        if not is_sandbox_allowed():
            return {"ok": False, "error": "تأیید پرداخت آزمایشی (Sandbox) در محیط عملیاتی مجاز نیست."}
        if not authority or not str(authority).startswith("SBX-"):
            return {"ok": False, "error": "شناسه تراکنش آزمایشی معتبر نیست."}
        ref = f"REF-{uuid.uuid4().hex[:10].upper()}"
        return {"ok": True, "ref_id": ref}

    if provider == "zarinpal":
        base = "https://sandbox.zarinpal.com" if cfg["sandbox"] else "https://api.zarinpal.com"
        payload = {"merchant_id": cfg["merchant_id"], "amount": amount_int, "authority": authority}
        status, resp = _post_json(f"{base}/pg/v4/payment/verify.json", payload)
        data = resp.get("data") or {}
        if status == 200 and data.get("code") in (100, 101):
            return {"ok": True, "ref_id": str(data.get("ref_id") or "")}
        return {"ok": False, "error": str(resp.get("errors") or "تأیید تراکنش زرین‌پال ناموفق بود.")}

    if provider == "zibal":
        merchant = "zibal" if cfg["sandbox"] else cfg["merchant_id"]
        payload = {"merchant": merchant, "trackId": authority}
        status, resp = _post_json("https://gateway.zibal.ir/v1/verify", payload)
        if status == 200 and resp.get("result") in (100, 201):
            return {"ok": True, "ref_id": str(resp.get("refNumber") or authority)}
        return {"ok": False, "error": resp.get("message") or "تأیید تراکنش زیبال ناموفق بود."}

    if provider == "idpay":
        headers = {"X-API-KEY": cfg["api_key"] or cfg["merchant_id"]}
        if cfg["sandbox"]:
            headers["X-SANDBOX"] = "1"
        payload = {"id": authority, "order_id": str(order_id)}
        status, resp = _post_json("https://api.idpay.ir/v1.1/payment/verify", payload, headers=headers)
        if status == 200 and str(resp.get("status")) in ("100", "101"):
            return {"ok": True, "ref_id": str(resp.get("track_id") or authority)}
        return {"ok": False, "error": resp.get("error_message") or "تأیید تراکنش آیدی‌پی ناموفق بود."}

    return {"ok": False, "error": f"درگاه «{provider}» پشتیبانی نمی‌شود."}
