"""تست‌های امنیتی و عملکردی واقعی پروژه Nivad Kanon (Django TestCase).

اجرا در محیط دارای Django:
    python manage.py test core
"""
import json
import os
from datetime import date, time
from unittest.mock import patch

from django.contrib.admin.sites import AdminSite
from django.contrib.auth import get_user_model
from django.test import Client, RequestFactory, TestCase, override_settings

from .admin import ProfileAdmin
from .models import (
    ContractInstance,
    Course,
    DiscountRequest,
    HallBooking,
    PaymentTransaction,
    Profile,
)

User = get_user_model()


def _make_user(username, password, access_level, is_staff=False, is_superuser=False):
    user = User.objects.create_user(
        username=username,
        password=password,
        is_staff=is_staff,
        is_superuser=is_superuser,
    )
    Profile.objects.update_or_create(
        user=user,
        defaults={
            "full_name": f"کاربر {username}",
            "phone": "09181112233",
            "access_level": access_level,
        },
    )
    return user


class NivadSecurityTestSuite(TestCase):
    """پوشش کامل ۱۳ سناریوی امنیتی و کنترلی سامانه."""

    def setUp(self):
        self.pw = "StrongPass#1405!"
        self.manager = _make_user("mgr1", self.pw, "kanon_manager", is_staff=True)
        self.district1 = _make_user("dist1", self.pw, "district1_admin_expert", is_staff=True)
        self.expert = _make_user("exp1", self.pw, "expert", is_staff=True)
        self.student = _make_user("stu1", self.pw, "student", is_staff=False)
        self.superuser = _make_user("rootadmin", self.pw, "kanon_manager", is_staff=True, is_superuser=True)

        self.booking = HallBooking.objects.create(
            hall="سالن آمفی‌تئاتر",
            event_title="همایش دانش‌آموزی",
            full_name="علی رضایی",
            phone="09181234567",
            booking_date=date(2026, 6, 15),
            start_time=time(9, 0),
            end_time=time(12, 0),
            attendees=100,
            commitment_accepted=True,
            base_amount=1_000_000,
            discount_amount=0,
            final_amount=1_000_000,
            status="awaiting_payment",
        )
        self.contract = ContractInstance.objects.create(
            target_type="hall",
            hall_booking=self.booking,
            applicant_name="علی رضایی",
            applicant_phone="09181234567",
            rendered_body="متن قرارداد نمونه",
            base_amount=1_000_000,
            discount_amount=0,
            final_amount=1_000_000,
            signed_by_user=True,
            signer_name="علی رضایی",
            status="signed",
        )
        self.tx = PaymentTransaction.objects.create(
            target_type="hall",
            title="پرداخت رزرو سالن آمفی‌تئاتر",
            hall_booking=self.booking,
            contract=self.contract,
            payer_name="علی رضایی",
            payer_phone="09181234567",
            base_amount=1_000_000,
            discount_amount=0,
            final_amount=1_000_000,
            paid_amount=0,
            payment_method="online",
            gateway_provider="sandbox",
            authority="SBX-TESTAUTHORITY1234",
            status="pending",
        )
        self.discount = DiscountRequest.objects.create(
            target_type="hall",
            hall_booking=self.booking,
            applicant_name="علی رضایی",
            applicant_phone="09181234567",
            base_amount=1_000_000,
            requested_percent=35,
            requested_amount=350_000,
            reason="درخواست تخفیف مدرسه دولتی",
            status="pending_review",
        )

    def _post_json(self, client, url, payload):
        return client.post(
            url,
            data=json.dumps(payload),
            content_type="application/json",
        )

    # ── تست ۱: کاربر بدون احراز هویت نمی‌تواند با transaction_id پرداخت را شروع کند ──
    @override_settings(DEBUG=True)
    @patch.dict(os.environ, {"PAYMENT_GATEWAY_PROVIDER": "sandbox", "PAYMENT_SANDBOX": "1"})
    def test_01_unauthenticated_cannot_initiate_by_transaction_id(self):
        c = Client()
        resp = self._post_json(c, "/api/payments/initiate/", {"transaction_id": self.tx.id})
        self.assertEqual(resp.status_code, 401)

    # ── تست ۲: کاربر فاقد مجوز پرداخت نمی‌تواند تراکنش مدیریتی را شروع کند ──
    @override_settings(DEBUG=True)
    @patch.dict(os.environ, {"PAYMENT_GATEWAY_PROVIDER": "sandbox", "PAYMENT_SANDBOX": "1"})
    def test_02_unauthorized_roles_cannot_initiate_by_transaction_id(self):
        for user in (self.student, self.expert, self.district1):
            c = Client()
            c.force_login(user)
            resp = self._post_json(c, "/api/payments/initiate/", {"transaction_id": self.tx.id})
            self.assertEqual(resp.status_code, 403, f"Expected 403 for {user.username}")

        # مدیر کانون دارای مجوز پرداخت مجاز است
        c_mgr = Client()
        c_mgr.force_login(self.manager)
        resp_ok = self._post_json(c_mgr, "/api/payments/initiate/", {"transaction_id": self.tx.id})
        self.assertEqual(resp_ok.status_code, 200)

    # ── تست ۳: پرداخت عمومی با contract_token معتبر همچنان کار می‌کند ──
    @override_settings(DEBUG=True)
    @patch.dict(os.environ, {"PAYMENT_GATEWAY_PROVIDER": "sandbox", "PAYMENT_SANDBOX": "1"})
    def test_03_public_initiate_with_valid_contract_token_works(self):
        c = Client()
        resp = self._post_json(c, "/api/payments/initiate/", {"contract_token": str(self.contract.token)})
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertTrue(body.get("ok"))
        self.assertIn("payment_url", body)
        self.assertIn("authority", body)

    # ── تست ۴: شناسه تراکنش نامعتبر باعث خطای 500 نمی‌شود ──
    @override_settings(DEBUG=True)
    @patch.dict(os.environ, {"PAYMENT_GATEWAY_PROVIDER": "sandbox", "PAYMENT_SANDBOX": "1"})
    def test_04_invalid_transaction_id_never_returns_500(self):
        c = Client()
        c.force_login(self.manager)
        for bad_id, expected_status in [("not-a-number", 400), (-5, 400), (0, 400), (999999, 404)]:
            resp = self._post_json(c, "/api/payments/initiate/", {"transaction_id": bad_id})
            self.assertEqual(resp.status_code, expected_status)

    # ── تست ۵: Sandbox در محیط عملیاتی قابل اجرا نیست ──
    @override_settings(DEBUG=False)
    @patch.dict(os.environ, {"PAYMENT_GATEWAY_PROVIDER": "sandbox", "PAYMENT_SANDBOX": "1"})
    def test_05a_sandbox_blocked_when_debug_false(self):
        c = Client()
        resp = self._post_json(c, f"/api/payments/sandbox/{self.tx.authority}/", {"action": "success"})
        self.assertEqual(resp.status_code, 403)
        self.tx.refresh_from_db()
        self.assertEqual(self.tx.status, "pending")

    @override_settings(DEBUG=True)
    @patch.dict(os.environ, {"PAYMENT_GATEWAY_PROVIDER": "sandbox", "PAYMENT_SANDBOX": "0"})
    def test_05b_sandbox_blocked_when_env_flag_disabled(self):
        c = Client()
        resp = self._post_json(c, f"/api/payments/sandbox/{self.tx.authority}/", {"action": "success"})
        self.assertEqual(resp.status_code, 403)
        self.tx.refresh_from_db()
        self.assertEqual(self.tx.status, "pending")

    # ── تست ۶: تکمیل دوباره پرداخت موفق امکان‌پذیر نیست ──
    @override_settings(DEBUG=True)
    @patch.dict(os.environ, {"PAYMENT_GATEWAY_PROVIDER": "sandbox", "PAYMENT_SANDBOX": "1"})
    def test_06_duplicate_sandbox_completion_prevented(self):
        c = Client()
        r1 = self._post_json(c, f"/api/payments/sandbox/{self.tx.authority}/", {"action": "success"})
        self.assertEqual(r1.status_code, 200)
        r2 = self._post_json(c, f"/api/payments/sandbox/{self.tx.authority}/", {"action": "success"})
        self.assertEqual(r2.status_code, 409)

    # ── تست ۷: tracking_code به‌تنهایی برای دریافت وضعیت تراکنش کافی نیست ──
    def test_07_tracking_code_cannot_query_payment_status(self):
        c = Client()
        r_bad = c.get(f"/api/payments/status/{self.tx.tracking_code}/")
        self.assertEqual(r_bad.status_code, 404)
        r_ok = c.get(f"/api/payments/status/{self.tx.authority}/")
        self.assertEqual(r_ok.status_code, 200)

    # ── تست ۸: اطلاعات حساس در پاسخ عمومی API وضعیت پرداخت نمایش داده نمی‌شوند ──
    def test_08_payment_status_hides_sensitive_fields(self):
        c = Client()
        resp = c.get(f"/api/payments/status/{self.tx.authority}/")
        self.assertEqual(resp.status_code, 200)
        tx_data = resp.json().get("transaction", {})
        forbidden = {"id", "payer_name", "payer_phone", "tracking_code", "authority", "ref_id", "gateway_provider"}
        self.assertTrue(forbidden.isdisjoint(set(tx_data.keys())), f"Leaked keys: {forbidden & set(tx_data.keys())}")
        self.assertIn("status", tx_data)
        self.assertIn("final_amount", tx_data)

    # ── تست ۹ و ۱۰: مدیر کانون نمی‌تواند تخفیف >۲۰٪ را تأیید کند (حتی با شماره مجوز جعلی) ──
    def test_09_and_10_manager_cannot_approve_over_20_percent_even_with_fake_ref(self):
        c = Client()
        c.force_login(self.manager)
        # بدون شماره نامه
        r1 = self._post_json(c, f"/api/dashboard/discounts/{self.discount.id}/decide/", {
            "decision": "approve",
            "base_amount": 1_000_000,
            "approved_percent": 30,
        })
        self.assertEqual(r1.status_code, 403)
        # با شماره نامه جعلی — نباید سقف ۲۰٪ را دور بزند
        r2 = self._post_json(c, f"/api/dashboard/discounts/{self.discount.id}/decide/", {
            "decision": "approve",
            "base_amount": 1_000_000,
            "approved_percent": 30,
            "higher_authority_ref": "نامه جعلی ۱۲۳۴۵",
        })
        self.assertEqual(r2.status_code, 403)
        self.discount.refresh_from_db()
        self.assertEqual(self.discount.status, "pending_review")

    # ── تست ۱۱: کارشناس اداری ناحیه ۱ می‌تواند تخفیف >۲۰٪ را تأیید کند و روی رزرو اعمال می‌شود ──
    def test_11_district1_admin_expert_can_approve_over_20_percent(self):
        c = Client()
        c.force_login(self.district1)
        resp = self._post_json(c, f"/api/dashboard/discounts/{self.discount.id}/decide/", {
            "decision": "approve",
            "base_amount": 1_000_000,
            "approved_percent": 35,
            "review_note": "تأیید کارشناس اداری ناحیه ۱",
        })
        self.assertEqual(resp.status_code, 200)
        self.discount.refresh_from_db()
        self.booking.refresh_from_db()
        self.assertEqual(self.discount.status, "approved")
        self.assertEqual(self.discount.approved_amount, 350_000)
        self.assertEqual(self.discount.reviewed_by_id, self.district1.id)
        self.assertEqual(self.booking.discount_amount, 350_000)
        self.assertEqual(self.booking.final_amount, 650_000)

    # ── تست ۱۲: کاربر فاقد مجوز نمی‌تواند سطح دسترسی خود را تغییر دهد (API و Django Admin) ──
    def test_12_unauthorized_user_cannot_escalate_access_level(self):
        # الف) کارشناس و دانش‌آموز نمی‌توانند سطح دسترسی خود یا دیگران را تغییر دهند
        for u in (self.expert, self.student):
            c = Client()
            c.force_login(u)
            resp = c.patch(
                f"/api/dashboard/users/{u.id}/",
                data=json.dumps({"access_level": "kanon_manager"}),
                content_type="application/json",
            )
            self.assertEqual(resp.status_code, 403)
            u.profile.refresh_from_db()
            self.assertNotEqual(u.profile.access_level, "kanon_manager")

        # ب) مدیر کانون نمی‌تواند نقش مدیر کانون یا مسئول ناحیه تعریف کند (فقط کارشناس کانون مجاز است)
        c_mgr = Client()
        c_mgr.force_login(self.manager)
        r_forbid = self._post_json(c_mgr, "/api/dashboard/users/", {
            "username": "new_mgr_test",
            "password": self.pw,
            "full_name": "تست مدیر",
            "access_level": "kanon_manager",
        })
        self.assertEqual(r_forbid.status_code, 400)
        r_forbid_edit = c_mgr.patch(
            f"/api/dashboard/users/{self.district1.id}/",
            data=json.dumps({"full_name": "تغییر غیرمجاز"}),
            content_type="application/json",
        )
        self.assertEqual(r_forbid_edit.status_code, 403)

        # ب) از طریق ProfileAdmin در Django Admin
        rf = RequestFactory()
        req = rf.post("/admin/core/profile/")
        req.user = self.expert
        ma = ProfileAdmin(Profile, AdminSite())
        self.assertIn("access_level", ma.get_readonly_fields(req, self.expert.profile))
        self.assertFalse(ma.has_delete_permission(req, self.expert.profile))
        prof = self.expert.profile
        prof.access_level = "kanon_manager"
        ma.save_model(req, prof, form=None, change=True)
        prof.refresh_from_db()
        self.assertEqual(prof.access_level, "expert")

    # ── تست ۱۳: عملیات مالی در شرایط خطا وضعیت ناقص ایجاد نمی‌کنند و خطای پیامک پرداخت را خراب نمی‌کند ──
    @override_settings(DEBUG=True)
    @patch.dict(os.environ, {"PAYMENT_GATEWAY_PROVIDER": "sandbox", "PAYMENT_SANDBOX": "1"})
    def test_13_financial_atomicity_and_sms_failure_resilience(self):
        # الف) تناقض درصد و مبلغ تخفیف رد می‌شود و تغییری در دیتابیس ایجاد نمی‌کند
        c_mgr = Client()
        c_mgr.force_login(self.manager)
        r_bad = self._post_json(c_mgr, f"/api/dashboard/discounts/{self.discount.id}/decide/", {
            "decision": "approve",
            "base_amount": 1_000_000,
            "approved_percent": 10,
            "approved_amount": 190_000,
        })
        self.assertEqual(r_bad.status_code, 400)
        self.discount.refresh_from_db()
        self.booking.refresh_from_db()
        self.assertEqual(self.discount.status, "pending_review")
        self.assertEqual(self.booking.discount_amount, 0)

        # ب) خطای سرویس پیامک باعث ناموفق‌شدن پرداخت ثبت‌شده نمی‌شود
        c_pub = Client()
        with patch("core.views_extended.send_event_sms", side_effect=RuntimeError("SMS gateway down")):
            r_pay = self._post_json(c_pub, f"/api/payments/sandbox/{self.tx.authority}/", {"action": "success"})
        self.assertEqual(r_pay.status_code, 200)
        self.tx.refresh_from_db()
        self.booking.refresh_from_db()
        self.assertEqual(self.tx.status, "paid")
        self.assertEqual(self.booking.payment_status, "paid")

    # ── تست ۱۴: ثبت‌نام دوره بدون ورود به حساب کاربری مسدود است (401) ──
    def test_14_course_enrollment_requires_authentication(self):
        course = Course.objects.create(
            title="دوره رباتیک مقدماتی",
            category="educational",
            delivery_mode="in_person",
            capacity=20,
            fee=500_000,
            is_active=True,
        )
        payload = {
            "course": course.id,
            "full_name": "سارا احمدی",
            "national_code": "1234567890",
            "phone": "09181234567",
        }
        # کاربر واردنشده باید 401 بگیرد
        c_anon = Client()
        r_anon = self._post_json(c_anon, f"/api/public/courses/{course.id}/enroll/", payload)
        self.assertEqual(r_anon.status_code, 401)

        # کاربر واردشده می‌تواند در دوره ثبت‌نام کند
        c_stu = Client()
        c_stu.force_login(self.student)
        r_ok = self._post_json(c_stu, f"/api/public/courses/{course.id}/enroll/", payload)
        self.assertIn(r_ok.status_code, (200, 201))
