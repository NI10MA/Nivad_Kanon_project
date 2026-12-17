"""Role-Based Access Control (RBAC) for Nivad Kanon Dashboard.

سه نقش سازمانی پنل مدیریت:
1) kanon_manager (مدیر کانون): بالاترین اختیارات اجرایی و تأیید نهایی امور کانون، مدیریت مالی،
   ثبت پوز محلی، قسط‌بندی، تخفیف تا سقف ۲۰٪، قرارداد مربیان، تعیین و تغییر نقش کاربران و حذف سوابق.
2) district1_admin_expert (کارشناس اداری ناحیه ۱): مسئول بالاتر (نظارتی)؛ دسترسی کامل به تمام
   گزارشات سامانه (گزارشات عملکردی، گزارشات مالی دقیق و خروجی اکسل/PDF، عملکرد مربیان)، مشاهده سوابق
   و تأیید نهایی تخفیف‌های ارجاع‌شده بالای ۲۰٪.
3) expert (کارشناس کانون): دسترسی عملیاتی کمتر از مدیر کانون؛ بدون دسترسی به مدیریت و تغییر نقش
   کاربران، بدون دسترسی به عملیات مالی/پوز/اقساط/تخفیف/قرارداد مربیان و بدون تأیید نهایی رزروها و قراردادها.
"""

MAX_MANAGER_DISCOUNT_PERCENT = 20

# نقش‌های سازمانی قابل انتخاب در بخش «کاربران و نقش‌ها» (نقش کاربر عادی/والدین از لیست نقش‌های پنل حذف شده است)
ACCESS_LEVELS = [
    ("kanon_manager", "مدیر کانون"),
    ("district1_admin_expert", "کارشناس اداری ناحیه ۱"),
    ("expert", "کارشناس کانون"),
]

PROFILE_ACCESS_CHOICES = ACCESS_LEVELS + [("student", "کاربر سایت (عمومی)")]

DASHBOARD_ROLES = {"kanon_manager", "district1_admin_expert", "expert"}

# نگاشت سازگاری برای نقش‌های قبلی موجود در دیتابیس
LEGACY_ROLE_MAP = {
    "super_admin": "kanon_manager",
    "senior_manager": "district1_admin_expert",
    "district1_admin_expert": "district1_admin_expert",
    "financial_manager": "kanon_manager",
    "reservation_manager": "expert",
    "education_manager": "expert",
    "operator": "expert",
    "kanon_manager": "kanon_manager",
    "expert": "expert",
    "student": "student",
}

ROLE_PERMISSIONS = {
    "kanon_manager": {
        "overview",
        "courses",
        "enrollments",
        "attendance",
        "instructors",
        "instructor_performance",
        "instructor_contracts",
        "accommodations",
        "stays",
        "bookings",
        "final_approve",
        "contracts",
        "contract_templates",
        "discounts_view",
        "discounts_refer",
        "discounts_approve",
        "payments",
        "pos_payments",
        "installments",
        "financial_summary",
        "financial_reports",
        "reports",
        "sms",
        "users",
        "manage_roles",
        "delete_records",
    },
    "district1_admin_expert": {
        "overview",
        "courses",
        "instructors",
        "instructor_performance",
        "accommodations",
        "stays",
        "bookings",
        "contracts",
        "discounts_view",
        "discounts_approve",
        "discounts_approve_higher",
        "payments",
        "installments",
        "financial_summary",
        "financial_reports",
        "reports",
        "read_only_oversight",
    },
    "expert": {
        "overview",
        "courses",
        "enrollments",
        "attendance",
        "instructors",
        "instructor_performance",
        "accommodations",
        "stays",
        "bookings",
        "contracts",
        "discounts_view",
        "discounts_refer",
        "financial_summary",
        "reports",
        "sms",
    },
    "student": set(),
}


def normalize_access_level(raw_level: str) -> str:
    return LEGACY_ROLE_MAP.get(str(raw_level or "").strip(), "student")


def get_user_access_level(user) -> str:
    """تعیین سطح دسترسی موثر کاربر با سازگاری کامل با حساب‌های قبلی."""
    if not user or not getattr(user, "is_authenticated", False):
        return "student"
    if getattr(user, "is_superuser", False):
        return "kanon_manager"
    prof = getattr(user, "profile", None)
    raw = getattr(prof, "access_level", "") if prof else ""
    level = normalize_access_level(raw)
    if level in DASHBOARD_ROLES:
        return level
    if getattr(user, "is_staff", False):
        return "kanon_manager"
    return "student"


def is_dashboard_user(user) -> bool:
    return get_user_access_level(user) in DASHBOARD_ROLES


def is_kanon_manager(user) -> bool:
    return get_user_access_level(user) == "kanon_manager"


def is_district_higher_authority(user) -> bool:
    return get_user_access_level(user) == "district1_admin_expert"


def get_user_permissions(user) -> list:
    level = get_user_access_level(user)
    return sorted(ROLE_PERMISSIONS.get(level, set()))


def has_permission(user, perm: str) -> bool:
    level = get_user_access_level(user)
    return perm in ROLE_PERMISSIONS.get(level, set())


def can_approve_discount(user) -> bool:
    """مدیر کانون (تا ۲۰٪ مستقیم؛ بالای ۲۰٪ با مجوز) و کارشناس اداری ناحیه ۱ (مسئول بالاتر)."""
    return is_kanon_manager(user) or is_district_higher_authority(user)
