/* Data layer for the dashboard (Remote Django API + Demo fallback). */
"use strict";

class ApiError extends Error {
  constructor(message, status, fields) { super(message); this.status = status; this.fields = fields || {}; }
}

/* ───────────────────────── Remote (Django) ───────────────────────── */
const RemoteAPI = {
  mode: "remote",

  _csrf() {
    const m = (function () { try { return document.cookie || ""; } catch (_) { return ""; } })().match(/(?:^|;\s*)csrftoken=([^;]+)/);
    return m ? decodeURIComponent(m[1]) : "";
  },

  _qs(params) {
    if (!params) return "";
    const sp = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && String(v) !== "") sp.set(k, String(v));
    });
    const s = sp.toString();
    return s ? "?" + s : "";
  },

  async _req(method, path, body) {
    const opts = { method, credentials: "same-origin", headers: { "Accept": "application/json" } };
    if (method !== "GET") {
      opts.headers["Content-Type"] = "application/json";
      opts.headers["X-CSRFToken"] = this._csrf();
      opts.body = JSON.stringify(body || {});
    }
    let res;
    try { res = await fetch("/api" + path, opts); }
    catch (e) { throw new ApiError("ارتباط با سرور برقرار نشد.", 0); }
    let data = null;
    try { data = await res.json(); } catch (e) { /* non-JSON */ }
    if (!res.ok) throw new ApiError((data && data.error) || "خطای سرور (" + res.status + ")", res.status, data && data.fields);
    return data;
  },

  async _upload(path, formData) {
    let res;
    try {
      res = await fetch("/api" + path, {
        method: "POST",
        credentials: "same-origin",
        headers: { "Accept": "application/json", "X-CSRFToken": this._csrf() },
        body: formData,
      });
    } catch (e) {
      throw new ApiError("ارتباط با سرور برقرار نشد.", 0);
    }
    let data = null;
    try { data = await res.json(); } catch (e) {}
    if (!res.ok) throw new ApiError((data && data.error) || "خطای سرور (" + res.status + ")", res.status);
    return data;
  },

  async probe() {
    try {
      const res = await fetch("/api/auth/me/", { credentials: "same-origin" });
      const ct = res.headers.get("content-type") || "";
      return res.ok && ct.includes("json");
    } catch (e) { return false; }
  },

  // احراز هویت و بازیابی امن رمز عبور با پیامک
  me() { return this._req("GET", "/auth/me/"); },
  login(username, password) { return this._req("POST", "/auth/login/", { username, password }); },
  logout() { return this._req("POST", "/auth/logout/"); },
  requestPasswordReset(username, phone) { return this._req("POST", "/auth/password-reset/request/", { username, phone }); },
  confirmPasswordReset(username, otp_code, new_password) { return this._req("POST", "/auth/password-reset/confirm/", { username, otp_code, new_password }); },

  // CRUD عمومی منابع
  _base(res) { return "/dashboard/" + res + "/"; },
  async list(res) { return (await this._req("GET", this._base(res))).items; },
  create(res, data) { return this._req("POST", this._base(res), data); },
  update(res, id, data) { return this._req("PUT", this._base(res) + id + "/", data); },
  remove(res, id, params) { return this._req("DELETE", this._base(res) + id + "/" + this._qs(params)); },

  // قرارداد اختیاری مربیان (فقط مدیر کانون)
  uploadInstructorContract(instructorId, file) {
    const fd = new FormData();
    fd.append("contract_file", file);
    return this._upload(`/dashboard/instructors/${instructorId}/contract/`, fd);
  },
  deleteInstructorContract(instructorId) { return this._req("DELETE", `/dashboard/instructors/${instructorId}/contract/`); },
  instructorContractUrl(instructorId) { return `/api/dashboard/instructors/${instructorId}/contract/`; },
  instructorPerformance(instructorId, params) { return this._req("GET", `/dashboard/instructors/${instructorId}/performance/` + this._qs(params)); },

  // پنل مربی (دوره‌های اختصاصی مربی)
  instructorCourses() { return this._req("GET", "/dashboard/instructor/courses/"); },

  // ثبت‌نام‌های دوره و حضور و غیاب
  async getEnrollments(courseId) { return (await this._req("GET", "/dashboard/courses/" + courseId + "/enrollments/")).student_ids; },
  setEnrollments(courseId, ids) { return this._req("PUT", "/dashboard/courses/" + courseId + "/enrollments/", { student_ids: ids }); },
  async getAttendance(courseId, date) {
    return (await this._req("GET", "/dashboard/attendance/?course=" + encodeURIComponent(courseId) + "&date=" + encodeURIComponent(date))).records;
  },
  saveAttendance(courseId, date, records) { return this._req("POST", "/dashboard/attendance/", { course: courseId, date, records }); },

  // سطوح دسترسی
  roles() { return this._req("GET", "/dashboard/roles/"); },

  // قراردادها و تأیید رزروها
  approveBookingContract(id, data) { return this._req("POST", `/dashboard/bookings/${id}/approve-contract/`, data); },
  approveStayContract(id, data) { return this._req("POST", `/dashboard/stays/${id}/approve-contract/`, data); },
  listContracts() { return this._req("GET", "/dashboard/contracts/"); },

  // تخفیف‌ها (تا ۲۰٪ مدیر کانون، بیش از ۲۰٪ ارجاع به مسئول بالاتر)
  listDiscounts(params) { return this._req("GET", "/dashboard/discounts/" + this._qs(params)); },
  createDiscount(data) { return this._req("POST", "/dashboard/discounts/", data); },
  referDiscount(id, data) { return this._req("POST", `/dashboard/discounts/${id}/refer/`, data); },
  decideDiscount(id, data) { return this._req("POST", `/dashboard/discounts/${id}/decide/`, data); },

  // پرداخت‌ها، دستگاه پوز محلی و اقساط (فقط مدیر کانون)
  listPayments(params) { return this._req("GET", "/dashboard/payments/" + this._qs(params)); },
  createPayment(data) { return this._req("POST", "/dashboard/payments/", data); },
  updatePayment(id, data) { return this._req("PUT", `/dashboard/payments/${id}/`, data); },
  createInstallments(paymentId, data) { return this._req("POST", `/dashboard/payments/${paymentId}/installments/`, data); },
  listInstallments(params) { return this._req("GET", "/dashboard/installments/" + this._qs(params)); },
  markInstallmentPaid(id, data) { return this._req("POST", `/dashboard/installments/${id}/pay/`, data); },
  remindInstallment(id) { return this._req("POST", `/dashboard/installments/${id}/remind/`, {}); },

  // پنل پیامک
  listSms(params) { return this._req("GET", "/dashboard/sms/" + this._qs(params)); },
  sendSms(data) { return this._req("POST", "/dashboard/sms/send/", data); },
  listSmsTemplates() { return this._req("GET", "/dashboard/sms-templates/"); },
  updateSmsTemplate(id, data) { return this._req("PUT", `/dashboard/sms-templates/${id}/`, data); },

  // گزارش‌های عملکردی و مالی
  reports(params) { return this._req("GET", "/dashboard/reports/" + this._qs(params)); },
  financialReports(params) { return this._req("GET", "/dashboard/financial-reports/" + this._qs(params)); },
  financialSummary() { return this._req("GET", "/dashboard/financial-summary/"); },
};

