from datetime import date
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from .permissions import ACCESS_LEVELS, PROFILE_ACCESS_CHOICES

# مدل کاربر پروژه (کاربر پیش‌فرض جنگو)؛ به‌جای import مستقیم از تنظیمات خوانده می‌شود.
User = settings.AUTH_USER_MODEL


# پروفایل کاربر: اطلاعات تکمیلی و سطح دسترسی هر کاربر.
class Profile(models.Model):
    """اطلاعات تکمیلی کاربر (دانش‌آموز / والدین / کارکنان و مدیران)."""
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    full_name = models.CharField("نام و نام خانوادگی", max_length=120, blank=True)
    phone = models.CharField("شماره تماس والدین (پدر یا مادر)", max_length=20, blank=True)
    national_code = models.CharField("کد ملی", max_length=10, blank=True, default="")
    access_level = models.CharField(
        "سطح دسترسی",
        max_length=32,
        choices=PROFILE_ACCESS_CHOICES,
        default="student",
    )

    def __str__(self):
        return self.full_name or self.user.get_username()


# مربی: افرادی که دوره‌ها را برگزار می‌کنند.
class Instructor(models.Model):
    EMPLOYMENT_TYPES = [
        ("official_moe", "مربی رسمی آموزش و پرورش"),
        ("contractual", "مربی قراردادی"),
    ]
    user = models.OneToOneField(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="instructor_profile",
        verbose_name="حساب کاربری مربی",
    )
    full_name = models.CharField("نام مربی", max_length=120)
    specialty = models.CharField("تخصص", max_length=120, blank=True)
    phone = models.CharField("تلفن", max_length=20, blank=True)
    employment_type = models.CharField("نوع همکاری / استخدام", max_length=24, choices=EMPLOYMENT_TYPES, default="contractual")
    contract_stored_name = models.CharField("نام فایل قرارداد (مسیر خصوصی)", max_length=200, blank=True, default="")
    contract_original_name = models.CharField("نام اصلی فایل قرارداد", max_length=200, blank=True, default="")
    contract_uploaded_at = models.DateTimeField("زمان بارگذاری قرارداد", null=True, blank=True)
    bio = models.TextField("توضیحات", blank=True)
    is_active = models.BooleanField("فعال", default=True)
    is_deleted = models.BooleanField("حذف‌شده (آرشیو)", default=False)
    deleted_at = models.DateTimeField("زمان حذف", null=True, blank=True)
    created_at = models.DateTimeField("زمان ثبت", auto_now_add=True, null=True)

    class Meta:
        ordering = ["full_name"]

    def __str__(self):
        return self.full_name


