# Generated migration for contracts, payment gateway, installments, discounts, SMS panel, RBAC, soft-delete, and Jalali reporting.
import uuid
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("core", "0005_alter_accommodation_gender"),
    ]

    operations = [
        # Profile: access_level + parent phone verbose_name
        migrations.AddField(
            model_name="profile",
            name="access_level",
            field=models.CharField(
                choices=[
                    ("super_admin", "مدیر کل / مسئول ارشد"),
                    ("senior_manager", "معاون / مسئول بالاتر"),
                    ("financial_manager", "مسئول مالی"),
                    ("reservation_manager", "مسئول رزرواسیون و قراردادها"),
                    ("education_manager", "مسئول آموزش و دوره‌ها"),
                    ("operator", "اپراتور / کارشناس پذیرش"),
                    ("student", "دانش‌آموز / والدین"),
                ],
                default="student",
                max_length=32,
                verbose_name="سطح دسترسی",
            ),
        ),
        migrations.AlterField(
            model_name="profile",
            name="phone",
            field=models.CharField(blank=True, max_length=20, verbose_name="شماره تماس والدین (پدر یا مادر)"),
        ),
        # Instructor: soft-delete & timestamps
        migrations.AddField(
            model_name="instructor",
            name="is_deleted",
            field=models.BooleanField(default=False, verbose_name="حذف‌شده (آرشیو)"),
        ),
        migrations.AddField(
            model_name="instructor",
            name="deleted_at",
            field=models.DateTimeField(blank=True, null=True, verbose_name="زمان حذف"),
        ),
        migrations.AddField(
            model_name="instructor",
            name="created_at",
            field=models.DateTimeField(auto_now_add=True, null=True, verbose_name="زمان ثبت"),
        ),
        # Course: fee, status, dates, soft-delete
        migrations.AddField(
            model_name="course",
            name="fee",
            field=models.PositiveBigIntegerField(default=0, verbose_name="شهریه دوره (تومان)"),
        ),
        migrations.AddField(
            model_name="course",
            name="course_status",
            field=models.CharField(
                choices=[
                    ("scheduled", "در انتظار برگزاری"),
                    ("ongoing", "در حال برگزاری"),
                    ("completed", "برگزار شده"),
                    ("cancelled", "لغو شده"),
                ],
                default="ongoing",
                max_length=20,
                verbose_name="وضعیت برگزاری دوره",
            ),
        ),
        migrations.AddField(
            model_name="course",
            name="start_date",
            field=models.DateField(blank=True, null=True, verbose_name="تاریخ شروع"),
        ),
        migrations.AddField(
            model_name="course",
            name="end_date",
            field=models.DateField(blank=True, null=True, verbose_name="تاریخ پایان"),
        ),
        migrations.AddField(
            model_name="course",
            name="is_deleted",
            field=models.BooleanField(default=False, verbose_name="حذف‌شده (آرشیو)"),
        ),
        migrations.AddField(
            model_name="course",
            name="deleted_at",
            field=models.DateTimeField(blank=True, null=True, verbose_name="زمان حذف"),
        ),
        migrations.AddField(
            model_name="course",
            name="created_at",
            field=models.DateTimeField(auto_now_add=True, null=True, verbose_name="زمان ثبت"),
        ),
        # Enrollment: commitment, financials, soft-delete, parent phone label
        migrations.AlterField(
            model_name="enrollment",
            name="phone",
            field=models.CharField(blank=True, default="", max_length=20, verbose_name="شماره تماس والدین"),
        ),
        migrations.AddField(
            model_name="enrollment",
            name="commitment_accepted",
            field=models.BooleanField(default=False, verbose_name="پذیرش تعهدنامه"),
        ),
        migrations.AddField(
            model_name="enrollment",
            name="base_amount",
            field=models.PositiveBigIntegerField(default=0, verbose_name="مبلغ پایه (تومان)"),
        ),
        migrations.AddField(
            model_name="enrollment",
            name="discount_amount",
            field=models.PositiveBigIntegerField(default=0, verbose_name="مبلغ تخفیف (تومان)"),
        ),
        migrations.AddField(
            model_name="enrollment",
            name="final_amount",
            field=models.PositiveBigIntegerField(default=0, verbose_name="مبلغ نهایی (تومان)"),
        ),
        migrations.AddField(
            model_name="enrollment",
            name="payment_method",
            field=models.CharField(
                choices=[
                    ("online", "پرداخت آنلاین"),
                    ("installment", "پرداخت قسطی"),
                    ("cash", "نقدی / کارتخوان حضوری"),
                    ("free", "رایگان / بورسیه"),
                ],
                default="online",
                max_length=20,
                verbose_name="روش پرداخت",
            ),
        ),
        migrations.AddField(
            model_name="enrollment",
            name="payment_status",
            field=models.CharField(
                choices=[
                    ("unpaid", "پرداخت نشده"),
                    ("partial", "پرداخت ناقص / در حال اقساط"),
                    ("paid", "تسویه کامل"),
                ],
                default="unpaid",
                max_length=20,
                verbose_name="وضعیت پرداخت",
            ),
        ),
        migrations.AddField(
            model_name="enrollment",
            name="is_deleted",
            field=models.BooleanField(default=False, verbose_name="حذف‌شده (آرشیو)"),
        ),
        migrations.AddField(
            model_name="enrollment",
            name="deleted_at",
            field=models.DateTimeField(blank=True, null=True, verbose_name="زمان حذف"),
        ),
        # Accommodation: nightly_fee, soft-delete
        migrations.AddField(
            model_name="accommodation",
            name="nightly_fee",
            field=models.PositiveBigIntegerField(default=0, verbose_name="تعرفه هر شب (تومان)"),
        ),
        migrations.AddField(
            model_name="accommodation",
            name="is_deleted",
            field=models.BooleanField(default=False, verbose_name="حذف‌شده (آرشیو)"),
        ),
        migrations.AddField(
            model_name="accommodation",
            name="deleted_at",
            field=models.DateTimeField(blank=True, null=True, verbose_name="زمان حذف"),
        ),
        migrations.AddField(
            model_name="accommodation",
            name="created_at",
            field=models.DateTimeField(auto_now_add=True, null=True, verbose_name="زمان ثبت"),
        ),
        # Stay: commitment, discount, financials, expanded status, soft-delete
        migrations.AlterField(
            model_name="stay",
            name="phone",
            field=models.CharField(blank=True, default="", max_length=20, verbose_name="شماره تماس والدین / سرپرست"),
        ),
        migrations.AlterField(
            model_name="stay",
            name="status",
            field=models.CharField(
                choices=[
                    ("pending", "در انتظار بررسی"),
                    ("awaiting_contract", "در انتظار امضای قرارداد"),
                    ("awaiting_payment", "در انتظار پرداخت"),
                    ("approved", "تأیید و قطعی شده"),
                    ("rejected", "رد شده"),
                ],
                default="pending",
                max_length=24,
                verbose_name="وضعیت",
            ),
        ),
        migrations.AddField(
            model_name="stay",
            name="commitment_accepted",
            field=models.BooleanField(default=False, verbose_name="پذیرش تعهدنامه قرارداد"),
        ),
        migrations.AddField(
            model_name="stay",
            name="discount_requested",
            field=models.BooleanField(default=False, verbose_name="درخواست تخفیف"),
        ),
        migrations.AddField(
            model_name="stay",
            name="discount_reason",
            field=models.TextField(blank=True, default="", verbose_name="دلیل درخواست تخفیف"),
        ),
        migrations.AddField(
            model_name="stay",
            name="base_amount",
            field=models.PositiveBigIntegerField(default=0, verbose_name="مبلغ پایه (تومان)"),
        ),
        migrations.AddField(
            model_name="stay",
            name="discount_amount",
            field=models.PositiveBigIntegerField(default=0, verbose_name="مبلغ تخفیف (تومان)"),
        ),
        migrations.AddField(
            model_name="stay",
            name="final_amount",
            field=models.PositiveBigIntegerField(default=0, verbose_name="مبلغ نهایی قابل پرداخت (تومان)"),
        ),
        migrations.AddField(
            model_name="stay",
            name="payment_method",
            field=models.CharField(
                choices=[
                    ("online", "پرداخت آنلاین"),
                    ("installment", "پرداخت قسطی"),
                    ("cash", "نقدی / کارتخوان حضوری"),
                ],
                default="online",
                max_length=20,
                verbose_name="روش پرداخت",
            ),
        ),
        migrations.AddField(
            model_name="stay",
            name="payment_status",
            field=models.CharField(
                choices=[
                    ("unpaid", "پرداخت نشده"),
                    ("partial", "پرداخت ناقص / اقساط"),
                    ("paid", "تسویه کامل"),
                ],
                default="unpaid",
                max_length=20,
                verbose_name="وضعیت پرداخت",
            ),
        ),
        migrations.AddField(
            model_name="stay",
            name="is_deleted",
            field=models.BooleanField(default=False, verbose_name="حذف‌شده (آرشیو)"),
        ),
        migrations.AddField(
            model_name="stay",
            name="deleted_at",
            field=models.DateTimeField(blank=True, null=True, verbose_name="زمان حذف"),
        ),
        # HallBooking: sports hall, commitment, discount, financials, expanded status, soft-delete
        migrations.AlterField(
            model_name="hallbooking",
            name="hall",
            field=models.CharField(
                choices=[
                    ("سالن اجتماعات", "سالن اجتماعات"),
                    ("سالن کنفرانس", "سالن کنفرانس"),
                    ("سالن ورزشی", "سالن ورزشی"),
                ],
                max_length=80,
                verbose_name="سالن",
            ),
        ),
        migrations.AlterField(
            model_name="hallbooking",
            name="phone",
            field=models.CharField(max_length=20, verbose_name="شماره تماس والدین / مسئول"),
        ),
        migrations.AlterField(
            model_name="hallbooking",
            name="status",
            field=models.CharField(
                choices=[
                    ("pending", "در انتظار بررسی"),
                    ("awaiting_contract", "در انتظار امضای قرارداد"),
                    ("awaiting_payment", "در انتظار پرداخت"),
                    ("approved", "تأیید و قطعی شده"),
                    ("rejected", "رد شده"),
                ],
                default="pending",
                max_length=24,
                verbose_name="وضعیت",
            ),
        ),
        migrations.AddField(
            model_name="hallbooking",
            name="commitment_accepted",
            field=models.BooleanField(default=False, verbose_name="پذیرش تعهدنامه قرارداد"),
        ),
        migrations.AddField(
            model_name="hallbooking",
            name="discount_requested",
            field=models.BooleanField(default=False, verbose_name="درخواست تخفیف"),
        ),
        migrations.AddField(
            model_name="hallbooking",
            name="discount_reason",
            field=models.TextField(blank=True, default="", verbose_name="دلیل درخواست تخفیف"),
        ),
        migrations.AddField(
            model_name="hallbooking",
            name="base_amount",
            field=models.PositiveBigIntegerField(default=0, verbose_name="مبلغ پایه (تومان)"),
        ),
        migrations.AddField(
            model_name="hallbooking",
            name="discount_amount",
            field=models.PositiveBigIntegerField(default=0, verbose_name="مبلغ تخفیف (تومان)"),
        ),
        migrations.AddField(
            model_name="hallbooking",
            name="final_amount",
            field=models.PositiveBigIntegerField(default=0, verbose_name="مبلغ نهایی قابل پرداخت (تومان)"),
        ),
        migrations.AddField(
            model_name="hallbooking",
            name="payment_method",
            field=models.CharField(
                choices=[
                    ("online", "پرداخت آنلاین"),
                    ("installment", "پرداخت قسطی"),
                    ("cash", "نقدی / کارتخوان حضوری"),
                ],
                default="online",
                max_length=20,
                verbose_name="روش پرداخت",
            ),
        ),
        migrations.AddField(
            model_name="hallbooking",
            name="payment_status",
            field=models.CharField(
                choices=[
                    ("unpaid", "پرداخت نشده"),
                    ("partial", "پرداخت ناقص / اقساط"),
                    ("paid", "تسویه کامل"),
                ],
                default="unpaid",
                max_length=20,
                verbose_name="وضعیت پرداخت",
            ),
        ),
        migrations.AddField(
            model_name="hallbooking",
            name="is_deleted",
            field=models.BooleanField(default=False, verbose_name="حذف‌شده (آرشیو)"),
        ),
        migrations.AddField(
            model_name="hallbooking",
            name="deleted_at",
            field=models.DateTimeField(blank=True, null=True, verbose_name="زمان حذف"),
        ),
        # New models
        migrations.CreateModel(
            name="ContractTemplate",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("title", models.CharField(max_length=160, verbose_name="عنوان قالب قرارداد")),
                ("target_type", models.CharField(choices=[("hall", "رزرو سالن (اجتماعات / کنفرانس / ورزشی)"), ("stay", "رزرو خوابگاه و اقامتگاه"), ("course", "ثبت‌نام دوره"), ("general", "عمومی")], default="hall", max_length=20, verbose_name="بخش مرتبط")),
                ("body", models.TextField(blank=True, default="", verbose_name="متن قالب قرارداد (قابل ویرایش توسط مدیر)")),
                ("is_active", models.BooleanField(default=True, verbose_name="فعال")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="زمان ایجاد")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="آخرین ویرایش")),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="created_contract_templates", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-updated_at", "-id"]},
        ),
        migrations.CreateModel(
            name="ContractInstance",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("token", models.UUIDField(default=uuid.uuid4, editable=False, unique=True, verbose_name="توکن اختصاصی قرارداد")),
                ("target_type", models.CharField(choices=[("hall", "رزرو سالن"), ("stay", "رزرو خوابگاه"), ("course", "ثبت‌نام دوره")], default="hall", max_length=20, verbose_name="نوع خدمت")),
                ("applicant_name", models.CharField(max_length=120, verbose_name="نام متقاضی")),
                ("applicant_national_code", models.CharField(blank=True, default="", max_length=10, verbose_name="کد ملی متقاضی")),
                ("applicant_phone", models.CharField(blank=True, default="", max_length=20, verbose_name="شماره تماس متقاضی")),
                ("rendered_body", models.TextField(verbose_name="متن نهایی قرارداد")),
                ("base_amount", models.PositiveBigIntegerField(default=0, verbose_name="مبلغ پایه (تومان)")),
                ("discount_amount", models.PositiveBigIntegerField(default=0, verbose_name="تخفیف (تومان)")),
                ("final_amount", models.PositiveBigIntegerField(default=0, verbose_name="مبلغ نهایی (تومان)")),
                ("status", models.CharField(choices=[("sent", "ارسال شده (در انتظار امضای متقاضی)"), ("signed", "امضا شده (در انتظار پرداخت)"), ("paid", "امضا و پرداخت شده (قطعی)"), ("cancelled", "لغو شده")], default="sent", max_length=20, verbose_name="وضعیت قرارداد")),
                ("signed_by_user", models.BooleanField(default=False, verbose_name="امضا شده توسط متقاضی")),
                ("signer_name", models.CharField(blank=True, default="", max_length=120, verbose_name="نام امضاکننده")),
                ("signed_at", models.DateTimeField(blank=True, null=True, verbose_name="زمان امضا")),
                ("signed_ip", models.CharField(blank=True, default="", max_length=64, verbose_name="آی‌پی امضا")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="زمان صدور")),
                ("approved_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="approved_contracts", to=settings.AUTH_USER_MODEL)),
                ("enrollment", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="contracts", to="core.enrollment")),
                ("hall_booking", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="contracts", to="core.hallbooking")),
                ("stay", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="contracts", to="core.stay")),
                ("template", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="instances", to="core.contracttemplate")),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="DiscountRequest",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("target_type", models.CharField(choices=[("hall", "رزرو سالن"), ("stay", "رزرو خوابگاه"), ("course", "ثبت‌نام دوره")], default="hall", max_length=20, verbose_name="بخش")),
                ("applicant_name", models.CharField(max_length=120, verbose_name="نام متقاضی")),
                ("applicant_phone", models.CharField(blank=True, default="", max_length=20, verbose_name="شماره تماس")),
                ("base_amount", models.PositiveBigIntegerField(default=0, verbose_name="مبلغ پایه (تومان)")),
                ("requested_percent", models.PositiveSmallIntegerField(default=0, verbose_name="درصد تخفیف درخواستی")),
                ("requested_amount", models.PositiveBigIntegerField(default=0, verbose_name="مبلغ تخفیف درخواستی (تومان)")),
                ("reason", models.TextField(blank=True, default="", verbose_name="دلیل درخواست تخفیف")),
                ("status", models.CharField(choices=[("pending_review", "ثبت شده (در انتظار بررسی اولیه)"), ("referred_to_higher", "ارجاع شده به مسئول بالاتر"), ("approved", "تأیید شده توسط مسئول بالاتر"), ("rejected", "رد شده")], default="pending_review", max_length=24, verbose_name="وضعیت")),
                ("referred_at", models.DateTimeField(blank=True, null=True, verbose_name="زمان ارجاع")),
                ("referral_note", models.TextField(blank=True, default="", verbose_name="یادداشت ارجاع به مسئول بالاتر")),
                ("approved_percent", models.PositiveSmallIntegerField(default=0, verbose_name="درصد تخفیف مصوب")),
                ("approved_amount", models.PositiveBigIntegerField(default=0, verbose_name="مبلغ تخفیف مصوب (تومان)")),
                ("reviewed_at", models.DateTimeField(blank=True, null=True, verbose_name="زمان تصمیم‌گیری نهایی")),
                ("review_note", models.TextField(blank=True, default="", verbose_name="توضیحات مسئول بالاتر")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="زمان ثبت")),
                ("enrollment", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="discount_requests", to="core.enrollment")),
                ("hall_booking", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="discount_requests", to="core.hallbooking")),
                ("referred_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="referred_discounts", to=settings.AUTH_USER_MODEL)),
                ("reviewed_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="reviewed_discounts", to=settings.AUTH_USER_MODEL)),
                ("stay", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="discount_requests", to="core.stay")),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="PaymentTransaction",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("tracking_code", models.CharField(blank=True, max_length=40, unique=True, verbose_name="کد پیگیری داخلی")),
                ("target_type", models.CharField(choices=[("hall", "رزرو سالن"), ("stay", "رزرو خوابگاه"), ("course", "شهریه دوره"), ("other", "سایر درآمدها")], default="hall", max_length=20, verbose_name="منبع درآمد")),
                ("title", models.CharField(blank=True, default="", max_length=200, verbose_name="عنوان شرح درآمد")),
                ("payer_name", models.CharField(max_length=120, verbose_name="نام پرداخت‌کننده")),
                ("payer_phone", models.CharField(blank=True, default="", max_length=20, verbose_name="شماره تماس")),
                ("base_amount", models.PositiveBigIntegerField(default=0, verbose_name="مبلغ پایه (تومان)")),
                ("discount_amount", models.PositiveBigIntegerField(default=0, verbose_name="مبلغ تخفیف (تومان)")),
                ("final_amount", models.PositiveBigIntegerField(default=0, verbose_name="مبلغ نهایی (تومان)")),
                ("paid_amount", models.PositiveBigIntegerField(default=0, verbose_name="مبلغ پرداخت‌شده تاکنون (تومان)")),
                ("payment_method", models.CharField(choices=[("online", "درگاه پرداخت آنلاین"), ("installment", "پرداخت قسطی"), ("cash", "نقدی / کارتخوان حضوری"), ("card_to_card", "کارت به کارت / واریز بانکی")], default="online", max_length=20, verbose_name="روش پرداخت")),
                ("gateway_provider", models.CharField(blank=True, default="sandbox", max_length=32, verbose_name="درگاه پرداخت")),
                ("authority", models.CharField(blank=True, default="", max_length=120, verbose_name="شناسه درگاه (Authority)")),
                ("ref_id", models.CharField(blank=True, default="", max_length=120, verbose_name="شماره مرجع بانکی (RefID)")),
                ("status", models.CharField(choices=[("pending", "در انتظار پرداخت"), ("partial", "پرداخت قسطی / ناقص"), ("paid", "پرداخت شده (تسویه)"), ("failed", "ناموفق"), ("cancelled", "لغو شده")], default="pending", max_length=20, verbose_name="وضعیت پرداخت")),
                ("paid_at", models.DateTimeField(blank=True, null=True, verbose_name="زمان تسویه")),
                ("note", models.TextField(blank=True, default="", verbose_name="یادداشت مالی")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="زمان ایجاد")),
                ("contract", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="payments", to="core.contractinstance")),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="created_payments", to=settings.AUTH_USER_MODEL)),
                ("enrollment", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="payments", to="core.enrollment")),
                ("hall_booking", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="payments", to="core.hallbooking")),
                ("stay", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="payments", to="core.stay")),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="Installment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("installment_number", models.PositiveSmallIntegerField(default=1, verbose_name="شماره قسط")),
                ("amount", models.PositiveBigIntegerField(verbose_name="مبلغ قسط (تومان)")),
                ("due_date", models.DateField(verbose_name="تاریخ سررسید قسط")),
                ("paid_date", models.DateField(blank=True, null=True, verbose_name="تاریخ پرداخت واقعی")),
                ("status", models.CharField(choices=[("pending", "در انتظار سررسید"), ("paid", "پرداخت شده"), ("overdue", "معوق (سررسید گذشته)"), ("cancelled", "لغو شده")], default="pending", max_length=20, verbose_name="وضعیت قسط")),
                ("tracking_code", models.CharField(blank=True, default="", max_length=80, verbose_name="کد پیگیری / شماره رسید")),
                ("note", models.TextField(blank=True, default="", verbose_name="توضیحات قسط")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="زمان ثبت")),
                ("transaction", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="installments", to="core.paymenttransaction")),
            ],
            options={"ordering": ["due_date", "installment_number", "id"]},
        ),
        migrations.CreateModel(
            name="SMSLog",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("recipient_phone", models.CharField(max_length=20, verbose_name="شماره گیرنده")),
                ("recipient_name", models.CharField(blank=True, default="", max_length=120, verbose_name="نام گیرنده")),
                ("message", models.TextField(verbose_name="متن پیامک")),
                ("category", models.CharField(choices=[("booking", "رزرواسیون سالن و خوابگاه"), ("contract", "ارسال لینک قرارداد"), ("payment", "پرداخت و رسید"), ("installment", "یادآوری سررسید قسط"), ("discount", "نتیجه تخفیف"), ("course", "ثبت‌نام و اطلاع‌رسانی دوره"), ("manual", "ارسال دستی از پنل"), ("system", "سیستمی")], default="manual", max_length=20, verbose_name="دسته")),
                ("provider", models.CharField(default="sandbox", max_length=32, verbose_name="سرویس‌دهنده")),
                ("status", models.CharField(choices=[("sent", "ارسال موفق"), ("sandbox_logged", "ثبت‌شده (حالت آزمایشی)"), ("failed", "ناموفق")], default="sandbox_logged", max_length=24, verbose_name="وضعیت ارسال")),
                ("provider_message_id", models.CharField(blank=True, default="", max_length=100, verbose_name="شناسه پیامک در پنل")),
                ("error_message", models.TextField(blank=True, default="", verbose_name="پیام خطا")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="زمان ارسال")),
                ("sent_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="sent_sms_logs", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="SMSTemplate",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.CharField(max_length=40, unique=True, verbose_name="کد رویداد")),
                ("title", models.CharField(max_length=120, verbose_name="عنوان قالب")),
                ("body", models.TextField(verbose_name="متن قالب پیامک")),
                ("is_active", models.BooleanField(default=True, verbose_name="فعال")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="آخرین ویرایش")),
            ],
            options={"ordering": ["code"]},
        ),
        migrations.CreateModel(
            name="ActivityLog",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("action", models.CharField(max_length=60, verbose_name="عملیات")),
                ("entity_type", models.CharField(max_length=40, verbose_name="بخش")),
                ("entity_id", models.PositiveIntegerField(blank=True, null=True, verbose_name="شناسه رکورد")),
                ("title", models.CharField(max_length=255, verbose_name="شرح کوتاه")),
                ("details", models.TextField(blank=True, default="", verbose_name="جزئیات")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="زمان ثبت")),
                ("actor", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="activity_logs", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-created_at"]},
        ),
    ]
