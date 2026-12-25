"""JSON API for the public site, student panel, and management dashboard (plain Django, no DRF)."""
import json
import re
from datetime import date, time, timedelta
from functools import wraps

from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, Q, Sum
from django.db.models.functions import Coalesce
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_http_methods

from .jalali import format_jalali, format_jalali_datetime, parse_any_date
from .models import (
    Accommodation,
    Attendance,
    ContractTemplate,
    Course,
    DiscountRequest,
    Enrollment,
    HallBooking,
    Instructor,
    LoginAttempt,
    PaymentTransaction,
    Profile,
    Stay,
)
from .permissions import (
    ACCESS_LEVELS,
    DASHBOARD_ROLES,
    PROFILE_ACCESS_CHOICES,
    ROLE_SORT_ORDER,
    can_manage_target_user,
    get_assignable_roles,
    get_user_access_level,
    get_user_permissions,
    has_permission,
    is_dashboard_user,
    is_district_higher_authority,
    is_instructor,
    is_kanon_manager,
    normalize_access_level,
)
from .security import get_client_ip
from .services.payment_gateway import initiate_payment
from .services.sms_service import send_event_sms
from .views_extended import (  # noqa: F401
    _ensure_default_sms_templates,
    _log_activity,
    approve_booking_and_send_contract,
    approve_stay_and_send_contract,
    dashboard_contracts_list,
    dashboard_roles,
    discount_decide,
    discount_refer,
    discounts_list,
    financial_reports,
    installment_mark_paid,
    installment_send_reminder,
    installments_list,
    payment_callback,
    payment_initiate,
    payment_installments_create,
    payment_sandbox_complete,
    payment_status,
    payments_detail,
    payments_list,
    public_availability,
    public_contract_detail,
    public_contract_sign,
    reports,
    sms_logs_view,
    sms_send_view,
    sms_template_detail,
    sms_templates_view,
)

User = get_user_model()
USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,24}$")
DIGITS_RE = re.compile(r"\d+")
IRAN_MOBILE_RE = re.compile(r"^09\d{9}$")


# ───────────────────────────── اعتبارسنجی‌ها ─────────────────────────────

def err(message, status=400, fields=None):
    body = {"error": message}
    if fields:
        body["fields"] = fields
    return JsonResponse(body, status=status)


def body_of(request):
    try:
        data = json.loads(request.body or b"{}")
    except (ValueError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def normalize_digits(val):
    """Convert Persian/Arabic digits to ASCII digits."""
    if val is None:
        return ""
    s = str(val).strip()
    persian = "۰۱۲۳۴۵۶۷۸۹"
    arabic = "٠١٢٣٤٥٦٧٨٩"
    for i, ch in enumerate(persian):
        s = s.replace(ch, str(i))
    for i, ch in enumerate(arabic):
        s = s.replace(ch, str(i))
    return s


def validate_parent_phone(phone_raw: str):
    """نرمال‌سازی و اعتبارسنجی شماره موبایل والدین."""
    cleaned = "".join(DIGITS_RE.findall(normalize_digits(phone_raw or "")))
    if cleaned.startswith("98") and len(cleaned) == 12:
        cleaned = "0" + cleaned[2:]
    if not cleaned:
        return None, "وارد کردن شماره تماس والدین (پدر یا مادر) الزامی است."
    if not IRAN_MOBILE_RE.match(cleaned):
        return None, "شماره تماس والدین باید یک شماره موبایل ۱۱ رقمی معتبر با شروع 09 باشد."
    return cleaned, None


def admin_required(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return err("ابتدا وارد شوید.", 401)
        if not is_dashboard_user(request.user):
            return err("دسترسی مجاز نیست.", 403)
        return view(request, *args, **kwargs)
    return wrapper


def perm_required(perm):
    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return err("ابتدا وارد شوید.", 401)
            if not is_dashboard_user(request.user) or not has_permission(request.user, perm):
                return err("سطح دسترسی شما برای این بخش کافی نیست.", 403)
            return view(request, *args, **kwargs)
        return wrapper
    return decorator


def validation_response(exc):
    if hasattr(exc, "message_dict"):
        fields = {k: " ".join(v) for k, v in exc.message_dict.items()}
        first = next(iter(fields.values()), "اطلاعات نامعتبر است.")
        return err(first, 400, fields)
    return err(" ".join(exc.messages), 400)


def _resolve_instructor_for_user(user):
    """یافتن پروفایل مربی متصل به کاربر؛ در صورت نبود اتصال مستقیم، تطبیق امن با تلفن یا نام کامل."""
    if not user or not getattr(user, "is_authenticated", False):
        return None
    inst = Instructor.objects.filter(user=user, is_deleted=False).first()
    if inst:
        return inst
    prof = getattr(user, "profile", None)
    if prof:
        phone = normalize_digits(prof.phone)
        if phone:
            cand = Instructor.objects.filter(user__isnull=True, is_deleted=False, phone=phone).first()
            if cand:
                cand.user = user
                cand.save(update_fields=["user"])
                return cand
        fname = (prof.full_name or "").strip()
        if fname:
            cand = Instructor.objects.filter(user__isnull=True, is_deleted=False, full_name=fname).first()
            if cand:
                cand.user = user
                cand.save(update_fields=["user"])
                return cand
    return None


def _start_course_enrollment_payment(request, enrollments, payer_name, payer_phone):
    """ایجاد تراکنش پرداخت آنلاین برای یک یا چند ثبت‌نام دوره و شروع درگاه پرداخت."""
    total_amount = sum(int(e.final_amount or 0) for e in enrollments)
    titles = [e.course.title for e in enrollments if e.course]
    if len(titles) == 1:
        title = f"شهریه ثبت‌نام دوره «{titles[0]}»"
    else:
        title = f"شهریه ثبت‌نام {len(titles)} دوره ({'، '.join(titles[:3])})"
    enr_ids_note = "enrollment_ids:" + ",".join(str(e.id) for e in enrollments)
    primary_enr = enrollments[0]

    # لغو تراکنش‌های معلق قبلی برای همین ثبت‌نام تا فقط یک لینک معتبر وجود داشته باشد
    PaymentTransaction.objects.filter(
        enrollment=primary_enr, status="pending", payment_method="online"
    ).update(status="cancelled")

    tx = PaymentTransaction.objects.create(
        target_type="course",
        enrollment=primary_enr,
        title=title[:180],
        payer_name=(payer_name or "")[:120],
        payer_phone=(payer_phone or "")[:20],
        base_amount=total_amount,
        discount_amount=0,
        final_amount=total_amount,
        paid_amount=0,
        payment_method="online",
        status="pending",
        notes=enr_ids_note,
    )
    callback_url = request.build_absolute_uri(f"/api/payments/callback/?tx={tx.tracking_code}")
    gw = initiate_payment(
        amount=tx.final_amount,
        description=tx.title,
        callback_url=callback_url,
        mobile=tx.payer_phone,
        order_id=tx.tracking_code,
    )
    if not gw.get("ok"):
        tx.status = "failed"
        tx.save(update_fields=["status"])
        return tx, gw
    tx.gateway_provider = gw.get("provider") or "sandbox"
    tx.authority = gw.get("authority") or ""
    tx.save(update_fields=["gateway_provider", "authority"])
    return tx, gw


def user_dict(u, actor=None):
    p = getattr(u, "profile", None)
    level = get_user_access_level(u)
    level_label = dict(PROFILE_ACCESS_CHOICES).get(level, level)
    is_dash = level in DASHBOARD_ROLES
    inst_id = None
    if level == "instructor":
        inst = Instructor.objects.filter(user=u, is_deleted=False).first()
        inst_id = inst.id if inst else None
    d = {
        "id": u.id,
        "username": u.username,
        "full_name": p.full_name if p else "",
        "phone": p.phone if p else "",
        "parent_phone": p.phone if p else "",
        "national_code": getattr(p, "national_code", "") if p else "",
        "role": "admin" if is_dash else "student",
        "access_level": level,
        "access_level_label": level_label,
        "instructor_id": inst_id,
        "permissions": get_user_permissions(u),
        "assignable_roles": get_assignable_roles(u),
        "is_active": u.is_active,
        "joined": u.date_joined.date().isoformat(),
        "joined_jalali": format_jalali(u.date_joined.date()),
    }
    if actor is not None:
        d["can_manage"] = can_manage_target_user(actor, u) and (u.pk != actor.pk)
    return d


def ensure_default_accommodations():
    """Ensure at least the default accommodations exist so the dormitory form is usable immediately."""
    if Accommodation.objects.filter(is_deleted=False).exists():
        return
    defaults = [
        ("خوابگاه پسرانه شهید بهشتی", "همدان، بلوار آیت‌الله کاشانی، مجتمع اردویی و آموزشی کانون", "male", 40),
        ("خوابگاه دخترانه حضرت معصومه (س)", "همدان، خیابان مهدیه، مجموعه فرهنگی‌تربیتی سازمان دانش‌آموزی", "female", 36),
        ("مهمانسرا و سوئیت فرهنگیان", "همدان، میدان فلسطین، ساختمان مرکزی کانون دانش‌آموزی", "mixed", 16),
    ]
    for name, addr, gender, cap in defaults:
        Accommodation.objects.create(name=name, address=addr, gender=gender, capacity=cap, is_active=True)


def _merge_guest_student_records(target_user, national_code="", phone=""):
    if not target_user or is_dashboard_user(target_user):
        return
    clean_nc = "".join(DIGITS_RE.findall(national_code or ""))[:10]
    clean_ph = "".join(DIGITS_RE.findall(phone or ""))[-10:]
    if not clean_nc and not clean_ph:
        return

    q = Q()
    if clean_nc:
        q |= Q(national_code=clean_nc) | Q(student__profile__national_code=clean_nc)
    if clean_ph:
        q |= Q(phone__endswith=clean_ph) | Q(student__profile__phone__endswith=clean_ph)

    matching_enrollments = list(
        Enrollment.objects.filter(q)
        .exclude(student=target_user)
        .select_related("student")
    )
    for enr in matching_enrollments:
        old_student = enr.student
        if old_student and not is_dashboard_user(old_student) and (
            old_student.username.startswith("st_") or not old_student.has_usable_password()
        ):
            if not Enrollment.objects.filter(course_id=enr.course_id, student=target_user).exists():
                enr.student = target_user
                enr.save(update_fields=["student"])
            for att in Attendance.objects.filter(course_id=enr.course_id, student=old_student):
                if not Attendance.objects.filter(course_id=enr.course_id, student=target_user, date=att.date).exists():
                    att.student = target_user
                    att.save(update_fields=["student"])


# ───────────────────────────── احراز هویت کاربران ─────────────────────────────

@ensure_csrf_cookie
@require_http_methods(["GET"])
def me(request):
    u = request.user
    return JsonResponse({
        "authenticated": u.is_authenticated,
        "user": user_dict(u) if u.is_authenticated else None,
    })


@require_http_methods(["POST"])
def login_view(request):
    data = body_of(request)
    if data is None:
        return err("درخواست نامعتبر است.")
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))
    ip = get_client_ip(request)
    window_start = timezone.now() - timedelta(minutes=15)
    recent_fails = LoginAttempt.objects.filter(
        succeeded=False,
        created_at__gte=window_start,
    ).filter(Q(ip_address=ip) | Q(username__iexact=username)).count()
    if recent_fails >= 5:
        return err("به دلیل تلاش‌های ناموفق متوالی، ورود به مدت ۱۵ دقیقه محدود شد. در صورت فراموشی رمز، از بازیابی پیامکی استفاده کنید.", 429)

    user = authenticate(request, username=username, password=password)
    if user is None or not user.is_active:
        LoginAttempt.objects.create(username=username[:150], ip_address=ip, succeeded=False)
        return err("نام کاربری یا رمز عبور اشتباه است.", 401)
    LoginAttempt.objects.create(username=username[:150], ip_address=ip, succeeded=True)
    login(request, user)
    prof = getattr(user, "profile", None)
    if prof and not is_dashboard_user(user):
        _merge_guest_student_records(user, prof.national_code, prof.phone)
    return JsonResponse({"user": user_dict(user)})