# دوره: کلاس‌های آموزشی یا ورزشی کانون که دانش‌آموزان در آن ثبت‌نام می‌کنند.
class Course(models.Model):
    CATEGORIES = [("educational", "آموزشی"), ("sports", "ورزشی")]
    COLORS = [(c, c) for c in ("blue", "purple", "orange", "green", "pink", "gold")]
    MODES = [("in_person", "حضوری"), ("online", "آنلاین")]
    COURSE_STATUSES = [
        ("active", "فعال"),
        ("cancelled", "لغو شده"),
    ]

    title = models.CharField("عنوان", max_length=120)
    description = models.TextField("توضیحات", blank=True)
    category = models.CharField("دسته", max_length=20, choices=CATEGORIES, default="educational")
    level = models.CharField("سطح", max_length=60, blank=True)
    delivery_mode = models.CharField("شیوه برگزاری", max_length=20, choices=MODES, default="in_person")
    color = models.CharField("رنگ کارت", max_length=20, choices=COLORS, default="blue")
    instructor = models.ForeignKey(
        Instructor, null=True, blank=True, on_delete=models.SET_NULL, related_name="courses"
    )
    capacity = models.PositiveIntegerField("ظرفیت", default=30)
    fee = models.PositiveBigIntegerField("شهریه دوره (تومان)", default=0)
    course_status = models.CharField("وضعیت برگزاری دوره", max_length=20, choices=COURSE_STATUSES, default="active")
    start_date = models.DateField("تاریخ شروع", null=True, blank=True)
    end_date = models.DateField("تاریخ پایان", null=True, blank=True)
    is_active = models.BooleanField("فعال", default=True)
    is_deleted = models.BooleanField("حذف‌شده (آرشیو)", default=False)
    deleted_at = models.DateTimeField("زمان حذف", null=True, blank=True)
    created_at = models.DateTimeField("زمان ثبت", auto_now_add=True, null=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.title


# ثبت‌نام: ارتباط یک دانش‌آموز با یک دوره به‌همراه اطلاعات فرم ثبت‌نام و وضعیت مالی.
class Enrollment(models.Model):
    STATUSES = [
        ("pending", "در انتظار بررسی"),
        ("awaiting_payment", "در انتظار پرداخت"),
        ("approved", "تأیید و نهایی شده"),
        ("rejected", "رد شده"),
    ]
    PAYMENT_METHODS = [
        ("online", "پرداخت آنلاین"),
        ("installment", "پرداخت قسطی"),
        ("cash", "نقدی / کارتخوان حضوری"),
        ("free", "رایگان / بورسیه"),
    ]
    PAYMENT_STATUSES = [
        ("unpaid", "پرداخت نشده"),
        ("partial", "پرداخت ناقص / در حال اقساط"),
        ("paid", "تسویه کامل"),
    ]

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="enrollments")
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name="enrollments")
    full_name = models.CharField("نام و نام خانوادگی دانش‌آموز", max_length=120, blank=True, default="")
    national_code = models.CharField("کد ملی", max_length=10, blank=True, default="")
    phone = models.CharField("شماره تماس والدین", max_length=20, blank=True, default="")
    grade = models.CharField("پایه تحصیلی / رده سنی", max_length=60, blank=True, default="")
    school_name = models.CharField("نام مدرسه", max_length=120, blank=True, default="")
    note = models.TextField("توضیحات", blank=True, default="")
    commitment_accepted = models.BooleanField("پذیرش تعهدنامه", default=False)
    base_amount = models.PositiveBigIntegerField("مبلغ پایه (تومان)", default=0)
    discount_amount = models.PositiveBigIntegerField("مبلغ تخفیف (تومان)", default=0)
    final_amount = models.PositiveBigIntegerField("مبلغ نهایی (تومان)", default=0)
    payment_method = models.CharField("روش پرداخت", max_length=20, choices=PAYMENT_METHODS, default="online")
    payment_status = models.CharField("وضعیت پرداخت", max_length=20, choices=PAYMENT_STATUSES, default="unpaid")
    status = models.CharField("وضعیت", max_length=24, choices=STATUSES, default="approved")
    is_deleted = models.BooleanField("حذف‌شده (آرشیو)", default=False)
    deleted_at = models.DateTimeField("زمان حذف", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("course", "student")
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.full_name or self.student} - {self.course}"


