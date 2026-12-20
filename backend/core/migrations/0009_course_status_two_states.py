from django.db import migrations, models


def old_statuses_to_active(apps, schema_editor):
    Course = apps.get_model("core", "Course")
    Course.objects.filter(course_status__in=["scheduled", "ongoing", "completed"]).update(course_status="active")


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0008_district1_role_and_rbac_refinement"),
    ]

    operations = [
        migrations.RunPython(old_statuses_to_active, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="course",
            name="course_status",
            field=models.CharField(
                choices=[("active", "فعال"), ("cancelled", "لغو شده")],
                default="active",
                max_length=20,
                verbose_name="وضعیت برگزاری دوره",
            ),
        ),
    ]