@require_http_methods(["POST"])
def logout_view(request):
    logout(request)
    return JsonResponse({"ok": True})


@require_http_methods(["POST"])
def register_view(request):
    data = body_of(request)
    if data is None:
        return err("درخواست نامعتبر است.")
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))
    full_name = str(data.get("full_name", "")).strip()
    phone_raw = data.get("phone") or data.get("parent_phone") or ""
    phone, phone_err = validate_parent_phone(phone_raw)
    national_code = "".join(DIGITS_RE.findall(normalize_digits(data.get("national_code", ""))))[:10]

    if not full_name:
        return err("نام و نام خانوادگی دانش‌آموز الزامی است.")
    if phone_err:
        return err(phone_err)
    if len(full_name) > 120:
        return err("طول نام معتبر نیست.")
    if not USERNAME_RE.match(username):
        return err("نام کاربری باید ۳ تا ۲۴ حرف انگلیسی، عدد یا زیرخط باشد.")
    try:
        validate_password(password)
    except ValidationError as e:
        return err(" ".join(e.messages))
    if User.objects.filter(username__iexact=username).exists():
        return err("این نام کاربری قبلاً ثبت شده است.", 409)
    try:
        with transaction.atomic():
            user = User.objects.create_user(username=username, password=password)
            Profile.objects.create(
                user=user,
                full_name=full_name,
                phone=phone,
                national_code=national_code,
                access_level="student",
            )
            _merge_guest_student_records(user, national_code, phone)
    except IntegrityError:
        return err("این نام کاربری قبلاً ثبت شده است.", 409)
    login(request, user)
    return JsonResponse({"user": user_dict(user)}, status=201)


# ───────────────────────────── عمومی ─────────────────────────────

@require_http_methods(["GET"])
def public_courses(request):
    qs = (
        Course.objects.filter(is_active=True, is_deleted=False)
        .select_related("instructor")
        .annotate(
            active_enrolled=Count(
                "enrollments",
                filter=Q(enrollments__is_deleted=False, enrollments__status="approved"),
                distinct=True,
            )
        )
    )
    courses_list = []
    for c in qs:
        enrolled = getattr(c, "active_enrolled", 0)
        courses_list.append({
            "id": c.id,
            "title": c.title,
            "description": c.description,
            "level": c.level,
            "color": c.color,
            "category": c.category,
            "delivery_mode": c.delivery_mode,
            "capacity": c.capacity,
            "fee": c.fee,
            "enrolled": enrolled,
            "remaining": max(0, c.capacity - enrolled),
            "instructor": c.instructor.full_name if c.instructor else "",
            "instructor_specialty": c.instructor.specialty if c.instructor else "",
        })
    return JsonResponse({"courses": courses_list})


@require_http_methods(["GET"])
def public_instructors(request):
    qs = Instructor.objects.filter(is_active=True, is_deleted=False)
    return JsonResponse({
        "instructors": [
            {
                "id": i.id,
                "full_name": i.full_name,
                "specialty": i.specialty,
                "bio": i.bio,
            }
            for i in qs
        ]
    })


def _resolve_or_create_student(request, full_name, phone, national_code, course=None):
    clean_nc = "".join(DIGITS_RE.findall(normalize_digits(national_code or "")))[:10]
    clean_ph = "".join(DIGITS_RE.findall(normalize_digits(phone or "")))[-10:]
    req_user = getattr(request, "user", None)

    if clean_nc:
        prof = Profile.objects.select_related("user").filter(national_code=clean_nc, user__is_staff=False).first()
        if prof:
            if full_name:
                prof.full_name = full_name[:120]
            if phone:
                prof.phone = normalize_digits(phone)[:20]
            prof.save()
            return prof.user

    if req_user and req_user.is_authenticated and not is_dashboard_user(req_user):
        user = req_user
        profile, _ = Profile.objects.get_or_create(user=user)
        same_person = (
            not clean_nc
            or not profile.national_code
            or profile.national_code == clean_nc
        )
        already_in_course = (
            course is not None
            and Enrollment.objects.filter(course=course, student=user, is_deleted=False, status="approved").exists()
        )
        if same_person and not already_in_course:
            if full_name:
                profile.full_name = full_name[:120]
            if phone:
                profile.phone = normalize_digits(phone)[:20]
            if clean_nc:
                profile.national_code = clean_nc
            profile.save()
            return user

    if clean_ph and not clean_nc:
        prof_qs = Profile.objects.select_related("user").filter(phone__endswith=clean_ph, user__is_staff=False)
        for prof in prof_qs:
            if course is None or not Enrollment.objects.filter(course=course, student=prof.user, is_deleted=False, status="approved").exists():
                if full_name:
                    prof.full_name = full_name[:120]
                    prof.save()
                return prof.user

    if not full_name or not phone:
        return None

    base_username = f"st_{clean_nc or clean_ph or 'user'}"[:20]
    candidate = base_username
    seq = 1
    while User.objects.filter(username__iexact=candidate).exists():
        candidate = f"{base_username}_{seq}"[:24]
        seq += 1

    with transaction.atomic():
        user = User.objects.create_user(username=candidate, password=None)
        Profile.objects.create(
            user=user,
            full_name=full_name[:120],
            phone=normalize_digits(phone)[:20],
            national_code=clean_nc,
            access_level="student",
        )
    return user


@require_http_methods(["POST"])
def public_enroll(request, course_id=None):
    if not request.user.is_authenticated:
        return err(
            "برای ثبت‌نام در دوره، ابتدا باید وارد حساب کاربری خود شوید یا ثبت‌نام کنید.",
            401,
        )
    data = body_of(request)
    if data is None:
        return err("درخواست نامعتبر است.")

    target_course_id = course_id or data.get("course") or data.get("course_id")
    try:
        course = Course.objects.get(pk=int(target_course_id), is_active=True, is_deleted=False)
    except (Course.DoesNotExist, TypeError, ValueError):
        return err("دوره انتخاب‌شده معتبر یا فعال نیست.", 404)

    full_name = str(data.get("full_name", "")).strip()
    phone_raw = data.get("phone") or data.get("parent_phone") or ""
    national_code = normalize_digits(data.get("national_code", ""))
    grade = str(data.get("grade", "")).strip()
    school_name = str(data.get("school_name", "")).strip()
    note = str(data.get("note", "")).strip()

    if request.user.is_authenticated and not is_dashboard_user(request.user):
        prof = getattr(request.user, "profile", None)
        if not full_name and prof:
            full_name = prof.full_name
        if not phone_raw and prof:
            phone_raw = prof.phone
        if not national_code and prof:
            national_code = getattr(prof, "national_code", "")

    phone, phone_err = validate_parent_phone(phone_raw)
    if phone_err:
        return err(phone_err)

    if national_code and (not national_code.isdigit() or len(national_code) != 10):
        return err("کد ملی باید یک عدد ۱۰ رقمی معتبر باشد.")

    if national_code and Enrollment.objects.filter(
        course=course, national_code=national_code, is_deleted=False, status="approved"
    ).exists():
        return err("دانش‌آموز با این کد ملی قبلاً در این دوره ثبت‌نام قطعی شده است.", 409)

    student = _resolve_or_create_student(request, full_name, phone, national_code, course=course)
    if student is None:
        return err("برای ثبت‌نام لطفاً نام و نام خانوادگی دانش‌آموز و شماره تماس والدین را وارد کنید.", 401)

    existing = Enrollment.objects.filter(course=course, student=student).first()
    if existing and not existing.is_deleted and existing.status == "approved":
        return err("این دانش‌آموز قبلاً در این دوره ثبت‌نام قطعی شده است.", 409)

    active_count = course.enrollments.filter(is_deleted=False, status="approved").count()
    if active_count >= course.capacity:
        return err("ظرفیت این دوره تکمیل شده است.", 409)

    needs_payment = int(course.fee or 0) > 0
    enr_status = "awaiting_payment" if needs_payment else "approved"
    enr_pay_status = "unpaid" if needs_payment else "paid"
    enr_pay_method = "online" if needs_payment else "free"

    with transaction.atomic():
        if existing:
            existing.full_name = full_name[:120]
            existing.national_code = national_code[:10]
            existing.phone = phone[:20]
            existing.grade = grade[:60]
            existing.school_name = school_name[:120]
            existing.note = note[:1000]
            existing.base_amount = course.fee
            existing.discount_amount = 0
            existing.final_amount = course.fee
            existing.payment_method = enr_pay_method
            existing.payment_status = enr_pay_status
            existing.status = enr_status
            existing.is_deleted = False
            existing.deleted_at = None
            existing.save()
            enrollment = existing
        else:
            enrollment = Enrollment.objects.create(
                course=course,
                student=student,
                full_name=full_name[:120],
                national_code=national_code[:10],
                phone=phone[:20],
                grade=grade[:60],
                school_name=school_name[:120],
                note=note[:1000],
                base_amount=course.fee,
                discount_amount=0,
                final_amount=course.fee,
                payment_method=enr_pay_method,
                payment_status=enr_pay_status,
                status=enr_status,
            )

        _log_activity(
            student,
            "enroll_course_pending_payment" if needs_payment else "enroll_course",
            "enrollment",
            enrollment.id,
            f"ثبت‌نام {'در انتظار پرداخت' if needs_payment else 'قطعی'} {full_name} در دوره {course.title}",
        )

    if needs_payment:
        tx, gw = _start_course_enrollment_payment(request, [enrollment], full_name, phone)
        if not gw.get("ok"):
            return err(gw.get("error") or "اتصال به درگاه پرداخت ممکن نشد.", 502)
        return JsonResponse({
            "ok": True,
            "requires_payment": True,
            "id": enrollment.id,
            "enrollment_id": enrollment.id,
            "student_id": student.id,
            "amount": tx.final_amount,
            "authority": tx.authority,
            "payment_url": gw.get("payment_url"),
            "message": f"درخواست ثبت‌نام «{full_name}» در دوره «{course.title}» ثبت شد. برای نهایی‌شدن ثبت‌نام و ورود به لیست دوره مربی، در حال انتقال به درگاه پرداخت هستید…",
        }, status=201)

    return JsonResponse({
        "ok": True,
        "requires_payment": False,
        "id": enrollment.id,
        "enrollment_id": enrollment.id,
        "student_id": student.id,
        "message": f"ثبت‌نام «{full_name}» در دوره رایگان «{course.title}» نهایی شد و دانش‌آموز وارد لیست دوره و حضور و غیاب مربی گردید.",
    }, status=201)