# اقامتگاه / خوابگاه: محل‌هایی که می‌توان در آن‌ها رزرو اقامت انجام داد.
class Accommodation(models.Model):
    GENDERS = [("male", "پسران"), ("female", "دختران"), ("mixed", "مختلط / خانواده")]

    name = models.CharField("نام اقامتگاه", max_length=120)
    address = models.CharField("آدرس", max_length=255, blank=True)
    gender = models.CharField("مخصوص", max_length=10, choices=GENDERS, default="mixed")
    capacity = models.PositiveIntegerField("ظرفیت", default=10)
    nightly_fee = models.PositiveBigIntegerField("تعرفه هر شب (تومان)", default=0)
    is_active = models.BooleanField("فعال", default=True)
    is_deleted = models.BooleanField("حذف‌شده (آرشیو)", default=False)
    deleted_at = models.DateTimeField("زمان حذف", null=True, blank=True)
    created_at = models.DateTimeField("زمان ثبت", auto_now_add=True, null=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


# درخواست رزرو اقامت؛ هر رکورد یک درخواست برای یک بازه‌ی زمانی مشخص است.
class Stay(models.Model):
    """درخواست رزرو خوابگاه و اقامتگاه کانون."""
    STATUSES = [
        ("pending", "در انتظار بررسی"),
        ("awaiting_contract", "در انتظار امضای قرارداد"),
        ("awaiting_payment", "در انتظار پرداخت"),
        ("approved", "تأیید و قطعی شده"),
        ("rejected", "رد شده"),
    ]
    GENDERS = [
        ("male", "پسران / آقایان"),
        ("female", "دختران / بانوان"),
        ("family", "خانواده / مختلط"),
    ]
    ROOM_TYPES = [
        ("dorm", "اتاق خوابگاهی گروهی"),
        ("suite", "سوئیت اختصاصی"),
        ("vip", "اتاق ویژه مهمان"),
    ]
    PAYMENT_METHODS = [
        ("online", "پرداخت آنلاین"),
        ("installment", "پرداخت قسطی"),
        ("cash", "نقدی / کارتخوان حضوری"),
    ]
    PAYMENT_STATUSES = [
        ("unpaid", "پرداخت نشده"),
        ("partial", "پرداخت ناقص / اقساط"),
        ("paid", "تسویه کامل"),
    ]

    accommodation = models.ForeignKey(Accommodation, on_delete=models.CASCADE, related_name="stays")
    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="stays")
    full_name = models.CharField("نام و نام خانوادگی متقاضی / سرپرست", max_length=120, blank=True, default="")
    national_code = models.CharField("کد ملی", max_length=10, blank=True, default="")
    phone = models.CharField("شماره تماس والدین / سرپرست", max_length=20, blank=True, default="")
    gender = models.CharField("بخش / جنسیت", max_length=12, choices=GENDERS, default="male")
    room_type = models.CharField("نوع اسکان", max_length=20, choices=ROOM_TYPES, default="dorm")
    guests_count = models.PositiveIntegerField("تعداد نفرات", default=1)
    organization = models.CharField("نام مدرسه / شهر / واحد اعزام‌کننده", max_length=160, blank=True, default="")
    purpose = models.CharField("علت اقامت / عنوان اردو یا برنامه", max_length=160, blank=True, default="")
    check_in = models.DateField("تاریخ ورود")
    check_out = models.DateField("تاریخ خروج")
    arrival_time = models.CharField("ساعت تقریبی ورود", max_length=20, blank=True, default="")
    needs_catering = models.BooleanField("درخواست خدمات پذیرایی / وعده غذایی", default=False)
    commitment_accepted = models.BooleanField("پذیرش تعهدنامه قرارداد", default=False)
    discount_requested = models.BooleanField("درخواست تخفیف", default=False)
    discount_reason = models.TextField("دلیل درخواست تخفیف", blank=True, default="")
    base_amount = models.PositiveBigIntegerField("مبلغ پایه (تومان)", default=0)
    discount_amount = models.PositiveBigIntegerField("مبلغ تخفیف (تومان)", default=0)
    final_amount = models.PositiveBigIntegerField("مبلغ نهایی قابل پرداخت (تومان)", default=0)
    payment_method = models.CharField("روش پرداخت", max_length=20, choices=PAYMENT_METHODS, default="online")
    payment_status = models.CharField("وضعیت پرداخت", max_length=20, choices=PAYMENT_STATUSES, default="unpaid")
    note = models.TextField("توضیحات تکمیلی", blank=True, default="")
    status = models.CharField("وضعیت", max_length=24, choices=STATUSES, default="pending")
    is_deleted = models.BooleanField("حذف‌شده (آرشیو)", default=False)
    deleted_at = models.DateTimeField("زمان حذف", null=True, blank=True)
    created_at = models.DateTimeField("زمان ثبت", auto_now_add=True, null=True)

    class Meta:
        ordering = ["-check_in", "-id"]

    def __str__(self):
        return f"{self.full_name or self.user or 'متقاضی'} - {self.accommodation}"

    def clean(self):
        from django.core.exceptions import ValidationError
        if (isinstance(self.check_in, date) and isinstance(self.check_out, date)
                and self.check_out <= self.check_in):
            raise ValidationError({"check_out": "تاریخ خروج باید بعد از تاریخ ورود باشد."})


