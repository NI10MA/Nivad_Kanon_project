import os
"""Extended API views: Online Contracts, Payment Gateway, Installments, Discounts & Escalation, SMS Panel, and Jalali Annual/Monthly & Financial Reports."""
from datetime import date, datetime, time as dt_time, timedelta
import uuid

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.db.models.functions import Coalesce
from django.http import FileResponse, JsonResponse
from django.shortcuts import redirect
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from .jalali import (
    JALALI_MONTHS,
    format_jalali,
    format_jalali_datetime,
    gregorian_to_jalali,
    jalali_month_bounds,
    jalali_year_bounds,
    parse_any_date,
)
from .models import (
    Accommodation,
    ActivityLog,
    Attendance,
    ContractInstance,
    ContractTemplate,
    Course,
    DiscountRequest,
    Enrollment,
    HallBooking,
    Installment,
    Instructor,
    PaymentTransaction,
    SMSLog,
    SMSTemplate,
    LoginAttempt,
    PasswordResetOTP,
    Stay,
)
from .permissions import (
    ACCESS_LEVELS,
    MAX_MANAGER_DISCOUNT_PERCENT,
    can_approve_discount,
    get_assignable_roles,
    get_user_access_level,
    get_user_permissions,
    has_permission,
    is_dashboard_user,
    is_kanon_manager,
    is_district_higher_authority,
)
from .security import (
    generate_otp_code,
    generate_otp_salt,
    get_private_contracts_dir,
    hash_otp,
    remove_private_contract_file,
    validate_and_save_instructor_contract,
    validate_strong_password,
    verify_otp_hash,
)
from .services.payment_gateway import get_gateway_config, initiate_payment, is_sandbox_allowed, verify_payment
from .services.sms_service import get_sms_config, send_event_sms, send_sms

User = get_user_model()


def _err(message, status=400, fields=None):
    body = {"error": message}
    if fields:
        body["fields"] = fields
    return JsonResponse(body, status=status)


def _day_start_dt(d: date):
    """شروع روز به وقت محلی (سازگار با MySQL بدون نیاز به جداول Timezone)."""
    dt = datetime.combine(d, dt_time.min)
    return timezone.make_aware(dt) if timezone.is_naive(dt) else dt


def _day_end_dt(d: date):
    """پایان روز به وقت محلی (سازگار با MySQL بدون نیاز به جداول Timezone)."""
    dt = datetime.combine(d, dt_time.max)
    return timezone.make_aware(dt) if timezone.is_naive(dt) else dt