# ───────────────────────────── پنل کاربری دانش‌آموز (dashboard-login.html) ─────────────────────────────

@ensure_csrf_cookie
@require_http_methods(["GET"])
def student_dashboard(request):
    if not request.user.is_authenticated:
        return JsonResponse({
            "authenticated": False,
            "user": None,
            "stats": {
                "active_courses": 0,
                "total_sessions": 0,
                "present_sessions": 0,
                "late_sessions": 0,
                "absent_sessions": 0,
                "attendance_rate": 0,
            },
            "enrollments": [],
            "attendance_by_date": {},
            "attendance_records": [],
        })

    u = request.user
    prof = getattr(u, "profile", None)
    if prof and not is_dashboard_user(u):
        _merge_guest_student_records(u, prof.national_code, prof.phone)

    enr_qs = (
        Enrollment.objects.filter(student=u, is_deleted=False)
        .exclude(status="rejected")
        .select_related("course", "course__instructor")
        .order_by("-created_at")
    )
    enrollments = []
    pending_enrollments = []
    for e in enr_qs:
        c = e.course
        if not c or c.is_deleted:
            continue
        item = {
            "id": e.id,
            "course_id": c.id,
            "title": c.title,
            "category": c.category,
            "delivery_mode": c.delivery_mode,
            "level": c.level,
            "fee": c.fee,
            "instructor": c.instructor.full_name if c.instructor else "",
            "status": e.status,
            "payment_status": e.payment_status,
            "grade": e.grade,
            "school_name": e.school_name,
            "created_at": e.created_at.date().isoformat() if e.created_at else "",
            "created_at_jalali": format_jalali(e.created_at.date()) if e.created_at else "",
        }
        if e.status == "approved":
            enrollments.append(item)
        elif e.status == "awaiting_payment":
            pending_tx = (
                PaymentTransaction.objects.filter(enrollment=e, status="pending")
                .order_by("-id")
                .first()
            )
            item["authority"] = pending_tx.authority if pending_tx else ""
            item["payment_url"] = f"/payment-result.html?authority={pending_tx.authority}" if (pending_tx and pending_tx.authority) else ""
            pending_enrollments.append(item)

    att_qs = (
        Attendance.objects.filter(student=u)
        .select_related("course")
        .order_by("date", "id")
    )
    present_count = 0
    late_count = 0
    absent_count = 0
    attendance_by_date = {}
    attendance_records = []

    status_priority = {"absent": 3, "late": 2, "present": 1}
    for a in att_qs:
        if a.status == "present":
            present_count += 1
        elif a.status == "late":
            late_count += 1
        elif a.status == "absent":
            absent_count += 1
        iso_d = a.date.isoformat()
        prev = attendance_by_date.get(iso_d)
        if not prev or status_priority.get(a.status, 0) >= status_priority.get(prev, 0):
            attendance_by_date[iso_d] = a.status
        attendance_records.append({
            "date": iso_d,
            "date_jalali": format_jalali(a.date),
            "course_id": a.course_id,
            "course_title": a.course.title if a.course else "",
            "status": a.status,
        })

    total_sessions = present_count + late_count + absent_count
    attended_sessions = present_count + late_count
    attendance_rate = round(attended_sessions * 100 / total_sessions) if total_sessions else (100 if enrollments else 0)

    return JsonResponse({
        "authenticated": True,
        "user": user_dict(u),
        "stats": {
            "active_courses": len(enrollments),
            "total_sessions": total_sessions,
            "present_sessions": attended_sessions,
            "late_sessions": late_count,
            "absent_sessions": absent_count,
            "attendance_rate": attendance_rate,
        },
        "enrollments": enrollments,
        "pending_enrollments": pending_enrollments,
        "attendance_by_date": attendance_by_date,
        "attendance_records": attendance_records,
    })


@require_http_methods(["POST"])
def student_enroll(request):
    if not request.user.is_authenticated:
        return err("برای ثبت‌نام مستقیم از پنل کاربری، لطفاً ابتدا وارد حساب خود شوید.", 401)

    data = body_of(request)
    if data is None:
        return err("درخواست نامعتبر است.")

    raw_ids = data.get("course_ids") or data.get("courses") or []
    if isinstance(raw_ids, (int, str)):
        raw_ids = [raw_ids]
    if not isinstance(raw_ids, list) or not raw_ids:
        return err("لطفاً حداقل یک دوره را برای ثبت‌نام انتخاب کنید.")

    course_ids = []
    for item in raw_ids:
        try:
            course_ids.append(int(item))
        except (TypeError, ValueError):
            continue
    if not course_ids:
        return err("شناسه دوره‌های انتخابی معتبر نیست.")

    user = request.user
    prof, _ = Profile.objects.get_or_create(user=user)
    full_name = str(data.get("full_name") or prof.full_name or user.username).strip()[:120]
    phone = normalize_digits(data.get("phone") or prof.phone or "")[:20]
    national_code = normalize_digits(data.get("national_code") or prof.national_code or "")[:10]
    grade = str(data.get("grade") or "").strip()[:60]
    school_name = str(data.get("school_name") or "").strip()[:120]

    courses = list(Course.objects.filter(pk__in=course_ids, is_active=True, is_deleted=False))
    if not courses:
        return err("دوره‌های انتخاب‌شده فعال یا معتبر نیستند.", 404)

    enrolled_titles = []
    pending_enrollments = []
    already_titles = []
    full_titles = []

    with transaction.atomic():
        for course in courses:
            existing = Enrollment.objects.filter(course=course, student=user).first()
            if existing and not existing.is_deleted and existing.status == "approved":
                already_titles.append(course.title)
                continue
            active_count = course.enrollments.filter(is_deleted=False, status="approved").count()
            if active_count >= course.capacity:
                full_titles.append(course.title)
                continue
            needs_payment = int(course.fee or 0) > 0
            enr_status = "awaiting_payment" if needs_payment else "approved"
            enr_pay_status = "unpaid" if needs_payment else "paid"
            enr_pay_method = "online" if needs_payment else "free"
            if existing:
                existing.full_name = full_name
                existing.phone = phone
                existing.national_code = national_code
                if grade:
                    existing.grade = grade
                if school_name:
                    existing.school_name = school_name
                existing.base_amount = course.fee
                existing.discount_amount = 0
                existing.final_amount = course.fee
                existing.payment_method = enr_pay_method
                existing.payment_status = enr_pay_status
                existing.status = enr_status
                existing.is_deleted = False
                existing.deleted_at = None
                existing.save()
                enr = existing
            else:
                enr = Enrollment.objects.create(
                    course=course,
                    student=user,
                    full_name=full_name,
                    phone=phone,
                    national_code=national_code,
                    grade=grade,
                    school_name=school_name,
                    base_amount=course.fee,
                    discount_amount=0,
                    final_amount=course.fee,
                    payment_method=enr_pay_method,
                    payment_status=enr_pay_status,
                    status=enr_status,
                )
            if needs_payment:
                pending_enrollments.append(enr)
            else:
                enrolled_titles.append(course.title)

    if not enrolled_titles and not pending_enrollments:
        if full_titles:
            return err(f"ظرفیت دوره(های) «{'، '.join(full_titles)}» تکمیل است.", 409)
        if already_titles:
            return err(f"شما قبلاً در دوره(های) «{'، '.join(already_titles)}» ثبت‌نام قطعی کرده‌اید.", 409)
        return err("ثبت‌نام انجام نشد.")

    if pending_enrollments:
        tx, gw = _start_course_enrollment_payment(request, pending_enrollments, full_name, phone)
        if not gw.get("ok"):
            return err(gw.get("error") or "اتصال به درگاه پرداخت ممکن نشد.", 502)
        pending_titles = [e.course.title for e in pending_enrollments]
        return JsonResponse({
            "ok": True,
            "requires_payment": True,
            "payment_url": gw.get("payment_url"),
            "authority": tx.authority,
            "amount": tx.final_amount,
            "enrolled_courses": enrolled_titles,
            "pending_courses": pending_titles,
            "already_enrolled": already_titles,
            "full_courses": full_titles,
            "message": f"برای نهایی‌شدن ثبت‌نام دوره(های) «{'، '.join(pending_titles)}» و ورود نام شما به لیست دوره مربی، در حال انتقال به درگاه پرداخت هستید…",
        }, status=201)

    msg = f"ثبت‌نام شما در دوره(های) رایگان «{'، '.join(enrolled_titles)}» نهایی شد و به لیست دوره و حضور و غیاب مربی اضافه گردید."
    return JsonResponse({
        "ok": True,
        "requires_payment": False,
        "enrolled_courses": enrolled_titles,
        "already_enrolled": already_titles,
        "full_courses": full_titles,
        "message": msg,
    }, status=201)