# حضور و غیاب: وضعیت حضور هر دانش‌آموز در هر روز برای یک دوره.
class Attendance(models.Model):
    STATUSES = [("present", "حاضر"), ("absent", "غایب"), ("late", "تأخیر")]

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="attendance")
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name="attendance")
    date = models.DateField()
    status = models.CharField(max_length=10, choices=STATUSES, default="present")

    class Meta:
        unique_together = ("course", "student", "date")
        indexes = [models.Index(fields=["course", "date"])]

    def __str__(self):
        return f"{self.course} - {self.student} ({self.date})"


# رزرو سالن: درخواست استفاده از سالن اجتماعات، کنفرانس یا ورزشی در یک روز و بازه‌ی ساعتی.
class HallBooking(models.Model):
    STATUSES = [
        ("pending", "در انتظار بررسی"),
        ("awaiting_contract", "در انتظار امضای قرارداد"),
        ("awaiting_payment", "در انتظار پرداخت"),
        ("approved", "تأیید و قطعی شده"),
        ("rejected", "رد شده"),
    ]
    HALLS = [
        ("سالن اجتماعات", "سالن اجتماعات"),
        ("سالن کنفرانس", "سالن کنفرانس"),
        ("سالن ورزشی", "سالن ورزشی"),
    ]
    PAYMENT_METHODS = [
        ("online", "پرداخت آنلاین"),
        ("installment", "پرداخت قسطی"),
        ("cash", "نقدی / کارتخوان حضوری"),
    ]
    PAYMENT_STATUSES = [
        ("unpaid", "پرداخت نشده"),
        ("partial", "پرداخت ناقص / اقساط"),
        ("paid", "تسویه کامل"),
    ]

    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="hall_bookings")
    hall = models.CharField("سالن", max_length=80, choices=HALLS)
    event_title = models.CharField("عنوان برنامه", max_length=160)
    full_name = models.CharField("نام و نام خانوادگی درخواست‌کننده", max_length=120, blank=True, default="")
    national_code = models.CharField("کد ملی", max_length=10, blank=True, default="")
    organization = models.CharField("سازمان / مدرسه / واحد درخواست‌کننده", max_length=160, blank=True, default="")
    booking_date = models.DateField("تاریخ درخواست")
    start_time = models.TimeField("ساعت شروع")
    end_time = models.TimeField("ساعت پایان")
    attendees = models.PositiveIntegerField("تعداد افراد", default=1)
    phone = models.CharField("شماره تماس والدین / مسئول", max_length=20)
    equipment = models.CharField("تجهیزات مورد نیاز", max_length=255, blank=True, default="")
    commitment_accepted = models.BooleanField("پذیرش تعهدنامه قرارداد", default=False)
    discount_requested = models.BooleanField("درخواست تخفیف", default=False)
    discount_reason = models.TextField("دلیل درخواست تخفیف", blank=True, default="")
    base_amount = models.PositiveBigIntegerField("مبلغ پایه (تومان)", default=0)
    discount_amount = models.PositiveBigIntegerField("مبلغ تخفیف (تومان)", default=0)
    final_amount = models.PositiveBigIntegerField("مبلغ نهایی قابل پرداخت (تومان)", default=0)
    payment_method = models.CharField("روش پرداخت", max_length=20, choices=PAYMENT_METHODS, default="online")
    payment_status = models.CharField("وضعیت پرداخت", max_length=20, choices=PAYMENT_STATUSES, default="unpaid")
    note = models.TextField("توضیحات", blank=True)
    status = models.CharField("وضعیت", max_length=24, choices=STATUSES, default="pending")
    is_deleted = models.BooleanField("حذف‌شده (آرشیو)", default=False)
    deleted_at = models.DateTimeField("زمان حذف", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.hall} - {self.event_title}"


# ───────────────────────── قالب‌های قرارداد و قراردادهای آنلاین ─────────────────────────

