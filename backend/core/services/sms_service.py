"""
لایه یکپارچه‌سازی پنل پیامکی (SMS Provider Service Layer)

پشتیبانی آماده از ارائه‌دهندگان پیامک ایرانی:
  - sandbox     : حالت آزمایشی داخلی (ثبت کامل در جدول SMSLog بدون نیاز به کلید API)
  - kavenegar   : کاوه‌نگار (Kavenegar)
  - melipayamak : ملی‌پیامک (Melipayamak REST)
  - smsir       : پیامک‌رسان SMS.ir (v1)
  - farazsms    : فرازاس‌ام‌اس / IPPanel

برای فعال‌سازی در محیط واقعی، متغیرهای زیر را در فایل backend/.env مقداردهی کنید:
  SMS_PROVIDER=kavenegar   # یا melipayamak / smsir / farazsms / sandbox
  SMS_API_KEY=your-api-key
  SMS_SENDER_LINE=1000xxxx
"""
import json
import os
from urllib import parse as urlparse
from urllib import request as urlrequest
from urllib.error import HTTPError, URLError


def get_sms_config():
    return {
        "provider": os.environ.get("SMS_PROVIDER", "sandbox").strip().lower() or "sandbox",
        "api_key": os.environ.get("SMS_API_KEY", "").strip(),
        "sender_line": os.environ.get("SMS_SENDER_LINE", "").strip(),
        "username": os.environ.get("SMS_USERNAME", "").strip(),
        "password": os.environ.get("SMS_PASSWORD", "").strip(),
    }


def _http_post_json(url: str, payload: dict, headers: dict = None, timeout: int = 10):
    data = json.dumps(payload).encode("utf-8")
    req_headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    req = urlrequest.Request(url, data=data, headers=req_headers, method="POST")
    try:
        with urlrequest.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8") or "{}")
    except HTTPError as e:
        try:
            body = json.loads(e.read().decode("utf-8") or "{}")
        except Exception:
            body = {"error": str(e)}
        return e.code, body
    except URLError as e:
        return 0, {"error": str(e.reason)}


def _dispatch_to_provider(phone: str, message: str):
    """ارسال واقعی پیامک به ارائه‌دهنده تنظیم‌شده در .env"""
    cfg = get_sms_config()
    provider = cfg["provider"]

    if provider == "sandbox" or (provider != "sandbox" and not cfg["api_key"] and not cfg["username"]):
        return {
            "ok": True,
            "provider": "sandbox",
            "status": "sandbox_logged",
            "provider_message_id": "SANDBOX",
            "error": "",
        }

    # ۱) کاوه‌نگار
    if provider == "kavenegar":
        params = {"receptor": phone, "message": message}
        if cfg["sender_line"]:
            params["sender"] = cfg["sender_line"]
        url = f"https://api.kavenegar.com/v1/{cfg['api_key']}/sms/send.json"
        encoded = urlparse.urlencode(params).encode("utf-8")
        req = urlrequest.Request(url, data=encoded, method="POST")
        try:
            with urlrequest.urlopen(req, timeout=10) as resp:
                body = json.loads(resp.read().decode("utf-8") or "{}")
                entries = body.get("entries") or []
                msg_id = str(entries[0].get("messageid", "")) if entries else ""
                return {"ok": True, "provider": "kavenegar", "status": "sent", "provider_message_id": msg_id, "error": ""}
        except Exception as e:
            return {"ok": False, "provider": "kavenegar", "status": "failed", "provider_message_id": "", "error": str(e)}

    # ۲) ملی‌پیامک (REST)
    if provider == "melipayamak":
        payload = {
            "username": cfg["username"],
            "password": cfg["password"] or cfg["api_key"],
            "to": phone,
            "from": cfg["sender_line"],
            "text": message,
        }
        status, body = _http_post_json("https://rest.payamak-panel.com/api/SendSMS/SendSMS", payload)
        if status == 200 and body.get("RetStatus") == 1:
            return {"ok": True, "provider": "melipayamak", "status": "sent", "provider_message_id": str(body.get("Value", "")), "error": ""}
        return {"ok": False, "provider": "melipayamak", "status": "failed", "provider_message_id": "", "error": str(body.get("StrRetStatus") or body)}

    # ۳) SMS.ir (v1)
    if provider == "smsir":
        payload = {
            "lineNumber": cfg["sender_line"],
            "messageText": message,
            "mobiles": [phone],
        }
        status, body = _http_post_json(
            "https://api.sms.ir/v1/send/bulk",
            payload,
            headers={"X-API-KEY": cfg["api_key"]},
        )
        if status == 200 and body.get("status") == 1:
            return {"ok": True, "provider": "smsir", "status": "sent", "provider_message_id": str(body.get("data", {}).get("packId", "")), "error": ""}
        return {"ok": False, "provider": "smsir", "status": "failed", "provider_message_id": "", "error": str(body.get("message") or body)}

    # ۴) فراز اس‌ام‌اس / IPPanel
    if provider == "farazsms":
        payload = {
            "sending_type": "webservice",
            "from_number": cfg["sender_line"],
            "message": message,
            "params": {"recipients": [phone]},
        }
        status, body = _http_post_json(
            "https://edge.ippanel.com/v1/api/send",
            payload,
            headers={"Authorization": cfg["api_key"]},
        )
        if status in (200, 201):
            return {"ok": True, "provider": "farazsms", "status": "sent", "provider_message_id": str(body.get("data", {}).get("message_outbox_ids", "")), "error": ""}
        return {"ok": False, "provider": "farazsms", "status": "failed", "provider_message_id": "", "error": str(body)}

    return {
        "ok": False,
        "provider": provider,
        "status": "failed",
        "provider_message_id": "",
        "error": f"ارائه‌دهنده پیامک «{provider}» پشتیبانی نمی‌شود.",
    }


def send_sms(phone: str, message: str, recipient_name: str = "", category: str = "manual", sent_by=None):
    """
    ارسال پیامک و ثبت خودکار گزارش در جدول SMSLog.
    هیچ‌گاه باعث کرش شدن درخواست اصلی نمی‌شود.
    """
    from core.models import SMSLog

    clean_phone = (phone or "").strip()
    if not clean_phone or not message:
        return None

    result = _dispatch_to_provider(clean_phone, message)
    log = SMSLog.objects.create(
        recipient_phone=clean_phone[:20],
        recipient_name=(recipient_name or "")[:120],
        message=message[:1000],
        category=category,
        provider=result["provider"],
        status=result["status"],
        provider_message_id=result["provider_message_id"][:100],
        error_message=result["error"][:500],
        sent_by=sent_by if (sent_by and getattr(sent_by, "is_authenticated", False)) else None,
    )
    return log


def send_event_sms(code: str, phone: str, context: dict, recipient_name: str = "", category: str = "system", sent_by=None):
    """
    ارسال پیامک بر اساس قالب تعریف‌شده در پنل مدیریت (SMSTemplate).
    اگر مدیر قالب را غیرفعال کرده باشد، ارسال نمی‌شود.
    """
    from core.models import SMSTemplate

    tpl = SMSTemplate.objects.filter(code=code, is_active=True).first()
    if not tpl or not tpl.body.strip():
        return None
    text = tpl.body
    for k, v in (context or {}).items():
        text = text.replace("{{" + str(k) + "}}", str(v if v is not None else ""))
    return send_sms(phone, text, recipient_name=recipient_name, category=category, sent_by=sent_by)