@require_http_methods(["GET"])
def public_accommodations(request):
    ensure_default_accommodations()
    today = timezone.localdate()
    qs = Accommodation.objects.filter(is_active=True, is_deleted=False).annotate(
        occupied=Coalesce(
            Sum(
                "stays__guests_count",
                filter=Q(
                    stays__is_deleted=False,
                    stays__status__in=["pending", "awaiting_contract", "awaiting_payment", "approved"],
                    stays__check_in__lte=today,
                    stays__check_out__gte=today,
                ),
            ),
            0,
        )
    )
    return JsonResponse({
        "accommodations": [
            {
                "id": a.id,
                "name": a.name,
                "address": a.address,
                "gender": a.gender,
                "capacity": a.capacity,
                "nightly_fee": a.nightly_fee,
                "occupied": a.occupied,
                "available": max(0, a.capacity - a.occupied),
            }
            for a in qs
        ]
    })


@require_http_methods(["POST"])
def public_stay_booking(request):
    """ثبت درخواست رزرو خوابگاه با الزام پذیرش تعهد قرارداد، بررسی تداخل همزمان (قفل دیتابیس) و گزینه درخواست تخفیف."""
    ensure_default_accommodations()
    data = body_of(request)
    if data is None:
        return err("درخواست نامعتبر است.")

    if not bool(data.get("commitment_accepted")):
        return err("برای ثبت درخواست رزرو خوابگاه، تأیید تیک تعهدنامه قرارداد الزامی است.")

    full_name = str(data.get("full_name", "")).strip()
    national_code = normalize_digits(data.get("national_code", ""))
    phone_raw = data.get("phone") or data.get("parent_phone") or ""
    gender = str(data.get("gender", "male")).strip() or "male"
    room_type = str(data.get("room_type", "dorm")).strip() or "dorm"
    organization = str(data.get("organization", "")).strip()
    purpose = str(data.get("purpose", "")).strip()
    arrival_time = str(data.get("arrival_time", "")).strip()
    needs_catering = bool(data.get("needs_catering"))
    discount_requested = bool(data.get("discount_requested"))
    discount_reason = str(data.get("discount_reason", "")).strip()
    note = str(data.get("note", "")).strip()

    if request.user.is_authenticated and not is_dashboard_user(request.user):
        prof = getattr(request.user, "profile", None)
        if not full_name and prof:
            full_name = prof.full_name
        if not phone_raw and prof:
            phone_raw = prof.phone
        if not national_code and prof:
            national_code = getattr(prof, "national_code", "")

    phone = normalize_digits(phone_raw)
    if not full_name or not phone or not national_code:
        return err("لطفاً نام و نام خانوادگی، کد ملی و شماره تماس را به طور کامل وارد کنید.")

    if not national_code.isdigit() or len(national_code) != 10:
        return err("کد ملی باید یک عدد ۱۰ رقمی معتبر باشد.")

    try:
        guests_count = int(normalize_digits(data.get("guests_count", 1)) or 1)
    except (ValueError, TypeError):
        return err("تعداد نفرات معتبر نیست.")
    if guests_count < 1:
        return err("تعداد نفرات باید حداقل ۱ نفر باشد.")

    if gender not in dict(Stay.GENDERS):
        gender = "male"
    if room_type not in dict(Stay.ROOM_TYPES):
        room_type = "dorm"

    check_in = parse_any_date(data.get("check_in", ""))
    check_out = parse_any_date(data.get("check_out", ""))
    if not check_in or not check_out or check_out <= check_in:
        return err("تاریخ ورود و خروج معتبر نیست؛ تاریخ خروج باید بعد از تاریخ ورود باشد.")
    if check_in < timezone.localdate():
        return err("تاریخ ورود نمی‌تواند در گذشته باشد.")

    active_statuses = ["pending", "awaiting_contract", "awaiting_payment", "approved"]

    with transaction.atomic():
        try:
            accommodation = Accommodation.objects.select_for_update().get(
                pk=int(data.get("accommodation")), is_active=True, is_deleted=False
            )
        except (Accommodation.DoesNotExist, TypeError, ValueError):
            return err("اقامتگاه انتخاب‌شده معتبر نیست.", 404)

        dup_q = Q(
            accommodation=accommodation,
            is_deleted=False,
            check_in__lt=check_out,
            check_out__gt=check_in,
            status__in=active_statuses,
            national_code=national_code,
        )
        if Stay.objects.filter(dup_q).exists():
            return err("برای این بازه زمانی قبلاً درخواست فعالی با این کد ملی ثبت شده است.", 409)

        overlapping_guests = (
            Stay.objects.filter(
                accommodation=accommodation,
                is_deleted=False,
                check_in__lt=check_out,
                check_out__gt=check_in,
                status__in=active_statuses,
            ).aggregate(total=Coalesce(Sum("guests_count"), 0))["total"]
            or 0
        )
        if overlapping_guests + guests_count > accommodation.capacity:
            remaining_cap = max(0, accommodation.capacity - overlapping_guests)
            return err(
                f"ظرفیت اقامتگاه در این بازه کافی نیست (ظرفیت خالی: {remaining_cap} نفر).",
                409,
            )

        nights = max(1, (check_out - check_in).days)
        est_base = accommodation.nightly_fee * nights * guests_count
        user_obj = _resolve_or_create_student(request, full_name, phone, national_code)
        stay = Stay.objects.create(
            accommodation=accommodation,
            user=user_obj,
            full_name=full_name[:120],
            national_code=national_code[:10],
            phone=phone[:20],
            gender=gender,
            room_type=room_type,
            guests_count=guests_count,
            organization=organization[:160],
            purpose=purpose[:160],
            check_in=check_in,
            check_out=check_out,
            arrival_time=arrival_time[:20],
            needs_catering=needs_catering,
            commitment_accepted=True,
            discount_requested=discount_requested,
            discount_reason=discount_reason[:1500],
            base_amount=est_base,
            final_amount=est_base,
            note=note[:2000],
            status="pending",
        )
        if discount_requested:
            DiscountRequest.objects.create(
                target_type="stay",
                stay=stay,
                applicant_name=full_name[:120],
                applicant_phone=phone[:20],
                base_amount=est_base,
                reason=discount_reason[:1500] or "درخواست تخفیف رزرو خوابگاه از فرم سایت",
                status="pending_review",
            )
        _log_activity(user_obj, "create_stay", "stay", stay.id, f"درخواست رزرو خوابگاه {accommodation.name} ({full_name})")

    _ensure_default_sms_templates()
    send_event_sms(
        "booking_submitted",
        phone,
        {"full_name": full_name, "title": accommodation.name, "date": format_jalali(check_in)},
        recipient_name=full_name,
        category="booking",
    )
    return JsonResponse({
        "ok": True,
        "id": stay.id,
        "message": "درخواست رزرو خوابگاه شما با پذیرش تعهدنامه ثبت شد. پس از تأیید مدیریت، لینک قرارداد آنلاین و درگاه پرداخت برای شما ارسال خواهد شد.",
    }, status=201)


@require_http_methods(["POST"])
def public_hall_booking(request):
    """ثبت درخواست رزرو سالن با الزام پذیرش تعهد قرارداد، قفل جلوگیری از رزرو همزمان و گزینه تخفیف."""
    data = body_of(request)
    if data is None:
        return err("درخواست نامعتبر است.")

    if not bool(data.get("commitment_accepted")):
        return err("برای ثبت درخواست رزرو سالن، تأیید تیک تعهدنامه قرارداد الزامی است.")

    required = ["hall", "event_title", "booking_date", "start_time", "end_time", "phone"]
    if any(not str(data.get(k, "")).strip() for k in required):
        return err("لطفاً همه فیلدهای ضروری را تکمیل کنید.")

    if data["hall"] not in dict(HallBooking.HALLS):
        return err("سالن انتخاب‌شده معتبر نیست.")

    full_name = str(data.get("full_name", "")).strip()
    national_code = normalize_digits(data.get("national_code", ""))[:10]
    organization = str(data.get("organization", "")).strip()
    phone = normalize_digits(data.get("phone", ""))
    equipment = str(data.get("equipment", "")).strip()
    discount_requested = bool(data.get("discount_requested"))
    discount_reason = str(data.get("discount_reason", "")).strip()

    if request.user.is_authenticated and not is_dashboard_user(request.user):
        prof = getattr(request.user, "profile", None)
        if not full_name and prof:
            full_name = prof.full_name
        if not national_code and prof:
            national_code = getattr(prof, "national_code", "")

    if not full_name:
        return err("لطفاً نام و نام خانوادگی درخواست‌کننده را وارد کنید.")
    if national_code and (not national_code.isdigit() or len(national_code) != 10):
        return err("کد ملی باید یک عدد ۱۰ رقمی معتبر باشد.")

    day = parse_any_date(data["booking_date"])
    start = normalize_digits(data["start_time"])
    end = normalize_digits(data["end_time"])
    try:
        st = time.fromisoformat(start)
        en = time.fromisoformat(end)
        attendees = int(normalize_digits(data.get("attendees", 1)) or 1)
    except (ValueError, TypeError):
        return err("تاریخ، ساعت یا تعداد شرکت‌کنندگان معتبر نیست.")

    if not day or en <= st or attendees < 1:
        return err("تاریخ، بازه ساعت یا تعداد شرکت‌کنندگان معتبر نیست.")
    if day < timezone.localdate():
        return err("تاریخ رزرو نمی‌تواند در گذشته باشد.")

    active_statuses = ["pending", "awaiting_contract", "awaiting_payment", "approved"]

    with transaction.atomic():
        # قفل ردیف‌های هم‌تاریخ و هم‌سالن برای جلوگیری قطعی از رزرو همزمان در یک تاریخ و ساعت
        conflict = (
            HallBooking.objects.select_for_update()
            .filter(
                hall=data["hall"],
                booking_date=day,
                is_deleted=False,
                status__in=active_statuses,
                start_time__lt=en,
                end_time__gt=st,
            )
            .exists()
        )
        if conflict:
            return err(
                "این سالن در تاریخ و بازه ساعتی انتخاب‌شده درخواست رزرو فعال دارد. امکان رزرو همزمان در یک تاریخ و ساعت وجود ندارد.",
                409,
            )

        user_obj = _resolve_or_create_student(request, full_name, phone, national_code)
        booking = HallBooking.objects.create(
            user=user_obj,
            hall=data["hall"],
            event_title=str(data["event_title"]).strip()[:160],
            full_name=full_name[:120],
            national_code=national_code[:10],
            organization=organization[:160],
            booking_date=day,
            start_time=st,
            end_time=en,
            attendees=attendees,
            phone=phone[:20],
            equipment=equipment[:255],
            commitment_accepted=True,
            discount_requested=discount_requested,
            discount_reason=discount_reason[:1500],
            note=str(data.get("note", "")).strip()[:2000],
            status="pending",
        )
        if discount_requested:
            DiscountRequest.objects.create(
                target_type="hall",
                hall_booking=booking,
                applicant_name=full_name[:120],
                applicant_phone=phone[:20],
                reason=discount_reason[:1500] or "درخواست تخفیف رزرو سالن از فرم سایت",
                status="pending_review",
            )
        _log_activity(user_obj, "create_booking", "hall_booking", booking.id, f"درخواست رزرو {booking.hall} - {booking.event_title}")

    _ensure_default_sms_templates()
    send_event_sms(
        "booking_submitted",
        phone,
        {"full_name": full_name, "title": f"{booking.hall} ({booking.event_title})", "date": format_jalali(day)},
        recipient_name=full_name,
        category="booking",
    )
    return JsonResponse({
        "ok": True,
        "id": booking.id,
        "message": "درخواست رزرو سالن با پذیرش تعهدنامه ثبت شد. پس از تأیید مدیریت، لینک قرارداد آنلاین و درگاه پرداخت برای شما ارسال می‌شود.",
    }, status=201)