def _body(request):
    import json
    try:
        data = json.loads(request.body or b"{}")
    except (ValueError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _norm_digits(val):
    if val is None:
        return ""
    s = str(val).strip()
    for i, ch in enumerate("۰۱۲۳۴۵۶۷۸۹"):
        s = s.replace(ch, str(i))
    for i, ch in enumerate("٠١٢٣٤٥٦٧٨٩"):
        s = s.replace(ch, str(i))
    return s


def _int_val(val, default=0):
    try:
        return max(0, int(_norm_digits(val) or default))
    except (ValueError, TypeError):
        return default


def _log_activity(actor, action, entity_type, entity_id, title, details=""):
    try:
        ActivityLog.objects.create(
            actor=actor if (actor and getattr(actor, "is_authenticated", False)) else None,
            action=action[:60],
            entity_type=entity_type[:40],
            entity_id=entity_id,
            title=str(title)[:255],
            details=str(details)[:2000],
        )
    except Exception:
        pass


def _ensure_default_sms_templates():
    defaults = [
        ("booking_submitted", "ثبت درخواست رزرو", "متقاضی گرامی {{full_name}}، درخواست رزرو {{title}} برای تاریخ {{date}} ثبت شد و در انتظار بررسی مدیریت است."),
        ("contract_sent", "ارسال لینک قرارداد آنلاین", "متقاضی گرامی {{full_name}}، درخواست {{title}} تأیید شد. جهت مطالعه، امضای قرارداد آنلاین و پرداخت، وارد لینک زیر شوید:\n{{contract_url}}"),
        ("payment_success", "تأیید پرداخت موفق", "پرداخت شما به مبلغ {{amount}} تومان برای {{title}} با کد پیگیری {{ref_id}} با موفقیت انجام شد. کانون دانش‌آموزی همدان"),
        ("discount_approved", "تأیید تخفیف توسط مسئول بالاتر", "متقاضی گرامی {{full_name}}، درخواست تخفیف شما برای {{title}} به مبلغ {{discount_amount}} تومان توسط مسئول ارشد تأیید شد."),
        ("discount_rejected", "رد درخواست تخفیف", "متقاضی گرامی {{full_name}}، درخواست تخفیف شما برای {{title}} مورد تأیید قرار نگرفت."),
        ("installment_reminder", "یادآوری سررسید قسط", "والدین/متقاضی گرامی {{full_name}}، سررسید قسط شماره {{installment_number}} به مبلغ {{amount}} تومان در تاریخ {{due_date}} می‌باشد. لطفاً نسبت به پرداخت اقدام فرمایید."),
    ]
    for code, title, body in defaults:
        SMSTemplate.objects.get_or_create(code=code, defaults={"title": title, "body": body, "is_active": True})


def _require_perm(request, perm=None):
    if not request.user.is_authenticated:
        return _err("ابتدا وارد شوید.", 401)
    if not is_dashboard_user(request.user):
        return _err("دسترسی مجاز نیست.", 403)
    if perm and not has_permission(request.user, perm):
        return _err("سطح دسترسی شما برای این بخش کافی نیست.", 403)
    return None


def _render_template_body(template_body: str, context: dict) -> str:
    text = template_body or ""
    for k, v in context.items():
        text = text.replace("{{" + str(k) + "}}", str(v if v is not None else ""))
    return text


def _client_ip(request):
    xff = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if xff:
        return xff.split(",")[0].strip()[:64]
    return (request.META.get("REMOTE_ADDR") or "")[:64]


def _sync_transaction_payment_state(tx: PaymentTransaction):
    """Recalculate paid_amount and status for a transaction based on its installments or direct payment."""
    insts = list(tx.installments.exclude(status="cancelled"))
    if insts:
        paid_sum = sum(i.amount for i in insts if i.status == "paid")
        tx.paid_amount = paid_sum
        if paid_sum >= tx.final_amount and tx.final_amount > 0:
            tx.status = "paid"
            if not tx.paid_at:
                tx.paid_at = timezone.now()
        elif paid_sum > 0:
            tx.status = "partial"
        else:
            tx.status = "pending"
        tx.save(update_fields=["paid_amount", "status", "paid_at"])

    # همگام‌سازی وضعیت پرداخت روی رکورد مرتبط (سالن / خوابگاه / ثبت‌نام)
    p_status = "paid" if tx.status == "paid" else ("partial" if tx.status == "partial" else "unpaid")
    if tx.hall_booking_id:
        hb = tx.hall_booking
        hb.payment_status = p_status
        hb.payment_method = tx.payment_method if tx.payment_method in dict(HallBooking.PAYMENT_METHODS) else "online"
        if p_status == "paid" and hb.status in ("awaiting_payment", "awaiting_contract", "pending"):
            hb.status = "approved"
        hb.save(update_fields=["payment_status", "payment_method", "status"])
    if tx.stay_id:
        st = tx.stay
        st.payment_status = p_status
        st.payment_method = tx.payment_method if tx.payment_method in dict(Stay.PAYMENT_METHODS) else "online"
        if p_status == "paid" and st.status in ("awaiting_payment", "awaiting_contract", "pending"):
            st.status = "approved"
        st.save(update_fields=["payment_status", "payment_method", "status"])
    target_enrs = []
    if tx.enrollment_id:
        target_enrs.append(tx.enrollment)
    notes_str = str(tx.notes or "")
    if "enrollment_ids:" in notes_str:
        raw_ids = notes_str.split("enrollment_ids:", 1)[1].split()[0].strip()
        extra_ids = [int(x) for x in raw_ids.split(",") if x.strip().isdigit()]
        seen_ids = {e.id for e in target_enrs}
        extra_ids = [i for i in extra_ids if i not in seen_ids]
        if extra_ids:
            target_enrs.extend(list(Enrollment.objects.filter(pk__in=extra_ids, is_deleted=False)))
    for enr in target_enrs:
        enr.payment_status = p_status
        enr.payment_method = tx.payment_method if tx.payment_method in dict(Enrollment.PAYMENT_METHODS) else "online"
        if p_status == "paid" and enr.status in ("awaiting_payment", "pending"):
            enr.status = "approved"
        enr.save(update_fields=["payment_status", "payment_method", "status"])
        if p_status == "paid":
            _log_activity(
                enr.student,
                "finalize_enrollment",
                "enrollment",
                enr.id,
                f"تأیید نهایی ثبت‌نام دوره پس از پرداخت ({enr.full_name or enr.student})",
            )
    if tx.contract_id and p_status == "paid":
        ct = tx.contract
        if ct.status != "paid":
            ct.status = "paid"
            ct.save(update_fields=["status"])


# ───────────────────────── ۱) بررسی همزمان (Live Availability) ─────────────────────────

@require_http_methods(["GET"])
def public_availability(request):
    """
    بررسی لحظه‌ای تداخل رزرو همزمان برای سالن یا خوابگاه پیش از ثبت فرم.
    GET /api/public/availability/?type=hall&hall=...&date=...&start_time=...&end_time=...
    GET /api/public/availability/?type=stay&accommodation=...&check_in=...&check_out=...&guests_count=...
    """
    rtype = (request.GET.get("type") or "hall").strip().lower()
    active_statuses = ["pending", "awaiting_contract", "awaiting_payment", "approved"]

    if rtype == "hall":
        hall = (request.GET.get("hall") or "").strip()
        day = parse_any_date(request.GET.get("date") or request.GET.get("booking_date"))
        start_s = _norm_digits(request.GET.get("start_time") or "")
        end_s = _norm_digits(request.GET.get("end_time") or "")
        if not hall or not day:
            return _err("سالن و تاریخ الزامی است.")
        qs = HallBooking.objects.filter(
            hall=hall,
            booking_date=day,
            is_deleted=False,
            status__in=active_statuses,
        ).order_by("start_time")
        busy_slots = [
            {
                "start_time": b.start_time.strftime("%H:%M"),
                "end_time": b.end_time.strftime("%H:%M"),
                "status": b.status,
            }
            for b in qs
        ]
        conflict = False
        if start_s and end_s:
            from datetime import time as dtime
            try:
                st = dtime.fromisoformat(start_s)
                en = dtime.fromisoformat(end_s)
                if en <= st:
                    return JsonResponse({
                        "available": False,
                        "message": "ساعت پایان باید بعد از ساعت شروع باشد.",
                        "busy_slots": busy_slots,
                        "date_jalali": format_jalali(day),
                    })
                conflict = qs.filter(start_time__lt=en, end_time__gt=st).exists()
            except ValueError:
                return _err("فرمت ساعت نامعتبر است.")
        return JsonResponse({
            "available": not conflict,
            "date_jalali": format_jalali(day),
            "busy_slots": busy_slots,
            "message": (
                "این سالن در تاریخ و بازه ساعتی انتخاب‌شده قبلاً رزرو یا درخواست فعال دارد و امکان رزرو همزمان نیست."
                if conflict
                else "این بازه زمانی برای رزرو آزاد است."
            ),
        })

    if rtype == "stay":
        acc_id = _int_val(request.GET.get("accommodation"))
        check_in = parse_any_date(request.GET.get("check_in"))
        check_out = parse_any_date(request.GET.get("check_out"))
        guests = max(1, _int_val(request.GET.get("guests_count"), 1))
        if not acc_id or not check_in or not check_out or check_out <= check_in:
            return _err("اقامتگاه و بازه تاریخ ورود و خروج معتبر الزامی است.")
        acc = Accommodation.objects.filter(pk=acc_id, is_active=True, is_deleted=False).first()
        if not acc:
            return _err("اقامتگاه معتبر نیست.", 404)
        overlapping_guests = (
            Stay.objects.filter(
                accommodation=acc,
                is_deleted=False,
                check_in__lt=check_out,
                check_out__gt=check_in,
                status__in=active_statuses,
            ).aggregate(total=Coalesce(Sum("guests_count"), 0))["total"]
            or 0
        )
        remaining = max(0, acc.capacity - overlapping_guests)
        avail = (overlapping_guests + guests) <= acc.capacity
        return JsonResponse({
            "available": avail,
            "capacity": acc.capacity,
            "occupied": overlapping_guests,
            "remaining": remaining,
            "check_in_jalali": format_jalali(check_in),
            "check_out_jalali": format_jalali(check_out),
            "message": (
                f"ظرفیت آزاد در این بازه ({remaining} نفر) موجود است."
                if avail
                else f"ظرفیت اقامتگاه در این بازه تکمیل است (ظرفیت خالی: {remaining} نفر)."
            ),
        })

    return _err("نوع بررسی نامعتبر است.")


# ───────────────────────── ۲) سطوح دسترسی ─────────────────────────

@require_http_methods(["GET"])
def dashboard_roles(request):
    denied = _require_perm(request)
    if denied:
        return denied
    return JsonResponse({
        "roles": [{"value": k, "label": v} for k, v in ACCESS_LEVELS],
        "assignable_roles": [{"value": k, "label": v} for k, v in ACCESS_LEVELS if k in get_assignable_roles(request.user)],
        "current_access_level": get_user_access_level(request.user),
        "permissions": get_user_permissions(request.user),
        "can_approve_discount": can_approve_discount(request.user),
    })


# ───────────────────────── ۳) تأیید رزرو و صدور قرارداد آنلاین ─────────────────────────

def _contract_dict(c: ContractInstance):
    return {
        "id": c.id,
        "token": str(c.token),
        "contract_url": f"/contract.html?token={c.token}",
        "target_type": c.target_type,
        "template": c.template_id,
        "template_title": c.template.title if c.template else "",
        "hall_booking": c.hall_booking_id,
        "stay": c.stay_id,
        "enrollment": c.enrollment_id,
        "applicant_name": c.applicant_name,
        "applicant_national_code": c.applicant_national_code,
        "applicant_phone": c.applicant_phone,
        "rendered_body": c.rendered_body,
        "base_amount": c.base_amount,
        "discount_amount": c.discount_amount,
        "final_amount": c.final_amount,
        "status": c.status,
        "signed_by_user": c.signed_by_user,
        "signer_name": c.signer_name,
        "signed_at": c.signed_at.isoformat() if c.signed_at else "",
        "signed_at_jalali": format_jalali_datetime(c.signed_at) if c.signed_at else "",
        "created_at": c.created_at.isoformat() if c.created_at else "",
        "created_at_jalali": format_jalali_datetime(c.created_at) if c.created_at else "",
    }


@require_http_methods(["POST"])
def approve_booking_and_send_contract(request, pk):
    """فقط مدیر کانون می‌تواند رزرو سالن را تأیید نهایی کرده و قرارداد آنلاین صادر کند."""
    denied = _require_perm(request, "final_approve")
    if denied:
        return denied
    data = _body(request)
    if data is None:
        return _err("درخواست نامعتبر است.")

    with transaction.atomic():
        booking = HallBooking.objects.select_for_update().filter(pk=pk, is_deleted=False).first()
        if not booking:
            return _err("درخواست رزرو سالن یافت نشد.", 404)

        # بررسی تداخل همزمان پیش از تأیید نهایی
        conflict = HallBooking.objects.filter(
            hall=booking.hall,
            booking_date=booking.booking_date,
            is_deleted=False,
            status__in=["awaiting_contract", "awaiting_payment", "approved"],
            start_time__lt=booking.end_time,
            end_time__gt=booking.start_time,
        ).exclude(pk=booking.pk).exists()
        if conflict:
            return _err("در این تاریخ و ساعت رزرو فعال دیگری برای همین سالن وجود دارد و امکان تأیید همزمان نیست.", 409)

        tpl_id = data.get("template_id")
        tpl = None
        if tpl_id:
            tpl = ContractTemplate.objects.filter(pk=int(tpl_id)).first()
        else:
            tpl = ContractTemplate.objects.filter(target_type="hall", is_active=True).first() or ContractTemplate.objects.filter(is_active=True).first()

        if not tpl or not tpl.body.strip():
            return _err("هنوز قالب قراردادی توسط مدیریت تعریف نشده است. ابتدا از بخش «قالب‌های قرارداد» متن قرارداد خود را ثبت کنید.", 400)

        base_amount = _int_val(data.get("base_amount"), booking.base_amount)
        discount_amount = _int_val(data.get("discount_amount"), booking.discount_amount)
        final_amount = max(0, base_amount - discount_amount)

        context = {
            "full_name": booking.full_name,
            "national_code": booking.national_code,
            "phone": booking.phone,
            "organization": booking.organization,
            "title": f"{booking.hall} - {booking.event_title}",
            "hall": booking.hall,
            "event_title": booking.event_title,
            "date": format_jalali(booking.booking_date),
            "start_time": booking.start_time.strftime("%H:%M"),
            "end_time": booking.end_time.strftime("%H:%M"),
            "attendees": booking.attendees,
            "base_amount": f"{base_amount:,}",
            "discount_amount": f"{discount_amount:,}",
            "final_amount": f"{final_amount:,}",
            "today": format_jalali(timezone.localdate()),
        }
        rendered = _render_template_body(tpl.body, context)

        booking.base_amount = base_amount
        booking.discount_amount = discount_amount
        booking.final_amount = final_amount
        booking.status = "awaiting_contract"
        booking.save()

        contract = ContractInstance.objects.create(
            template=tpl,
            target_type="hall",
            hall_booking=booking,
            applicant_name=booking.full_name or "متقاضی",
            applicant_national_code=booking.national_code,
            applicant_phone=booking.phone,
            rendered_body=rendered,
            base_amount=base_amount,
            discount_amount=discount_amount,
            final_amount=final_amount,
            status="sent",
            approved_by=request.user,
        )
        _log_activity(request.user, "approve_contract", "hall_booking", booking.id, f"تأیید و صدور قرارداد {booking.hall} - {booking.event_title}")

    _ensure_default_sms_templates()
    cfg = get_gateway_config()
    base_url = cfg["callback_base"] or request.build_absolute_uri("/").rstrip("/")
    full_link = f"{base_url}/contract.html?token={contract.token}"
    send_event_sms(
        "contract_sent",
        booking.phone,
        {"full_name": booking.full_name, "title": f"{booking.hall} ({booking.event_title})", "contract_url": full_link},
        recipient_name=booking.full_name,
        category="contract",
        sent_by=request.user,
    )

    return JsonResponse({
        "ok": True,
        "contract": _contract_dict(contract),
        "full_contract_url": full_link,
        "message": "درخواست تأیید شد، قرارداد آنلاین صادر گردید و لینک آن از طریق پیامک ارسال شد.",
    })


@require_http_methods(["POST"])
def approve_stay_and_send_contract(request, pk):
    """فقط مدیر کانون می‌تواند رزرو خوابگاه را تأیید نهایی کرده و قرارداد آنلاین صادر کند."""
    denied = _require_perm(request, "final_approve")
    if denied:
        return denied
    data = _body(request)
    if data is None:
        return _err("درخواست نامعتبر است.")

    with transaction.atomic():
        stay = Stay.objects.select_for_update().select_related("accommodation").filter(pk=pk, is_deleted=False).first()
        if not stay:
            return _err("درخواست خوابگاه یافت نشد.", 404)

        tpl_id = data.get("template_id")
        tpl = None
        if tpl_id:
            tpl = ContractTemplate.objects.filter(pk=int(tpl_id)).first()
        else:
            tpl = ContractTemplate.objects.filter(target_type="stay", is_active=True).first() or ContractTemplate.objects.filter(is_active=True).first()

        if not tpl or not tpl.body.strip():
            return _err("هنوز قالب قراردادی برای خوابگاه توسط مدیریت تعریف نشده است. ابتدا در بخش «قالب‌های قرارداد» متن قرارداد را ثبت کنید.", 400)

        nights = max(1, (stay.check_out - stay.check_in).days)
        auto_base = (stay.accommodation.nightly_fee * nights * stay.guests_count) if stay.accommodation else 0
        base_amount = _int_val(data.get("base_amount"), stay.base_amount or auto_base)
        discount_amount = _int_val(data.get("discount_amount"), stay.discount_amount)
        final_amount = max(0, base_amount - discount_amount)

        context = {
            "full_name": stay.full_name,
            "national_code": stay.national_code,
            "phone": stay.phone,
            "organization": stay.organization,
            "title": f"{stay.accommodation.name if stay.accommodation else 'خوابگاه'} ({nights} شب)",
            "check_in": format_jalali(stay.check_in),
            "check_out": format_jalali(stay.check_out),
            "date": f"{format_jalali(stay.check_in)} تا {format_jalali(stay.check_out)}",
            "guests_count": stay.guests_count,
            "base_amount": f"{base_amount:,}",
            "discount_amount": f"{discount_amount:,}",
            "final_amount": f"{final_amount:,}",
            "today": format_jalali(timezone.localdate()),
        }
        rendered = _render_template_body(tpl.body, context)

        stay.base_amount = base_amount
        stay.discount_amount = discount_amount
        stay.final_amount = final_amount
        stay.status = "awaiting_contract"
        stay.save()

        contract = ContractInstance.objects.create(
            template=tpl,
            target_type="stay",
            stay=stay,
            applicant_name=stay.full_name or "متقاضی",
            applicant_national_code=stay.national_code,
            applicant_phone=stay.phone,
            rendered_body=rendered,
            base_amount=base_amount,
            discount_amount=discount_amount,
            final_amount=final_amount,
            status="sent",
            approved_by=request.user,
        )
        _log_activity(request.user, "approve_contract", "stay", stay.id, f"تأیید و صدور قرارداد خوابگاه {stay.full_name}")

    _ensure_default_sms_templates()
    cfg = get_gateway_config()
    base_url = cfg["callback_base"] or request.build_absolute_uri("/").rstrip("/")
    full_link = f"{base_url}/contract.html?token={contract.token}"
    send_event_sms(
        "contract_sent",
        stay.phone,
        {"full_name": stay.full_name, "title": stay.accommodation.name if stay.accommodation else "خوابگاه", "contract_url": full_link},
        recipient_name=stay.full_name,
        category="contract",
        sent_by=request.user,
    )

    return JsonResponse({
        "ok": True,
        "contract": _contract_dict(contract),
        "full_contract_url": full_link,
        "message": "درخواست خوابگاه تأیید شد، قرارداد آنلاین صادر گردید و لینک آن پیامک شد.",
    })


@require_http_methods(["GET"])
def dashboard_contracts_list(request):
    denied = _require_perm(request, "contracts")
    if denied:
        return denied
    qs = ContractInstance.objects.select_related("template", "hall_booking", "stay").order_by("-created_at")
    return JsonResponse({"items": [_contract_dict(c) for c in qs]})


@require_http_methods(["GET"])
def public_contract_detail(request, token):
    """نمایش قرارداد آنلاین به متقاضی با توکن اختصاصی."""
    try:
        uid = uuid.UUID(str(token))
    except ValueError:
        return _err("لینک یا کد قرارداد معتبر نیست.", 404)
    c = ContractInstance.objects.select_related("hall_booking", "stay", "stay__accommodation", "template").filter(token=uid).first()
    if not c:
        return _err("قراردادی با این مشخصات یافت نشد.", 404)
    return JsonResponse({"contract": _contract_dict(c)})


@require_http_methods(["POST"])
def public_contract_sign(request, token):
    """امضای آنلاین قرارداد توسط متقاضی و انتقال مستقیم به درگاه پرداخت."""
    try:
        uid = uuid.UUID(str(token))
    except ValueError:
        return _err("کد قرارداد معتبر نیست.", 404)
    data = _body(request)
    if data is None:
        return _err("درخواست نامعتبر است.")

    signer_name = str(data.get("signer_name", "")).strip()
    accepted = bool(data.get("accepted"))
    if not accepted or not signer_name:
        return _err("برای امضای قرارداد، وارد کردن نام و نام خانوادگی و تأیید پذیرش مفاد قرارداد الزامی است.")

    c = ContractInstance.objects.select_related("hall_booking", "stay").filter(token=uid).first()
    if not c:
        return _err("قرارداد یافت نشد.", 404)
    if c.status == "cancelled":
        return _err("این قرارداد لغو شده است.", 400)
    if c.status == "paid":
        return _err("این قرارداد قبلاً امضا و تسویه شده است.", 409)

    with transaction.atomic():
        c.signed_by_user = True
        c.signer_name = signer_name[:120]
        c.signed_at = timezone.now()
        c.signed_ip = _client_ip(request)
        if c.final_amount <= 0:
            c.status = "paid"
        else:
            c.status = "signed"
        c.save()

        if c.hall_booking_id:
            hb = c.hall_booking
            hb.status = "approved" if c.final_amount <= 0 else "awaiting_payment"
            if c.final_amount <= 0:
                hb.payment_status = "paid"
            hb.save(update_fields=["status", "payment_status"])
        if c.stay_id:
            st = c.stay
            st.status = "approved" if c.final_amount <= 0 else "awaiting_payment"
            if c.final_amount <= 0:
                st.payment_status = "paid"
            st.save(update_fields=["status", "payment_status"])

    if c.final_amount <= 0:
        return JsonResponse({
            "ok": True,
            "requires_payment": False,
            "contract": _contract_dict(c),
            "message": "قرارداد با موفقیت امضا شد و رزرو شما نهایی گردید.",
        })

    # ایجاد یا بازیابی اتمیک تراکنش پرداخت در انتظار برای جلوگیری از تراکنش تکراری
    with transaction.atomic():
        if PaymentTransaction.objects.select_for_update().filter(contract=c, status="paid").exists():
            return _err("پرداخت این قرارداد قبلاً انجام شده است.", 409)
        tx = PaymentTransaction.objects.select_for_update().filter(contract=c, status__in=("pending", "partial")).order_by("-id").first()
        if not tx:
            tx = PaymentTransaction.objects.create(
                target_type=c.target_type,
                title=f"قرارداد آنلاین #{c.id} - {c.applicant_name}",
                hall_booking=c.hall_booking,
                stay=c.stay,
                enrollment=c.enrollment,
                contract=c,
                payer_name=c.applicant_name,
                payer_phone=c.applicant_phone,
                base_amount=c.base_amount,
                discount_amount=c.discount_amount,
                final_amount=c.final_amount,
                payment_method="online",
                status="pending",
            )
    cfg = get_gateway_config()
    base_url = cfg["callback_base"] or request.build_absolute_uri("/").rstrip("/")
    callback_url = f"{base_url}/api/payments/callback/?tx={tx.tracking_code}"
    gw = initiate_payment(
        amount=tx.final_amount,
        description=tx.title,
        callback_url=callback_url,
        mobile=tx.payer_phone,
        order_id=tx.tracking_code,
    )
    if not gw.get("ok"):
        return _err(gw.get("error") or "خطا در اتصال به درگاه پرداخت.", 502)

    tx.gateway_provider = gw.get("provider", "sandbox")
    tx.authority = gw.get("authority", "")
    tx.save(update_fields=["gateway_provider", "authority"])

    return JsonResponse({
        "ok": True,
        "requires_payment": True,
        "contract": _contract_dict(c),
        "payment_url": gw["payment_url"],
        "tracking_code": tx.tracking_code,
        "authority": tx.authority,
        "provider": tx.gateway_provider,
        "message": "قرارداد امضا شد. در حال انتقال به درگاه پرداخت…",
    })


# ───────────────────────── ۴) درگاه پرداخت (Payment Gateway Endpoints) ─────────────────────────

@require_http_methods(["POST"])
def payment_initiate(request):
    """شروع امن پرداخت آنلاین برای تراکنش مدیریتی (با احراز هویت و مجوز payments) یا قرارداد عمومی (با contract_token)."""
    data = _body(request)
    if data is None:
        return _err("درخواست نامعتبر است.")

    tx_id = data.get("transaction_id")
    contract_token = data.get("contract_token")
    if tx_id is None and not contract_token:
        return _err("شناسه تراکنش یا توکن قرارداد الزامی است.", 400)

    with transaction.atomic():
        tx = None
        if tx_id is not None and str(tx_id).strip() != "":
            # مسیر transaction_id صرفاً برای کاربر احراز هویت‌شده با مجوز پرداخت (غیرنظارتی) مجاز است
            denied = _require_perm(request, "payments")
            if denied:
                return denied
            if has_permission(request.user, "read_only_oversight"):
                return _err("نقش کارشناس اداری ناحیه ۱ در این بخش دارای دسترسی نظارتی (فقط خواندنی) است.", 403)
            try:
                tx_pk = int(str(tx_id).strip())
                if tx_pk <= 0:
                    raise ValueError("non-positive")
            except (ValueError, TypeError):
                return _err("شناسه تراکنش نامعتبر است.", 400)
            tx = PaymentTransaction.objects.select_for_update().filter(pk=tx_pk).first()
            if not tx:
                return _err("تراکنش معتبر یافت نشد.", 404)
        elif contract_token:
            try:
                uid = uuid.UUID(str(contract_token).strip())
            except (ValueError, TypeError):
                return _err("توکن قرارداد نامعتبر است.", 400)
            c = ContractInstance.objects.select_for_update().filter(token=uid).first()
            if not c:
                return _err("قرارداد معتبر یافت نشد.", 404)
            if c.status == "cancelled":
                return _err("این قرارداد لغو شده است.", 400)
            if c.status == "paid":
                return _err("پرداخت این قرارداد قبلاً تکمیل شده است.", 409)
            if not c.signed_by_user:
                return _err("پیش از پرداخت، امضای آنلاین قرارداد الزامی است.", 400)
            if int(c.final_amount or 0) <= 0:
                return _err("مبلغ قابل پرداخت قرارداد معتبر نیست.", 400)

            if PaymentTransaction.objects.select_for_update().filter(contract=c, status="paid").exists():
                return _err("این قرارداد قبلاً تسویه شده است.", 409)
            tx = PaymentTransaction.objects.select_for_update().filter(
                contract=c, status__in=("pending", "partial")
            ).order_by("-id").first()
            if not tx:
                tx = PaymentTransaction.objects.create(
                    target_type=c.target_type,
                    title=f"قرارداد #{c.id} - {c.applicant_name}",
                    hall_booking=c.hall_booking,
                    stay=c.stay,
                    enrollment=c.enrollment,
                    contract=c,
                    payer_name=c.applicant_name,
                    payer_phone=c.applicant_phone,
                    base_amount=c.base_amount,
                    discount_amount=c.discount_amount,
                    final_amount=c.final_amount,
                    payment_method="online",
                    status="pending",
                )

        if not tx:
            return _err("تراکنش یا قرارداد معتبر یافت نشد.", 404)
        if tx.status == "paid":
            return _err("این تراکنش قبلاً تسویه شده است.", 409)
        if tx.status == "cancelled":
            return _err("این تراکنش لغو شده و قابل پرداخت نیست.", 400)

        remaining = int(tx.final_amount or 0) - int(tx.paid_amount or 0)
        if int(tx.final_amount or 0) <= 0 or remaining <= 0:
            return _err("مبلغ باقی‌مانده قابل پرداخت برای این تراکنش معتبر نیست.", 400)

        cfg = get_gateway_config()
        base_url = cfg["callback_base"] or request.build_absolute_uri("/").rstrip("/")
        callback_url = f"{base_url}/api/payments/callback/?tx={tx.tracking_code}"
        gw = initiate_payment(
            amount=remaining,
            description=tx.title or f"پرداخت کانون #{tx.tracking_code}",
            callback_url=callback_url,
            mobile=tx.payer_phone,
            order_id=tx.tracking_code,
        )
        if not gw.get("ok"):
            return _err(gw.get("error") or "اتصال به درگاه پرداخت ممکن نشد.", 502)

        tx.gateway_provider = gw.get("provider", "sandbox")
        tx.authority = gw.get("authority", "")
        if tx.status == "failed":
            tx.status = "pending"
        tx.save(update_fields=["gateway_provider", "authority", "status"])

    return JsonResponse({
        "ok": True,
        "payment_url": gw["payment_url"],
        "authority": tx.authority,
        "provider": tx.gateway_provider,
    })


@require_http_methods(["GET", "POST"])
def payment_callback(request):
    """کال‌بک امن درگاه‌های پرداخت (زرین‌پال، زیبال، آیدی‌پی، سندباکس در محیط توسعه)."""
    tracking = str(request.GET.get("tx") or request.POST.get("order_id") or "").strip()
    authority = str(
        request.GET.get("Authority")
        or request.GET.get("trackId")
        or request.POST.get("id")
        or request.GET.get("authority")
        or ""
    ).strip()
    status_param = str(request.GET.get("Status") or request.GET.get("success") or "").strip().upper()

    if not authority or len(authority) < 6:
        return redirect("/payment-result.html?status=failed&msg=شناسه+درگاه+نامعتبر+است")

    sms_payload = None
    with transaction.atomic():
        tx = PaymentTransaction.objects.select_for_update().filter(authority=authority).first()
        if not tx:
            return redirect("/payment-result.html?status=failed&msg=تراکنش+یافت+نشد")
        if tracking and tx.tracking_code != tracking:
            return redirect("/payment-result.html?status=failed&msg=عدم+تطابق+تراکنش")
        if tx.status == "paid":
            return redirect(f"/payment-result.html?status=success&authority={tx.authority}")
        if tx.status == "cancelled":
            return redirect(f"/payment-result.html?status=failed&authority={tx.authority}")
        if tx.gateway_provider == "sandbox" and not is_sandbox_allowed():
            return redirect("/payment-result.html?status=failed&msg=حالت+آزمایشی+غیرفعال+است")

        if status_param in ("NOK", "0", "FALSE", "CANCELLED"):
            tx.status = "failed"
            tx.save(update_fields=["status"])
            return redirect(f"/payment-result.html?status=failed&authority={tx.authority}")

        payable = int(tx.final_amount or 0) - int(tx.paid_amount or 0)
        if payable <= 0:
            return redirect(f"/payment-result.html?status=failed&authority={tx.authority}")

        res = verify_payment(tx.gateway_provider, tx.authority, payable, tx.tracking_code)
        if res.get("ok"):
            tx.status = "paid"
            tx.paid_amount = tx.final_amount
            tx.ref_id = str(res.get("ref_id") or tx.tracking_code)[:120]
            tx.paid_at = timezone.now()
            tx.save(update_fields=["status", "paid_amount", "ref_id", "paid_at"])
            _sync_transaction_payment_state(tx)
            sms_payload = (
                tx.payer_phone,
                {"amount": f"{tx.paid_amount:,}", "title": tx.title or "رزرو کانون", "ref_id": tx.ref_id},
                tx.payer_name,
            )
        else:
            tx.status = "failed"
            tx.save(update_fields=["status"])
            return redirect(f"/payment-result.html?status=failed&authority={tx.authority}")

    if sms_payload:
        try:
            _ensure_default_sms_templates()
            send_event_sms(
                "payment_success",
                sms_payload[0],
                sms_payload[1],
                recipient_name=sms_payload[2],
                category="payment",
            )
        except Exception:
            pass
    return redirect(f"/payment-result.html?status=success&authority={tx.authority}")


@require_http_methods(["POST"])
def payment_sandbox_complete(request, authority):
    """تکمیل پرداخت آزمایشی (Sandbox) — صرفاً مجاز در محیط توسعه با DEBUG=True و PAYMENT_SANDBOX=1."""
    if not is_sandbox_allowed():
        return _err("پرداخت آزمایشی (Sandbox) در محیط عملیاتی غیرفعال است.", 403)

    authority = str(authority or "").strip()
    if not authority or not authority.startswith("SBX-"):
        return _err("شناسه تراکنش آزمایشی نامعتبر است.", 400)

    data = _body(request) or {}
    action = str(data.get("action") or "success").strip().lower()
    if action not in ("success", "cancel"):
        return _err("عملیات درخواستی نامعتبر است.", 400)

    sms_payload = None
    with transaction.atomic():
        tx = PaymentTransaction.objects.select_for_update().filter(authority=authority).first()
        if not tx:
            return _err("تراکنش آزمایشی یافت نشد.", 404)
        if tx.gateway_provider != "sandbox":
            return _err("این تراکنش در حالت سندباکس نیست.", 400)
        if tx.status == "paid":
            return _err("این تراکنش قبلاً با موفقیت تسویه شده و امکان پرداخت مجدد وجود ندارد.", 409)
        if tx.status not in ("pending", "partial"):
            return _err("وضعیت فعلی تراکنش امکان تکمیل پرداخت را ندارد.", 400)

        if action == "cancel":
            tx.status = "failed"
            tx.save(update_fields=["status"])
            return JsonResponse({"ok": True, "status": "failed", "message": "پرداخت آزمایشی لغو شد."})

        payable = int(tx.final_amount or 0) - int(tx.paid_amount or 0)
        if int(tx.final_amount or 0) <= 0 or payable <= 0:
            return _err("مبلغ قابل پرداخت برای این تراکنش معتبر نیست.", 400)

        res = verify_payment("sandbox", tx.authority, payable, tx.tracking_code)
        if not res.get("ok"):
            return _err(res.get("error") or "تأیید پرداخت آزمایشی ناموفق بود.", 400)

        tx.status = "paid"
        tx.paid_amount = tx.final_amount
        tx.ref_id = str(res.get("ref_id") or f"REF-{tx.tracking_code}")[:120]
        tx.paid_at = timezone.now()
        tx.save(update_fields=["status", "paid_amount", "ref_id", "paid_at"])
        _sync_transaction_payment_state(tx)
        sms_payload = (
            tx.payer_phone,
            {"amount": f"{tx.paid_amount:,}", "title": tx.title or "رزرو کانون", "ref_id": tx.ref_id},
            tx.payer_name,
        )
        paid_at_str = format_jalali_datetime(tx.paid_at)

    # ارسال پیامک خارج از تراکنش دیتابیس تا خطای پیامک باعث لغو پرداخت ثبت‌شده نشود
    if sms_payload:
        try:
            _ensure_default_sms_templates()
            send_event_sms(
                "payment_success",
                sms_payload[0],
                sms_payload[1],
                recipient_name=sms_payload[2],
                category="payment",
            )
        except Exception:
            pass

    return JsonResponse({
        "ok": True,
        "status": "paid",
        "paid_at_jalali": paid_at_str,
        "message": "پرداخت آزمایشی با موفقیت تأیید و رزرو نهایی شد.",
    })


@require_http_methods(["GET"])
def payment_status(request, authority):
    """وضعیت عمومی و کمینه تراکنش صرفاً با شناسه امن و غیرقابل حدس درگاه (authority)."""
    authority = str(authority or "").strip()
    if not authority or len(authority) < 10:
        return _err("تراکنش یافت نشد.", 404)
    tx = PaymentTransaction.objects.filter(authority=authority).first()
    if not tx:
        return _err("تراکنش یافت نشد.", 404)
    return JsonResponse({
        "transaction": {
            "title": tx.title,
            "target_type": tx.target_type,
            "final_amount": tx.final_amount,
            "paid_amount": tx.paid_amount,
            "status": tx.status,
            "is_sandbox": bool(tx.gateway_provider == "sandbox" and is_sandbox_allowed()),
            "paid_at_jalali": format_jalali_datetime(tx.paid_at) if tx.paid_at else "",
        }
    })


# ───────────────────────── ۵) تخفیف‌ها و ارجاع به مسئول بالاتر ─────────────────────────

def _discount_dict(d: DiscountRequest):
    target_title = ""
    if d.hall_booking:
        target_title = f"{d.hall_booking.hall} - {d.hall_booking.event_title}"
    elif d.stay:
        target_title = f"خوابگاه {d.stay.accommodation.name if d.stay.accommodation else ''} ({format_jalali(d.stay.check_in)})"
    elif d.enrollment:
        target_title = f"دوره {d.enrollment.course.title if d.enrollment.course else ''}"
    return {
        "id": d.id,
        "target_type": d.target_type,
        "target_title": target_title,
        "hall_booking": d.hall_booking_id,
        "stay": d.stay_id,
        "enrollment": d.enrollment_id,
        "applicant_name": d.applicant_name,
        "applicant_phone": d.applicant_phone,
        "base_amount": d.base_amount,
        "requested_percent": d.requested_percent,
        "requested_amount": d.requested_amount,
        "reason": d.reason,
        "status": d.status,
        "referred_by_name": (getattr(d.referred_by, "profile", None).full_name if d.referred_by and getattr(d.referred_by, "profile", None) and d.referred_by.profile.full_name else (d.referred_by.username if d.referred_by else "")),
        "referred_at_jalali": format_jalali_datetime(d.referred_at) if d.referred_at else "",
        "referral_note": d.referral_note,
        "approved_percent": d.approved_percent,
        "approved_amount": d.approved_amount,
        "reviewed_by_name": (getattr(d.reviewed_by, "profile", None).full_name if d.reviewed_by and getattr(d.reviewed_by, "profile", None) and d.reviewed_by.profile.full_name else (d.reviewed_by.username if d.reviewed_by else "")),
        "reviewed_at_jalali": format_jalali_datetime(d.reviewed_at) if d.reviewed_at else "",
        "higher_authority_ref": getattr(d, "higher_authority_ref", "") or "",
        "review_note": d.review_note,
        "exceeds_manager_cap": bool(
            (d.requested_percent and d.requested_percent > MAX_MANAGER_DISCOUNT_PERCENT)
            or (d.base_amount and d.requested_amount and (d.requested_amount * 100 / d.base_amount) > MAX_MANAGER_DISCOUNT_PERCENT)
        ),
        "max_manager_percent": MAX_MANAGER_DISCOUNT_PERCENT,
        "created_at_jalali": format_jalali_datetime(d.created_at) if d.created_at else "",
    }


@require_http_methods(["GET", "POST"])
def discounts_list(request):
    denied = _require_perm(request, "discounts_view")
    if denied:
        return denied
    if request.method == "GET":
        qs = DiscountRequest.objects.select_related(
            "hall_booking", "stay", "stay__accommodation", "enrollment", "enrollment__course",
            "referred_by", "referred_by__profile", "reviewed_by", "reviewed_by__profile",
        ).order_by("-created_at")
        return JsonResponse({
            "items": [_discount_dict(d) for d in qs],
            "can_approve": can_approve_discount(request.user),
        })

    data = _body(request)
    if data is None:
        return _err("درخواست نامعتبر است.")
    target_type = data.get("target_type") or "hall"
    applicant_name = str(data.get("applicant_name") or "").strip()
    if not applicant_name:
        return _err("نام متقاضی الزامی است.")
    d = DiscountRequest.objects.create(
        target_type=target_type,
        hall_booking_id=data.get("hall_booking") or None,
        stay_id=data.get("stay") or None,
        enrollment_id=data.get("enrollment") or None,
        applicant_name=applicant_name[:120],
        applicant_phone=_norm_digits(data.get("applicant_phone") or "")[:20],
        base_amount=_int_val(data.get("base_amount"), 0),
        requested_percent=min(100, _int_val(data.get("requested_percent"), 0)),
        requested_amount=_int_val(data.get("requested_amount"), 0),
        reason=str(data.get("reason") or "")[:2000],
        status="referred_to_higher" if data.get("refer_immediately") else "pending_review",
        referred_by=request.user if data.get("refer_immediately") else None,
        referred_at=timezone.now() if data.get("refer_immediately") else None,
        referral_note=str(data.get("referral_note") or "")[:1000],
    )
    _log_activity(request.user, "create_discount", "discount", d.id, f"ثبت درخواست تخفیف برای {d.applicant_name}")
    return JsonResponse(_discount_dict(d), status=201)


@require_http_methods(["POST"])
def discount_refer(request, pk):
    """ارجاع درخواست تخفیف به مسئولان بالاتر (معاون / مدیر کل)."""
    denied = _require_perm(request, "discounts_refer")
    if denied:
        return denied
    data = _body(request) or {}
    d = DiscountRequest.objects.filter(pk=pk).first()
    if not d:
        return _err("درخواست تخفیف یافت نشد.", 404)
    if d.status in ("approved", "rejected"):
        return _err("این درخواست قبلاً تعیین تکلیف شده است.", 400)
    d.status = "referred_to_higher"
    d.referred_by = request.user
    d.referred_at = timezone.now()
    if data.get("base_amount") is not None:
        d.base_amount = _int_val(data.get("base_amount"), d.base_amount)
    d.referral_note = str(data.get("referral_note") or "").strip()[:1000]
    d.save()
    _log_activity(request.user, "refer_discount", "discount", d.id, f"ارجاع تخفیف {d.applicant_name} به مسئول بالاتر")
    return JsonResponse({"ok": True, "item": _discount_dict(d), "message": "درخواست تخفیف با موفقیت به مسئول بالاتر ارجاع شد."})


@require_http_methods(["POST"])
def discount_decide(request, pk):
    """تأیید یا رد نهایی درخواست تخفیف با اعمال سخت‌گیرانه سقف ۲۰٪ مدیر کانون و صلاحیت انحصاری کارشناس اداری ناحیه ۱ برای بالای ۲۰٪."""
    denied = _require_perm(request, "discounts_approve")
    if denied:
        return denied
    if not can_approve_discount(request.user):
        return _err("شما مجوز تأیید یا رد درخواست تخفیف را ندارید.", 403)

    data = _body(request)
    if data is None:
        return _err("درخواست نامعتبر است.", 400)

    raw_dec = str(data.get("decision") or "").strip().lower()
    if raw_dec in ("approve", "approved"):
        decision = "approve"
    elif raw_dec in ("reject", "rejected"):
        decision = "reject"
    else:
        return _err("تصمیم نامعتبر است (approve یا reject).", 400)

    def _strict_int(val, field_label):
        if val is None or val == "":
            return None, None
        if isinstance(val, bool):
            return None, f"مقدار «{field_label}» نامعتبر است."
        try:
            s = str(val).strip()
            if "." in s:
                fval = float(s)
                if not fval.is_integer():
                    return None, f"مقدار «{field_label}» باید عدد صحیح باشد."
                return int(fval), None
            return int(s), None
        except (ValueError, TypeError):
            return None, f"مقدار «{field_label}» نامعتبر است."

    sms_info = None
    with transaction.atomic():
        d = (
            DiscountRequest.objects.select_for_update()
            .select_related("hall_booking", "stay", "enrollment")
            .filter(pk=pk)
            .first()
        )
        if not d:
            return _err("درخواست تخفیف یافت نشد.", 404)
        if d.status in ("approved", "rejected"):
            return _err("برای این درخواست تخفیف قبلاً تصمیم نهایی ثبت شده است.", 409)

        review_note = str(data.get("review_note") or "").strip()[:1000]

        if decision == "reject":
            d.reviewed_by = request.user
            d.reviewed_at = timezone.now()
            d.review_note = review_note
            d.status = "rejected"
            d.approved_percent = 0
            d.approved_amount = 0
            d.save()
        else:
            raw_base = data.get("base_amount")
            if raw_base is None or raw_base == "":
                base = int(d.base_amount or 0)
            else:
                base, err_msg = _strict_int(raw_base, "مبلغ پایه")
                if err_msg:
                    return _err(err_msg, 400)
            if base is None or base <= 0:
                return _err("مبلغ پایه باید عددی معتبر و بزرگ‌تر از صفر باشد.", 400)

            pct_in, err_msg = _strict_int(data.get("approved_percent"), "درصد تخفیف")
            if err_msg:
                return _err(err_msg, 400)
            amt_in, err_msg = _strict_int(data.get("approved_amount"), "مبلغ تخفیف")
            if err_msg:
                return _err(err_msg, 400)

            if pct_in is not None and (pct_in < 0 or pct_in > 100):
                return _err("درصد تخفیف باید بین ۰ تا ۱۰۰ باشد.", 400)
            if amt_in is not None and (amt_in < 0 or amt_in > base):
                return _err("مبلغ تخفیف نمی‌تواند منفی یا بیشتر از مبلغ پایه باشد.", 400)

            if (pct_in is None or pct_in == 0) and (amt_in is None or amt_in == 0):
                return _err("درصد یا مبلغ تخفیف باید بیشتر از صفر باشد.", 400)

            if pct_in is not None and pct_in > 0 and amt_in is not None and amt_in > 0:
                expected_amt = round(base * pct_in / 100)
                tolerance = max(1000, round(base * 0.01))
                if abs(amt_in - expected_amt) > tolerance:
                    return _err(
                        "بین درصد تخفیف و مبلغ تخفیف واردشده تناقض وجود دارد؛ لطفاً یکی را وارد کنید یا مقادیر را هماهنگ نمایید.",
                        400,
                    )
                pct = pct_in
                amt = amt_in
            elif pct_in is not None and pct_in > 0:
                pct = pct_in
                amt = round(base * pct / 100)
            else:
                amt = amt_in
                pct = round(amt * 100 / base)

            if amt > base:
                return _err("مبلغ تخفیف نمی‌تواند از مبلغ پایه بیشتر باشد.", 400)

            effective_pct = (amt * 100.0) / base
            higher_ref = str(data.get("higher_authority_ref") or "").strip()[:120]

            # قاعده سخت‌گیرانه RBAC: تخفیف بیش از ۲۰٪ مطلقاً فقط توسط نقش واقعی «کارشناس اداری ناحیه ۱» قابل تأیید است
            # و وارد کردن متن یا شماره نامه توسط مدیر کانون به‌هیچ‌وجه سقف ۲۰٪ را دور نمی‌زند.
            if effective_pct > MAX_MANAGER_DISCOUNT_PERCENT or pct > MAX_MANAGER_DISCOUNT_PERCENT:
                if not is_district_higher_authority(request.user):
                    return _err(
                        f"سقف مجاز تأیید تخفیف توسط مدیر کانون حداکثر {MAX_MANAGER_DISCOUNT_PERCENT}٪ است. "
                        "تأیید تخفیف‌های بیش از ۲۰٪ صرفاً در صلاحیت کارشناس اداری ناحیه ۱ (مسئول بالاتر) است "
                        "و ثبت شماره نامه به‌تنهایی مجوز تأیید نیست؛ لطفاً درخواست را به مسئول بالاتر ارجاع دهید.",
                        403,
                    )
                if not higher_ref:
                    higher_ref = "تأیید مستقیم کارشناس اداری ناحیه ۱ (مسئول بالاتر)"

            d.reviewed_by = request.user
            d.reviewed_at = timezone.now()
            d.review_note = review_note
            d.base_amount = base
            d.approved_percent = min(100, pct)
            d.approved_amount = amt
            d.higher_authority_ref = higher_ref
            d.status = "approved"
            d.save()

            # اعمال اتمیک تخفیف روی رکورد مرتبط (رزرو سالن، خوابگاه یا ثبت‌نام دوره)
            final_amt = max(0, base - amt)
            if d.hall_booking_id:
                hb = HallBooking.objects.select_for_update().get(pk=d.hall_booking_id)
                hb.base_amount = base
                hb.discount_amount = amt
                hb.final_amount = final_amt
                hb.save(update_fields=["base_amount", "discount_amount", "final_amount"])
            elif d.stay_id:
                st = Stay.objects.select_for_update().get(pk=d.stay_id)
                st.base_amount = base
                st.discount_amount = amt
                st.final_amount = final_amt
                st.save(update_fields=["base_amount", "discount_amount", "final_amount"])
            elif d.enrollment_id:
                enr = Enrollment.objects.select_for_update().get(pk=d.enrollment_id)
                enr.base_amount = base
                enr.discount_amount = amt
                enr.final_amount = final_amt
                enr.save(update_fields=["base_amount", "discount_amount", "final_amount"])

            # همگام‌سازی خودکار تخفیف مصوب با تراکنش‌های مالی مرتبط (در صورت وجود) برای دقت گزارشات مالی
            tx_filter = Q()
            if d.hall_booking_id:
                tx_filter |= Q(hall_booking_id=d.hall_booking_id)
            if d.stay_id:
                tx_filter |= Q(stay_id=d.stay_id)
            if d.enrollment_id:
                tx_filter |= Q(enrollment_id=d.enrollment_id)
            if tx_filter:
                for linked_tx in PaymentTransaction.objects.select_for_update().filter(tx_filter).exclude(status="cancelled"):
                    linked_tx.base_amount = base
                    linked_tx.discount_amount = amt
                    linked_tx.final_amount = final_amt
                    linked_tx.save(update_fields=["base_amount", "discount_amount", "final_amount"])
                    _sync_transaction_payment_state(linked_tx)

        _log_activity(
            request.user,
            f"discount_{decision}",
            "discount",
            d.id,
            f"{'تأیید' if decision == 'approve' else 'رد'} تخفیف {d.applicant_name}",
        )
        item_payload = _discount_dict(d)
        if d.applicant_phone:
            sms_info = (
                "discount_approved" if decision == "approve" else "discount_rejected",
                d.applicant_phone,
                {
                    "full_name": d.applicant_name,
                    "title": item_payload["target_title"] or "رزرو کانون",
                    "discount_amount": f"{d.approved_amount:,}",
                },
                d.applicant_name,
            )

    if sms_info:
        try:
            _ensure_default_sms_templates()
            send_event_sms(
                sms_info[0],
                sms_info[1],
                sms_info[2],
                recipient_name=sms_info[3],
                category="discount",
                sent_by=request.user,
            )
        except Exception:
            pass
    return JsonResponse({"ok": True, "item": item_payload, "message": "نتیجه بررسی تخفیف ثبت شد."})


# ───────────────────────── ۶) پرداخت‌ها و اقساط (Payments & Installments) ─────────────────────────

def _installment_dict(inst: Installment):
    eff = inst.effective_status
    return {
        "id": inst.id,
        "transaction": inst.transaction_id,
        "tracking_code_tx": inst.transaction.tracking_code if inst.transaction else "",
        "payer_name": inst.transaction.payer_name if inst.transaction else "",
        "payer_phone": inst.transaction.payer_phone if inst.transaction else "",
        "target_type": inst.transaction.target_type if inst.transaction else "",
        "title": inst.transaction.title if inst.transaction else "",
        "installment_number": inst.installment_number,
        "amount": inst.amount,
        "due_date": inst.due_date.isoformat() if inst.due_date else "",
        "due_date_jalali": format_jalali(inst.due_date) if inst.due_date else "",
        "paid_date": inst.paid_date.isoformat() if inst.paid_date else "",
        "paid_date_jalali": format_jalali(inst.paid_date) if inst.paid_date else "",
        "status": eff,
        "raw_status": inst.status,
        "tracking_code": inst.tracking_code,
        "note": inst.note,
    }


def _payment_dict(tx: PaymentTransaction):
    insts = [_installment_dict(i) for i in tx.installments.all()]
    remaining = max(0, int(tx.final_amount or 0) - int(tx.paid_amount or 0))
    return {
        "id": tx.id,
        "tracking_code": tx.tracking_code,
        "target_type": tx.target_type,
        "title": tx.title,
        "hall_booking": tx.hall_booking_id,
        "stay": tx.stay_id,
        "enrollment": tx.enrollment_id,
        "contract": tx.contract_id,
        "payer_name": tx.payer_name,
        "payer_phone": tx.payer_phone,
        "base_amount": tx.base_amount,
        "discount_amount": tx.discount_amount,
        "final_amount": tx.final_amount,
        "paid_amount": tx.paid_amount,
        "remaining_amount": remaining,
        "payment_method": tx.payment_method,
        "gateway_provider": tx.gateway_provider,
        "authority": tx.authority,
        "ref_id": tx.ref_id,
        "pos_terminal_id": getattr(tx, "pos_terminal_id", "") or "",
        "pos_trace_no": getattr(tx, "pos_trace_no", "") or "",
        "status": tx.status,
        "paid_at": tx.paid_at.isoformat() if tx.paid_at else "",
        "paid_at_jalali": format_jalali_datetime(tx.paid_at) if tx.paid_at else "",
        "created_at": tx.created_at.isoformat() if tx.created_at else "",
        "created_at_jalali": format_jalali_datetime(tx.created_at) if tx.created_at else "",
        "note": tx.note,
        "installments_count": len(insts),
        "installments": insts,
    }


@require_http_methods(["GET", "POST"])
def payments_list(request):
    denied = _require_perm(request, "payments")
    if denied:
        return denied
    if request.method == "GET":
        qs = PaymentTransaction.objects.prefetch_related("installments").order_by("-created_at")
        return JsonResponse({"items": [_payment_dict(tx) for tx in qs]})

    if has_permission(request.user, "read_only_oversight"):
        return _err("نقش کارشناس اداری ناحیه ۱ در این بخش دارای دسترسی نظارتی (فقط خواندنی) است.", 403)

    data = _body(request)
    if data is None:
        return _err("درخواست نامعتبر است.")
    payer_name = str(data.get("payer_name") or "").strip()
    if not payer_name:
        return _err("نام پرداخت‌کننده الزامی است.")

    base_amount = _int_val(data.get("base_amount"), 0)
    discount_amount = _int_val(data.get("discount_amount"), 0)
    final_amount = _int_val(data.get("final_amount"), max(0, base_amount - discount_amount))
    payment_method = (data.get("payment_method") or "online").strip()
    default_paid = payment_method == "pos" or (payment_method in ("cash", "card_to_card", "online") and data.get("mark_paid"))
    raw_status = str(data.get("status") or "").strip()
    status = raw_status or ("paid" if default_paid else "pending")
    paid_amount = _int_val(data.get("paid_amount"), final_amount if status == "paid" else 0)
    if payment_method == "pos" and paid_amount == 0 and final_amount > 0:
        paid_amount = final_amount
        status = "paid"
    elif final_amount > 0 and paid_amount >= final_amount:
        paid_amount = final_amount
        status = "paid"
    elif 0 < paid_amount < final_amount and status not in ("cancelled", "failed"):
        status = "partial"

    with transaction.atomic():
        tx = PaymentTransaction.objects.create(
            target_type=data.get("target_type") or "course",
            title=str(data.get("title") or "").strip()[:200],
            hall_booking_id=data.get("hall_booking") or None,
            stay_id=data.get("stay") or None,
            enrollment_id=data.get("enrollment") or None,
            payer_name=payer_name[:120],
            payer_phone=_norm_digits(data.get("payer_phone") or "")[:20],
            base_amount=base_amount,
            discount_amount=discount_amount,
            final_amount=final_amount,
            paid_amount=paid_amount,
            payment_method=payment_method,
            gateway_provider="pos_local" if payment_method == "pos" else ("manual" if payment_method != "online" else "sandbox"),
            pos_terminal_id=str(data.get("pos_terminal_id") or "").strip()[:60],
            pos_trace_no=str(data.get("pos_trace_no") or "").strip()[:60],
            status=status,
            paid_at=timezone.now() if status == "paid" else None,
            ref_id=str(data.get("ref_id") or data.get("pos_trace_no") or "").strip()[:120],
            note=str(data.get("note") or "").strip()[:2000],
            created_by=request.user,
        )

        # اگر پرداخت قسطی باشد و تعداد اقساط مشخص شده باشد، جدول اقساط به صورت خودکار ساخته می‌شود
        inst_count = _int_val(data.get("installments_count"), 0)
        first_due = parse_any_date(data.get("first_due_date")) or timezone.localdate()
        interval_days = max(1, _int_val(data.get("interval_days"), 30))
        if payment_method == "installment" and inst_count >= 2 and final_amount > 0:
            per = final_amount // inst_count
            rem = final_amount - (per * inst_count)
            for idx in range(1, inst_count + 1):
                amt = per + (rem if idx == inst_count else 0)
                Installment.objects.create(
                    transaction=tx,
                    installment_number=idx,
                    amount=amt,
                    due_date=first_due + timedelta(days=interval_days * (idx - 1)),
                    status="pending",
                )
        _sync_transaction_payment_state(tx)
        _log_activity(request.user, "create_payment", "payment", tx.id, f"ثبت سند مالی {tx.title or tx.payer_name} ({tx.final_amount:,} تومان)")

    return JsonResponse(_payment_dict(tx), status=201)


@require_http_methods(["GET", "PUT", "PATCH", "DELETE"])
def payments_detail(request, pk):
    denied = _require_perm(request, "payments")
    if denied:
        return denied
    tx = PaymentTransaction.objects.prefetch_related("installments").filter(pk=pk).first()
    if not tx:
        return _err("تراکنش یافت نشد.", 404)
    if request.method == "GET":
        return JsonResponse(_payment_dict(tx))
    if request.method == "DELETE":
        if not has_permission(request.user, "delete_records"):
            return _err("مجوز حذف سند مالی ندارید.", 403)
        tx.status = "cancelled"
        tx.save(update_fields=["status"])
        _log_activity(request.user, "cancel_payment", "payment", tx.id, f"لغو سند مالی {tx.tracking_code}")
        return JsonResponse({"ok": True})

    if has_permission(request.user, "read_only_oversight"):
        return _err("نقش کارشناس اداری ناحیه ۱ در این بخش دارای دسترسی نظارتی (فقط خواندنی) است.", 403)

    data = _body(request) or {}
    for field in ("title", "payer_name", "payer_phone", "payment_method", "ref_id", "note", "status"):
        if field in data:
            setattr(tx, field, data[field])
    if "base_amount" in data:
        tx.base_amount = _int_val(data["base_amount"], tx.base_amount)
    if "discount_amount" in data:
        tx.discount_amount = _int_val(data["discount_amount"], tx.discount_amount)
    if "final_amount" in data:
        tx.final_amount = _int_val(data["final_amount"], max(0, tx.base_amount - tx.discount_amount))
    if "paid_amount" in data:
        tx.paid_amount = _int_val(data["paid_amount"], tx.paid_amount)
    if tx.status == "paid" and not tx.paid_at:
        tx.paid_at = timezone.now()
        if tx.paid_amount == 0:
            tx.paid_amount = tx.final_amount
    tx.save()
    _sync_transaction_payment_state(tx)
    return JsonResponse(_payment_dict(tx))


@require_http_methods(["POST"])
def payment_installments_create(request, pk):
    """تعریف یا افزودن اقساط برای یک تراکنش مالی."""
    denied = _require_perm(request, "installments")
    if denied:
        return denied
    if has_permission(request.user, "read_only_oversight"):
        return _err("نقش کارشناس اداری ناحیه ۱ در این بخش دارای دسترسی نظارتی (فقط خواندنی) است.", 403)
    tx = PaymentTransaction.objects.filter(pk=pk).first()
    if not tx:
        return _err("سند مالی یافت نشد.", 404)
    data = _body(request) or {}
    items = data.get("installments")
    if isinstance(items, list) and items:
        with transaction.atomic():
            tx.payment_method = "installment"
            tx.save(update_fields=["payment_method"])
            start_no = tx.installments.count() + 1
            for i, row in enumerate(items):
                due = parse_any_date(row.get("due_date"))
                amt = _int_val(row.get("amount"), 0)
                if not due or amt <= 0:
                    return _err("تاریخ سررسید و مبلغ هر قسط باید معتبر باشد.")
                Installment.objects.create(
                    transaction=tx,
                    installment_number=start_no + i,
                    amount=amt,
                    due_date=due,
                    note=str(row.get("note") or "")[:500],
                )
            _sync_transaction_payment_state(tx)
        return JsonResponse(_payment_dict(tx), status=201)

    due = parse_any_date(data.get("due_date"))
    amt = _int_val(data.get("amount"), 0)
    if not due or amt <= 0:
        return _err("تاریخ سررسید و مبلغ قسط الزامی است.")
    tx.payment_method = "installment"
    tx.save(update_fields=["payment_method"])
    inst = Installment.objects.create(
        transaction=tx,
        installment_number=tx.installments.count() + 1,
        amount=amt,
        due_date=due,
        note=str(data.get("note") or "")[:500],
    )
    _sync_transaction_payment_state(tx)
    return JsonResponse(_installment_dict(inst), status=201)


@require_http_methods(["GET"])
def installments_list(request):
    denied = _require_perm(request, "installments")
    if denied:
        return denied
    status_filter = (request.GET.get("status") or "").strip().lower()
    qs = Installment.objects.select_related("transaction").order_by("due_date", "installment_number")
    items = [_installment_dict(i) for i in qs]
    if status_filter and status_filter != "all":
        items = [x for x in items if x["status"] == status_filter]
    return JsonResponse({"items": items})


@require_http_methods(["POST"])
def installment_mark_paid(request, pk):
    denied = _require_perm(request, "installments")
    if denied:
        return denied
    if has_permission(request.user, "read_only_oversight"):
        return _err("نقش کارشناس اداری ناحیه ۱ در این بخش دارای دسترسی نظارتی (فقط خواندنی) است.", 403)
    inst = Installment.objects.select_related("transaction").filter(pk=pk).first()
    if not inst:
        return _err("قسط یافت نشد.", 404)
    data = _body(request) or {}
    inst.status = "paid"
    inst.paid_date = parse_any_date(data.get("paid_date")) or timezone.localdate()
    inst.tracking_code = str(data.get("tracking_code") or "").strip()[:80]
    if data.get("note"):
        inst.note = str(data.get("note")).strip()[:500]
    inst.save()
    _sync_transaction_payment_state(inst.transaction)
    _log_activity(request.user, "pay_installment", "installment", inst.id, f"تسویه قسط {inst.installment_number} ({inst.transaction.payer_name})")
    return JsonResponse({"ok": True, "item": _installment_dict(inst), "message": "پرداخت قسط ثبت شد."})


@require_http_methods(["POST"])
def installment_send_reminder(request, pk):
    denied = _require_perm(request, "sms")
    if denied:
        return denied
    inst = Installment.objects.select_related("transaction").filter(pk=pk).first()
    if not inst:
        return _err("قسط یافت نشد.", 404)
    phone = inst.transaction.payer_phone
    if not phone:
        return _err("شماره تماس برای این پرداخت‌کننده ثبت نشده است.", 400)
    _ensure_default_sms_templates()
    send_event_sms(
        "installment_reminder",
        phone,
        {
            "full_name": inst.transaction.payer_name,
            "installment_number": inst.installment_number,
            "amount": f"{inst.amount:,}",
            "due_date": format_jalali(inst.due_date),
        },
        recipient_name=inst.transaction.payer_name,
        category="installment",
        sent_by=request.user,
    )
    return JsonResponse({"ok": True, "message": "پیامک یادآوری سررسید قسط ارسال شد."})


# ───────────────────────── ۷) پنل پیامک‌ها (SMS Panel) ─────────────────────────

@require_http_methods(["GET"])
def sms_logs_view(request):
    denied = _require_perm(request, "sms")
    if denied:
        return denied
    _ensure_default_sms_templates()
    category = (request.GET.get("category") or "").strip()
    qs = SMSLog.objects.all()
    if category and category != "all":
        qs = qs.filter(category=category)
    cfg = get_sms_config()
    return JsonResponse({
        "provider": cfg["provider"],
        "is_configured": cfg["provider"] != "sandbox" and bool(cfg["api_key"] or cfg["username"]),
        "items": [
            {
                "id": s.id,
                "recipient_phone": s.recipient_phone,
                "recipient_name": s.recipient_name,
                "message": s.message,
                "category": s.category,
                "provider": s.provider,
                "status": s.status,
                "provider_message_id": s.provider_message_id,
                "error_message": s.error_message,
                "created_at_jalali": format_jalali_datetime(s.created_at),
            }
            for s in qs[:300]
        ],
    })


@require_http_methods(["POST"])
def sms_send_view(request):
    """ارسال پیامک تکی یا گروهی (مثلاً به والدین یک دوره یا همه کاربران) از پنل مدیریت."""
    denied = _require_perm(request, "sms")
    if denied:
        return denied
    data = _body(request)
    if data is None:
        return _err("درخواست نامعتبر است.")
    message = str(data.get("message") or "").strip()
    if not message:
        return _err("متن پیامک نمی‌تواند خالی باشد.")

    target = (data.get("target") or "single").strip()
    recipients = []  # list of (phone, name)

    if target == "single":
        phone = _norm_digits(data.get("phone") or "")
        if not phone:
            return _err("شماره گیرنده الزامی است.")
        recipients.append((phone, str(data.get("recipient_name") or "").strip()))
    elif target == "course":
        course_id = _int_val(data.get("course_id"), 0)
        if not course_id:
            return _err("انتخاب دوره الزامی است.")
        for e in Enrollment.objects.filter(course_id=course_id, is_deleted=False, status="approved"):
            if e.phone:
                recipients.append((e.phone, e.full_name))
    elif target == "all_students":
        for u in User.objects.filter(is_staff=False, is_active=True).select_related("profile"):
            p = getattr(u, "profile", None)
            if p and p.phone:
                recipients.append((p.phone, p.full_name or u.username))
    else:
        return _err("مقصد ارسال پیامک نامعتبر است.")

    if not recipients:
        return _err("هیچ شماره تماس معتبری برای ارسال یافت نشد.", 404)

    # حذف شماره‌های تکراری
    seen = set()
    sent_count = 0
    for ph, name in recipients:
        if ph in seen:
            continue
        seen.add(ph)
        send_sms(ph, message, recipient_name=name, category="manual", sent_by=request.user)
        sent_count += 1

    _log_activity(request.user, "send_sms", "sms", None, f"ارسال پیامک ({sent_count} گیرنده)")
    return JsonResponse({"ok": True, "sent_count": sent_count, "message": f"پیامک برای {sent_count} مخاطب ثبت/ارسال شد."})


@require_http_methods(["GET"])
def sms_templates_view(request):
    denied = _require_perm(request, "sms")
    if denied:
        return denied
    _ensure_default_sms_templates()
    return JsonResponse({
        "items": [
            {
                "id": t.id,
                "code": t.code,
                "title": t.title,
                "body": t.body,
                "is_active": t.is_active,
                "updated_at_jalali": format_jalali_datetime(t.updated_at),
            }
            for t in SMSTemplate.objects.all()
        ]
    })


@require_http_methods(["PUT", "PATCH"])
def sms_template_detail(request, pk):
    denied = _require_perm(request, "sms")
    if denied:
        return denied
    tpl = SMSTemplate.objects.filter(pk=pk).first()
    if not tpl:
        return _err("قالب پیامک یافت نشد.", 404)
    data = _body(request) or {}
    if "title" in data:
        tpl.title = str(data["title"]).strip()[:120]
    if "body" in data:
        tpl.body = str(data["body"]).strip()[:1000]
    if "is_active" in data:
        tpl.is_active = bool(data["is_active"])
    tpl.save()
    return JsonResponse({"ok": True, "id": tpl.id, "title": tpl.title, "body": tpl.body, "is_active": tpl.is_active})


# ───────────────────────── ۸) گزارش‌گیری جامع سالانه/ماهانه با فیلترها و حفظ سوابق حذف‌شده ─────────────────────────

def _resolve_jalali_range(request):
    """Parse period=annual|monthly|range|all, jalali_year, jalali_month, date_from, date_to."""
    today = timezone.localdate()
    cur_jy, cur_jm, _ = gregorian_to_jalali(today.year, today.month, today.day)

    period = (request.GET.get("period") or "all").strip().lower()
    jy = _int_val(request.GET.get("year"), cur_jy)
    jm = _int_val(request.GET.get("month"), cur_jm)
    if jm < 1 or jm > 12:
        jm = cur_jm

    start_d, end_d = None, None
    label = "کل بازه زمانی"
    if period == "annual":
        start_d, end_d = jalali_year_bounds(jy)
        label = f"گزارش سالانه {jy}"
    elif period == "monthly":
        start_d, end_d = jalali_month_bounds(jy, jm)
        label = f"گزارش ماهانه {JALALI_MONTHS[jm]} {jy}"
    elif period == "range":
        start_d = parse_any_date(request.GET.get("date_from"))
        end_d = parse_any_date(request.GET.get("date_to"))
        if start_d and end_d:
            label = f"بازه {format_jalali(start_d)} تا {format_jalali(end_d)}"

    return period, jy, jm, start_d, end_d, label, cur_jy, cur_jm


@require_http_methods(["GET"])
def reports(request):
    """
    گزارش‌گیری جامع سالانه، ماهانه و بازه دلخواه (شمسی):
    - شامل تمام دوره‌ها (فعال، برگزار شده و حتی حذف‌شده‌ها!)
    - فیلتر بر اساس بازه زمانی شمسی، نوع دوره (آموزشی/ورزشی)، شیوه برگزاری و وضعیت
    - آمار کامل رزرواسیون سالن و خوابگاه، حضور و غیاب و تفکیک ماه‌به‌ماه سال شمسی
    """
    denied = _require_perm(request, "overview")
    if denied:
        return denied

    from .views import ensure_default_accommodations
    ensure_default_accommodations()

    today = timezone.localdate()
    period, jy, jm, start_d, end_d, range_label, cur_jy, cur_jm = _resolve_jalali_range(request)
    category = (request.GET.get("category") or "all").strip()
    delivery_mode = (request.GET.get("delivery_mode") or "all").strip()
    course_state = (request.GET.get("course_state") or "all").strip()  # all / active / completed / deleted
    instructor_id_raw = (request.GET.get("instructor_id") or "").strip()
    instructor_id = int(instructor_id_raw) if instructor_id_raw.isdigit() else None

    # فیلتر دوره‌ها (شامل حذف‌شده‌ها برای حفظ سابقه کامل!)
    course_qs = Course.objects.select_related("instructor").all()
    if instructor_id:
        course_qs = course_qs.filter(instructor_id=instructor_id)
    if category in ("educational", "sports"):
        course_qs = course_qs.filter(category=category)
    if delivery_mode in ("in_person", "online"):
        course_qs = course_qs.filter(delivery_mode=delivery_mode)
    if course_state == "active":
        course_qs = course_qs.filter(is_deleted=False, is_active=True)
    elif course_state == "completed":
        course_qs = course_qs.filter(course_status="completed")
    elif course_state == "deleted":
        course_qs = course_qs.filter(is_deleted=True)

    enr_qs = Enrollment.objects.all()
    stay_qs = Stay.objects.all()
    hall_qs = HallBooking.objects.all()
    att_qs = Attendance.objects.all()
    act_qs = ActivityLog.objects.select_related("actor", "actor__profile").all()

    if start_d:
        enr_qs = enr_qs.filter(created_at__gte=_day_start_dt(start_d))
        stay_qs = stay_qs.filter(Q(check_in__gte=start_d) | Q(created_at__gte=_day_start_dt(start_d)))
        hall_qs = hall_qs.filter(Q(booking_date__gte=start_d) | Q(created_at__gte=_day_start_dt(start_d)))
        att_qs = att_qs.filter(date__gte=start_d)
        act_qs = act_qs.filter(created_at__gte=_day_start_dt(start_d))
    if end_d:
        enr_qs = enr_qs.filter(created_at__lte=_day_end_dt(end_d))
        stay_qs = stay_qs.filter(Q(check_in__lte=end_d) | Q(created_at__lte=_day_end_dt(end_d)))
        hall_qs = hall_qs.filter(Q(booking_date__lte=end_d) | Q(created_at__lte=_day_end_dt(end_d)))
        att_qs = att_qs.filter(date__lte=end_d)
        act_qs = act_qs.filter(created_at__lte=_day_end_dt(end_d))

    if category in ("educational", "sports"):
        enr_qs = enr_qs.filter(course__category=category)
        att_qs = att_qs.filter(course__category=category)
    if delivery_mode in ("in_person", "online"):
        enr_qs = enr_qs.filter(course__delivery_mode=delivery_mode)
        att_qs = att_qs.filter(course__delivery_mode=delivery_mode)

    can_see_fin = has_permission(request.user, "financial_reports")
    courses_out = []
    for c in course_qs:
        c_enr_qs = enr_qs.filter(course=c).exclude(status="rejected")
        c_enr = c_enr_qs.count()
        c_att_qs = att_qs.filter(course=c)
        c_marks = c_att_qs.count()
        c_came = c_att_qs.filter(status__in=("present", "late")).count()
        c_sessions = c_att_qs.values("date").distinct().count()
        c_tx_qs = PaymentTransaction.objects.filter(enrollment__course=c).exclude(status="cancelled")
        if start_d:
            c_tx_qs = c_tx_qs.filter(created_at__gte=_day_start_dt(start_d))
        if end_d:
            c_tx_qs = c_tx_qs.filter(created_at__lte=_day_end_dt(end_d))
        c_fin = c_tx_qs.aggregate(
            gross=Coalesce(Sum("base_amount"), 0),
            discounts=Coalesce(Sum("discount_amount"), 0),
            collected=Coalesce(Sum("paid_amount"), 0),
        )
        courses_out.append({
            "id": c.id,
            "title": c.title,
            "category": c.category,
            "delivery_mode": c.delivery_mode,
            "instructor_id": c.instructor_id,
            "instructor_name": c.instructor.full_name if c.instructor else "",
            "capacity": c.capacity,
            "fee": c.fee,
            "enrolled": c_enr,
            "sessions_held": c_sessions,
            "financial_gross": c_fin["gross"] if can_see_fin else None,
            "financial_discounts": c_fin["discounts"] if can_see_fin else None,
            "financial_collected": c_fin["collected"] if can_see_fin else None,
            "expected_tuition": (c_enr * int(c.fee or 0)) if can_see_fin else None,
            "course_status": "deleted" if c.is_deleted else ("inactive" if not c.is_active else c.course_status),
            "is_active": c.is_active,
            "is_deleted": c.is_deleted,
            "deleted_at_jalali": format_jalali_datetime(c.deleted_at) if c.deleted_at else "",
            "created_at_jalali": format_jalali(c.created_at) if c.created_at else "",
            "attendance_rate": round(c_came * 100 / c_marks) if c_marks else None,
        })

    # نمودار حضور ۱۴ روز اخیر (با تاریخ شمسی)
    daily = []
    for i in range(13, -1, -1):
        d = today - timedelta(days=i)
        dqs = Attendance.objects.filter(date=d)
        total = dqs.count()
        came = dqs.filter(status__in=("present", "late")).count()
        daily.append({
            "date": d.isoformat(),
            "date_jalali": format_jalali(d),
            "rate": round(came * 100 / total) if total else None,
        })

    # تفکیک ۱۲ ماه سال شمسی انتخاب‌شده (برای گزارش سالانه)
    monthly_breakdown = []
    for m in range(1, 13):
        ms, me = jalali_month_bounds(jy, m)
        m_enr = Enrollment.objects.filter(created_at__gte=_day_start_dt(ms), created_at__lte=_day_end_dt(me), is_deleted=False, status="approved").count()
        m_halls = HallBooking.objects.filter(booking_date__gte=ms, booking_date__lte=me).count()
        m_stays = Stay.objects.filter(check_in__gte=ms, check_in__lte=me).count()
        m_courses = Course.objects.filter(Q(created_at__gte=_day_start_dt(ms), created_at__lte=_day_end_dt(me)) | Q(start_date__gte=ms, start_date__lte=me)).count()
        monthly_breakdown.append({
            "month": m,
            "month_name": JALALI_MONTHS[m],
            "enrollments": m_enr,
            "hall_bookings": m_halls,
            "stays": m_stays,
            "courses_started": m_courses,
        })

    acc_cap = sum(Accommodation.objects.filter(is_active=True, is_deleted=False).values_list("capacity", flat=True))
    acc_occ = (
        Stay.objects.filter(
            is_deleted=False,
            status__in=["pending", "awaiting_contract", "awaiting_payment", "approved"],
            check_in__lte=today,
            check_out__gte=today,
        ).aggregate(total=Coalesce(Sum("guests_count"), 0))["total"]
        or 0
    )

    # آمار جامع عملکرد مربیان در بازه انتخابی (تعداد دوره، عناوین دوره‌ها، تعداد دانش‌آموز، تعداد جلسات، نرخ حضور)
    inst_qs = Instructor.objects.all().order_by("full_name")
    if instructor_id:
        inst_qs = inst_qs.filter(pk=instructor_id)
    instructors_performance = []
    for inst in inst_qs:
        i_courses = [c for c in courses_out if c.get("instructor_id") == inst.id]
        if instructor_id is None and not i_courses and inst.is_deleted:
            continue
        i_enr = sum(c["enrolled"] for c in i_courses)
        i_sess = sum(c["sessions_held"] for c in i_courses)
        i_rates = [c["attendance_rate"] for c in i_courses if c["attendance_rate"] is not None]
        i_avg_rate = round(sum(i_rates) / len(i_rates)) if i_rates else None
        i_collected = sum((c["financial_collected"] or 0) for c in i_courses) if can_see_fin else None
        instructors_performance.append({
            "id": inst.id,
            "full_name": inst.full_name,
            "employment_type": inst.employment_type,
            "employment_type_label": "مربی رسمی آموزش و پرورش" if inst.employment_type == "official_moe" else "مربی قراردادی",
            "specialty": inst.specialty or "",
            "is_active": inst.is_active,
            "courses_count": len(i_courses),
            "active_courses_count": sum(1 for c in i_courses if not c["is_deleted"] and c["is_active"]),
            "deleted_courses_count": sum(1 for c in i_courses if c["is_deleted"]),
            "course_titles": [c["title"] for c in i_courses],
            "total_students": i_enr,
            "total_sessions": i_sess,
            "attendance_rate": i_avg_rate,
            "financial_collected": i_collected,
        })

    # تفکیک رزرو سالن‌ها بر اساس نام سالن
    hall_names = sorted(set(hall_qs.values_list("hall", flat=True)))
    bookings_breakdown = []
    for hname in hall_names:
        hsub = hall_qs.filter(hall=hname)
        bookings_breakdown.append({
            "hall": hname,
            "total": hsub.count(),
            "approved": hsub.filter(status="approved", is_deleted=False).count(),
            "pending": hsub.filter(status__in=["pending", "awaiting_contract", "awaiting_payment"], is_deleted=False).count(),
            "rejected_or_cancelled": hsub.filter(status__in=["rejected", "cancelled"]).count(),
        })

    # آمار کل جلسات، میانگین حضور، قراردادها و پیامک‌ها در بازه
    total_sessions_held = sum(c["sessions_held"] for c in courses_out)
    all_att_marks = att_qs.count()
    all_att_came = att_qs.filter(status__in=("present", "late")).count()
    avg_attendance_rate = round(all_att_came * 100 / all_att_marks) if all_att_marks else None
    contracts_qs = ContractInstance.objects.all()
    sms_qs = SMSLog.objects.all()
    if start_d:
        contracts_qs = contracts_qs.filter(created_at__gte=_day_start_dt(start_d))
        sms_qs = sms_qs.filter(created_at__gte=_day_start_dt(start_d))
    if end_d:
        contracts_qs = contracts_qs.filter(created_at__lte=_day_end_dt(end_d))
        sms_qs = sms_qs.filter(created_at__lte=_day_end_dt(end_d))

    return JsonResponse({
        "filter": {
            "period": period,
            "year": jy,
            "month": jm,
            "current_jalali_year": cur_jy,
            "current_jalali_month": cur_jm,
            "label": range_label,
            "category": category,
            "delivery_mode": delivery_mode,
            "course_state": course_state,
            "instructor_id": instructor_id or "",
        },
        "instructors_list": [
            {"id": inst.id, "full_name": inst.full_name}
            for inst in Instructor.objects.all().order_by("full_name")
        ],
        "totals": {
            "students": User.objects.filter(is_staff=False).count(),
            "courses": Course.objects.filter(is_active=True, is_deleted=False).count(),
            "courses_all": course_qs.count(),
            "courses_completed": course_qs.filter(course_status="completed", is_deleted=False).count(),
            "courses_inactive": course_qs.filter(is_active=False, is_deleted=False).count(),
            "courses_deleted": course_qs.filter(is_deleted=True).count(),
            "instructors": Instructor.objects.filter(is_active=True, is_deleted=False).count(),
            "accommodation_capacity": acc_cap,
            "accommodation_occupied": acc_occ,
            "enrollments": enr_qs.filter(is_deleted=False, status="approved").count(),
            "sessions_held_total": total_sessions_held,
            "attendance_rate_avg": avg_attendance_rate,
            "contracts_total": contracts_qs.count(),
            "contracts_signed": contracts_qs.filter(signed_by_user=True).count(),
            "sms_sent": sms_qs.count(),
            "hall_bookings_total": hall_qs.count(),
            "hall_bookings_approved": hall_qs.filter(status="approved", is_deleted=False).count(),
            "hall_bookings_deleted": hall_qs.filter(is_deleted=True).count(),
            "stays_total": stay_qs.count(),
            "stays_approved": stay_qs.filter(status="approved", is_deleted=False).count(),
            "stays_deleted": stay_qs.filter(is_deleted=True).count(),
            "pending_stays": Stay.objects.filter(status="pending", is_deleted=False).count(),
            "pending_bookings": HallBooking.objects.filter(status="pending", is_deleted=False).count(),
            "pending_discounts": DiscountRequest.objects.filter(status__in=["pending_review", "referred_to_higher"]).count(),
        },
        "courses": courses_out,
        "instructors_performance": instructors_performance,
        "bookings_breakdown": bookings_breakdown,
        "daily_attendance": daily,
        "monthly_breakdown": monthly_breakdown,
        "recent_activities": [
            {
                "id": a.id,
                "action": a.action,
                "entity_type": a.entity_type,
                "title": a.title,
                "actor": (getattr(a.actor, "profile", None).full_name if a.actor and getattr(a.actor, "profile", None) and a.actor.profile.full_name else (a.actor.username if a.actor else "سیستم")),
                "created_at_jalali": format_jalali_datetime(a.created_at),
            }
            for a in act_qs[:40]
        ],
    })


# ───────────────────────── ۹) گزارش‌گیری مالی کانون (درآمدها، تخفیف‌ها، ریز درآمدها و اقساط) ─────────────────────────

@require_http_methods(["GET"])
def financial_reports(request):
    denied = _require_perm(request, "financial_reports")
    if denied:
        return denied

    period, jy, jm, start_d, end_d, range_label, cur_jy, cur_jm = _resolve_jalali_range(request)
    source = (request.GET.get("source") or "all").strip()
    pay_status = (request.GET.get("status") or request.GET.get("payment_status") or "all").strip()
    pay_method = (request.GET.get("method") or "all").strip()

    tx_qs = PaymentTransaction.objects.exclude(status="cancelled").prefetch_related("installments").order_by("-created_at")
    disc_qs = DiscountRequest.objects.filter(status="approved").select_related("reviewed_by", "reviewed_by__profile")

    if start_d:
        tx_qs = tx_qs.filter(created_at__gte=_day_start_dt(start_d))
        disc_qs = disc_qs.filter(created_at__gte=_day_start_dt(start_d))
    if end_d:
        tx_qs = tx_qs.filter(created_at__lte=_day_end_dt(end_d))
        disc_qs = disc_qs.filter(created_at__lte=_day_end_dt(end_d))
    if source in ("hall", "stay", "course", "other"):
        tx_qs = tx_qs.filter(target_type=source)
        if source in ("hall", "stay", "course"):
            disc_qs = disc_qs.filter(target_type=source)
    if pay_status in ("paid", "partial", "pending", "failed"):
        tx_qs = tx_qs.filter(status=pay_status)
    if pay_method in ("online", "pos", "installment", "cash", "card_to_card"):
        tx_qs = tx_qs.filter(payment_method=pay_method)

    tx_list = list(tx_qs)
    disc_list = list(disc_qs.order_by("-reviewed_at", "-created_at"))
    # مجموع تخفیف‌ها شامل تخفیف‌های ثبت‌شده در تراکنش‌ها + تخفیف‌های مصوبی که هنوز تراکنش مالی برایشان ثبت نشده است
    tx_hb_ids = {t.hall_booking_id for t in tx_list if t.hall_booking_id and t.discount_amount > 0}
    tx_st_ids = {t.stay_id for t in tx_list if t.stay_id and t.discount_amount > 0}
    tx_enr_ids = {t.enrollment_id for t in tx_list if t.enrollment_id and t.discount_amount > 0}
    standalone_disc_sum = 0
    for dr in disc_list:
        already_in_tx = (
            (dr.hall_booking_id and dr.hall_booking_id in tx_hb_ids)
            or (dr.stay_id and dr.stay_id in tx_st_ids)
            or (dr.enrollment_id and dr.enrollment_id in tx_enr_ids)
        )
        if not already_in_tx:
            standalone_disc_sum += int(dr.approved_amount or 0)

    gross_revenue = sum(t.base_amount for t in tx_list)
    total_discounts = sum(t.discount_amount for t in tx_list) + standalone_disc_sum
    net_revenue = sum(t.final_amount for t in tx_list)
    collected_revenue = sum(t.paid_amount for t in tx_list)
    remaining_receivables = sum(max(0, t.final_amount - t.paid_amount) for t in tx_list)

    # تفکیک درآمد بر اساس منبع (دوره، سالن، خوابگاه، سایر)
    by_source = {}
    for key, label in [("course", "دوره‌های آموزشی و ورزشی"), ("hall", "رزرو سالن‌ها"), ("stay", "رزرو خوابگاه و اقامتگاه"), ("other", "سایر درآمدها")]:
        rows = [t for t in tx_list if t.target_type == key]
        by_source[key] = {
            "source": key,
            "label": label,
            "count": len(rows),
            "gross": sum(t.base_amount for t in rows),
            "discount": sum(t.discount_amount for t in rows),
            "discounts": sum(t.discount_amount for t in rows),
            "net": sum(t.final_amount for t in rows),
            "collected": sum(t.paid_amount for t in rows),
        }

    def _chan_stats(rows, key, label):
        return {
            "channel": key,
            "label": label,
            "count": len(rows),
            "gross": sum(t.base_amount for t in rows),
            "discounts": sum(t.discount_amount for t in rows),
            "net": sum(t.final_amount for t in rows),
            "collected": sum(t.paid_amount for t in rows),
        }

    by_channel = [
        _chan_stats([t for t in tx_list if t.payment_method == "online"], "online", "درگاه پرداخت آنلاین (سامانه)"),
        _chan_stats([t for t in tx_list if t.payment_method == "pos"], "pos", "دستگاه پوز محلی (POS)"),
        _chan_stats([t for t in tx_list if t.payment_method == "installment"], "installment", "پرداخت اقساطی"),
        _chan_stats([t for t in tx_list if t.payment_method in ("cash", "card_to_card")], "other", "نقدی و کارت‌به‌کارت"),
    ]
    gateway_collected = sum(t.paid_amount for t in tx_list if t.payment_method == "online")
    pos_collected = sum(t.paid_amount for t in tx_list if t.payment_method == "pos")

    # گزارش دقیق اقساط (زمان سررسید و وضعیت پرداخت)
    inst_qs = Installment.objects.exclude(status="cancelled").select_related("transaction").order_by("due_date", "installment_number")
    if start_d:
        inst_qs = inst_qs.filter(due_date__gte=start_d)
    if end_d:
        inst_qs = inst_qs.filter(due_date__lte=end_d)
    if source in ("hall", "stay", "course", "other"):
        inst_qs = inst_qs.filter(transaction__target_type=source)

    inst_items = [_installment_dict(i) for i in inst_qs]
    inst_summary = {
        "total_count": len(inst_items),
        "paid_count": sum(1 for i in inst_items if i["status"] == "paid"),
        "paid_amount": sum(i["amount"] for i in inst_items if i["status"] == "paid"),
        "pending_count": sum(1 for i in inst_items if i["status"] == "pending"),
        "pending_amount": sum(i["amount"] for i in inst_items if i["status"] == "pending"),
        "overdue_count": sum(1 for i in inst_items if i["status"] == "overdue"),
        "overdue_amount": sum(i["amount"] for i in inst_items if i["status"] == "overdue"),
    }

    # روند ماهانه مالی سال شمسی انتخاب‌شده
    monthly_financial = []
    for m in range(1, 13):
        ms, me = jalali_month_bounds(jy, m)
        m_tx = PaymentTransaction.objects.exclude(status="cancelled").filter(created_at__gte=_day_start_dt(ms), created_at__lte=_day_end_dt(me))
        agg = m_tx.aggregate(
            gross=Coalesce(Sum("base_amount"), 0),
            discount=Coalesce(Sum("discount_amount"), 0),
            net=Coalesce(Sum("final_amount"), 0),
            collected=Coalesce(Sum("paid_amount"), 0),
        )
        monthly_financial.append({
            "month": m,
            "month_name": JALALI_MONTHS[m],
            "gross": agg["gross"],
            "discount": agg["discount"],
            "net": agg["net"],
            "collected": agg["collected"],
        })

    return JsonResponse({
        "filter": {
            "period": period,
            "year": jy,
            "month": jm,
            "current_jalali_year": cur_jy,
            "current_jalali_month": cur_jm,
            "label": range_label,
            "source": source,
            "payment_status": pay_status,
        },
        "summary": {
            "gross_revenue": gross_revenue,
            "total_discounts": total_discounts,
            "approved_discounts_count": disc_qs.count(),
            "net_revenue": net_revenue,
            "collected_revenue": collected_revenue,
            "remaining_receivables": remaining_receivables,
            "transactions_count": len(tx_list),
            "gateway_collected": gateway_collected,
            "pos_collected": pos_collected,
        },
        "by_source": list(by_source.values()),
        "by_channel": by_channel,
        "monthly_financial": monthly_financial,
        "approved_discounts": [_discount_dict(d) for d in disc_list],
        "installments_summary": inst_summary,
        "installments": inst_items,
        "itemized_revenues": [_payment_dict(t) for t in tx_list],
        "approved_discounts": [_discount_dict(d) for d in disc_qs],
    })


# ───────────────────────── ۱۰) خلاصه مالی محدود برای کارشناس (فقط در حد اطلاع) ─────────────────────────

@require_http_methods(["GET"])
def financial_summary_for_expert(request):
    """خلاصه بسیار محدود وضعیت مالی برای کارشناس (بدون دسترسی به مبالغ ریز، پوز و گزارش مالی)."""
    denied = _require_perm(request, "financial_summary")
    if denied:
        return denied
    return JsonResponse({
        "role": get_user_access_level(request.user),
        "paid_bookings": HallBooking.objects.filter(is_deleted=False, payment_status="paid").count(),
        "unpaid_bookings": HallBooking.objects.filter(is_deleted=False, status__in=["awaiting_payment", "awaiting_contract"]).count(),
        "paid_stays": Stay.objects.filter(is_deleted=False, payment_status="paid").count(),
        "unpaid_stays": Stay.objects.filter(is_deleted=False, status__in=["awaiting_payment", "awaiting_contract"]).count(),
        "pending_discounts": DiscountRequest.objects.filter(status__in=["pending_review", "referred_to_higher"]).count(),
    })


# ───────────────────────── ۱۱) بارگذاری و دریافت امن قرارداد مربی (فقط مدیر کانون) ─────────────────────────

@require_http_methods(["GET", "POST", "DELETE"])
def instructor_contract_view(request, pk):
    """مدیریت فایل قرارداد مربی (بارگذاری اختیاری، دانلود احرازهویت‌شده و حذف) — صرفاً برای مدیر کانون."""
    denied = _require_perm(request, "instructor_contracts")
    if denied:
        return denied
    inst = Instructor.objects.filter(pk=pk, is_deleted=False).first()
    if not inst:
        return _err("مربی مورد نظر یافت نشد.", 404)

    if request.method == "GET":
        if not inst.contract_stored_name:
            return _err("برای این مربی قراردادی بارگذاری نشده است.", 404)
        file_path = get_private_contracts_dir() / os.path.basename(inst.contract_stored_name)
        if not file_path.exists() or not file_path.is_file():
            return _err("فایل قرارداد در سرور یافت نشد.", 404)
        return FileResponse(
            open(file_path, "rb"),
            as_attachment=True,
            filename=inst.contract_original_name or file_path.name,
        )

    if request.method == "DELETE":
        if inst.contract_stored_name:
            remove_private_contract_file(inst.contract_stored_name)
            inst.contract_stored_name = ""
            inst.contract_original_name = ""
            inst.contract_uploaded_at = None
            inst.save(update_fields=["contract_stored_name", "contract_original_name", "contract_uploaded_at"])
            _log_activity(request.user, "delete_instructor_contract", "instructor", inst.id, f"حذف فایل قرارداد مربی {inst.full_name}")
        return JsonResponse({"ok": True, "message": "فایل قرارداد مربی حذف شد."})

    uploaded = request.FILES.get("contract_file") or request.FILES.get("file")
    if not uploaded:
        return _err("لطفاً فایل قرارداد (PDF، JPG یا PNG) را انتخاب کنید.")
    try:
        stored_name, orig_name = validate_and_save_instructor_contract(uploaded)
    except ValueError as exc:
        return _err(str(exc), 400)

    old_name = inst.contract_stored_name
    inst.contract_stored_name = stored_name
    inst.contract_original_name = orig_name
    inst.contract_uploaded_at = timezone.now()
    inst.save(update_fields=["contract_stored_name", "contract_original_name", "contract_uploaded_at"])
    if old_name:
        remove_private_contract_file(old_name)
    _log_activity(request.user, "upload_instructor_contract", "instructor", inst.id, f"بارگذاری فایل قرارداد مربی {inst.full_name}")
    return JsonResponse({
        "ok": True,
        "message": "فایل قرارداد مربی با موفقیت و به صورت امن بارگذاری شد.",
        "contract_original_name": orig_name,
        "contract_uploaded_at_jalali": format_jalali_datetime(inst.contract_uploaded_at),
    })


# ───────────────────────── ۱۲) پروتکل امن بازیابی رمز عبور با پیامک (OTP) ─────────────────────────

@require_http_methods(["POST"])
def password_reset_request(request):
    """گام اول بازیابی رمز عبور: دریافت نام کاربری + شماره موبایل ثبت‌شده و ارسال کد یک‌بارمصرف ۶ رقمی با پیامک."""
    data = _body(request)
    if data is None:
        return _err("درخواست نامعتبر است.")
    username = str(data.get("username") or "").strip()
    phone = _norm_digits(data.get("phone") or "").replace(" ", "").replace("-", "")
    if not username or not phone:
        return _err("نام کاربری و شماره موبایل ثبت‌شده الزامی است.")

    ip = _client_ip(request)
    now = timezone.now()
    window_15m = now - timedelta(minutes=15)

    recent_count = PasswordResetOTP.objects.filter(
        created_at__gte=window_15m
    ).filter(Q(ip_address=ip) | Q(phone=phone)).count()
    if recent_count >= 3:
        return _err("تعداد درخواست‌های بازیابی رمز بیش از حد مجاز است. لطفاً ۱۵ دقیقه دیگر تلاش کنید.", 429)

    cooldown = now - timedelta(seconds=60)
    if PasswordResetOTP.objects.filter(created_at__gte=cooldown, phone=phone).exists():
        return _err("لطفاً ۶۰ ثانیه تا درخواست مجدد کد صبر کنید.", 429)

    generic_msg = "در صورت تطابق نام کاربری و شماره موبایل ثبت‌شده، کد تأیید ۶ رقمی (با اعتبار ۵ دقیقه) پیامک شد."

    user = User.objects.filter(username__iexact=username, is_active=True).select_related("profile").first()
    prof = getattr(user, "profile", None) if user else None
    stored_phone = _norm_digits(getattr(prof, "phone", "") or "").replace(" ", "").replace("-", "")

    if user and stored_phone and stored_phone == phone:
        PasswordResetOTP.objects.filter(user=user, is_used=False).update(is_used=True)
        otp_code = generate_otp_code()
        salt = generate_otp_salt()
        PasswordResetOTP.objects.create(
            user=user,
            phone=phone,
            salt=salt,
            code_hash=hash_otp(salt, otp_code),
            ip_address=ip,
            expires_at=now + timedelta(minutes=5),
        )
        send_sms(
            phone,
            f"کد تأیید بازیابی رمز عبور کانون دانش‌آموزی: {otp_code} (اعتبار: ۵ دقیقه). این کد را در اختیار دیگران قرار ندهید.",
            recipient_name=prof.full_name if prof else user.username,
            category="password_reset_otp",
            sent_by=None,
        )
        _log_activity(user, "password_reset_requested", "user", user.id, f"درخواست بازیابی رمز عبور پیامکی برای {user.username}")

    return JsonResponse({"ok": True, "message": generic_msg})


@require_http_methods(["POST"])
def password_reset_confirm(request):
    """گام دوم بازیابی رمز عبور: بررسی کد OTP رمزنگاری‌شده و ثبت رمز عبور جدید قوی."""
    data = _body(request)
    if data is None:
        return _err("درخواست نامعتبر است.")
    username = str(data.get("username") or "").strip()
    otp_code = _norm_digits(data.get("otp_code") or "").strip()
    new_password = str(data.get("new_password") or "")

    if not username or not otp_code or not new_password:
        return _err("نام کاربری، کد تأیید ۶ رقمی و رمز عبور جدید الزامی هستند.")

    pw_err = validate_strong_password(new_password)
    if pw_err:
        return _err(pw_err)

    user = User.objects.filter(username__iexact=username, is_active=True).first()
    if not user:
        return _err("کد تأیید نامعتبر یا منقضی شده است.", 400)

    otp = PasswordResetOTP.objects.filter(
        user=user,
        is_used=False,
        expires_at__gt=timezone.now(),
    ).order_by("-created_at").first()
    if not otp:
        return _err("کد تأیید نامعتبر یا منقضی شده است. لطفاً مجدداً کد درخواست کنید.", 400)

    if otp.attempts >= 5:
        otp.is_used = True
        otp.save(update_fields=["is_used"])
        return _err("تعداد تلاش‌های اشتباه بیش از حد مجاز بود. لطفاً کد جدید درخواست کنید.", 429)

    if not verify_otp_hash(otp.salt, otp_code, otp.code_hash):
        otp.attempts += 1
        if otp.attempts >= 5:
            otp.is_used = True
        otp.save(update_fields=["attempts", "is_used"])
        return _err("کد تأیید واردشده اشتباه است.", 400)

    with transaction.atomic():
        otp.is_used = True
        otp.save(update_fields=["is_used"])
        PasswordResetOTP.objects.filter(user=user, is_used=False).update(is_used=True)
        user.set_password(new_password)
        user.save(update_fields=["password"])
        LoginAttempt.objects.filter(username__iexact=user.username, succeeded=False).delete()
        _log_activity(user, "password_reset_completed", "user", user.id, f"تغییر موفق رمز عبور از طریق پیامک برای {user.username}")

    return JsonResponse({"ok": True, "message": "رمز عبور شما با موفقیت تغییر یافت. اکنون می‌توانید وارد شوید."})


# ───────────────────────── ۱۲) بررسی عملکرد مربیان ─────────────────────────

@require_http_methods(["GET"])
def instructor_performance_view(request, pk):
    """گزارش جامع عملکرد یک مربی: تمام دوره‌ها (فعال، برگزارشده و حذف‌شده)، تعداد دانش‌آموزان، تعداد جلسات و نرخ حضور."""
    denied = _require_perm(request, "instructor_performance")
    if denied:
        return denied

    inst = Instructor.objects.filter(pk=pk).first()
    if not inst:
        return _err("مربی مورد نظر یافت نشد.", 404)

    period, jy, jm, start_d, end_d, range_label, cur_jy, cur_jm = _resolve_jalali_range(request)
    can_see_fin = has_permission(request.user, "financial_reports")

    courses_qs = Course.objects.filter(instructor=inst).order_by("-created_at")
    enr_base = Enrollment.objects.filter(course__instructor=inst, is_deleted=False, status="approved")
    att_base = Attendance.objects.filter(course__instructor=inst)
    tx_base = PaymentTransaction.objects.filter(enrollment__course__instructor=inst).exclude(status="cancelled")

    if start_d:
        enr_base = enr_base.filter(created_at__gte=_day_start_dt(start_d))
        att_base = att_base.filter(date__gte=start_d)
        tx_base = tx_base.filter(created_at__gte=_day_start_dt(start_d))
    if end_d:
        enr_base = enr_base.filter(created_at__lte=_day_end_dt(end_d))
        att_base = att_base.filter(date__lte=end_d)
        tx_base = tx_base.filter(created_at__lte=_day_end_dt(end_d))

    courses_list = []
    total_sessions = 0
    total_enrollments = 0
    total_collected = 0
    total_expected = 0
    total_discounts = 0

    for c in courses_qs:
        c_enr_qs = enr_base.filter(course=c)
        c_enr_count = c_enr_qs.count()
        c_att_qs = att_base.filter(course=c)
        c_marks = c_att_qs.count()
        c_came = c_att_qs.filter(status__in=("present", "late")).count()
        c_sessions = c_att_qs.values("date").distinct().count()

        c_fin = tx_base.filter(enrollment__course=c).aggregate(
            gross=Coalesce(Sum("base_amount"), 0),
            discounts=Coalesce(Sum("discount_amount"), 0),
            collected=Coalesce(Sum("paid_amount"), 0),
        )
        c_expected = c_enr_count * int(c.fee or 0)

        total_sessions += c_sessions
        total_enrollments += c_enr_count
        total_collected += int(c_fin["collected"] or 0)
        total_expected += c_expected
        total_discounts += int(c_fin["discounts"] or 0)

        courses_list.append({
            "id": c.id,
            "title": c.title,
            "category": c.category,
            "delivery_mode": c.delivery_mode,
            "course_status": "deleted" if c.is_deleted else ("inactive" if not c.is_active else c.course_status),
            "is_active": c.is_active,
            "is_deleted": c.is_deleted,
            "capacity": c.capacity,
            "fee": c.fee,
            "enrolled": c_enr_count,
            "sessions_held": c_sessions,
            "attendance_rate": round(c_came * 100 / c_marks) if c_marks else None,
            "start_date_jalali": format_jalali(c.start_date) if c.start_date else "",
            "created_at_jalali": format_jalali(c.created_at) if c.created_at else "",
            "financial_collected": int(c_fin["collected"] or 0) if can_see_fin else None,
            "financial_discounts": int(c_fin["discounts"] or 0) if can_see_fin else None,
            "expected_tuition": c_expected if can_see_fin else None,
        })

    # محاسبه تعداد دانش‌آموزان یکتا (بر اساس student_id یا کد ملی / شماره تماس)
    unique_keys = set()
    for e in enr_base.values("student_id", "national_code", "phone", "full_name"):
        if e["student_id"]:
            unique_keys.add(("u", e["student_id"]))
        elif e["national_code"]:
            unique_keys.add(("nc", e["national_code"]))
        elif e["phone"]:
            unique_keys.add(("ph", e["phone"]))
        else:
            unique_keys.add(("nm", e["full_name"]))

    all_marks = att_base.count()
    all_came = att_base.filter(status__in=("present", "late")).count()

    return JsonResponse({
        "filter": {
            "period": period,
            "year": jy,
            "month": jm,
            "current_jalali_year": cur_jy,
            "current_jalali_month": cur_jm,
            "label": range_label,
        },
        "instructor": {
            "id": inst.id,
            "full_name": inst.full_name,
            "employment_type": inst.employment_type,
            "employment_type_label": "مربی رسمی آموزش و پرورش" if inst.employment_type == "official_moe" else "مربی قراردادی",
            "specialty": inst.specialty or "",
            "phone": inst.phone or "",
            "is_active": inst.is_active,
        },
        "summary": {
            "total_courses": len(courses_list),
            "active_courses": sum(1 for c in courses_list if not c["is_deleted"] and c["is_active"]),
            "completed_courses": sum(1 for c in courses_list if c["course_status"] == "completed"),
            "deleted_courses": sum(1 for c in courses_list if c["is_deleted"]),
            "total_enrollments": total_enrollments,
            "unique_students": len(unique_keys),
            "total_sessions_held": total_sessions,
            "attendance_rate": round(all_came * 100 / all_marks) if all_marks else None,
            "total_collected": total_collected if can_see_fin else None,
            "total_expected": total_expected if can_see_fin else None,
            "total_discounts": total_discounts if can_see_fin else None,
        },
        "courses": courses_list,
    })