class ContractTemplate(models.Model):
    """قالب قرارداد تعریف‌شده توسط مدیر در پنل مدیریت (متن صرفاً توسط مدیر وارد می‌شود)."""
    TARGET_TYPES = [
        ("hall", "رزرو سالن (اجتماعات / کنفرانس / ورزشی)"),
        ("stay", "رزرو خوابگاه و اقامتگاه"),
        ("course", "ثبت‌نام دوره"),
        ("general", "عمومی"),
    ]

    title = models.CharField("عنوان قالب قرارداد", max_length=160)
    target_type = models.CharField("بخش مرتبط", max_length=20, choices=TARGET_TYPES, default="hall")
    body = models.TextField("متن قالب قرارداد (قابل ویرایش توسط مدیر)", blank=True, default="")
    is_active = models.BooleanField("فعال", default=True)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="created_contract_templates")
    created_at = models.DateTimeField("زمان ایجاد", auto_now_add=True)
    updated_at = models.DateTimeField("آخرین ویرایش", auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-id"]

    def __str__(self):
        return f"{self.title} ({self.get_target_type_display()})"


class ContractInstance(models.Model):
    """قرارداد آنلاین صادرشده برای یک رزرو پس از تأیید مدیر."""
    STATUSES = [
        ("sent", "ارسال شده (در انتظار امضای متقاضی)"),
        ("signed", "امضا شده (در انتظار پرداخت)"),
        ("paid", "امضا و پرداخت شده (قطعی)"),
        ("cancelled", "لغو شده"),
    ]
    TARGET_TYPES = [
        ("hall", "رزرو سالن"),
        ("stay", "رزرو خوابگاه"),
        ("course", "ثبت‌نام دوره"),
    ]

    token = models.UUIDField("توکن اختصاصی قرارداد", default=uuid.uuid4, unique=True, editable=False)
    template = models.ForeignKey(ContractTemplate, null=True, blank=True, on_delete=models.SET_NULL, related_name="instances")
    target_type = models.CharField("نوع خدمت", max_length=20, choices=TARGET_TYPES, default="hall")
    hall_booking = models.ForeignKey(HallBooking, null=True, blank=True, on_delete=models.SET_NULL, related_name="contracts")
    stay = models.ForeignKey(Stay, null=True, blank=True, on_delete=models.SET_NULL, related_name="contracts")
    enrollment = models.ForeignKey(Enrollment, null=True, blank=True, on_delete=models.SET_NULL, related_name="contracts")
    applicant_name = models.CharField("نام متقاضی", max_length=120)
    applicant_national_code = models.CharField("کد ملی متقاضی", max_length=10, blank=True, default="")
    applicant_phone = models.CharField("شماره تماس متقاضی", max_length=20, blank=True, default="")
    rendered_body = models.TextField("متن نهایی قرارداد")
    base_amount = models.PositiveBigIntegerField("مبلغ پایه (تومان)", default=0)
    discount_amount = models.PositiveBigIntegerField("تخفیف (تومان)", default=0)
    final_amount = models.PositiveBigIntegerField("مبلغ نهایی (تومان)", default=0)
    status = models.CharField("وضعیت قرارداد", max_length=20, choices=STATUSES, default="sent")
    signed_by_user = models.BooleanField("امضا شده توسط متقاضی", default=False)
    signer_name = models.CharField("نام امضاکننده", max_length=120, blank=True, default="")
    signed_at = models.DateTimeField("زمان امضا", null=True, blank=True)
    signed_ip = models.CharField("آی‌پی امضا", max_length=64, blank=True, default="")
    approved_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="approved_contracts")
    created_at = models.DateTimeField("زمان صدور", auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"قرارداد {self.applicant_name} ({self.get_status_display()})"


# ───────────────────────── درخواست تخفیف و ارجاع به مسئول بالاتر ─────────────────────────

class DiscountRequest(models.Model):
    """درخواست تخفیف رزرواسیون و دوره‌ها با امکان ارجاع به مسئولان بالاتر."""
    STATUSES = [
        ("pending_review", "ثبت شده (در انتظار بررسی اولیه)"),
        ("referred_to_higher", "ارجاع شده به مسئول بالاتر"),
        ("approved", "تأیید شده توسط مسئول بالاتر"),
        ("rejected", "رد شده"),
    ]
    TARGET_TYPES = [
        ("hall", "رزرو سالن"),
        ("stay", "رزرو خوابگاه"),
        ("course", "ثبت‌نام دوره"),
    ]

    target_type = models.CharField("بخش", max_length=20, choices=TARGET_TYPES, default="hall")
    hall_booking = models.ForeignKey(HallBooking, null=True, blank=True, on_delete=models.SET_NULL, related_name="discount_requests")
    stay = models.ForeignKey(Stay, null=True, blank=True, on_delete=models.SET_NULL, related_name="discount_requests")
    enrollment = models.ForeignKey(Enrollment, null=True, blank=True, on_delete=models.SET_NULL, related_name="discount_requests")
    applicant_name = models.CharField("نام متقاضی", max_length=120)
    applicant_phone = models.CharField("شماره تماس", max_length=20, blank=True, default="")
    base_amount = models.PositiveBigIntegerField("مبلغ پایه (تومان)", default=0)
    requested_percent = models.PositiveSmallIntegerField("درصد تخفیف درخواستی", default=0)
    requested_amount = models.PositiveBigIntegerField("مبلغ تخفیف درخواستی (تومان)", default=0)
    reason = models.TextField("دلیل درخواست تخفیف", blank=True, default="")
    status = models.CharField("وضعیت", max_length=24, choices=STATUSES, default="pending_review")
    referred_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="referred_discounts")
    referred_at = models.DateTimeField("زمان ارجاع", null=True, blank=True)
    referral_note = models.TextField("یادداشت ارجاع به مسئول بالاتر", blank=True, default="")
    approved_percent = models.PositiveSmallIntegerField("درصد تخفیف مصوب", default=0)
    approved_amount = models.PositiveBigIntegerField("مبلغ تخفیف مصوب (تومان)", default=0)
    reviewed_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="reviewed_discounts")
    reviewed_at = models.DateTimeField("زمان تصمیم‌گیری نهایی", null=True, blank=True)
    higher_authority_ref = models.CharField("شماره نامه / مجوز مسئول بالاتر", max_length=120, blank=True, default="")
    review_note = models.TextField("توضیحات مسئول بالاتر", blank=True, default="")
    created_at = models.DateTimeField("زمان ثبت", auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"تخفیف {self.applicant_name} ({self.get_status_display()})"


# ───────────────────────── تراکنش‌های پرداخت و مدیریت اقساط ─────────────────────────

class PaymentTransaction(models.Model):
    """تراکنش‌های مالی کانون (آنلاین، قسطی، حضوری)."""
    TARGET_TYPES = [
        ("hall", "رزرو سالن"),
        ("stay", "رزرو خوابگاه"),
        ("course", "شهریه دوره"),
        ("other", "سایر درآمدها"),
    ]
    PAYMENT_METHODS = [
        ("online", "درگاه پرداخت آنلاین"),
        ("pos", "دستگاه پوز محلی (POS)"),
        ("installment", "پرداخت قسطی"),
        ("cash", "نقدی"),
        ("card_to_card", "کارت به کارت / واریز بانکی"),
    ]
    STATUSES = [
        ("pending", "در انتظار پرداخت"),
        ("partial", "پرداخت قسطی / ناقص"),
        ("paid", "پرداخت شده (تسویه)"),
        ("failed", "ناموفق"),
        ("cancelled", "لغو شده"),
    ]

    tracking_code = models.CharField("کد پیگیری داخلی", max_length=40, unique=True, blank=True)
    target_type = models.CharField("منبع درآمد", max_length=20, choices=TARGET_TYPES, default="hall")
    title = models.CharField("عنوان شرح درآمد", max_length=200, blank=True, default="")
    hall_booking = models.ForeignKey(HallBooking, null=True, blank=True, on_delete=models.SET_NULL, related_name="payments")
    stay = models.ForeignKey(Stay, null=True, blank=True, on_delete=models.SET_NULL, related_name="payments")
    enrollment = models.ForeignKey(Enrollment, null=True, blank=True, on_delete=models.SET_NULL, related_name="payments")
    contract = models.ForeignKey(ContractInstance, null=True, blank=True, on_delete=models.SET_NULL, related_name="payments")
    payer_name = models.CharField("نام پرداخت‌کننده", max_length=120)
    payer_phone = models.CharField("شماره تماس", max_length=20, blank=True, default="")
    base_amount = models.PositiveBigIntegerField("مبلغ پایه (تومان)", default=0)
    discount_amount = models.PositiveBigIntegerField("مبلغ تخفیف (تومان)", default=0)
    final_amount = models.PositiveBigIntegerField("مبلغ نهایی (تومان)", default=0)
    paid_amount = models.PositiveBigIntegerField("مبلغ پرداخت‌شده تاکنون (تومان)", default=0)
    payment_method = models.CharField("روش پرداخت", max_length=20, choices=PAYMENT_METHODS, default="online")
    gateway_provider = models.CharField("درگاه پرداخت", max_length=32, blank=True, default="sandbox")
    authority = models.CharField("شناسه درگاه (Authority)", max_length=120, blank=True, default="")
    ref_id = models.CharField("شماره مرجع بانکی (RefID)", max_length=120, blank=True, default="")
    pos_terminal_id = models.CharField("شماره پایانه / ترمینال پوز", max_length=60, blank=True, default="")
    pos_trace_no = models.CharField("شماره پیگیری دستگاه پوز", max_length=60, blank=True, default="")
    status = models.CharField("وضعیت پرداخت", max_length=20, choices=STATUSES, default="pending")
    paid_at = models.DateTimeField("زمان تسویه", null=True, blank=True)
    note = models.TextField("یادداشت مالی", blank=True, default="")
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="created_payments")
    created_at = models.DateTimeField("زمان ایجاد", auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if not self.tracking_code:
            self.tracking_code = f"NV-{uuid.uuid4().hex[:10].upper()}"
        if self.final_amount == 0 and self.base_amount > 0:
            self.final_amount = max(0, int(self.base_amount) - int(self.discount_amount or 0))
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.tracking_code} - {self.payer_name} ({self.final_amount})"


