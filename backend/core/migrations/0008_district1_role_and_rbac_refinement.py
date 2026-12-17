from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0007_two_roles_instructor_contracts_pos_otp_security"),
    ]

    operations = [
        migrations.AlterField(
            model_name="profile",
            name="access_level",
            field=models.CharField(
                choices=[
                    ("kanon_manager", "مدیر کانون"),
                    ("district1_admin_expert", "کارشناس اداری ناحیه ۱"),
                    ("expert", "کارشناس کانون"),
                    ("student", "کاربر سایت (عمومی)"),
                ],
                default="student",
                max_length=30,
                verbose_name="سطح دسترسی",
            ),
        ),
    ]
