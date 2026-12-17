"""Pure-Python Jalali (Shamsi / Persian) calendar utilities (zero external dependencies)."""
from datetime import date, datetime
import re

JALALI_MONTHS = [
    "",
    "فروردین",
    "اردیبهشت",
    "خرداد",
    "تیر",
    "مرداد",
    "شهریور",
    "مهر",
    "آبان",
    "آذر",
    "دی",
    "بهمن",
    "اسفند",
]

_PERSIAN_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
_ASCII_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def to_ascii_digits(val) -> str:
    if val is None:
        return ""
    return str(val).strip().translate(_ASCII_DIGITS)


def to_persian_digits(val) -> str:
    if val is None:
        return ""
    return str(val).translate(_PERSIAN_DIGITS)


def gregorian_to_jalali(gy: int, gm: int, gd: int):
    """Convert Gregorian (gy, gm, gd) to Jalali (jy, jm, jd)."""
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy + 1 if gm > 2 else gy
    days = (
        355666
        + (365 * gy)
        + ((gy2 + 3) // 4)
        - ((gy2 + 99) // 100)
        + ((gy2 + 399) // 400)
        + gd
        + g_d_m[gm - 1]
    )
    jy = -1595 + (33 * (days // 12053))
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm = 1 + (days // 31)
        jd = 1 + (days % 31)
    else:
        jm = 7 + ((days - 186) // 30)
        jd = 1 + ((days - 186) % 30)
    return jy, jm, jd


def jalali_to_gregorian(jy: int, jm: int, jd: int):
    """Convert Jalali (jy, jm, jd) to Gregorian (gy, gm, gd)."""
    jy += 1595
    days = (
        -355668
        + (365 * jy)
        + ((jy // 33) * 8)
        + (((jy % 33) + 3) // 4)
        + jd
        + ((jm - 1) * 31 if jm < 7 else ((jm - 7) * 30) + 186)
    )
    gy = 400 * (days // 146097)
    days %= 146097
    if days > 36524:
        days -= 1
        gy += 100 * (days // 36524)
        days %= 36524
        if days >= 365:
            days += 1
    gy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        gy += (days - 1) // 365
        days = (days - 1) % 365
    gd = days + 1
    sal_a = [
        0,
        31,
        29 if ((gy % 4 == 0 and gy % 100 != 0) or (gy % 400 == 0)) else 28,
        31,
        30,
        31,
        30,
        31,
        31,
        30,
        31,
        30,
        31,
    ]
    gm = 0
    for gm in range(1, 13):
        if gd <= sal_a[gm]:
            break
        gd -= sal_a[gm]
    return gy, gm, gd


def is_jalali_leap(jy: int) -> bool:
    """Check whether Jalali year jy is a leap year."""
    g1 = date(*jalali_to_gregorian(jy, 12, 29))
    g2 = date(*jalali_to_gregorian(jy + 1, 1, 1))
    return (g2 - g1).days == 2


def jalali_month_days(jy: int, jm: int) -> int:
    if jm <= 6:
        return 31
    if jm <= 11:
        return 30
    return 30 if is_jalali_leap(jy) else 29


def format_jalali(d, sep="/", persian_digits=False) -> str:
    """Format a date/datetime/ISO string to Jalali YYYY/MM/DD."""
    if not d:
        return ""
    if isinstance(d, datetime):
        d = d.date()
    elif isinstance(d, str):
        parsed = parse_any_date(d)
        if not parsed:
            return d
        d = parsed
    if not isinstance(d, date):
        return ""
    jy, jm, jd = gregorian_to_jalali(d.year, d.month, d.day)
    res = f"{jy:04d}{sep}{jm:02d}{sep}{jd:02d}"
    return to_persian_digits(res) if persian_digits else res


def format_jalali_datetime(dt, persian_digits=False) -> str:
    """Format datetime to Jalali YYYY/MM/DD HH:MM."""
    if not dt:
        return ""
    jdate = format_jalali(dt.date(), persian_digits=False)
    res = f"{jdate} {dt.strftime('%H:%M')}"
    return to_persian_digits(res) if persian_digits else res


def parse_any_date(val):
    """
    Parse either a Gregorian ISO date ('2026-12-16') or a Jalali date ('1405/09/25' or '1405-09-25').
    Returns a Python datetime.date or None.
    """
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    if not val:
        return None
    s = to_ascii_digits(val)
    if "T" in s:
        s = s.split("T", 1)[0]
    m = re.match(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$", s)
    if not m:
        return None
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    try:
        if 1200 <= y <= 1600:
            # Jalali date
            if not (1 <= mo <= 12):
                return None
            max_d = jalali_month_days(y, mo)
            if not (1 <= d <= max_d):
                return None
            gy, gm, gd = jalali_to_gregorian(y, mo, d)
            return date(gy, gm, gd)
        return date(y, mo, d)
    except ValueError:
        return None


def jalali_month_bounds(jy: int, jm: int):
    """Return (start_date, end_date) in Gregorian for a given Jalali year and month."""
    gy1, gm1, gd1 = jalali_to_gregorian(jy, jm, 1)
    last_day = jalali_month_days(jy, jm)
    gy2, gm2, gd2 = jalali_to_gregorian(jy, jm, last_day)
    return date(gy1, gm1, gd1), date(gy2, gm2, gd2)


def jalali_year_bounds(jy: int):
    """Return (start_date, end_date) in Gregorian for an entire Jalali year."""
    start, _ = jalali_month_bounds(jy, 1)
    _, end = jalali_month_bounds(jy, 12)
    return start, end