class Installment(models.Model):
    """جدول زمان‌بندی اقساط و وضعیت پرداخت هر قسط."""
    STATUSES = [
        ("pending", "در انتظار سررسید"),
        ("paid", "پرداخت شده"),
        ("overdue", "معوق (سررسید گذشته)"),
        ("cancelled", "لغو شده"),
    ]

    transaction = models.ForeignKey(PaymentTransaction, on_delete=models.CASCADE, related_name="installments")
    installment_number = models.PositiveSmallIntegerField("شماره قسط", default=1)
    amount = models.PositiveBigIntegerField("مبلغ قسط (تومان)")
    due_date = models.DateField("تاریخ سررسید قسط")
    paid_date = models.DateField("تاریخ پرداخت واقعی", null=True, blank=True)
    status = models.CharField("وضعیت قسط", max_length=20, choices=STATUSES, default="pending")
    tracking_code = models.CharField("کد پیگیری / شماره رسید", max_length=80, blank=True, default="")
    note = models.TextField("توضیحات قسط", blank=True, default="")
    created_at = models.DateTimeField("زمان ثبت", auto_now_add=True)

    class Meta:
        ordering = ["due_date", "installment_number", "id"]

    @property
    def effective_status(self):
        if self.status == "pending" and self.due_date and self.due_date < timezone.localdate():
            return "overdue"
        return self.status

    def __str__(self):
        return f"قسط {self.installment_number} ({self.transaction.payer_name}) - {self.amount}"


