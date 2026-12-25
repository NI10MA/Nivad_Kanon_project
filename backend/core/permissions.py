"""Role-Based Access Control (RBAC) for Nivad Kanon Dashboard.

سلسله‌مراتب نقش‌های سازمانی پنل مدیریت و پنل مربی:
1) district1_admin_expert (مسئول ناحیه ۱ / کارشناس اداری ناحیه ۱): بالاترین سطح نظارتی و نقش اولیه سامانه (Superuser)؛
   تعیین و مدیریت نقش‌های مدیر کانون، کارشناس کانون و مربی، دسترسی کامل به تمام گزارشات عملکردی و مالی و عملکرد مربیان،
   مشاهده نظارتی (فقط خواندنی) عملیات اجرایی، و تنها نقش مجاز برای تأیید تخفیف‌های بیش از ۲۰٪.
2) kanon_manager (مدیر کانون): بالاترین اختیارات اجرایی کانون؛ تأیید نهایی رزروها و قراردادها، مدیریت کامل مالی و پوز محلی،
   قسط‌بندی، اعمال و تأیید تخفیف مستقیم تا سقف ۲۰٪، قرارداد مربیان، حذف سوابق، و تعریف/تغییر نقش «کارشناس کانون» و «مربی کانون».
3) expert (کارشناس کانون): عملیات اجرایی روزمره؛ بدون دسترسی به تعیین/تغییر نقش کاربران، بدون دسترسی به عملیات مالی/پوز/اقساط/قرارداد مربیان
   و بدون تأیید نهایی رزروها و قراردادها.
4) instructor (مربی کانون): پنل اختصاصی مربی؛ صرفاً مشاهده دوره‌های منتسب به خود، لیست دانش‌آموزان تاییدشده و ثبت/ویرایش حضور و غیاب کلاس‌های خود.
"""

MAX_MANAGER_DISCOUNT_PERCENT = 20

# نقش‌های سازمانی قابل انتخاب در بخش «کاربران و نقش‌ها»
ACCESS_LEVELS = [
    ("district1_admin_expert", "مسئول ناحیه ۱ (کارشناس اداری ناحیه ۱)"),
    ("kanon_manager", "مدیر کانون"),
    ("expert", "کارشناس کانون"),
    ("instructor", "مربی کانون"),
]

PROFILE_ACCESS_CHOICES = ACCESS_LEVELS + [("student", "دانش‌آموز / کاربر سایت")]

DASHBOARD_ROLES = {"district1_admin_expert", "kanon_manager", "expert", "instructor"}

ROLE_SORT_ORDER = {
    "district1_admin_expert": 1,
    "kanon_manager": 2,
    "expert": 3,
    "instructor": 4,
    "student": 5,
}

# نگاشت سازگاری برای نقش‌های قبلی موجود در دیتابیس
LEGACY_ROLE_MAP = {
    "super_admin": "district1_admin_expert",
    "senior_manager": "district1_admin_expert",
    "district1_admin_expert": "district1_admin_expert",
    "financial_manager": "kanon_manager",
    "reservation_manager": "expert",
    "education_manager": "expert",
    "operator": "expert",
    "kanon_manager": "kanon_manager",
    "expert": "expert",
    "instructor": "instructor",
    "teacher": "instructor",
    "student": "student",
}

ROLE_PERMISSIONS = {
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
        "users",
        "manage_roles",
        "read_only_oversight",
    },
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
    "instructor": {
        "instructor_panel",
        "attendance",
    },
    "student": set(),
}


def normalize_access_level(raw_level: str) -> str:
    return LEGACY_ROLE_MAP.get(str(raw_level or "").strip(), "student")


def get_user_access_level(user) -> str:
    """تعیین سطح دسترسی موثر کاربر.
    اگر نقش در پروفایل صراحتاً روی یکی از نقش‌های سازمانی تنظیم شده باشد، همان ملاک است؛
    در غیر این صورت، اولین کاربر ارشد (Superuser) به‌طور پیش‌فرض «مسئول ناحیه ۱» محسوب می‌شود.
    """
    if not user or not getattr(user, "is_authenticated", False):
        return "student"
    prof = getattr(user, "profile", None)
    raw = getattr(prof, "access_level", "") if prof else ""
    level = normalize_access_level(raw)
    if level in DASHBOARD_ROLES:
        return level
    if getattr(user, "is_superuser", False):
        return "district1_admin_expert"
    if getattr(user, "is_staff", False):
        return "kanon_manager"
    return "student"


def is_dashboard_user(user) -> bool:
    return get_user_access_level(user) in DASHBOARD_ROLES


def is_kanon_manager(user) -> bool:
    return get_user_access_level(user) == "kanon_manager"


def is_district_higher_authority(user) -> bool:
    return get_user_access_level(user) == "district1_admin_expert"


def is_instructor(user) -> bool:
    return get_user_access_level(user) == "instructor"


def get_assignable_roles(actor) -> list:
    """نقش‌هایی که کاربر فعلی مجاز به تعریف یا تخصیص آن‌ها است."""
    level = get_user_access_level(actor)
    if level == "district1_admin_expert":
        return ["district1_admin_expert", "kanon_manager", "expert", "instructor"]
    if level == "kanon_manager":
        return ["expert", "instructor"]
    return []


def can_manage_target_user(actor, target_user) -> bool:
    """آیا کاربر فعلی مجاز به ویرایش/تغییر نقش/غیرفعال‌سازی کاربر هدف هست؟"""
    actor_level = get_user_access_level(actor)
    target_level = get_user_access_level(target_user)
    if actor_level == "district1_admin_expert":
        return True
    if actor_level == "kanon_manager":
        # مدیر کانون فقط می‌تواند کارشناس کانون و مربی را مدیریت کند (نه مسئول ناحیه و نه مدیر کانون دیگر)
        return target_level in ("expert", "instructor") and not getattr(target_user, "is_superuser", False)
    return False


def get_user_permissions(user) -> list:
    level = get_user_access_level(user)
    return sorted(ROLE_PERMISSIONS.get(level, set()))


def has_permission(user, perm: str) -> bool:
    level = get_user_access_level(user)
    return perm in ROLE_PERMISSIONS.get(level, set())


def can_approve_discount(user) -> bool:
    """مدیر کانون (تا ۲۰٪ مستقیم) و مسئول ناحیه ۱ (هر درصد شامل بالای ۲۰٪)."""
    return is_kanon_manager(user) or is_district_higher_authority(user)
