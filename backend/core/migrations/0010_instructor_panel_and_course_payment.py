from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0009_course_status_two_states"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="instructor",
            name="user",
            field=models.OneToOneField(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="instructor_profile",
                to=settings.AUTH_USER_MODEL,
                verbose_name="حساب کاربری مربی",
            ),
        ),
        migrations.AlterField(
            model_name="profile",
            name="access_level",
            field=models.CharField(
                choices=[
                    ("district1_admin_expert", "مسئول ناحیه ۱ (کارشناس اداری ناحیه ۱)"),
                    ("kanon_manager", "مدیر کانون"),
                    ("expert", "کارشناس کانون"),
                    ("instructor", "مربی کانون"),
                    ("student", "دانش‌آموز / کاربر سایت"),
                ],
                default="student",
                max_length=32,
                verbose_name="سطح دسترسی",
            ),
        ),
        migrations.AlterField(
            model_name="enrollment",
            name="status",
            field=models.CharField(
                choices=[
                    ("pending", "در انتظار بررسی"),
                    ("awaiting_payment", "در انتظار پرداخت"),
                    ("approved", "تأیید و نهایی شده"),
                    ("rejected", "رد شده"),
                ],
                default="approved",
                max_length=24,
                verbose_name="وضعیت",
            ),
        ),
    ]
