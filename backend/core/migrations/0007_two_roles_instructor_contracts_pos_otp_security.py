# Migration 0007: دو نقش مدیریتی، نوع استخدام و قرارداد مربی، پوز محلی، مجوز مسئول بالاتر و امنیت OTP/Brute-Force
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("core", "0006_contracts_payments_sms_rbac_jalali_reports"),
    ]

    operations = [
        migrations.AddField(
            model_name="instructor",
            name="employment_type",
            field=models.CharField(
                choices=[("official_moe", "مربی رسمی آموزش و پرورش"), ("contractual", "مربی قراردادی")],
                default="contractual",
                max_length=24,
                verbose_name="نوع همکاری / استخدام",
            ),
        ),
        migrations.AddField(
            model_name="instructor",
            name="contract_stored_name",
            field=models.CharField(blank=True, default="", max_length=200, verbose_name="نام فایل قرارداد (مسیر خصوصی)"),
        ),
        migrations.AddField(
            model_name="instructor",
            name="contract_original_name",
            field=models.CharField(blank=True, default="", max_length=200, verbose_name="نام اصلی فایل قرارداد"),
        ),
        migrations.AddField(
            model_name="instructor",
            name="contract_uploaded_at",
            field=models.DateTimeField(blank=True, null=True, verbose_name="زمان بارگذاری قرارداد"),
        ),
        migrations.AddField(
            model_name="discountrequest",
            name="higher_authority_ref",
            field=models.CharField(blank=True, default="", max_length=120, verbose_name="شماره نامه / مجوز مسئول بالاتر"),
        ),
        migrations.AddField(
            model_name="paymenttransaction",
            name="pos_terminal_id",
            field=models.CharField(blank=True, default="", max_length=60, verbose_name="شماره پایانه / ترمینال پوز"),
        ),
        migrations.AddField(
            model_name="paymenttransaction",
            name="pos_trace_no",
            field=models.CharField(blank=True, default="", max_length=60, verbose_name="شماره پیگیری دستگاه پوز"),
        ),
        migrations.AlterField(
            model_name="paymenttransaction",
            name="payment_method",
            field=models.CharField(
                choices=[
                    ("online", "درگاه پرداخت آنلاین"),
                    ("pos", "دستگاه پوز محلی (POS)"),
                    ("installment", "پرداخت قسطی"),
                    ("cash", "نقدی"),
                    ("card_to_card", "کارت به کارت / واریز بانکی"),
                ],
                default="online",
                max_length=20,
                verbose_name="روش پرداخت",
            ),
        ),
        migrations.CreateModel(
            name="PasswordResetOTP",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("phone", models.CharField(max_length=20, verbose_name="شماره موبایل")),
                ("salt", models.CharField(max_length=64, verbose_name="نمک رمزنگاری")),
                ("code_hash", models.CharField(max_length=128, verbose_name="هش کد یک‌بارمصرف")),
                ("attempts", models.PositiveSmallIntegerField(default=0, verbose_name="تعداد تلاش ناموفق")),
                ("is_used", models.BooleanField(default=False, verbose_name="استفاده‌شده")),
                ("ip_address", models.CharField(blank=True, default="", max_length=45, verbose_name="آدرس IP")),
                ("expires_at", models.DateTimeField(verbose_name="زمان انقضا")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="زمان ایجاد")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="password_reset_otps", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="LoginAttempt",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("username", models.CharField(db_index=True, max_length=150, verbose_name="نام کاربری")),
                ("ip_address", models.CharField(db_index=True, max_length=45, verbose_name="آدرس IP")),
                ("succeeded", models.BooleanField(default=False, verbose_name="موفق")),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True, verbose_name="زمان")),
            ],
            options={"ordering": ["-created_at"]},
        ),
    ]