# ───────────────────────── generic CRUD resources ─────────────────────────

DIGIT_NORMALIZED_FIELDS = {
    "phone", "national_code", "capacity", "guests_count", "attendees",
    "check_in", "check_out", "booking_date", "start_time", "end_time", "arrival_time",
    "fee", "nightly_fee", "base_amount", "discount_amount", "final_amount",
    "start_date", "end_date",
}

DATE_FIELDS = {"check_in", "check_out", "booking_date", "start_date", "end_date"}


class Resource:
    model = None
    writable = ()
    ordering = None
    permission = "overview"
    soft_delete = False

    def queryset(self):
        qs = self.model.objects.all()
        if self.soft_delete:
            qs = qs.filter(is_deleted=False)
        return qs

    def to_dict(self, obj):
        raise NotImplementedError

    def assign(self, obj, data):
        for name in self.writable:
            if name not in data:
                continue
            field = self.model._meta.get_field(name)
            value = data[name]
            if isinstance(value, str) and name in DIGIT_NORMALIZED_FIELDS:
                value = normalize_digits(value)
            if name in DATE_FIELDS and isinstance(value, str) and value:
                parsed = parse_any_date(value)
                if parsed:
                    value = parsed
            if value == "" and (field.null or field.is_relation):
                value = None
            attr = field.attname
            setattr(obj, attr, value)

    def save(self, obj, data):
        self.assign(obj, data)
        obj.full_clean()
        obj.save()
        return obj


class CourseRes(Resource):
    model = Course
    permission = "courses"
    soft_delete = True
    writable = (
        "title", "description", "category", "level", "delivery_mode",
        "color", "instructor", "capacity", "fee", "course_status",
        "start_date", "end_date", "is_active",
    )

    def queryset(self):
        return (
            Course.objects.filter(is_deleted=False)
            .select_related("instructor")
            .annotate(
                enrolled=Count(
                    "enrollments",
                    filter=Q(enrollments__is_deleted=False, enrollments__status="approved"),
                    distinct=True,
                )
            )
        )

    def to_dict(self, c):
        enrolled = getattr(c, "enrolled", None)
        if enrolled is None:
            enrolled = c.enrollments.filter(is_deleted=False, status="approved").count()
        return {
            "id": c.id,
            "title": c.title,
            "description": c.description,
            "category": c.category,
            "level": c.level,
            "delivery_mode": c.delivery_mode,
            "color": c.color,
            "instructor": c.instructor_id,
            "instructor_name": c.instructor.full_name if c.instructor else "",
            "capacity": c.capacity,
            "fee": c.fee,
            "course_status": c.course_status,
            "start_date": c.start_date.isoformat() if c.start_date else "",
            "start_date_jalali": format_jalali(c.start_date) if c.start_date else "",
            "end_date": c.end_date.isoformat() if c.end_date else "",
            "end_date_jalali": format_jalali(c.end_date) if c.end_date else "",
            "enrolled": enrolled,
            "is_active": c.is_active,
        }


class EnrollmentRes(Resource):
    model = Enrollment
    permission = "enrollments"
    soft_delete = True
    writable = (
        "course", "student", "full_name", "national_code",
        "phone", "grade", "school_name", "note", "status",
        "base_amount", "discount_amount", "final_amount", "payment_method", "payment_status",
    )

    def queryset(self):
        return Enrollment.objects.filter(is_deleted=False).select_related("course", "student", "student__profile")

    def save(self, obj, data):
        self.assign(obj, data)
        if obj.phone:
            obj.phone = normalize_digits(obj.phone)[:20]
        if obj.national_code:
            obj.national_code = "".join(DIGITS_RE.findall(normalize_digits(obj.national_code)))[:10]

        student_username = str(data.get("student_username") or data.get("username") or "").strip()
        student_password = str(data.get("student_password") or data.get("password") or "")
        creating_enr = obj.pk is None

        # اگر دانش‌آموز از قبل با این کد ملی حساب دانش‌آموزی دارد، شناسایی شود
        existing_student = obj.student if obj.student_id else None
        if existing_student is None and obj.national_code:
            prof_match = Profile.objects.select_related("user").filter(
                national_code=obj.national_code, user__is_staff=False
            ).first()
            if prof_match:
                existing_student = prof_match.user

        errors = {}
        if student_username:
            if not USERNAME_RE.match(student_username):
                errors["student_username"] = "نام کاربری دانش‌آموز باید ۳ تا ۲۴ کاراکتر انگلیسی، عدد یا زیرخط باشد."
            else:
                dup_qs = User.objects.filter(username__iexact=student_username)
                if existing_student:
                    dup_qs = dup_qs.exclude(pk=existing_student.pk)
                if dup_qs.exists():
                    errors["student_username"] = "این نام کاربری قبلاً در سامانه ثبت شده است."
        elif creating_enr and existing_student is None and student_password:
            errors["student_username"] = "برای ایجاد حساب ورود دانش‌آموز، وارد کردن نام کاربری الزامی است."

        if student_password:
            try:
                validate_password(student_password, existing_student or User(username=student_username))
            except ValidationError as exc:
                errors["student_password"] = " ".join(exc.messages)
        elif creating_enr and existing_student is None and student_username:
            errors["student_password"] = "برای ساخت حساب کاربری دانش‌آموز، وارد کردن رمز عبور الزامی است."

        if errors:
            raise ValidationError(errors)

        with transaction.atomic():
            if existing_student is not None:
                obj.student = existing_student
                # همگام‌سازی نام کاربری و رمز عبور فقط برای حساب‌های دانش‌آموزی (غیرمدیریتی)
                if not is_dashboard_user(existing_student):
                    changed_user = False
                    if student_username and existing_student.username != student_username:
                        existing_student.username = student_username
                        changed_user = True
                    if student_password:
                        existing_student.set_password(student_password)
                        changed_user = True
                    if changed_user:
                        existing_student.save()
                prof, _ = Profile.objects.get_or_create(user=existing_student)
                if obj.full_name:
                    prof.full_name = obj.full_name[:120]
                elif prof.full_name:
                    obj.full_name = prof.full_name
                if obj.phone:
                    prof.phone = obj.phone[:20]
                elif prof.phone:
                    obj.phone = prof.phone
                if obj.national_code:
                    prof.national_code = obj.national_code[:10]
                elif prof.national_code:
                    obj.national_code = prof.national_code
                prof.save()
            elif student_username:
                new_stu = User(username=student_username, is_staff=False, is_active=True)
                new_stu.set_password(student_password)
                new_stu.save()
                Profile.objects.create(
                    user=new_stu,
                    full_name=(obj.full_name or student_username)[:120],
                    phone=(obj.phone or "")[:20],
                    national_code=(obj.national_code or "")[:10],
                    access_level="student",
                )
                obj.student = new_stu
            else:
                course_obj = Course.objects.filter(pk=obj.course_id).first() if obj.course_id else None
                resolved = _resolve_or_create_student(
                    None, obj.full_name, obj.phone, obj.national_code, course=course_obj
                )
                if resolved:
                    if not resolved.has_usable_password():
                        fallback_pw = student_password or obj.national_code or obj.phone
                        if fallback_pw:
                            resolved.set_password(fallback_pw)
                            resolved.save(update_fields=["password"])
                    obj.student = resolved

            if obj.base_amount == 0 and obj.course_id:
                c = Course.objects.filter(pk=obj.course_id).first()
                if c:
                    obj.base_amount = c.fee
            obj.final_amount = max(0, int(obj.base_amount or 0) - int(obj.discount_amount or 0))
            obj.full_clean()
            obj.save()
            if obj.status == "approved" and obj.course_id and obj.student_id:
                Attendance.objects.get_or_create(
                    course_id=obj.course_id,
                    student_id=obj.student_id,
                    date=timezone.localdate(),
                    defaults={"status": "present"},
                )
        return obj

    def to_dict(self, e):
        p = getattr(e.student, "profile", None) if e.student else None
        full_name = e.full_name or (p.full_name if p and p.full_name else (e.student.username if e.student else ""))
        phone = e.phone or (p.phone if p and p.phone else "")
        national_code = e.national_code or (getattr(p, "national_code", "") if p else "")
        return {
            "id": e.id,
            "course": e.course_id,
            "course_title": e.course.title if e.course else "",
            "student": e.student_id,
            "student_username": e.student.username if e.student else "",
            "full_name": full_name,
            "national_code": national_code,
            "phone": phone,
            "parent_phone": phone,
            "grade": e.grade,
            "school_name": e.school_name,
            "note": e.note,
            "base_amount": e.base_amount,
            "discount_amount": e.discount_amount,
            "final_amount": e.final_amount,
            "payment_method": e.payment_method,
            "payment_status": e.payment_status,
            "status": e.status,
            "created_at": e.created_at.date().isoformat() if e.created_at else "",
            "created_at_jalali": format_jalali(e.created_at.date()) if e.created_at else "",
        }


