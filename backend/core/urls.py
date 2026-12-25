from django.urls import path

from . import views, views_extended

# مسیرهای API؛ همگی زیر پیشوند /api/ هستند (در nivad/urls.py include شده‌اند).
urlpatterns = [
    # auth (used by the public site, student dashboard, and admin dashboard)
    path("auth/me/", views.me),
    path("auth/login/", views.login_view),
    path("auth/logout/", views.logout_view),
    path("auth/register/", views.register_view),

    # بازیابی امن رمز عبور با پیامک (OTP)
    path("auth/password-reset/request/", views_extended.password_reset_request),
    path("auth/password-reset/confirm/", views_extended.password_reset_confirm),

    # public
    path("public/courses/", views.public_courses),
    path("public/instructors/", views.public_instructors),
    path("public/accommodations/", views.public_accommodations),
    path("public/availability/", views.public_availability),
    path("public/stays/", views.public_stay_booking),
    path("public/courses/<int:course_id>/enroll/", views.public_enroll),
    path("public/enrollments/", views.public_enroll),
    path("public/bookings/", views.public_hall_booking),

    # online contracts (applicant views & signs contract -> redirects to payment gateway)
    path("public/contracts/<str:token>/", views.public_contract_detail),
    path("public/contracts/<str:token>/sign/", views.public_contract_sign),

    # payment gateway endpoints (sandbox + Zarinpal / Zibal / IDPay ready)
    path("payments/initiate/", views.payment_initiate),
    path("payments/callback/", views.payment_callback),
    path("payments/sandbox/<str:authority>/", views.payment_sandbox_complete),
    path("payments/status/<str:authority>/", views.payment_status),

    # student dashboard (used by dashboard-login.html)
    path("student/dashboard/", views.student_dashboard),
    path("student/enroll/", views.student_enroll),

    # dashboard (two roles: kanon_manager & expert)
    path("dashboard/roles/", views.dashboard_roles),
    path("dashboard/users/", views.users_list),
    path("dashboard/users/<int:pk>/", views.users_detail),
    path("dashboard/courses/<int:pk>/enrollments/", views.course_enrollments),
    path("dashboard/instructor/courses/", views.instructor_courses_view),
    path("dashboard/attendance/", views.attendance_view),

    # قرارداد مربیان (فقط مدیر کانون) و خلاصه مالی محدود کارشناس
    path("dashboard/instructors/<int:pk>/contract/", views_extended.instructor_contract_view),
    path("dashboard/instructors/<int:pk>/performance/", views_extended.instructor_performance_view),
    path("dashboard/financial-summary/", views_extended.financial_summary_for_expert),

    # contracts & approval flow in dashboard
    path("dashboard/bookings/<int:pk>/approve-contract/", views.approve_booking_and_send_contract),
    path("dashboard/stays/<int:pk>/approve-contract/", views.approve_stay_and_send_contract),
    path("dashboard/contracts/", views.dashboard_contracts_list),

    # discount requests & escalation to higher authorities
    path("dashboard/discounts/", views.discounts_list),
    path("dashboard/discounts/<int:pk>/refer/", views.discount_refer),
    path("dashboard/discounts/<int:pk>/decide/", views.discount_decide),

    # payments, local POS & installments
    path("dashboard/payments/", views.payments_list),
    path("dashboard/payments/<int:pk>/", views.payments_detail),
    path("dashboard/payments/<int:pk>/installments/", views.payment_installments_create),
    path("dashboard/installments/", views.installments_list),
    path("dashboard/installments/<int:pk>/pay/", views.installment_mark_paid),
    path("dashboard/installments/<int:pk>/remind/", views.installment_send_reminder),

    # SMS panel
    path("dashboard/sms/", views.sms_logs_view),
    path("dashboard/sms/send/", views.sms_send_view),
    path("dashboard/sms-templates/", views.sms_templates_view),
    path("dashboard/sms-templates/<int:pk>/", views.sms_template_detail),

    # reports & financial reports (Jalali annual/monthly/range + deleted records archive)
    path("dashboard/reports/", views.reports),
    path("dashboard/financial-reports/", views.financial_reports),

    # generic CRUD resources (MUST stay last so specific dashboard/... paths match first)
    path("dashboard/<str:name>/", views.resource_list),
    path("dashboard/<str:name>/<int:pk>/", views.resource_detail),
]