/* ───────────────────────── Demo (localStorage) ───────────────────────── */
const DemoAPI = {
  mode: "demo",
  KEY: "nivad_dashboard_demo_v2",
  db: null,
  _iso(d) { const z = new Date(d.getTime() - d.getTimezoneOffset() * 60000); return z.toISOString().slice(0, 10); },
  _today() { return this._iso(new Date()); },
  _addDays(n) { const d = new Date(); d.setDate(d.getDate() + n); return this._iso(d); },
  _seed() {
    return {
      v: 2,
      seq: { instructors: 10, courses: 10, users: 10, accommodations: 10, stays: 10, bookings: 10, enrollments: 10 },
      instructors: [], courses: [],
      users: [{ id: 1, username: "admin", full_name: "مدیر کانون", phone: "", national_code: "", role: "admin", access_level: "kanon_manager", is_active: true, joined: this._addDays(-120) }],
      enrollments: {}, enrollmentRows: [], attendance: [], accommodations: [], stays: [], bookings: [],
    };
  },
  load() {
    try { const raw = localStorage.getItem(this.KEY); if (raw) { this.db = JSON.parse(raw); return; } } catch (e) {}
    this.db = this._seed();
    this._persist();
  },
  _persist() { try { localStorage.setItem(this.KEY, JSON.stringify(this.db)); } catch (e) {} },
  reset() { try { localStorage.removeItem(this.KEY); } catch (e) {} this.db = this._seed(); this._persist(); },
  async me() { return { authenticated: true, user: this.db.users[0] }; },
  async login() { return { user: this.db.users[0] }; },
  async logout() { return { ok: true }; },
};