class InstructorRes(Resource):
    model = Instructor
    permission = "instructors"
    soft_delete = True
    writable = ("full_name", "specialty", "phone", "employment_type", "bio", "is_active")

    def queryset(self):
        return (
            Instructor.objects.filter(is_deleted=False)
            .select_related("user")
            .annotate(
                course_count=Count("courses", filter=Q(courses__is_deleted=False), distinct=True)
            )
        )

    def save(self, obj, data):
        self.assign(obj, data)
        if obj.phone:
            obj.phone = normalize_digits(obj.phone)[:20]

        username = str(data.get("username") or "").strip()
        password = str(data.get("password") or "")
        creating_inst = obj.pk is None

        errors = {}
        linked_user = obj.user if obj.user_id else None

        if username:
            if not USERNAME_RE.match(username):
                errors["username"] = "نام کاربری مربی باید ۳ تا ۲۴ کاراکتر انگلیسی، عدد یا زیرخط باشد."
            else:
                dup_qs = User.objects.filter(username__iexact=username)
                if linked_user:
                    dup_qs = dup_qs.exclude(pk=linked_user.pk)
                if dup_qs.exists():
                    errors["username"] = "این نام کاربری قبلاً در سامانه ثبت شده است."
        elif creating_inst and password:
            errors["username"] = "برای ایجاد حساب ورود مربی، وارد کردن نام کاربری الزامی است."

        if password:
            try:
                validate_password(password, linked_user or User(username=username))
            except ValidationError as exc:
                errors["password"] = " ".join(exc.messages)
        elif username and not linked_user:
            errors["password"] = "برای ساخت حساب کاربری جدید مربی، وارد کردن رمز عبور الزامی است."

        if errors:
            raise ValidationError(errors)

        obj.full_clean()
        with transaction.atomic():
            if username or linked_user:
                if linked_user is None:
                    linked_user = User(username=username, is_staff=True, is_active=obj.is_active)
                    linked_user.set_password(password)
                    linked_user.save()
                else:
                    if username and linked_user.username != username:
                        linked_user.username = username
                    if password:
                        linked_user.set_password(password)
                    linked_user.is_staff = True
                    linked_user.is_active = obj.is_active
                    linked_user.save()
                prof, _ = Profile.objects.get_or_create(user=linked_user)
                prof.full_name = obj.full_name[:120]
                if obj.phone:
                    prof.phone = obj.phone[:20]
                # نقش مربی را تنظیم کن (مگر اینکه کاربر قبلاً مدیر یا مسئول ناحیه باشد)
                if normalize_access_level(prof.access_level) not in ("district1_admin_expert", "kanon_manager"):
                    prof.access_level = "instructor"
                prof.save()
                obj.user = linked_user
            obj.save()
        return obj

    def to_dict(self, i):
        count = getattr(i, "course_count", None)
        if count is None:
            count = i.courses.filter(is_deleted=False).count()
        emp_labels = dict(Instructor.EMPLOYMENT_TYPES)
        return {
            "id": i.id,
            "user_id": i.user_id,
            "username": i.user.username if (i.user_id and i.user) else "",
            "full_name": i.full_name,
            "specialty": i.specialty,
            "phone": i.phone,
            "employment_type": i.employment_type,
            "employment_type_label": emp_labels.get(i.employment_type, "مربی قراردادی"),
            "has_contract": bool(i.contract_stored_name),
            "contract_original_name": i.contract_original_name or "",
            "contract_uploaded_at_jalali": format_jalali_datetime(i.contract_uploaded_at) if i.contract_uploaded_at else "",
            "bio": i.bio,
            "is_active": i.is_active,
            "course_count": count,
        }


class AccommodationRes(Resource):
    model = Accommodation
    permission = "accommodations"
    soft_delete = True
    writable = ("name", "address", "gender", "capacity", "nightly_fee", "is_active")

    def queryset(self):
        ensure_default_accommodations()
        today = timezone.localdate()
        return Accommodation.objects.filter(is_deleted=False).annotate(
            occupied=Coalesce(
                Sum(
                    "stays__guests_count",
                    filter=Q(
                        stays__is_deleted=False,
                        stays__status__in=["pending", "awaiting_contract", "awaiting_payment", "approved"],
                        stays__check_in__lte=today,
                        stays__check_out__gte=today,
                    ),
                ),
                0,
            )
        )

    def to_dict(self, a):
        occ = getattr(a, "occupied", None)
        if occ is None:
            today = timezone.localdate()
            occ = (
                a.stays.filter(
                    is_deleted=False,
                    status__in=["pending", "awaiting_contract", "awaiting_payment", "approved"],
                    check_in__lte=today,
                    check_out__gte=today,
                ).aggregate(total=Coalesce(Sum("guests_count"), 0))["total"]
                or 0
            )
        return {
            "id": a.id,
            "name": a.name,
            "address": a.address,
            "gender": a.gender,
            "capacity": a.capacity,
            "nightly_fee": a.nightly_fee,
            "occupied": occ,
            "is_active": a.is_active,
        }


class StayRes(Resource):
    model = Stay
    permission = "stays"
    soft_delete = True
    writable = (
        "accommodation", "user", "full_name", "national_code", "phone",
        "gender", "room_type", "guests_count", "organization", "purpose",
        "check_in", "check_out", "arrival_time", "needs_catering",
        "commitment_accepted", "discount_requested", "discount_reason",
        "base_amount", "discount_amount", "final_amount", "payment_method", "payment_status",
        "note", "status",
    )

    def queryset(self):
        return Stay.objects.filter(is_deleted=False).select_related("accommodation", "user", "user__profile").prefetch_related("contracts")

    def save(self, obj, data):
        self.assign(obj, data)
        obj.final_amount = max(0, int(obj.base_amount or 0) - int(obj.discount_amount or 0))
        obj.full_clean()
        if obj.status != "rejected" and obj.accommodation_id and obj.check_in and obj.check_out:
            overlapping = (
                Stay.objects.filter(
                    accommodation_id=obj.accommodation_id,
                    is_deleted=False,
                    check_in__lt=obj.check_out,
                    check_out__gt=obj.check_in,
                    status__in=["pending", "awaiting_contract", "awaiting_payment", "approved"],
                )
                .exclude(pk=obj.pk)
                .aggregate(total=Coalesce(Sum("guests_count"), 0))["total"]
                or 0
            )
            acc = Accommodation.objects.filter(pk=obj.accommodation_id).first()
            if acc and overlapping + int(obj.guests_count or 1) > acc.capacity:
                raise ValidationError(f"ظرفیت اقامتگاه در این بازه تکمیل است (ظرفیت خالی: {max(0, acc.capacity - overlapping)} نفر).")
        obj.save()
        return obj

    def to_dict(self, s):
        p = getattr(s.user, "profile", None) if s.user else None
        user_name = s.full_name or (p.full_name if p and p.full_name else (s.user.username if s.user else "متقاضی مهمان"))
        phone = s.phone or (p.phone if p and p.phone else "")
        national_code = s.national_code or (getattr(p, "national_code", "") if p else "")
        latest_c = s.contracts.first()
        return {
            "id": s.id,
            "accommodation": s.accommodation_id,
            "accommodation_name": s.accommodation.name if s.accommodation else "",
            "user": s.user_id,
            "user_name": user_name,
            "full_name": user_name,
            "national_code": national_code,
            "phone": phone,
            "gender": s.gender,
            "room_type": s.room_type,
            "guests_count": s.guests_count,
            "organization": s.organization,
            "purpose": s.purpose,
            "check_in": s.check_in.isoformat(),
            "check_in_jalali": format_jalali(s.check_in),
            "check_out": s.check_out.isoformat(),
            "check_out_jalali": format_jalali(s.check_out),
            "arrival_time": s.arrival_time,
            "needs_catering": s.needs_catering,
            "commitment_accepted": s.commitment_accepted,
            "discount_requested": s.discount_requested,
            "discount_reason": s.discount_reason,
            "base_amount": s.base_amount,
            "discount_amount": s.discount_amount,
            "final_amount": s.final_amount,
            "payment_method": s.payment_method,
            "payment_status": s.payment_status,
            "contract_url": f"/contract.html?token={latest_c.token}" if latest_c else "",
            "contract_status": latest_c.status if latest_c else "",
            "note": s.note,
            "status": s.status,
            "created_at": s.created_at.isoformat() if s.created_at else "",
            "created_at_jalali": format_jalali_datetime(s.created_at) if s.created_at else "",
        }


class HallBookingRes(Resource):
    model = HallBooking
    permission = "bookings"
    soft_delete = True
    writable = (
        "hall", "event_title", "full_name", "national_code", "organization",
        "booking_date", "start_time", "end_time", "attendees", "phone",
        "equipment", "commitment_accepted", "discount_requested", "discount_reason",
        "base_amount", "discount_amount", "final_amount", "payment_method", "payment_status",
        "note", "status",
    )

    def queryset(self):
        return HallBooking.objects.filter(is_deleted=False).select_related("user", "user__profile").prefetch_related("contracts")

    def save(self, obj, data):
        self.assign(obj, data)
        obj.final_amount = max(0, int(obj.base_amount or 0) - int(obj.discount_amount or 0))
        obj.full_clean()
        if obj.end_time <= obj.start_time:
            raise ValidationError("ساعت پایان باید بعد از ساعت شروع باشد.")
        if obj.status != "rejected":
            conflict = HallBooking.objects.filter(
                hall=obj.hall,
                booking_date=obj.booking_date,
                is_deleted=False,
                status__in=["pending", "awaiting_contract", "awaiting_payment", "approved"],
                start_time__lt=obj.end_time,
                end_time__gt=obj.start_time,
            ).exclude(pk=obj.pk).exists()
            if conflict:
                raise ValidationError("تداخل زمانی: در این تاریخ و ساعت رزرو فعال دیگری برای همین سالن ثبت شده است.")
        obj.save()
        return obj

    def to_dict(self, b):
        p = getattr(b.user, "profile", None) if b.user else None
        user_name = b.full_name or (p.full_name if p and p.full_name else (b.user.username if b.user else "متقاضی"))
        latest_c = b.contracts.first()
        return {
            "id": b.id,
            "user": b.user_id,
            "user_name": user_name,
            "full_name": user_name,
            "national_code": b.national_code or (getattr(p, "national_code", "") if p else ""),
            "organization": b.organization,
            "hall": b.hall,
            "event_title": b.event_title,
            "booking_date": b.booking_date.isoformat(),
            "booking_date_jalali": format_jalali(b.booking_date),
            "start_time": b.start_time.strftime("%H:%M"),
            "end_time": b.end_time.strftime("%H:%M"),
            "attendees": b.attendees,
            "phone": b.phone,
            "equipment": b.equipment,
            "commitment_accepted": b.commitment_accepted,
            "discount_requested": b.discount_requested,
            "discount_reason": b.discount_reason,
            "base_amount": b.base_amount,
            "discount_amount": b.discount_amount,
            "final_amount": b.final_amount,
            "payment_method": b.payment_method,
            "payment_status": b.payment_status,
            "contract_url": f"/contract.html?token={latest_c.token}" if latest_c else "",
            "contract_status": latest_c.status if latest_c else "",
            "note": b.note,
            "status": b.status,
            "created_at": b.created_at.isoformat(),
            "created_at_jalali": format_jalali_datetime(b.created_at),
        }


