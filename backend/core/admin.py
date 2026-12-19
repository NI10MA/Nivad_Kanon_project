from django.contrib import admin
from django.utils import timezone

from . import models

admin.site.site_header = "پنل مدیریت کانون فرهنگی و تربیتی مهدیه"
admin.site.site_title = "مدیریت کانون فرهنگی و تربیتی مهدیه"
admin.site.index_title = "مدیریت جامع دوره‌ها، مربیان، خوابگاه، سالن، قراردادها، مالی و پیامک"


@admin.register(models.Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "full_name", "national_code", "phone", "access_level")
    list_filter = ("access_level",)
    search_fields = ("user__username", "full_name", "national_code", "phone")

    def get_readonly_fields(self, request, obj=None):
        ro = list(super().get_readonly_fields(request, obj))
        if not request.user.is_superuser:
            if "access_level" not in ro:
                ro.append("access_level")
            if obj is not None and "user" not in ro:
                ro.append("user")
        return tuple(ro)

    def has_change_permission(self, request, obj=None):
        if obj is not None and obj.user.is_superuser and not request.user.is_superuser:
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        if not request.user.is_superuser:
            return False
        return super().has_delete_permission(request, obj)

    def save_model(self, request, obj, form, change):
        if not request.user.is_superuser:
            if change and obj.pk:
                orig_level = (
                    models.Profile.objects.filter(pk=obj.pk)
                    .values_list("access_level", flat=True)
                    .first()
                )
                obj.access_level = orig_level or "student"
            else:
                obj.access_level = "student"
        super().save_model(request, obj, form, change)


@admin.register(models.Instructor)
class InstructorAdmin(admin.ModelAdmin):
    list_display = ("full_name", "specialty", "phone", "is_active", "is_deleted")
    list_filter = ("is_active", "is_deleted")
    search_fields = ("full_name", "specialty", "phone")
    list_editable = ("is_active",)


@admin.register(models.Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = ("title", "category", "delivery_mode", "instructor", "capacity", "fee", "course_status", "is_active", "is_deleted")
    list_filter = ("category", "delivery_mode", "course_status", "is_active", "is_deleted")
    search_fields = ("title", "level", "instructor__full_name")
    list_editable = ("capacity", "fee", "course_status", "is_active")


@admin.register(models.Enrollment)
class EnrollmentAdmin(admin.ModelAdmin):
    list_display = ("full_name", "national_code", "phone", "course", "grade", "final_amount", "payment_status", "status", "is_deleted", "created_at")
    list_filter = ("status", "payment_status", "payment_method", "course", "is_deleted")
    search_fields = ("full_name", "national_code", "phone", "school_name", "course__title", "student__username")
    list_editable = ("status", "payment_status")

    def save_model(self, request, obj, form, change):
        if not obj.full_name and obj.student_id:
            prof = getattr(obj.student, "profile", None)
            if prof:
                obj.full_name = obj.full_name or prof.full_name
                obj.phone = obj.phone or prof.phone
                obj.national_code = obj.national_code or prof.national_code
        super().save_model(request, obj, form, change)
        if obj.status != "rejected" and not obj.is_deleted and obj.course_id and obj.student_id:
            models.Attendance.objects.get_or_create(
                course_id=obj.course_id,
                student_id=obj.student_id,
                date=timezone.localdate(),
                defaults={"status": "present"},
            )


@admin.register(models.Accommodation)
class AccommodationAdmin(admin.ModelAdmin):
    list_display = ("name", "gender", "capacity", "nightly_fee", "address", "is_active", "is_deleted")
    list_filter = ("gender", "is_active", "is_deleted")
    search_fields = ("name", "address")
    list_editable = ("capacity", "nightly_fee", "is_active")


@admin.register(models.Stay)
class StayAdmin(admin.ModelAdmin):
    list_display = (
        "full_name", "national_code", "phone", "accommodation",
        "room_type", "guests_count", "check_in", "check_out",
        "commitment_accepted", "discount_requested", "final_amount", "payment_status", "status", "is_deleted",
    )
    list_filter = ("status", "payment_status", "accommodation", "room_type", "gender", "discount_requested", "is_deleted")
    search_fields = ("full_name", "national_code", "phone", "organization", "purpose")
    list_editable = ("status",)


@admin.register(models.Attendance)
class AttendanceAdmin(admin.ModelAdmin):
    list_display = ("course", "student", "date", "status")
    list_filter = ("status", "date", "course")
    search_fields = ("student__username", "student__profile__full_name", "course__title")
    list_editable = ("status",)


@admin.register(models.HallBooking)
class HallBookingAdmin(admin.ModelAdmin):
    list_display = (
        "hall", "event_title", "full_name", "organization",
        "booking_date", "start_time", "end_time", "attendees", "phone",
        "commitment_accepted", "discount_requested", "final_amount", "payment_status", "status", "is_deleted",
    )
    list_filter = ("hall", "status", "payment_status", "booking_date", "discount_requested", "is_deleted")
    search_fields = ("event_title", "full_name", "national_code", "organization", "phone")
    list_editable = ("status",)


@admin.register(models.ContractTemplate)
class ContractTemplateAdmin(admin.ModelAdmin):
    list_display = ("title", "target_type", "is_active", "updated_at")
    list_filter = ("target_type", "is_active")
    search_fields = ("title", "body")


@admin.register(models.ContractInstance)
class ContractInstanceAdmin(admin.ModelAdmin):
    list_display = ("applicant_name", "target_type", "final_amount", "status", "signed_by_user", "signed_at", "created_at")
    list_filter = ("target_type", "status", "signed_by_user")
    search_fields = ("applicant_name", "applicant_phone", "applicant_national_code", "token")


@admin.register(models.DiscountRequest)
class DiscountRequestAdmin(admin.ModelAdmin):
    list_display = ("applicant_name", "target_type", "base_amount", "requested_percent", "approved_amount", "status", "created_at")
    list_filter = ("target_type", "status")
    search_fields = ("applicant_name", "applicant_phone", "reason")


@admin.register(models.PaymentTransaction)
class PaymentTransactionAdmin(admin.ModelAdmin):
    list_display = ("tracking_code", "payer_name", "target_type", "final_amount", "paid_amount", "payment_method", "gateway_provider", "status", "created_at")
    list_filter = ("target_type", "payment_method", "gateway_provider", "status")
    search_fields = ("tracking_code", "payer_name", "payer_phone", "authority", "ref_id", "title")


@admin.register(models.Installment)
class InstallmentAdmin(admin.ModelAdmin):
    list_display = ("transaction", "installment_number", "amount", "due_date", "paid_date", "status")
    list_filter = ("status", "due_date")
    search_fields = ("transaction__payer_name", "transaction__tracking_code", "tracking_code")


@admin.register(models.SMSLog)
class SMSLogAdmin(admin.ModelAdmin):
    list_display = ("recipient_phone", "recipient_name", "category", "provider", "status", "created_at")
    list_filter = ("category", "provider", "status")
    search_fields = ("recipient_phone", "recipient_name", "message")


@admin.register(models.SMSTemplate)
class SMSTemplateAdmin(admin.ModelAdmin):
    list_display = ("code", "title", "is_active", "updated_at")
    list_filter = ("is_active",)


@admin.register(models.ActivityLog)
class ActivityLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "actor", "action", "entity_type", "title")
    list_filter = ("entity_type", "action")
    search_fields = ("title", "details")