# ───────────────────────── پنل پیامک و سوابق فعالیت‌ها ─────────────────────────

class SMSLog(models.Model):
    """تاریخچه و گزارش پیامک‌های ارسالی سامانه."""
    CATEGORIES = [
        ("booking", "رزرواسیون سالن و خوابگاه"),
        ("contract", "ارسال لینک قرارداد"),
        ("payment", "پرداخت و رسید"),
        ("installment", "یادآوری سررسید قسط"),
        ("discount", "نتیجه تخفیف"),
        ("course", "ثبت‌نام و اطلاع‌رسانی دوره"),
        ("manual", "ارسال دستی از پنل"),
        ("system", "سیستمی"),
    ]
    STATUSES = [
        ("sent", "ارسال موفق"),
        ("sandbox_logged", "ثبت‌شده (حالت آزمایشی)"),
        ("failed", "ناموفق"),
    ]

    recipient_phone = models.CharField("شماره گیرنده", max_length=20)
    recipient_name = models.CharField("نام گیرنده", max_length=120, blank=True, default="")
    message = models.TextField("متن پیامک")
    category = models.CharField("دسته", max_length=20, choices=CATEGORIES, default="manual")
    provider = models.CharField("سرویس‌دهنده", max_length=32, default="sandbox")
    status = models.CharField("وضعیت ارسال", max_length=24, choices=STATUSES, default="sandbox_logged")
    provider_message_id = models.CharField("شناسه پیامک در پنل", max_length=100, blank=True, default="")
    error_message = models.TextField("پیام خطا", blank=True, default="")
    sent_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="sent_sms_logs")
    created_at = models.DateTimeField("زمان ارسال", auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.recipient_phone} ({self.get_status_display()})"