class ContractTemplateRes(Resource):
    model = ContractTemplate
    permission = "contract_templates"
    soft_delete = False
    writable = ("title", "target_type", "body", "is_active")

    def to_dict(self, t):
        return {
            "id": t.id,
            "title": t.title,
            "target_type": t.target_type,
            "body": t.body,
            "is_active": t.is_active,
            "updated_at_jalali": format_jalali_datetime(t.updated_at),
        }


RESOURCES = {
    "courses": CourseRes(),
    "enrollments": EnrollmentRes(),
    "instructors": InstructorRes(),
    "accommodations": AccommodationRes(),
    "stays": StayRes(),
    "bookings": HallBookingRes(),
    "contract-templates": ContractTemplateRes(),
}


@admin_required
@require_http_methods(["GET", "POST"])
def resource_list(request, name):
    res = RESOURCES.get(name)
    if res is None:
        return err("منبع پیدا نشد.", 404)
    if not has_permission(request.user, res.permission):
        return err("سطح دسترسی شما برای این بخش کافی نیست.", 403)
    if request.method == "GET":
        return JsonResponse({"items": [res.to_dict(o) for o in res.queryset()]})
    if has_permission(request.user, "read_only_oversight"):
        return err("نقش کارشناس اداری ناحیه ۱ دارای دسترسی نظارتی و گزارش‌گیری است.", 403)
    data = body_of(request)
    if data is None:
        return err("درخواست نامعتبر است.")
    if name in ("bookings", "stays") and str(data.get("status") or "").strip() in ("approved", "awaiting_contract", "awaiting_payment") and not has_permission(request.user, "final_approve"):
        return err("تأیید نهایی رزروها و ثبت‌نام‌ها منحصراً بر عهده مدیر کانون است.", 403)
    try:
        obj = res.save(res.model(), data)
        if name == "contract-templates" and not obj.created_by_id:
            obj.created_by = request.user
            obj.save(update_fields=["created_by"])
        _log_activity(request.user, f"create_{name}", name, obj.pk, f"ایجاد رکورد جدید در {name}: {obj}")
    except ValidationError as e:
        return validation_response(e)
    except IntegrityError:
        return err("این رکورد قبلاً ثبت شده است.", 409)
    except (ValueError, TypeError):
        return err("مقدار نامعتبر است.")
    return JsonResponse(res.to_dict(res.queryset().get(pk=obj.pk)), status=201)


@admin_required
@require_http_methods(["GET", "PUT", "PATCH", "DELETE"])
def resource_detail(request, name, pk):
    res = RESOURCES.get(name)
    if res is None:
        return err("منبع پیدا نشد.", 404)
    if not has_permission(request.user, res.permission):
        return err("سطح دسترسی شما برای این بخش کافی نیست.", 403)
    try:
        obj = res.queryset().get(pk=pk)
    except res.model.DoesNotExist:
        return err("یافت نشد.", 404)
    if request.method == "GET":
        return JsonResponse(res.to_dict(obj))
    if request.method == "DELETE":
        if not has_permission(request.user, "delete_records"):
            return err("سطح دسترسی شما اجازه حذف رکورد را ندارد.", 403)
        if res.soft_delete:
            # حذف نرم برای حفظ کامل سوابق در گزارش‌گیری سالانه و ماهانه
            obj.is_deleted = True
            obj.deleted_at = timezone.now()
            update_fields = ["is_deleted", "deleted_at"]
            if hasattr(obj, "is_active"):
                obj.is_active = False
                update_fields.append("is_active")
            obj.save(update_fields=update_fields)
        else:
            obj.delete()
        _log_activity(request.user, f"delete_{name}", name, pk, f"حذف (آرشیو) رکورد در {name}: {obj}")
        return JsonResponse({"ok": True})
    if has_permission(request.user, "read_only_oversight"):
        return err("نقش کارشناس اداری ناحیه ۱ دارای دسترسی نظارتی و گزارش‌گیری است.", 403)
    data = body_of(request)
    if data is None:
        return err("درخواست نامعتبر است.")
    if name in ("bookings", "stays", "enrollments") and "status" in data:
        new_st = str(data.get("status") or "").strip()
        old_st = getattr(obj, "status", "")
        if new_st != old_st and new_st in ("approved", "awaiting_contract", "awaiting_payment") and not has_permission(request.user, "final_approve"):
            return err("تأیید نهایی رزروها و صدور قرارداد منحصراً بر عهده مدیر کانون است.", 403)
    try:
        res.save(obj, data)
        _log_activity(request.user, f"update_{name}", name, pk, f"ویرایش رکورد در {name}: {obj}")
    except ValidationError as e:
        return validation_response(e)
    except IntegrityError:
        return err("تداخل با رکوردهای موجود وجود دارد.", 409)
    except (ValueError, TypeError):
        return err("مقدار نامعتبر است.")
    return JsonResponse(res.to_dict(res.queryset().get(pk=pk)))


# ───────────────────────────── users ─────────────────────────────

def _apply_user(user, data, creating, actor=None):
    errors = {}
    if creating or "username" in data:
        username = str(data.get("username", "")).strip()
        if not USERNAME_RE.match(username):
            errors["username"] = "نام کاربری باید ۳ تا ۲۴ حرف انگلیسی، عدد یا زیرخط باشد."
        elif User.objects.filter(username__iexact=username).exclude(pk=user.pk).exists():
            errors["username"] = "این نام کاربری قبلاً ثبت شده است."
        else:
            user.username = username
    password = str(data.get("password", ""))
    if creating or password:
        try:
            validate_password(password, user)
            user.set_password(password)
        except ValidationError as e:
            errors["password"] = " ".join(e.messages)
    if errors:
        raise ValidationError(errors)

    valid_levels = dict(ACCESS_LEVELS)
    requested_level = str(data.get("access_level") or "").strip()
    if not requested_level and creating:
        requested_level = "expert"
    if requested_level and requested_level not in valid_levels:
        raise ValidationError({"access_level": "نقش انتخاب‌شده معتبر نیست. نقش‌های مجاز: مسئول ناحیه ۱، مدیر کانون، کارشناس کانون، مربی کانون."})

    if requested_level in valid_levels:
        if actor and not has_permission(actor, "manage_roles"):
            raise ValidationError({"access_level": "شما مجوز تعیین یا تغییر نقش کاربران را ندارید."})
        if actor:
            allowed_roles = get_assignable_roles(actor)
            if requested_level not in allowed_roles:
                if is_kanon_manager(actor):
                    raise ValidationError({"access_level": "مدیر کانون صرفاً مجاز به تعریف یا تغییر نقش «کارشناس کانون» و «مربی کانون» است؛ تعیین نقش مدیر کانون و مسئول ناحیه بر عهده مسئول ناحیه ۱ می‌باشد."})
                raise ValidationError({"access_level": "مجاز به تخصیص این نقش کاربری نیستید."})
        user.is_staff = requested_level in DASHBOARD_ROLES
        # اگر نقش کاربر دیگری از مسئول ناحیه ۱ به مدیر کانون یا کارشناس تغییر کرد، پرچم is_superuser را هم بردار
        if not creating and actor and user.pk != actor.pk and requested_level != "district1_admin_expert":
            user.is_superuser = False

    if "is_active" in data:
        user.is_active = bool(data["is_active"])
    with transaction.atomic():
        user.save()
        profile, _ = Profile.objects.get_or_create(user=user)
        if "full_name" in data:
            profile.full_name = str(data["full_name"])[:120]
        if "phone" in data:
            profile.phone = normalize_digits(data["phone"])[:20]
        if "national_code" in data:
            profile.national_code = normalize_digits(data["national_code"])[:10]
        if requested_level in valid_levels:
            profile.access_level = requested_level
        profile.save()
        if normalize_access_level(profile.access_level) == "instructor":
            inst = Instructor.objects.filter(user=user, is_deleted=False).first()
            if not inst:
                inst = _resolve_instructor_for_user(user)
            if not inst:
                Instructor.objects.create(
                    user=user,
                    full_name=(profile.full_name or user.username)[:120],
                    phone=(profile.phone or "")[:20],
                    is_active=user.is_active,
                )


@perm_required("manage_roles")
@require_http_methods(["GET", "POST"])
def users_list(request):
    if request.method == "GET":
        qs = list(User.objects.select_related("profile").order_by("-date_joined"))
        qs.sort(key=lambda u: (
            ROLE_SORT_ORDER.get(get_user_access_level(u), 99),
            (getattr(getattr(u, "profile", None), "full_name", "") or u.username).strip(),
        ))
        allowed = get_assignable_roles(request.user)
        return JsonResponse({
            "items": [user_dict(u, actor=request.user) for u in qs],
            "assignable_roles": [{"value": k, "label": v} for k, v in ACCESS_LEVELS if k in allowed],
        })
    data = body_of(request)
    if data is None:
        return err("درخواست نامعتبر است.")
    user = User()
    try:
        _apply_user(user, data, creating=True, actor=request.user)
    except ValidationError as e:
        return validation_response(e)
    return JsonResponse(user_dict(user, actor=request.user), status=201)


@perm_required("manage_roles")
@require_http_methods(["GET", "PUT", "PATCH", "DELETE"])
def users_detail(request, pk):
    try:
        user = User.objects.select_related("profile").get(pk=pk)
    except User.DoesNotExist:
        return err("یافت نشد.", 404)
    if request.method == "GET":
        return JsonResponse(user_dict(user, actor=request.user))
    if user.pk == request.user.pk and request.method == "DELETE":
        return err("حساب خودتان را نمی‌توانید حذف کنید.", 400)
    if user.pk != request.user.pk and not can_manage_target_user(request.user, user):
        return err("شما فقط مجاز به مدیریت کاربران زیرمجموعه خود (کارشناس کانون) هستید.", 403)
    if request.method == "DELETE":
        if not (is_district_higher_authority(request.user) or has_permission(request.user, "delete_records")):
            return err("مجوز حذف یا غیرفعال‌سازی کاربر ندارید.", 403)
        hard = str(request.GET.get("hard") or "").strip().lower() in ("1", "true", "yes")
        uname = user.username
        if hard:
            try:
                user.delete()
                _log_activity(request.user, "delete_user", "user", pk, f"حذف کامل کاربر {uname}")
                return JsonResponse({"ok": True, "deleted": True})
            except IntegrityError:
                user.is_active = False
                user.save(update_fields=["is_active"])
                _log_activity(request.user, "deactivate_user", "user", pk, f"غیرفعال‌سازی کاربر {uname} (به دلیل داشتن سوابق)")
                return JsonResponse({"ok": True, "deleted": False, "message": "این کاربر سوابق ثبت‌شده دارد؛ به‌جای حذف فیزیکی، حساب او غیرفعال شد."})
        user.is_active = False
        user.save(update_fields=["is_active"])
        _log_activity(request.user, "deactivate_user", "user", pk, f"غیرفعال‌سازی کاربر {uname}")
        return JsonResponse({"ok": True, "deleted": False})
    data = body_of(request)
    if data is None:
        return err("درخواست نامعتبر است.")
    if user.pk == request.user.pk:
        data = {k: v for k, v in data.items() if k not in ("role", "access_level", "is_active")}
    try:
        _apply_user(user, data, creating=False, actor=request.user)
    except ValidationError as e:
        return validation_response(e)
    return JsonResponse(user_dict(user, actor=request.user))


# ───────────────────────── enrollments & attendance ─────────────────────────

@perm_required("courses")
@require_http_methods(["GET", "PUT"])
def course_enrollments(request, pk):
    try:
        course = Course.objects.get(pk=pk, is_deleted=False)
    except Course.DoesNotExist:
        return err("دوره پیدا نشد.", 404)
    if request.method == "GET":
        ids = list(course.enrollments.filter(is_deleted=False, status="approved").values_list("student_id", flat=True))
        return JsonResponse({"student_ids": ids})
    data = body_of(request)
    ids = data.get("student_ids") if data else None
    if not isinstance(ids, list) or not all(isinstance(i, int) for i in ids):
        return err("فهرست دانش‌آموزان نامعتبر است.")
    ids = set(ids)
    if len(ids) > course.capacity:
        return err(f"ظرفیت دوره ({course.capacity} نفر) تکمیل است.")
    valid_users = User.objects.filter(pk__in=ids).select_related("profile")
    valid = {u.pk: u for u in valid_users}
    today = timezone.localdate()
    with transaction.atomic():
        course.enrollments.exclude(student_id__in=valid.keys()).update(is_deleted=True, deleted_at=timezone.now())
        existing = set(course.enrollments.filter(is_deleted=False).values_list("student_id", flat=True))
        for uid in set(valid.keys()) - existing:
            u = valid[uid]
            p = getattr(u, "profile", None)
            enr, created = Enrollment.objects.update_or_create(
                course=course,
                student_id=uid,
                defaults={
                    "full_name": p.full_name if p else "",
                    "phone": p.phone if p else "",
                    "national_code": getattr(p, "national_code", "") if p else "",
                    "base_amount": course.fee,
                    "final_amount": course.fee,
                    "status": "approved",
                    "is_deleted": False,
                    "deleted_at": None,
                },
            )
            Attendance.objects.get_or_create(
                course=course,
                student_id=uid,
                date=today,
                defaults={"status": "present"},
            )
    return JsonResponse({"student_ids": sorted(valid.keys())})


@perm_required("instructor_panel")
@require_http_methods(["GET"])
def instructor_courses_view(request):
    """پنل اختصاصی مربی: صرفاً دوره‌های منتسب به مربی واردشده به‌همراه فهرست دانش‌آموزان تاییدشده و آمار حضور."""
    inst = _resolve_instructor_for_user(request.user)
    if not inst:
        return JsonResponse({
            "instructor": None,
            "summary": {
                "total_courses": 0,
                "active_courses": 0,
                "total_students": 0,
                "total_sessions": 0,
                "attendance_rate": None,
            },
            "courses": [],
            "message": "هنوز پروفایل مربی به این حساب کاربری متصل نشده است. لطفاً از مدیر کانون بخواهید حساب شما را در بخش «مدیریت مربیان» متصل کند.",
        })

    courses_qs = (
        Course.objects.filter(instructor=inst, is_deleted=False)
        .order_by("-is_active", "title")
    )
    courses_data = []
    total_students = 0
    total_sessions = 0
    all_marks = 0
    all_came = 0

    for c in courses_qs:
        enrs = (
            Enrollment.objects.filter(course=c, is_deleted=False, status="approved")
            .select_related("student", "student__profile")
            .order_by("full_name", "id")
        )
        att_qs = Attendance.objects.filter(course=c)
        c_sessions = att_qs.values("date").distinct().count()
        c_marks = att_qs.count()
        c_came = att_qs.filter(status__in=("present", "late")).count()
        all_marks += c_marks
        all_came += c_came
        total_sessions += c_sessions

        # آمار حضور هر دانش‌آموز در این دوره
        per_student = {}
        for row in att_qs.values("student_id", "status"):
            st_map = per_student.setdefault(row["student_id"], {"present": 0, "late": 0, "absent": 0})
            if row["status"] in st_map:
                st_map[row["status"]] += 1

        students_list = []
        for enr in enrs:
            s = enr.student
            p = getattr(s, "profile", None) if s else None
            name = enr.full_name or (p.full_name if p and p.full_name else (s.username if s else ""))
            st_stats = per_student.get(s.id, {"present": 0, "late": 0, "absent": 0}) if s else {"present": 0, "late": 0, "absent": 0}
            students_list.append({
                "student_id": s.id if s else None,
                "enrollment_id": enr.id,
                "full_name": name,
                "national_code": enr.national_code or (getattr(p, "national_code", "") if p else ""),
                "phone": enr.phone or (p.phone if p else ""),
                "grade": enr.grade or "",
                "school_name": enr.school_name or "",
                "enrolled_at_jalali": format_jalali(enr.created_at.date()) if enr.created_at else "",
                "present_count": st_stats["present"],
                "late_count": st_stats["late"],
                "absent_count": st_stats["absent"],
            })

        total_students += len(students_list)
        courses_data.append({
            "id": c.id,
            "title": c.title,
            "description": c.description,
            "category": c.category,
            "level": c.level,
            "delivery_mode": c.delivery_mode,
            "capacity": c.capacity,
            "fee": c.fee,
            "course_status": c.course_status,
            "is_active": c.is_active,
            "start_date": c.start_date.isoformat() if c.start_date else "",
            "start_date_jalali": format_jalali(c.start_date) if c.start_date else "",
            "end_date": c.end_date.isoformat() if c.end_date else "",
            "end_date_jalali": format_jalali(c.end_date) if c.end_date else "",
            "enrolled": len(students_list),
            "sessions_held": c_sessions,
            "attendance_rate": round(c_came * 100 / c_marks) if c_marks else None,
            "students": students_list,
        })

    emp_labels = dict(Instructor.EMPLOYMENT_TYPES)
    return JsonResponse({
        "instructor": {
            "id": inst.id,
            "full_name": inst.full_name,
            "specialty": inst.specialty or "",
            "phone": inst.phone or "",
            "employment_type": inst.employment_type,
            "employment_type_label": emp_labels.get(inst.employment_type, "مربی قراردادی"),
        },
        "summary": {
            "total_courses": len(courses_data),
            "active_courses": sum(1 for c in courses_data if c["is_active"] and c["course_status"] == "active"),
            "total_students": total_students,
            "total_sessions": total_sessions,
            "attendance_rate": round(all_came * 100 / all_marks) if all_marks else None,
        },
        "courses": courses_data,
    })


@perm_required("attendance")
@require_http_methods(["GET", "POST"])
def attendance_view(request):
    if request.method == "GET":
        course_id, day = request.GET.get("course"), parse_any_date(request.GET.get("date", ""))
        if not course_id or not day:
            return err("دوره و تاریخ لازم است.")
        try:
            course = Course.objects.get(pk=int(course_id), is_deleted=False)
        except (Course.DoesNotExist, ValueError):
            return err("دوره پیدا نشد.", 404)
        if is_instructor(request.user):
            inst = _resolve_instructor_for_user(request.user)
            if not inst or course.instructor_id != inst.id:
                return err("شما فقط مجاز به مشاهده و ثبت حضور و غیاب دوره‌های خودتان هستید.", 403)
        saved = dict(
            Attendance.objects.filter(course=course, date=day)
            .values_list("student_id", "status")
        )
        enrollments = (
            Enrollment.objects.filter(course=course, is_deleted=False, status="approved")
            .select_related("student", "student__profile")
        )
        records = []
        for enr in enrollments:
            s = enr.student
            p = getattr(s, "profile", None) if s else None
            u_info = user_dict(s) if s else {}
            name = enr.full_name or u_info.get("full_name") or (s.username if s else "")
            national_code = enr.national_code or (getattr(p, "national_code", "") if p else "")
            phone = enr.phone or (p.phone if p else "")
            records.append({
                "student": s.id,
                "enrollment_id": enr.id,
                "name": name,
                "full_name": name,
                "national_code": national_code,
                "phone": phone,
                "grade": enr.grade or "",
                "school_name": enr.school_name or "",
                "note": enr.note or "",
                "enrolled_at": enr.created_at.date().isoformat() if enr.created_at else "",
                "enrolled_at_jalali": format_jalali(enr.created_at.date()) if enr.created_at else "",
                "status": saved.get(s.id, "present"),
            })
        records.sort(key=lambda r: r["name"])
        return JsonResponse({"records": records, "date_jalali": format_jalali(day)})

    data = body_of(request)
    if data is None:
        return err("درخواست نامعتبر است.")
    day = parse_any_date(str(data.get("date", "")))
    records = data.get("records")
    if not day or not isinstance(records, list):
        return err("اطلاعات نامعتبر است.")
    try:
        course = Course.objects.get(pk=int(data.get("course")), is_deleted=False)
    except (Course.DoesNotExist, TypeError, ValueError):
        return err("دوره پیدا نشد.", 404)
    if is_instructor(request.user):
        inst = _resolve_instructor_for_user(request.user)
        if not inst or course.instructor_id != inst.id:
            return err("شما فقط مجاز به ثبت حضور و غیاب برای دوره‌های خودتان هستید.", 403)
    allowed = {s for s, _ in Attendance.STATUSES}
    enrolled = set(course.enrollments.filter(is_deleted=False, status="approved").values_list("student_id", flat=True))
    saved_count = 0
    with transaction.atomic():
        for r in records:
            if (not isinstance(r, dict) or r.get("status") not in allowed
                    or r.get("student") not in enrolled):
                continue
            Attendance.objects.update_or_create(
                course=course,
                student_id=r["student"],
                date=day,
                defaults={"status": r["status"]},
            )
            saved_count += 1
    _log_activity(
        request.user,
        "save_attendance",
        "attendance",
        course.id,
        f"ثبت حضور و غیاب دوره «{course.title}» ({format_jalali(day)} — {saved_count} نفر)",
    )
    return JsonResponse({"ok": True, "saved_count": saved_count})