class SMSTemplate(models.Model):
    """قالب‌های پیامک خودکار قابل ویرایش در پنل مدیریت."""
    code = models.CharField("کد رویداد", max_length=40, unique=True)
    title = models.CharField("عنوان قالب", max_length=120)
    body = models.TextField("متن قالب پیامک")
    is_active = models.BooleanField("فعال", default=True)
    updated_at = models.DateTimeField("آخرین ویرایش", auto_now=True)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return self.title


class ActivityLog(models.Model):
    """آرشیو دائمی فعالیت‌های کانون (از جمله دوره‌ها و رزروهای حذف‌شده) برای گزارش‌گیری سالانه و ماهانه."""
    actor = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="activity_logs")
    action = models.CharField("عملیات", max_length=60)
    entity_type = models.CharField("بخش", max_length=40)
    entity_id = models.PositiveIntegerField("شناسه رکورد", null=True, blank=True)
    title = models.CharField("شرح کوتاه", max_length=255)
    details = models.TextField("جزئیات", blank=True, default="")
    created_at = models.DateTimeField("زمان ثبت", auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.action} - {self.title}"


# ───────────────────────── امنیت: بازیابی رمز عبور با پیامک (OTP) و محدودسازی ورود ─────────────────────────

class PasswordResetOTP(models.Model):
    """کد یک‌بارمصرف بازیابی رمز عبور (ذخیره به صورت Hash رمزنگاری‌شده)."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="password_reset_otps")
    phone = models.CharField("شماره موبایل", max_length=20)
    salt = models.CharField("نمک رمزنگاری", max_length=64)
    code_hash = models.CharField("هش کد یک‌بارمصرف", max_length=128)
    attempts = models.PositiveSmallIntegerField("تعداد تلاش ناموفق", default=0)
    is_used = models.BooleanField("استفاده‌شده", default=False)
    ip_address = models.CharField("آدرس IP", max_length=45, blank=True, default="")
    expires_at = models.DateTimeField("زمان انقضا")
    created_at = models.DateTimeField("زمان ایجاد", auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"OTP {self.user.username} ({'used' if self.is_used else 'active'})"


class LoginAttempt(models.Model):
    """ثبت تلاش‌های ورود برای جلوگیری از حملات Brute-Force."""
    username = models.CharField("نام کاربری", max_length=150, db_index=True)
    ip_address = models.CharField("آدرس IP", max_length=45, db_index=True)
    succeeded = models.BooleanField("موفق", default=False)
    created_at = models.DateTimeField("زمان", auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
