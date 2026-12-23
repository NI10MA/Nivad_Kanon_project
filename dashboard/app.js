// منطق اصلی داشبورد مدیریت: دو نقش (مدیر کانون و کارشناس)، تقویم شمسی، قرارداد، سقف تخفیف ۲۰٪،
// پوز محلی و درگاه پرداخت، اقساط، قرارداد مربیان، بازیابی امن پیامکی رمز و گزارش‌های دقیق.
"use strict";

/* ───────────── helpers ───────────── */
const $ = (sel, root = document) => root.querySelector(sel);
const fa = n => new Intl.NumberFormat("fa-IR").format(Number(n || 0));
const toman = n => fa(n) + " تومان";
const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const faDate = iso => {
  if (!iso) return "—";
  if (window.JalaliDate && typeof window.JalaliDate.formatJalali === "function") {
    const out = window.JalaliDate.formatJalali(iso);
    if (out) return out;
  }
  try {
    return new Intl.DateTimeFormat("fa-IR-u-ca-persian", { dateStyle: "medium" }).format(new Date(String(iso).slice(0, 10) + "T00:00:00"));
  } catch (e) {
    return String(iso);
  }
};

const todayISO = () => {
  const d = new Date();
  return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
};

const MAX_MANAGER_DISCOUNT_PERCENT = 20;

const JALALI_MONTHS = [
  { value: 1, label: "فروردین" }, { value: 2, label: "اردیبهشت" }, { value: 3, label: "خرداد" },
  { value: 4, label: "تیر" }, { value: 5, label: "مرداد" }, { value: 6, label: "شهریور" },
  { value: 7, label: "مهر" }, { value: 8, label: "آبان" }, { value: 9, label: "آذر" },
  { value: 10, label: "دی" }, { value: 11, label: "بهمن" }, { value: 12, label: "اسفند" },
];

const LABELS = {
  category: { educational: "آموزشی", sports: "ورزشی" },
  delivery_mode: { in_person: "حضوری", online: "آنلاین" },
  course_status: { active: "فعال / در حال برگزاری", inactive: "غیرفعال", completed: "برگزار شده", cancelled: "لغو شده", deleted: "حذف شده (آرشیو)" },
  employment_type: { official_moe: "مربی رسمی آموزش و پرورش", contractual: "مربی قراردادی" },
  role: { admin: "مدیر", student: "کاربر" },
  access_level: {
    kanon_manager: "مدیر کانون",
    district1_admin_expert: "مسئول ناحیه ۱ (کارشناس اداری ناحیه ۱)",
    student: "دانش‌آموز / کاربر سایت",
    expert: "کارشناس کانون",
  },
  gender: { male: "پسران", female: "دختران", mixed: "مختلط / خانواده", family: "خانواده / مختلط" },
  room_type: { dorm: "اتاق خوابگاهی گروهی", suite: "سوئیت اختصاصی", vip: "اتاق ویژه مهمان" },
  color: { blue: "آبی", purple: "بنفش", orange: "نارنجی", green: "سبز", pink: "صورتی", gold: "طلایی" },
  status: {
    pending: "در انتظار بررسی",
    awaiting_contract: "در انتظار امضای قرارداد",
    awaiting_payment: "در انتظار پرداخت",
    approved: "تأیید شده",
    rejected: "رد شده",
    cancelled: "لغو شده",
  },
  contract_status: {
    sent: "ارسال شده (در انتظار امضا)",
    signed: "امضا شده (در انتظار پرداخت)",
    paid: "امضا و پرداخت شده",
    cancelled: "لغو شده",
  },
  discount_status: {
    pending_review: "در انتظار بررسی",
    referred_to_higher: "ارجاع‌شده به مسئولان بالاتر",
    approved: "تأیید شده",
    rejected: "رد شده",
  },
  payment_status: {
    unpaid: "پرداخت نشده",
    pending: "در انتظار پرداخت",
    partial: "پرداخت جزئی / اقساطی",
    paid: "پرداخت شده",
    failed: "ناموفق",
    refunded: "مسترد شده",
  },
  payment_method: {
    online: "درگاه پرداخت آنلاین (سامانه)",
    pos: "دستگاه پوز محلی (POS)",
    installment: "پرداخت اقساطی",
    cash: "نقدی",
    card_to_card: "کارت به کارت",
  },
  installment_status: {
    pending: "در انتظار سررسید",
    paid: "پرداخت شده",
    overdue: "معوق (سررسید گذشته)",
    cancelled: "لغو شده",
  },
  target_type: {
    hall: "رزرو سالن",
    stay: "رزرو خوابگاه",
    course: "دوره آموزشی/ورزشی",
    general: "عمومی",
    other: "سایر",
  },
  sms_status: {
    sent: "ارسال شده",
    sandbox: "حالت آزمایشی (ثبت‌شده)",
    failed: "ناموفق",
    pending: "در صف ارسال",
  },
};

let api = null;
let currentUser = null;

function hasPerm(perm) {
  if (!currentUser) return false;
  if (perm === "read_only_oversight") return currentUser.access_level === "district1_admin_expert";
  if (currentUser.access_level === "kanon_manager") return true;
  if (Array.isArray(currentUser.permissions)) return currentUser.permissions.includes(perm);
  return false;
}

function attachJalaliIn(root) {
  if (!window.JalaliDate || typeof window.JalaliDate.attach !== "function") return;
  root.querySelectorAll('input[type="date"], input[data-jalali]').forEach(el => window.JalaliDate.attach(el));
}

function downloadCSV(filename, rows) {
  const safe = v => {
    let s = String(v == null ? "" : v);
    if (/^[=+\-@\t\r]/.test(s)) s = "'" + s;
    return '"' + s.replace(/"/g, '""') + '"';
  };
  const blob = new Blob(["\uFEFF" + rows.map(l => l.map(safe).join(",")).join("\r\n")], { type: "text/csv;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

function toast(msg, isError) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.toggle("error", !!isError);
  t.classList.add("show");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.remove("show"), 3400);
}

/* ───────────── dialogs ───────────── */
const dlg = $("#dlg");
dlg.addEventListener("click", e => { if (e.target === dlg) dlg.close(); });

function openDialog({ title, body, foot }) {
  dlg.innerHTML =
    `<div class="dlg__head"><h2>${esc(title)}</h2><button class="icon-btn" type="button" data-close aria-label="بستن">✕</button></div>` +
    `<div class="dlg__body">${body}</div>` + (foot ? `<div class="dlg__foot">${foot}</div>` : "");
  dlg.querySelector("[data-close]").onclick = () => dlg.close();
  if (!dlg.open) dlg.showModal();
  return dlg;
}

function confirmBox(message, okLabel = "حذف") {
  return new Promise(resolve => {
    openDialog({
      title: "تأیید",
      body: `<p>${esc(message)}</p>`,
      foot: `<button class="btn btn--danger" data-ok type="button">${esc(okLabel)}</button><button class="btn" data-no type="button">انصراف</button>`,
    });
    let done = false;
    const finish = v => { if (!done) { done = true; resolve(v); } };
    dlg.querySelector("[data-ok]").onclick = () => { finish(true); dlg.close(); };
    dlg.querySelector("[data-no]").onclick = () => dlg.close();
    dlg.addEventListener("close", () => finish(false), { once: true });
  });
}

function formDialog({ title, fields, values = {}, submitLabel = "ذخیره", onSubmit, onOpen, headerHtml = "" }) {
  const input = f => {
    const v = values[f.name];
    const attrs = `name="${esc(f.name)}"${f.required ? " required" : ""}${f.ltr ? ' dir="ltr"' : ""}`;
    if (f.type === "checkbox") {
      const checked = v === undefined ? (f.defaultChecked !== false) : !!v;
      return `<label class="check ${f.full ? "full" : ""}"><input type="checkbox" ${attrs} ${checked ? "checked" : ""}>${esc(f.label)}</label>`;
    }
    let control;
    if (f.type === "select") {
      const opts = (f.options || []).map(o => `<option value="${esc(o.value)}" ${String(o.value) === String(v == null ? "" : v) ? "selected" : ""}>${esc(o.label)}</option>`).join("");
      control = `<select ${attrs}>${f.required ? "" : `<option value="">${esc(f.emptyLabel || "—")}</option>`}${opts}</select>`;
    } else if (f.type === "textarea") {
      control = `<textarea ${attrs} rows="${f.rows || 4}">${esc(v)}</textarea>`;
    } else {
      const minAttr = f.type === "number" ? ` min="${f.min !== undefined ? f.min : 0}"` : "";
      control = `<input type="${f.type || "text"}" ${attrs} value="${esc(v)}"${minAttr} ${f.type === "password" ? 'autocomplete="new-password"' : ""}>`;
    }
    return `<label class="${f.full ? "full" : ""}">${esc(f.label)}${f.required ? " *" : ""}${control}${f.hint ? `<small class="muted">${esc(f.hint)}</small>` : ""}</label>`;
  };
  openDialog({
    title,
    body: `${headerHtml}<form id="dlgForm" novalidate><div class="form-grid">${fields.map(input).join("")}</div><p class="form-error" role="alert"></p></form>`,
    foot: `<button class="btn btn--primary" type="submit" form="dlgForm">${esc(submitLabel)}</button><button class="btn" type="button" data-cancel>انصراف</button>`,
  });
  const form = $("#dlgForm", dlg), errBox = $(".form-error", form);
  dlg.querySelector("[data-cancel]").onclick = () => dlg.close();
  attachJalaliIn(form);
  if (onOpen) onOpen(form);
  const first = form.querySelector("input:not([type=hidden]),select,textarea");
  if (first) first.focus();
  form.addEventListener("submit", async e => {
    e.preventDefault();
    errBox.textContent = "";
    const data = {};
    fields.forEach(f => {
      const el = form.elements[f.name];
      if (!el) return;
      data[f.name] = f.type === "checkbox" ? el.checked : (el.value.trim ? el.value.trim() : el.value);
    });
    for (const f of fields) {
      if (f.required && f.type !== "checkbox" && (data[f.name] === "" || data[f.name] === undefined)) {
        errBox.textContent = `«${f.label}» الزامی است.`;
        if (form.elements[f.name]) form.elements[f.name].focus();
        return;
      }
    }
    const btn = dlg.querySelector('[type="submit"]');
    btn.disabled = true;
    try {
      await onSubmit(data);
      dlg.close();
    } catch (err) {
      errBox.textContent = err.message || "خطا در ذخیره‌سازی.";
      if (err.status === 401) showGate();
    } finally {
      btn.disabled = false;
    }
  });
}

/* ───────────── generic table / CRUD ───────────── */
function tableHTML(cols, rows, withActions) {
  if (!rows.length) return `<div class="table-wrap"><div class="empty">موردی برای نمایش وجود ندارد.</div></div>`;
  return `<div class="table-wrap"><table><thead><tr>${cols.map(c => `<th>${esc(c.label)}</th>`).join("")}${withActions ? "<th>عملیات</th>" : ""}</tr></thead><tbody>` +
    rows.map(r => `<tr data-id="${r.id}">${cols.map(c => `<td>${c.cell(r)}</td>`).join("")}${withActions ? `<td class="actions">${withActions(r)}</td>` : ""}</tr>`).join("") +
    `</tbody></table></div>`;
}

const bar = (value, max, extra = "") => {
  const pct = max > 0 ? Math.min(100, Math.round(value * 100 / max)) : 0;
  return `<div class="bar ${pct >= 100 ? "full" : ""} ${extra}" role="img" aria-label="${fa(pct)} درصد"><i style="width:${pct}%"></i></div>`;
};
const activeBadge = r => r.is_active ? `<span class="badge badge--ok">فعال</span>` : `<span class="badge badge--bad">غیرفعال</span>`;
const statusBadge = (s, map = LABELS.status) => {
  const ok = ["approved", "paid", "sent", "signed"].includes(s);
  const bad = ["rejected", "failed", "overdue", "cancelled", "deleted", "inactive"].includes(s);
  const cls = ok ? "badge--ok" : bad ? "badge--bad" : "badge--warn";
  return `<span class="badge ${cls}">${esc((map && map[s]) || s)}</span>`;
};

async function crud(host, cfg) {
  let rows = [], q = "";
  const isReadOnly = Boolean(currentUser && currentUser.access_level === "district1_admin_expert");
  const canCreate = !isReadOnly && cfg.allowCreate !== false;
  const canEdit = !isReadOnly && cfg.allowEdit !== false;
  const canDel = !isReadOnly && cfg.allowDelete !== false && hasPerm("delete_records");
  const reload = async () => { rows = await api.list(cfg.res); draw(); };
  const matches = r => !q || cfg.searchKeys.some(k => String(r[k] == null ? "" : r[k]).toLowerCase().includes(q));

  function draw() {
    const shown = rows.filter(matches);
    $(".crud-body", host).innerHTML = tableHTML(cfg.columns, shown, r =>
      (cfg.extraActions ? cfg.extraActions(r) : "") +
      (canEdit ? `<button class="btn btn--sm" data-act="edit" type="button">ویرایش</button>` : "") +
      (canDel ? ` <button class="btn btn--sm btn--danger" data-act="del" type="button">حذف</button>` : "")
    );
    $(".crud-count", host).textContent = fa(shown.length) + " مورد";
  }

  async function openForm(row) {
    const fields = typeof cfg.fields === "function" ? await cfg.fields(!!row) : cfg.fields;
    formDialog({
      title: row ? cfg.editTitle : cfg.addTitle,
      fields,
      values: row || cfg.defaults || {},
      onOpen: cfg.onFormOpen ? form => cfg.onFormOpen(form, row) : undefined,
      onSubmit: async data => {
        const payload = { ...data };
        if (cfg.prepare) cfg.prepare(payload, !!row);
        if (row) await api.update(cfg.res, row.id, payload);
        else await api.create(cfg.res, payload);
        toast(row ? "تغییرات ذخیره شد." : "با موفقیت اضافه شد.");
        await reload();
        if (cfg.onChange) cfg.onChange();
      },
    });
  }

  host.innerHTML =
    `<div class="toolbar"><input class="search" type="search" placeholder="جستجو…" aria-label="جستجو"><span class="muted crud-count"></span><span class="spacer"></span>` +
    `${!canCreate ? "" : `<button class="btn btn--primary" data-add type="button">+ ${esc(cfg.addLabel)}</button>`}</div><div class="crud-body"></div>`;
  $(".search", host).addEventListener("input", e => { q = e.target.value.trim().toLowerCase(); draw(); });
  const addButton = $("[data-add]", host);
  if (addButton) addButton.onclick = () => openForm(null).catch(e => toast(e.message, true));
  host.onclick = async e => {
    const btn = e.target.closest("[data-act]");
    if (!btn) return;
    const tr = btn.closest("tr");
    const id = Number(tr && tr.dataset.id);
    const row = rows.find(r => r.id === id);
    try {
      if (btn.dataset.act === "edit") await openForm(row);
      else if (btn.dataset.act === "del") {
        if (await confirmBox(cfg.deleteMessage(row))) {
          await api.remove(cfg.res, id);
          toast("رکورد حذف شد (سابقه در گزارش‌های آرشیوی حفظ می‌شود).");
          await reload();
        }
      } else if (cfg.onAction) await cfg.onAction(btn.dataset.act, row, reload);
    } catch (err) {
      toast(err.message, true);
      if (err.status === 401) showGate();
    }
  };
  await reload();
}

/* ───────────── icons & views (1-to-1 with backend/core/permissions.py) ───────────── */
const ICONS = {
  overview: '<path d="M3 12 12 3l9 9M5 10v10h5v-6h4v6h5V10"/>',
  courses: '<path d="M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2zM4 19V5M9 7h6"/>',
  enrollments: '<path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/>',
  users: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0M16 4.5a3.5 3.5 0 0 1 0 7M18 14.5a6 6 0 0 1 3.5 5.5"/>',
  instructors: '<circle cx="12" cy="7" r="3.5"/><path d="M5 21a7 7 0 0 1 14 0M9 14l3 3 3-3"/>',
  accommodations: '<path d="M3 20V9l9-6 9 6v11M3 20h18M9 20v-6h6v6"/>',
  bookings: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 8h10M7 12h6M7 16h4"/>',
  attendance: '<rect x="4" y="4" width="16" height="17" rx="2"/><path d="M8 2v4M16 2v4M8.5 13l2.5 2.5 4.5-5"/>',
  contracts: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M8 13h8M8 17h5"/>',
  discounts: '<path d="M19 5 5 19"/><circle cx="7" cy="7" r="2.5"/><circle cx="17" cy="17" r="2.5"/>',
  payments: '<rect x="2" y="5" width="20" height="14" rx="2"/><path d="M2 10h20M6 15h4"/>',
  sms: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
  reports: '<path d="M4 20V4M4 20h16M8 16v-5M13 16V8M18 16v-3"/>',
  financial_reports: '<path d="M12 2v20M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6"/>',
};

const VIEWS = [
  { id: "overview", title: "نمای کلی", perm: "overview", render: viewOverview },
  { id: "courses", title: "مدیریت دوره‌ها", perm: "courses", render: viewCourses },
  { id: "enrollments", title: "ثبت‌نام‌های دوره", perm: "enrollments", render: viewEnrollments },
  { id: "attendance", title: "حضور و غیاب", perm: "attendance", render: viewAttendance },
  { id: "instructors", title: "مدیریت مربیان", perm: "instructors", render: viewInstructors },
  { id: "accommodations", title: "مدیریت خوابگاه", perm: "accommodations", render: viewAccommodations },
  { id: "bookings", title: "رزروهای سالن", perm: "bookings", render: viewBookings },
  { id: "contracts", title: "قراردادهای آنلاین", perm: "contracts", render: viewContracts },
  { id: "discounts", title: "تخفیف‌ها و ارجاع", perm: "discounts_view", render: viewDiscounts },
  { id: "payments", title: "پرداخت‌ها، پوز و اقساط", perm: "payments", render: viewPayments },
  { id: "financial_reports", title: "گزارشات مالی کانون", perm: "financial_reports", render: viewFinancialReports },
  { id: "reports", title: "گزارش‌های عملکردی", perm: "reports", render: viewReports },
  { id: "sms", title: "پنل پیامک", perm: "sms", render: viewSms },
  { id: "users", title: "کاربران و نقش‌ها", perm: "manage_roles", render: viewUsers },
];

/* ───────────── helper: register local POS payment (مدیر کانون) ───────────── */
function openPosPaymentDialog(onDone) {
  formDialog({
    title: "ثبت پرداخت با دستگاه پوز محلی (POS)",
    submitLabel: "ثبت واریزی پوز",
    headerHtml: `<div class="card" style="margin-bottom:12px;background:#f0fdf4;border-color:#86efac;font-size:13px">این پرداخت مستقیماً در گزارشات مالی به عنوان <strong>ورودی دستگاه پوز محلی (POS)</strong> محاسبه می‌شود.</div>`,
    fields: [
      { name: "title", label: "شرح پرداخت (مثلاً رزرو سالن ورزشی / شهریه دوره)", required: true, full: true },
      { name: "target_type", label: "منبع درآمد", type: "select", required: true, options: [
        { value: "hall", label: "رزرو سالن" },
        { value: "stay", label: "رزرو خوابگاه" },
        { value: "course", label: "شهریه دوره" },
        { value: "other", label: "سایر درآمدها" },
      ] },
      { name: "payer_name", label: "نام پرداخت‌کننده / متقاضی", required: true },
      { name: "payer_phone", label: "شماره تماس", ltr: true },
      { name: "base_amount", label: "مبلغ پایه (تومان)", type: "number", required: true, min: 1 },
      { name: "discount_amount", label: "تخفیف (تومان)", type: "number", min: 0 },
      { name: "pos_terminal_id", label: "شماره پایانه / ترمینال پوز", ltr: true },
      { name: "pos_trace_no", label: "شماره پیگیری / مرجع رسید پوز", required: true, ltr: true },
      { name: "note", label: "توضیحات تکمیلی", type: "textarea", full: true, rows: 2 },
    ],
    values: { target_type: "hall", discount_amount: 0 },
    onSubmit: async d => {
      const base = Number(d.base_amount || 0);
      const disc = Number(d.discount_amount || 0);
      const finalAmt = Math.max(0, base - disc);
      await api.createPayment({
        title: d.title,
        target_type: d.target_type,
        payer_name: d.payer_name,
        payer_phone: d.payer_phone,
        base_amount: base,
        discount_amount: disc,
        final_amount: finalAmt,
        paid_amount: finalAmt,
        payment_method: "pos",
        pos_terminal_id: d.pos_terminal_id || "",
        pos_trace_no: d.pos_trace_no || "",
        ref_id: d.pos_trace_no || "",
        status: "paid",
        mark_paid: true,
        note: d.note || "",
      });
      toast("پرداخت دستگاه پوز محلی با موفقیت ثبت شد.");
      if (onDone) await onDone();
    },
  });
}

/* ───────────── helper: approve reservation & issue online contract ───────────── */
async function openApproveContractModal(kind, row, reload) {
  let templates = [];
  try {
    templates = await api.list("contract-templates");
  } catch (err) {
    toast("خطا در دریافت قالب‌های قرارداد: " + err.message, true);
    return;
  }
  const activeTemplates = templates.filter(t => t.is_active);
  if (!activeTemplates.length) {
    openDialog({
      title: "قالب قراردادی تعریف نشده است",
      body: `<p>هنوز هیچ قالب قراردادی در پنل ثبت نشده است. لطفاً ابتدا از بخش <strong>«قراردادهای آنلاین ← قالب‌های قرارداد»</strong> متن قرارداد اختصاصی خود را ایجاد کنید و سپس این درخواست را تأیید نمایید.</p>`,
      foot: `<button class="btn btn--primary" id="goTemplates" type="button">رفتن به قالب‌های قرارداد</button><button class="btn" data-cancel type="button">بستن</button>`,
    });
    dlg.querySelector("[data-cancel]").onclick = () => dlg.close();
    $("#goTemplates", dlg).onclick = () => { dlg.close(); location.hash = "#/contracts"; };
    return;
  }
  const targetFilter = kind === "booking" ? "hall" : "stay";
  const preferred = activeTemplates.filter(t => t.target_type === targetFilter || t.target_type === "general");
  const opts = (preferred.length ? preferred : activeTemplates).map(t => ({
    value: t.id,
    label: `${t.title} (${LABELS.target_type[t.target_type] || t.target_type})`,
  }));

  formDialog({
    title: kind === "booking" ? `تأیید و صدور قرارداد رزرو سالن (${row.hall})` : `تأیید و صدور قرارداد خوابگاه (${row.accommodation_name})`,
    submitLabel: "تأیید و ارسال لینک قرارداد",
    fields: [
      { name: "template_id", label: "انتخاب قالب قرارداد مدیر", type: "select", required: true, options: opts, full: true },
      { name: "base_amount", label: "مبلغ پایه قرارداد (تومان)", type: "number", required: true, min: 0 },
      { name: "discount_amount", label: "مبلغ تخفیف اعمال‌شده (تومان — سقف مدیر ۲۰٪)", type: "number", min: 0 },
      { name: "note", label: "یادداشت مدیر (اختیاری)", type: "textarea", full: true, rows: 2 },
    ],
    values: {
      template_id: opts[0].value,
      base_amount: row.base_amount || 0,
      discount_amount: row.discount_amount || 0,
      note: row.note || "",
    },
    onSubmit: async data => {
      const payload = {
        template_id: Number(data.template_id),
        base_amount: Number(data.base_amount || 0),
        discount_amount: Number(data.discount_amount || 0),
        note: data.note || "",
      };
      const res = kind === "booking"
        ? await api.approveBookingContract(row.id, payload)
        : await api.approveStayContract(row.id, payload);
      await reload();
      const fullUrl = location.origin + (res.contract_url || "");
      setTimeout(() => {
        openDialog({
          title: "قرارداد آنلاین صادر شد",
          body: `<p>${esc(res.message || "قرارداد با موفقیت صادر شد و پس از امضای متقاضی به درگاه پرداخت متصل می‌شود.")}</p>` +
            `<p style="margin-top:10px"><strong>لینک اختصاصی امضای قرارداد:</strong></p>` +
            `<input type="text" readonly dir="ltr" value="${esc(fullUrl)}" style="width:100%;padding:8px;border:1px solid #cbd5e1;border-radius:8px">` +
            `<p class="muted" style="margin-top:8px;font-size:12px">این لینک برای ارسال پیامک به متقاضی نیز ثبت شد.</p>`,
          foot: `<a class="btn btn--primary" href="${esc(res.contract_url)}" target="_blank" rel="noopener">مشاهده صفحه قرارداد</a><button class="btn" data-copy type="button">کپی لینک</button><button class="btn" data-close2 type="button">بستن</button>`,
        });
        dlg.querySelector("[data-close2]").onclick = () => dlg.close();
        dlg.querySelector("[data-copy]").onclick = () => {
          navigator.clipboard?.writeText(fullUrl).then(() => toast("لینک قرارداد کپی شد.")).catch(() => toast("لینک آماده کپی است."));
        };
      }, 60);
    },
  });
}

/* — hall bookings — */
async function viewBookings(host) {
  const canFin = hasPerm("payments");
  await crud(host, {
    res: "bookings", allowCreate: true, addLabel: "ثبت رزرو سالن", addTitle: "ثبت رزرو سالن جدید", editTitle: "بررسی و ویرایش درخواست رزرو سالن",
    searchKeys: ["user_name", "full_name", "national_code", "organization", "hall", "event_title", "phone", "equipment"],
    columns: [
      {
        label: "درخواست‌دهنده",
        cell: r => `<strong>${esc(r.full_name || r.user_name)}</strong>` +
          `<div class="muted" style="font-size:12px">${esc(r.organization || "—")} ${r.national_code ? `· کد ملی: ${esc(r.national_code)}` : ""}</div>` +
          `<div style="margin-top:4px;display:flex;gap:4px;flex-wrap:wrap">` +
          `${r.commitment_accepted ? `<span class="badge badge--ok">تعهد تأییدشده</span>` : `<span class="badge badge--bad">بدون تعهد</span>`}` +
          `${r.discount_requested ? `<span class="badge badge--warn">درخواست تخفیف</span>` : ""}` +
          `</div>`,
      },
      { label: "سالن / برنامه", cell: r => `<strong>${esc(r.hall)}</strong><div class="muted">${esc(r.event_title)}</div>${r.equipment ? `<div class="muted" style="font-size:11px">تجهیزات: ${esc(r.equipment)}</div>` : ""}` },
      { label: "تاریخ شمسی و ساعت", cell: r => `${esc(r.booking_date_jalali || faDate(r.booking_date))}<div class="muted">${esc(r.start_time)} تا ${esc(r.end_time)}</div>` },
      {
        label: "وضعیت مالی",
        cell: r => (canFin && r.final_amount ? `<strong>${toman(r.final_amount)}</strong>` : "") +
          (canFin && r.discount_amount ? `<div class="muted" style="font-size:11px">تخفیف: ${toman(r.discount_amount)}</div>` : "") +
          `<div style="margin-top:3px">${statusBadge(r.payment_status || "unpaid", LABELS.payment_status)}</div>`,
      },
      {
        label: "وضعیت",
        cell: r => statusBadge(r.status) +
          (r.contract_url ? `<div style="margin-top:4px"><a href="${esc(r.contract_url)}" target="_blank" rel="noopener" style="font-size:11px;color:#1d4ed8">مشاهده قرارداد ↗</a></div>` : ""),
      },
    ],
    fields: () => {
      const f = [
        { name: "hall", label: "نوع سالن", type: "select", required: true, options: [
          { value: "سالن اجتماعات", label: "سالن اجتماعات" },
          { value: "سالن کنفرانس", label: "سالن کنفرانس" },
          { value: "سالن ورزشی", label: "سالن ورزشی" },
        ] },
        { name: "event_title", label: "عنوان برنامه / رویداد", required: true },
        { name: "full_name", label: "نام و نام خانوادگی متقاضی", required: true },
        { name: "national_code", label: "کد ملی", ltr: true },
        { name: "organization", label: "سازمان / مدرسه / واحد درخواست‌کننده" },
        { name: "phone", label: "شماره تماس", required: true, ltr: true },
        { name: "booking_date", label: "تاریخ برگزاری (شمسی)", type: "date", required: true },
        { name: "attendees", label: "تعداد شرکت‌کنندگان", type: "number", required: true, min: 1 },
        { name: "start_time", label: "ساعت شروع", type: "time", required: true },
        { name: "end_time", label: "ساعت پایان", type: "time", required: true },
      ];
      if (canFin) {
        f.push({ name: "base_amount", label: "مبلغ پایه (تومان)", type: "number", min: 0 });
        f.push({ name: "discount_amount", label: "تخفیف (تومان)", type: "number", min: 0 });
      }
      f.push(
        { name: "equipment", label: "تجهیزات مورد نیاز", full: true },
        { name: "status", label: "وضعیت درخواست", type: "select", required: true, options: Object.entries(LABELS.status).filter(([value]) => hasPerm("final_approve") || !["approved", "awaiting_contract", "awaiting_payment"].includes(value)).map(([value, label]) => ({ value, label })) },
        { name: "commitment_accepted", label: "تعهد قرارداد تأیید شده است", type: "checkbox", defaultChecked: true },
        { name: "note", label: "توضیحات / یادداشت", type: "textarea", full: true },
      );
      return f;
    },
    defaults: { hall: "سالن اجتماعات", booking_date: todayISO(), attendees: 30, status: "pending", commitment_accepted: true, base_amount: 0, discount_amount: 0 },
    deleteMessage: r => `درخواست رزرو «${r.event_title}» حذف شود؟ (سابقه در گزارش‌ها باقی می‌ماند)`,
    extraActions: () => hasPerm("final_approve")
      ? `<button class="btn btn--sm btn--primary" data-act="approve_contract" type="button">تأیید نهایی و صدور قرارداد</button> `
      : "",
    onAction: async (act, row, reload) => {
      if (act === "approve_contract") await openApproveContractModal("booking", row, reload);
    },
  });
}

/* — courses — */
async function viewCourses(host) {
  const instructors = await api.list("instructors");
  const instOpts = instructors.filter(i => i.is_active).map(i => ({ value: i.id, label: i.full_name }));
  await crud(host, {
    res: "courses", addLabel: "دوره جدید", addTitle: "دوره جدید", editTitle: "ویرایش دوره",
    searchKeys: ["title", "instructor_name", "level"],
    columns: [
      { label: "عنوان", cell: r => `<strong>${esc(r.title)}</strong><div class="muted" style="font-size:12px">${esc(r.level || "")}${r.fee ? ` · ${toman(r.fee)}` : ""}</div>` },
      { label: "دسته / شیوه", cell: r => `${esc(LABELS.category[r.category] || r.category)}<div class="muted" style="font-size:12px">${esc(LABELS.delivery_mode[r.delivery_mode] || "حضوری")}</div>` },
      { label: "مربی", cell: r => esc(r.instructor_name || "—") },
      { label: "ظرفیت", cell: r => `<div class="num" style="font-size:13px">${fa(r.enrolled)} از ${fa(r.capacity)}</div>${bar(r.enrolled, r.capacity)}` },
      { label: "وضعیت اجرا", cell: r => `${activeBadge(r)}<div class="muted" style="font-size:11px;margin-top:3px">${esc(LABELS.course_status[r.course_status] || r.course_status || "فعال")}</div>` },
    ],
    fields: () => [
      { name: "title", label: "عنوان دوره", required: true, full: true },
      { name: "category", label: "دسته", type: "select", required: true, options: Object.entries(LABELS.category).map(([value, label]) => ({ value, label })) },
      { name: "delivery_mode", label: "شیوه برگزاری", type: "select", required: true, options: Object.entries(LABELS.delivery_mode).map(([value, label]) => ({ value, label })) },
      { name: "level", label: "سطح" },
      { name: "instructor", label: "مربی", type: "select", options: instOpts },
      { name: "capacity", label: "ظرفیت", type: "number", required: true, min: 1 },
      { name: "fee", label: "شهریه دوره (تومان)", type: "number", min: 0 },
      { name: "start_date", label: "تاریخ شروع (شمسی)", type: "date" },
      { name: "end_date", label: "تاریخ پایان (شمسی)", type: "date" },
      { name: "course_status", label: "وضعیت برگزاری دوره", type: "select", required: true, options: [
        { value: "active", label: "فعال / در حال برگزاری" },
        { value: "completed", label: "برگزار شده" },
        { value: "cancelled", label: "لغو شده" },
      ] },
      { name: "color", label: "رنگ کارت در سایت", type: "select", required: true, options: Object.entries(LABELS.color).map(([value, label]) => ({ value, label })) },
      { name: "is_active", label: "فعال (نمایش در سایت)", type: "checkbox" },
      { name: "description", label: "توضیحات", type: "textarea", full: true },
    ],
    defaults: { category: "educational", delivery_mode: "in_person", course_status: "active", color: "blue", capacity: 25, fee: 0, is_active: true },
    deleteMessage: r => `دوره «${r.title}» حذف شود؟ (سابقه آن در گزارش‌های سالانه و ماهانه حفظ خواهد شد)`,
    extraActions: () => `<button class="btn btn--sm" data-act="attendance" type="button">حضور و غیاب</button> <button class="btn btn--sm" data-act="students" type="button">دانش‌آموزان</button> `,
    onAction: async (act, row, reload) => {
      if (act === "students") await enrollDialog(row, reload);
      if (act === "attendance") {
        window.__preferredAttendanceCourseId = row.id;
        location.hash = "#/attendance";
      }
    },
  });
}

/* — course enrollments — */
async function viewEnrollments(host) {
  const courses = await api.list("courses");
  let users = [];
  if (hasPerm("users")) {
    try { users = await api.list("users"); } catch (_) {}
  }
  const courseOpts = courses.map(c => ({ value: c.id, label: c.title }));
  const studentUsers = users.filter(u => u.role !== "admin");
  const userOpts = studentUsers.map(u => ({ value: u.id, label: `${u.full_name || u.username} (@${u.username})` }));
  const userMap = new Map(studentUsers.map(u => [String(u.id), u]));

  await crud(host, {
    res: "enrollments", addLabel: "ثبت‌نام جدید", addTitle: "ثبت‌نام دانش‌آموز در دوره", editTitle: "بررسی و ویرایش ثبت‌نام دوره",
    searchKeys: ["full_name", "national_code", "phone", "course_title", "school_name", "grade"],
    columns: [
      { label: "دانش‌آموز", cell: r => `<strong>${esc(r.full_name || "—")}</strong><div class="muted" style="font-size:12px">${r.national_code ? `کد ملی: ${esc(r.national_code)}` : ""}</div>` },
      { label: "دوره انتخابی", cell: r => `<strong>${esc(r.course_title)}</strong>` },
      { label: "مدرسه / پایه", cell: r => `${esc(r.school_name || "—")}<div class="muted" style="font-size:12px">${esc(r.grade || "")}</div>` },
      { label: "شماره تماس والدین", cell: r => `<span class="num" dir="ltr">${esc(r.phone || "—")}</span>` },
      { label: "تاریخ ثبت (شمسی)", cell: r => esc(r.created_at_jalali || faDate(r.created_at)) },
      { label: "وضعیت", cell: r => statusBadge(r.status) },
    ],
    fields: () => {
      const f = [{ name: "course", label: "دوره", type: "select", required: true, options: courseOpts }];
      if (userOpts.length) {
        f.push({ name: "student", label: "کاربر دانش‌آموز (اختیاری)", type: "select", emptyLabel: "ایجاد خودکار از مشخصات زیر…", options: userOpts });
      }
      f.push(
        { name: "full_name", label: "نام و نام خانوادگی دانش‌آموز", required: true },
        { name: "national_code", label: "کد ملی", ltr: true },
        { name: "phone", label: "شماره تماس والدین (پدر یا مادر)", required: true, ltr: true, hint: "الزاماً شماره موبایل والدین (شروع با 09)" },
        { name: "grade", label: "پایه تحصیلی / رده سنی" },
        { name: "school_name", label: "نام مدرسه" },
        { name: "status", label: "وضعیت ثبت‌نام", type: "select", required: true, options: [{ value: "approved", label: "تأیید شده" }, { value: "pending", label: "در انتظار بررسی" }, { value: "rejected", label: "رد شده" }] },
        { name: "note", label: "توضیحات", type: "textarea", full: true },
      );
      return f;
    },
    onFormOpen: form => {
      const stuSelect = form.elements.student;
      if (!stuSelect) return;
      stuSelect.addEventListener("change", () => {
        const u = userMap.get(String(stuSelect.value));
        if (!u) return;
        if (u.full_name && !form.elements.full_name.value) form.elements.full_name.value = u.full_name;
        if (u.phone && !form.elements.phone.value) form.elements.phone.value = u.phone;
        if (u.national_code && !form.elements.national_code.value) form.elements.national_code.value = u.national_code;
      });
    },
    defaults: { status: "approved" },
    deleteMessage: r => `ثبت‌نام «${r.full_name}» در دوره «${r.course_title}» حذف شود؟`,
    extraActions: () => `<button class="btn btn--sm" data-act="go_attendance" type="button">حضور و غیاب</button> `,
    onAction: async (act, row) => {
      if (act === "go_attendance") {
        window.__preferredAttendanceCourseId = row.course;
        location.hash = "#/attendance";
      }
    },
  });
}

async function enrollDialog(course, reload) {
  const [users, current] = await Promise.all([api.list("users").catch(() => []), api.getEnrollments(course.id)]);
  const sel = new Set(current);
  const list = users.filter(u => u.role !== "admin" && (u.is_active || sel.has(u.id)));
  openDialog({
    title: `دانش‌آموزان «${course.title}»`,
    body: `<div class="toolbar"><input class="search" id="enrQ" type="search" placeholder="جستجو…" aria-label="جستجو"><span class="muted" id="enrCount"></span></div>` +
      `<div class="pick-list" id="enrList">${list.map(u => `<label data-name="${esc((u.full_name + " " + u.username).toLowerCase())}"><input type="checkbox" value="${u.id}" ${sel.has(u.id) ? "checked" : ""}> ${esc(u.full_name || u.username)} <span class="muted" dir="ltr">@${esc(u.username)}</span></label>`).join("") || '<div class="empty">کاربری برای انتخاب موجود نیست.</div>'}</div>` +
      `<p class="form-error" id="enrErr" role="alert"></p>`,
    foot: `<button class="btn btn--primary" id="enrSave" type="button">ذخیره</button><button class="btn" data-cancel type="button">انصراف</button>`,
  });
  const count = () => { $("#enrCount", dlg).textContent = `${fa(sel.size)} از ${fa(course.capacity)} نفر`; };
  count();
  $("#enrList", dlg).addEventListener("change", e => { const id = Number(e.target.value); e.target.checked ? sel.add(id) : sel.delete(id); count(); });
  $("#enrQ", dlg).addEventListener("input", e => {
    const q = e.target.value.trim().toLowerCase();
    dlg.querySelectorAll("#enrList label").forEach(l => { l.hidden = !!q && !l.dataset.name.includes(q); });
  });
  dlg.querySelector("[data-cancel]").onclick = () => dlg.close();
  $("#enrSave", dlg).onclick = async () => {
    try { await api.setEnrollments(course.id, [...sel]); dlg.close(); toast("فهرست دانش‌آموزان ذخیره شد."); await reload(); }
    catch (err) { $("#enrErr", dlg).textContent = err.message; }
  };
}

/* — users & EXACT two dashboard roles (مدیر کانون و کارشناس) — */
async function viewUsers(host) {
  const ROLE_ORDER = { district1_admin_expert: 1, kanon_manager: 2, expert: 3, student: 4 };
  const ALL_ROLE_OPTS = [
    { value: "district1_admin_expert", label: "مسئول ناحیه ۱ (کارشناس اداری ناحیه ۱ — تعریف مدیر کانون و کارشناس، گزارشات کامل و تأیید تخفیف بالای ۲۰٪)" },
    { value: "kanon_manager", label: "مدیر کانون (تأیید نهایی، مدیریت مالی، پوز، اقساط، تخفیف تا ۲۰٪ و تعیین نقش کارشناس کانون)" },
    { value: "expert", label: "کارشناس کانون (عملیاتی — بدون دسترسی به تعیین نقش، بدون عملیات مالی و بدون تأیید نهایی)" },
  ];

  let activeTab = "staff";
  let query = "";

  const load = async () => {
    const [usersData, instData] = await Promise.all([
      api.list("users"),
      api.list("instructors").catch(() => []),
    ]);
    const allUsers = Array.isArray(usersData) ? usersData : (usersData.items || []);
    const instructors = Array.isArray(instData) ? instData : (instData.items || []);
    const assignableKeys = (currentUser && Array.isArray(currentUser.assignable_roles) && currentUser.assignable_roles.length)
      ? currentUser.assignable_roles
      : (currentUser && currentUser.access_level === "district1_admin_expert"
          ? ["district1_admin_expert", "kanon_manager", "expert"]
          : (currentUser && currentUser.access_level === "kanon_manager" ? ["expert"] : []));
    const roleOpts = ALL_ROLE_OPTS.filter(o => assignableKeys.includes(o.value));

    const byName = (a, b) => String(a.full_name || a.username || "").localeCompare(String(b.full_name || b.username || ""), "fa");
    const staffUsers = allUsers
      .filter(u => ["district1_admin_expert", "kanon_manager", "expert"].includes(u.access_level))
      .sort((a, b) => (ROLE_ORDER[a.access_level] || 99) - (ROLE_ORDER[b.access_level] || 99) || byName(a, b));
    const studentUsers = allUsers
      .filter(u => !["district1_admin_expert", "kanon_manager", "expert"].includes(u.access_level))
      .sort(byName);
    const sortedInstructors = [...instructors].sort(byName);

    const matchQ = (row, keys) => {
      if (!query.trim()) return true;
      const q = query.trim().toLowerCase();
      return keys.some(k => String(row[k] ?? "").toLowerCase().includes(q));
    };

    const canAddStaff = roleOpts.length > 0;
    const isDistrict1 = currentUser && currentUser.access_level === "district1_admin_expert";

    host.innerHTML =
      `<div class="card" style="margin-bottom:14px;background:#f8fafc;font-size:13px">` +
      `<strong>سلسله‌مراتب مدیریت نقش‌ها:</strong> ` +
      (isDistrict1
        ? `شما به عنوان <strong>مسئول ناحیه ۱</strong> مجاز به تعریف و مدیریت نقش‌های <strong>مدیر کانون</strong>، <strong>کارشناس کانون</strong> و <strong>مسئول ناحیه ۱</strong> هستید.`
        : `شما به عنوان <strong>مدیر کانون</strong> صرفاً مجاز به تعریف و مدیریت نقش <strong>کارشناس کانون</strong> هستید؛ تعریف مدیر کانون و مسئول ناحیه بر عهده مسئول ناحیه ۱ است.`) +
      `</div>` +
      `<div class="tabs" role="tablist" style="margin-bottom:12px">` +
      `<button class="tab" role="tab" data-utab="staff" aria-selected="${activeTab === "staff"}">مسئولان و مدیران (${fa(staffUsers.length)})</button>` +
      `<button class="tab" role="tab" data-utab="instructors" aria-selected="${activeTab === "instructors"}">مربیان کانون (${fa(sortedInstructors.length)})</button>` +
      `<button class="tab" role="tab" data-utab="students" aria-selected="${activeTab === "students"}">دانش‌آموزان / کاربران سایت (${fa(studentUsers.length)})</button>` +
      `</div>` +
      `<div class="toolbar">` +
      `<input class="search" id="usersSearch" type="search" placeholder="جست‌وجو در نام، نام کاربری، موبایل یا کد ملی…" value="${esc(query)}">` +
      `<span class="spacer"></span>` +
      (activeTab === "staff" && canAddStaff
        ? `<button class="btn btn--primary" id="addStaffBtn" type="button">+ افزودن ${isDistrict1 ? "عضو جدید (مدیر / کارشناس)" : "کارشناس کانون جدید"}</button>`
        : "") +
      `</div>` +
      `<div id="usersTabBody"></div>`;

    const body = $("#usersTabBody", host);
    const renderBody = () => {
      if (activeTab === "staff") {
        const list = staffUsers.filter(r => matchQ(r, ["full_name", "username", "phone", "national_code", "access_level_label"]));
        body.innerHTML = tableHTML([
          { label: "نام و مشخصات", cell: r => `<strong>${esc(r.full_name || "—")}</strong>${r.national_code ? `<div class="muted" style="font-size:11px">کد ملی: ${esc(r.national_code)}</div>` : ""}` },
          { label: "نام کاربری", cell: r => `<span dir="ltr">${esc(r.username)}</span>` },
          { label: "شماره موبایل (بازیابی رمز)", cell: r => `<span dir="ltr" class="num">${esc(r.phone || "—")}</span>` },
          {
            label: "نقش سازمانی",
            cell: r => `<span class="badge ${r.access_level === "district1_admin_expert" ? "badge--warn" : (r.access_level === "kanon_manager" ? "badge--ok" : "")}">${esc(r.access_level_label || LABELS.access_level[r.access_level] || r.access_level)}</span>`,
          },
          { label: "عضویت (شمسی)", cell: r => esc(r.joined_jalali || faDate(r.joined)) },
          { label: "وضعیت", cell: activeBadge },
        ], list, r => {
          const canEditRow = r.can_manage === true || (isDistrict1 && currentUser && r.id !== currentUser.id);
          if (!canEditRow) {
            return `<span class="muted" style="font-size:12px">${currentUser && r.id === currentUser.id ? "حساب شما" : "خارج از حیطه"}</span>`;
          }
          return `<button class="btn btn--sm" data-uedit="${r.id}" type="button">ویرایش</button> ` +
            `<button class="btn btn--sm btn--danger" data-udel="${r.id}" type="button">حذف کاربر</button>`;
        });
      } else if (activeTab === "instructors") {
        const list = sortedInstructors.filter(r => matchQ(r, ["full_name", "specialty", "phone", "bio"]));
        body.innerHTML = tableHTML([
          { label: "نام مربی", cell: r => `<strong>${esc(r.full_name || "—")}</strong>` },
          { label: "تخصص", cell: r => esc(r.specialty || "—") },
          { label: "نوع همکاری", cell: r => `<span class="badge">${esc(LABELS.employment_type[r.employment_type] || "قراردادی")}</span>` },
          { label: "شماره تماس", cell: r => `<span dir="ltr" class="num">${esc(r.phone || "—")}</span>` },
          { label: "وضعیت", cell: activeBadge },
        ], list, r => `<button class="btn btn--sm" data-inst-perf="${r.id}" type="button">عملکرد مربی</button>`);
      } else {
        const list = studentUsers.filter(r => matchQ(r, ["full_name", "username", "phone", "national_code"]));
        body.innerHTML = tableHTML([
          { label: "نام دانش‌آموز", cell: r => `<strong>${esc(r.full_name || "—")}</strong>${r.national_code ? `<div class="muted" style="font-size:11px">کد ملی: ${esc(r.national_code)}</div>` : ""}` },
          { label: "نام کاربری", cell: r => `<span dir="ltr">${esc(r.username)}</span>` },
          { label: "شماره موبایل والدین", cell: r => `<span dir="ltr" class="num">${esc(r.phone || "—")}</span>` },
          { label: "دسته‌بندی", cell: () => `<span class="badge">دانش‌آموز / کاربر سایت</span>` },
          { label: "عضویت (شمسی)", cell: r => esc(r.joined_jalali || faDate(r.joined)) },
          { label: "وضعیت", cell: activeBadge },
        ], list, r => isDistrict1
          ? `<button class="btn btn--sm btn--danger" data-udel="${r.id}" type="button">حذف کاربر</button>`
          : `<span class="muted" style="font-size:12px">—</span>`);
      }
    };

    const openStaffDialog = (row = null) => {
      const editing = !!row;
      formDialog({
        title: editing ? `ویرایش کاربر (${row.full_name || row.username})` : "افزودن عضو جدید به پنل مدیریت",
        submitLabel: editing ? "ذخیره تغییرات" : "ایجاد کاربر",
        fields: [
          { name: "full_name", label: "نام و نام خانوادگی", required: true },
          { name: "national_code", label: "کد ملی", ltr: true },
          { name: "phone", label: "شماره موبایل (برای بازیابی پیامکی رمز عبور)", type: "tel", ltr: true },
          { name: "username", label: "نام کاربری", required: true, ltr: true, hint: "حروف انگلیسی، عدد و زیرخط (۳ تا ۲۴ کاراکتر)" },
          { name: "password", label: editing ? "رمز عبور جدید" : "رمز عبور", type: "password", required: !editing, ltr: true, hint: editing ? "خالی بگذارید تا تغییر نکند." : "حداقل ۸ کاراکتر شامل حرف و عدد" },
          { name: "access_level", label: "نقش سازمانی", type: "select", required: true, options: roleOpts, full: true },
          { name: "is_active", label: "حساب فعال", type: "checkbox" },
        ],
        values: editing
          ? {
              full_name: row.full_name || "",
              national_code: row.national_code || "",
              phone: row.phone || "",
              username: row.username || "",
              password: "",
              access_level: roleOpts.some(o => o.value === row.access_level) ? row.access_level : (roleOpts[0]?.value || "expert"),
              is_active: row.is_active !== false,
            }
          : { access_level: roleOpts[0]?.value || "expert", is_active: true },
        onSubmit: async d => {
          const payload = { ...d, role: "admin" };
          if (editing && !payload.password) delete payload.password;
          if (editing) {
            await api.update("users", row.id, payload);
            toast("اطلاعات و نقش کاربر با موفقیت به‌روزرسانی شد.");
          } else {
            await api.create("users", payload);
            toast("کاربر جدید با موفقیت تعریف شد.");
          }
          await load();
        },
      });
    };

    renderBody();

    host.querySelectorAll("[data-utab]").forEach(btn => {
      btn.onclick = () => {
        activeTab = btn.dataset.utab;
        load().catch(err => toast(err.message, true));
      };
    });
    $("#usersSearch", host).oninput = e => {
      query = e.target.value;
      renderBody();
    };
    const addBtn = $("#addStaffBtn", host);
    if (addBtn) addBtn.onclick = () => openStaffDialog(null);

    body.onclick = async e => {
      const editBtn = e.target.closest("[data-uedit]");
      if (editBtn) {
        const row = staffUsers.find(x => x.id === Number(editBtn.dataset.uedit));
        if (row) openStaffDialog(row);
        return;
      }
      const delBtn = e.target.closest("[data-udel]");
      if (delBtn) {
        const uid = Number(delBtn.dataset.udel);
        const row = allUsers.find(x => x.id === uid);
        if (row && await confirmBox(`آیا از حذف کامل کاربر «${row.full_name || row.username}» مطمئن هستید؟ (در صورت داشتن سوابق، حساب او غیرفعال می‌شود)`, "حذف کاربر")) {
          try {
            const res = await api.remove("users", row.id, { hard: "1" });
            toast(res && res.message ? res.message : "کاربر با موفقیت حذف شد.");
            await load();
          } catch (err) { toast(err.message, true); }
        }
        return;
      }
      const perfBtn = e.target.closest("[data-inst-perf]");
      if (perfBtn) {
        const inst = sortedInstructors.find(x => x.id === Number(perfBtn.dataset.instPerf));
        if (inst && typeof openInstructorPerformanceModal === "function") {
          openInstructorPerformanceModal(inst);
        }
      }
    };
  };
  await load();
}

/* — instructors (نوع استخدام: رسمی آموزش و پرورش / قراردادی + بارگذاری اختیاری قرارداد مربی برای مدیر کانون) — */
function openInstructorContractModal(row, reload) {
  openDialog({
    title: `قرارداد مربی: ${row.full_name}`,
    body:
      `<p class="muted" style="margin-bottom:12px">بارگذاری قرارداد مربی کاملاً اختیاری است. فایل‌ها در مسیر خصوصی و امن ذخیره می‌شوند و صرفاً برای <strong>مدیر کانون</strong> قابل دسترسی هستند.</p>` +
      (row.has_contract
        ? `<div class="card" style="margin-bottom:12px;background:#f8fafc"><strong>قرارداد فعلی بارگذاری‌شده:</strong><div style="margin-top:4px">${esc(row.contract_original_name)}</div><div class="muted" style="font-size:12px">تاریخ بارگذاری: ${esc(row.contract_uploaded_at_jalali || "—")}</div><div style="margin-top:8px;display:flex;gap:8px"><a class="btn btn--sm btn--primary" href="${esc(api.instructorContractUrl(row.id))}" target="_blank" rel="noopener">دانلود فایل قرارداد</a><button class="btn btn--sm btn--danger" id="delInstContract" type="button">حذف فایل</button></div></div>`
        : `<div class="card" style="margin-bottom:12px"><span class="muted">هنوز فایلی برای قرارداد این مربی بارگذاری نشده است.</span></div>`) +
      `<form id="instContractForm">` +
      `<label>انتخاب فایل قرارداد جدید (PDF، JPG یا PNG — حداکثر ۵ مگابایت)<input id="instContractFile" type="file" accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png" required></label>` +
      `<p class="form-error" id="instContractErr" role="alert"></p>` +
      `</form>`,
    foot: `<button class="btn btn--primary" type="submit" form="instContractForm">بارگذاری امن قرارداد</button><button class="btn" data-cancel type="button">بستن</button>`,
  });
  dlg.querySelector("[data-cancel]").onclick = () => dlg.close();
  const delBtn = $("#delInstContract", dlg);
  if (delBtn) {
    delBtn.onclick = async () => {
      try {
        await api.deleteInstructorContract(row.id);
        toast("فایل قرارداد مربی حذف شد.");
        dlg.close();
        await reload();
      } catch (err) { $("#instContractErr", dlg).textContent = err.message; }
    };
  }
  $("#instContractForm", dlg).onsubmit = async e => {
    e.preventDefault();
    const errBox = $("#instContractErr", dlg);
    errBox.textContent = "";
    const fileInput = $("#instContractFile", dlg);
    const file = fileInput.files && fileInput.files[0];
    if (!file) { errBox.textContent = "لطفاً یک فایل انتخاب کنید."; return; }
    const btn = dlg.querySelector('[type="submit"]');
    btn.disabled = true;
    try {
      await api.uploadInstructorContract(row.id, file);
      toast("فایل قرارداد مربی با موفقیت بارگذاری شد.");
      dlg.close();
      await reload();
    } catch (err) {
      errBox.textContent = err.message || "خطا در بارگذاری فایل.";
    } finally {
      btn.disabled = false;
    }
  };
}


/* — بررسی عملکرد مربی (تعداد دوره‌ها، عناوین دوره‌ها، دانش‌آموزان، جلسات و نرخ حضور) — */
function openInstructorPerformanceModal(row) {
  const canFin = hasPerm("financial_reports");
  const st = { period: "all", year: "", month: "" };

  const renderModal = async () => {
    try {
      const data = await api.instructorPerformance(row.id, st);
      const s = data.summary || {};
      const f = data.filter || {};
      if (!st.year && f.current_jalali_year) st.year = String(f.current_jalali_year);
      if (!st.month && f.current_jalali_month) st.month = String(f.current_jalali_month);
      const curY = Number(f.current_jalali_year || 1405);
      const years = [];
      for (let y = curY + 1; y >= curY - 4; y--) years.push(y);

      const cols = [
        { label: "عنوان دوره", cell: c => `<strong>${esc(c.title)}</strong>${c.is_deleted ? ` <span class="badge badge--bad">حذف‌شده</span>` : (!c.is_active ? ` <span class="badge badge--warn">غیرفعال</span>` : "")}` },
        { label: "دسته / شیوه", cell: c => `${esc(LABELS.category[c.category] || c.category)} · ${esc(LABELS.delivery_mode[c.delivery_mode] || c.delivery_mode)}` },
        { label: "وضعیت", cell: c => statusBadge(c.course_status, LABELS.course_status) },
        { label: "دانش‌آموز / ظرفیت", cell: c => `<strong>${fa(c.enrolled)}</strong> از ${fa(c.capacity)}` },
        { label: "جلسات برگزارشده", cell: c => `<strong>${fa(c.sessions_held || 0)}</strong> جلسه` },
        { label: "نرخ حضور", cell: c => c.attendance_rate != null ? `<strong>${fa(c.attendance_rate)}٪</strong>` : "—" },
      ];
      if (canFin) {
        cols.push({ label: "وصولی دوره", cell: c => `<strong>${toman(c.financial_collected || 0)}</strong>` });
      }

      const bodyHtml =
        `<div class="toolbar" style="flex-wrap:wrap;gap:8px;margin-bottom:12px">` +
        `<select id="ipPeriod"><option value="all" ${st.period === "all" ? "selected" : ""}>همه زمان‌ها (کل سوابق)</option><option value="annual" ${st.period === "annual" ? "selected" : ""}>سالانه (شمسی)</option><option value="monthly" ${st.period === "monthly" ? "selected" : ""}>ماهانه (شمسی)</option></select>` +
        `<select id="ipYear" ${st.period === "all" ? "hidden" : ""}>${years.map(y => `<option value="${y}" ${String(st.year) === String(y) ? "selected" : ""}>${fa(y)}</option>`).join("")}</select>` +
        `<select id="ipMonth" ${st.period !== "monthly" ? "hidden" : ""}>${JALALI_MONTHS.map(m => `<option value="${m.value}" ${String(st.month) === String(m.value) ? "selected" : ""}>${m.label}</option>`).join("")}</select>` +
        `<button class="btn btn--sm btn--primary" id="ipApply" type="button">اعمال</button>` +
        `<button class="btn btn--sm" id="ipCsv" type="button">خروجی CSV</button>` +
        `</div>` +
        `<div class="muted" style="font-size:12px;margin-bottom:10px">${esc(data.instructor?.employment_type_label || "")} ${data.instructor?.specialty ? `· تخصص: ${esc(data.instructor.specialty)}` : ""} · بازه: <strong>${esc(f.label || "همه زمان‌ها")}</strong></div>` +
        `<div class="grid kpis" style="margin-bottom:14px">` +
        kpi("کل دوره‌های گرفته", fa(s.total_courses || 0), `فعال: ${fa(s.active_courses || 0)} · برگزارشده: ${fa(s.completed_courses || 0)} · حذف‌شده: ${fa(s.deleted_courses || 0)}`) +
        kpi("مجموع دانش‌آموزان", fa(s.total_enrollments || 0), `دانش‌آموز یکتا: ${fa(s.unique_students || 0)} نفر`) +
        kpi("جلسات برگزارشده", fa(s.total_sessions_held || 0) + " جلسه", s.attendance_rate != null ? `میانگین حضور: ${fa(s.attendance_rate)}٪` : "حضور و غیاب ثبت نشده") +
        (canFin ? kpi("وصولی دوره‌های مربی", toman(s.total_collected || 0), `شهریه مورد انتظار: ${toman(s.total_expected || 0)}`) : "") +
        `</div>` +
        `<h3 style="margin:0 0 8px">فهرست دوره‌های مربی</h3>` +
        tableHTML(cols, data.courses || []);

      openDialog({
        title: `بررسی عملکرد مربی: ${row.full_name}`,
        body: bodyHtml,
        wide: true,
        onMount: d => {
          $("#ipPeriod", d).onchange = e => { st.period = e.target.value; renderModal(); };
          $("#ipApply", d).onclick = () => {
            st.period = $("#ipPeriod", d).value;
            st.year = $("#ipYear", d)?.value || st.year;
            st.month = $("#ipMonth", d)?.value || st.month;
            renderModal();
          };
          $("#ipCsv", d).onclick = () => {
            const hdr = ["نام مربی", "عنوان دوره", "دسته", "وضعیت", "تعداد دانش‌آموز", "ظرفیت", "جلسات برگزارشده", "نرخ حضور (٪)"];
            if (canFin) hdr.push("وصولی دوره (تومان)");
            const rows = [hdr].concat((data.courses || []).map(c => {
              const ln = [row.full_name, c.title, LABELS.category[c.category] || c.category, LABELS.course_status[c.course_status] || c.course_status, c.enrolled, c.capacity, c.sessions_held || 0, c.attendance_rate == null ? "" : c.attendance_rate];
              if (canFin) ln.push(c.financial_collected || 0);
              return ln;
            }));
            downloadCSV("instructor-performance-" + row.id + "-" + todayISO() + ".csv", rows);
          };
        },
      });
    } catch (err) {
      toast(err.message || "خطا در دریافت عملکرد مربی", true);
    }
  };
  renderModal();
}

function viewInstructors(host) {
  const canContract = hasPerm("instructor_contracts");
  const cols = [
    { label: "نام مربی", cell: r => `<strong>${esc(r.full_name)}</strong>` },
    { label: "نوع همکاری", cell: r => `<span class="badge ${r.employment_type === "official_moe" ? "badge--ok" : "badge--warn"}">${esc(r.employment_type_label || LABELS.employment_type[r.employment_type] || "مربی قراردادی")}</span>` },
    { label: "تخصص", cell: r => esc(r.specialty || "—") },
    { label: "تلفن", cell: r => `<span dir="ltr" class="num">${esc(r.phone || "—")}</span>` },
    { label: "دوره‌ها", cell: r => fa(r.course_count) },
  ];
  if (canContract) {
    cols.push({
      label: "قرارداد مربی",
      cell: r => r.has_contract
        ? `<span class="badge badge--ok">بارگذاری‌شده</span><div class="muted" style="font-size:11px">${esc(r.contract_original_name)}</div>`
        : `<span class="muted" style="font-size:12px">ثبت نشده</span>`,
    });
  }
  cols.push({ label: "وضعیت", cell: activeBadge });

  return crud(host, {
    res: "instructors", addLabel: "مربی جدید", addTitle: "مربی جدید", editTitle: "ویرایش مشخصات مربی",
    searchKeys: ["full_name", "specialty", "phone", "employment_type_label"],
    columns: cols,
    fields: [
      { name: "full_name", label: "نام و نام خانوادگی", required: true },
      { name: "employment_type", label: "نوع همکاری / استخدام", type: "select", required: true, options: [
        { value: "official_moe", label: "مربی رسمی آموزش و پرورش" },
        { value: "contractual", label: "مربی قراردادی" },
      ] },
      { name: "specialty", label: "تخصص" },
      { name: "phone", label: "تلفن", type: "tel", ltr: true },
      { name: "is_active", label: "فعال", type: "checkbox" },
      { name: "bio", label: "توضیحات / مدرک", type: "textarea", full: true },
    ],
    defaults: { employment_type: "contractual", is_active: true },
    deleteMessage: r => `مربی «${r.full_name}» حذف شود؟ دوره‌های او بدون مربی می‌مانند.`,
    extraActions: () =>
      `<button class="btn btn--sm" data-act="perf" type="button">بررسی عملکرد</button> ` +
      (canContract ? `<button class="btn btn--sm btn--primary" data-act="contract_file" type="button">قرارداد مربی</button> ` : ""),
    onAction: async (act, row, reload) => {
      if (act === "perf") openInstructorPerformanceModal(row);
      else if (act === "contract_file") openInstructorContractModal(row, reload);
    },
  });
}

/* — accommodation (two tabs) — */
async function viewAccommodations(host) {
  const canFin = hasPerm("payments");
  host.innerHTML = `<div class="tabs" role="tablist"><button class="tab" role="tab" data-tab="stays" aria-selected="true">درخواست‌های رزرو خوابگاه</button><button class="tab" role="tab" data-tab="places" aria-selected="false">تعریف اقامتگاه‌ها و ظرفیت</button></div><div id="tabHost"></div>`;
  const tabHost = $("#tabHost", host);
  const show = async tab => {
    host.querySelectorAll(".tab").forEach(t => t.setAttribute("aria-selected", String(t.dataset.tab === tab)));
    tabHost.onclick = null;
    if (tab === "places") {
      await crud(tabHost, {
        res: "accommodations", addLabel: "اقامتگاه جدید", addTitle: "اقامتگاه جدید", editTitle: "ویرایش اقامتگاه",
        searchKeys: ["name", "address"],
        columns: [
          { label: "نام", cell: r => `<strong>${esc(r.name)}</strong><div class="muted" style="font-size:12px">${esc(r.address)}</div>` },
          { label: "مخصوص", cell: r => esc(LABELS.gender[r.gender] || r.gender) },
          { label: "اشغال امروز", cell: r => `<div class="num" style="font-size:13px">${fa(r.occupied)} از ${fa(r.capacity)} نفر</div>${bar(r.occupied, r.capacity, "gold")}` },
          { label: "وضعیت", cell: activeBadge },
        ],
        fields: [
          { name: "name", label: "نام اقامتگاه", required: true, full: true },
          { name: "address", label: "آدرس", full: true },
          { name: "gender", label: "مخصوص", type: "select", required: true, options: [{ value: "male", label: "پسران" }, { value: "female", label: "دختران" }, { value: "mixed", label: "مختلط / خانواده" }] },
          { name: "capacity", label: "ظرفیت کل (نفر)", type: "number", required: true, min: 1 },
          { name: "is_active", label: "فعال", type: "checkbox" },
        ],
        defaults: { gender: "mixed", capacity: 20, is_active: true },
        deleteMessage: r => `اقامتگاه «${r.name}» حذف شود؟`,
      });
    } else {
      const places = await api.list("accommodations");
      const users = hasPerm("users") ? await api.list("users").catch(() => []) : [];
      await crud(tabHost, {
        res: "stays", addLabel: "ثبت درخواست اقامت", addTitle: "ثبت درخواست اقامت جدید", editTitle: "بررسی و ویرایش درخواست خوابگاه",
        searchKeys: ["user_name", "full_name", "national_code", "phone", "organization", "purpose", "accommodation_name", "note"],
        columns: [
          {
            label: "متقاضی / سرپرست",
            cell: r => `<strong>${esc(r.full_name || r.user_name)}</strong>` +
              `<div class="muted" style="font-size:12px">${r.national_code ? `کد ملی: ${esc(r.national_code)} · ` : ""}<span dir="ltr">${esc(r.phone || "")}</span></div>` +
              `<div style="margin-top:4px;display:flex;gap:4px;flex-wrap:wrap">` +
              `${r.commitment_accepted ? `<span class="badge badge--ok">تعهد تأییدشده</span>` : `<span class="badge badge--bad">بدون تعهد</span>`}` +
              `${r.discount_requested ? `<span class="badge badge--warn">درخواست تخفیف</span>` : ""}` +
              `</div>`,
          },
          { label: "اقامتگاه / نوع اسکان", cell: r => `<strong>${esc(r.accommodation_name)}</strong><div class="muted" style="font-size:12px">${esc(LABELS.room_type[r.room_type] || r.room_type || "")} · ${fa(r.guests_count || 1)} نفر</div>` },
          { label: "بازه اقامت (شمسی)", cell: r => `${esc(r.check_in_jalali || faDate(r.check_in))} تا ${esc(r.check_out_jalali || faDate(r.check_out))}${r.arrival_time ? `<div class="muted" style="font-size:11px">ورود: ${esc(r.arrival_time)}${r.needs_catering ? " · با پذیرایی" : ""}</div>` : ""}` },
          {
            label: "وضعیت مالی",
            cell: r => (canFin && r.final_amount ? `<strong>${toman(r.final_amount)}</strong>` : "") +
              `<div style="margin-top:3px">${statusBadge(r.payment_status || "unpaid", LABELS.payment_status)}</div>`,
          },
          {
            label: "وضعیت",
            cell: r => statusBadge(r.status) +
              (r.contract_url ? `<div style="margin-top:4px"><a href="${esc(r.contract_url)}" target="_blank" rel="noopener" style="font-size:11px;color:#1d4ed8">مشاهده قرارداد ↗</a></div>` : ""),
          },
        ],
        fields: () => {
          const f = [
            { name: "accommodation", label: "اقامتگاه", type: "select", required: true, options: places.filter(p => p.is_active).map(p => ({ value: p.id, label: p.name })) },
          ];
          if (users.length) {
            f.push({ name: "user", label: "حساب کاربری مرتبط (اختیاری)", type: "select", options: users.filter(u => u.role !== "admin").map(u => ({ value: u.id, label: u.full_name || u.username })) });
          }
          f.push(
            { name: "full_name", label: "نام و نام خانوادگی متقاضی / سرپرست", required: true },
            { name: "national_code", label: "کد ملی", required: true, ltr: true },
            { name: "phone", label: "شماره تماس", required: true, ltr: true },
            { name: "gender", label: "بخش / جنسیت", type: "select", required: true, options: [{ value: "male", label: "پسران / آقایان" }, { value: "female", label: "دختران / بانوان" }, { value: "family", label: "خانواده / مختلط" }] },
            { name: "room_type", label: "نوع اسکان", type: "select", required: true, options: Object.entries(LABELS.room_type).map(([value, label]) => ({ value, label })) },
            { name: "guests_count", label: "تعداد نفرات", type: "number", required: true, min: 1 },
            { name: "organization", label: "نام مدرسه / شهر / واحد اعزام‌کننده" },
            { name: "purpose", label: "علت اقامت / عنوان اردو یا برنامه" },
            { name: "check_in", label: "تاریخ ورود (شمسی)", type: "date", required: true },
            { name: "check_out", label: "تاریخ خروج (شمسی)", type: "date", required: true },
            { name: "arrival_time", label: "ساعت تقریبی ورود", type: "time" },
          );
          if (canFin) {
            f.push({ name: "base_amount", label: "مبلغ پایه (تومان)", type: "number", min: 0 });
            f.push({ name: "discount_amount", label: "تخفیف (تومان)", type: "number", min: 0 });
          }
          f.push(
            { name: "status", label: "وضعیت درخواست", type: "select", required: true, options: Object.entries(LABELS.status).filter(([value]) => hasPerm("final_approve") || !["approved", "awaiting_contract", "awaiting_payment"].includes(value)).map(([value, label]) => ({ value, label })) },
            { name: "commitment_accepted", label: "تعهد قرارداد تأیید شده است", type: "checkbox", defaultChecked: true },
            { name: "needs_catering", label: "درخواست خدمات پذیرایی و وعده غذایی", type: "checkbox", defaultChecked: false, full: true },
            { name: "note", label: "توضیحات و یادداشت", type: "textarea", full: true },
          );
          return f;
        },
        defaults: { check_in: todayISO(), guests_count: 1, gender: "male", room_type: "dorm", status: "pending", commitment_accepted: true, needs_catering: false, base_amount: 0, discount_amount: 0 },
        deleteMessage: r => `درخواست اقامت «${r.full_name || r.user_name}» حذف شود؟ (سابقه در گزارش‌ها باقی می‌ماند)`,
        extraActions: () => hasPerm("final_approve")
          ? `<button class="btn btn--sm btn--primary" data-act="approve_contract" type="button">تأیید نهایی و صدور قرارداد</button> `
          : "",
        onAction: async (act, row, reload) => {
          if (act === "approve_contract") await openApproveContractModal("stay", row, reload);
        },
      });
    }
  };
  host.querySelector(".tabs").addEventListener("click", e => { const t = e.target.closest(".tab"); if (t) show(t.dataset.tab).catch(err => toast(err.message, true)); });
  await show("stays");
}

/* — contracts — */
async function viewContracts(host) {
  const canEditTpl = hasPerm("contract_templates");
  host.innerHTML =
    `<div class="tabs" role="tablist">` +
    (canEditTpl ? `<button class="tab" role="tab" data-tab="templates" aria-selected="true">قالب‌های قرارداد (تعریف‌شده توسط مدیر)</button>` : "") +
    `<button class="tab" role="tab" data-tab="issued" aria-selected="${canEditTpl ? "false" : "true"}">قراردادهای صادرشده</button>` +
    `</div><div id="contractTabHost"></div>`;
  const tabHost = $("#contractTabHost", host);

  const show = async tab => {
    host.querySelectorAll(".tab").forEach(t => t.setAttribute("aria-selected", String(t.dataset.tab === tab)));
    tabHost.onclick = null;
    if (tab === "templates" && canEditTpl) {
      tabHost.innerHTML =
        `<div class="card" style="margin-bottom:14px;font-size:13px">` +
        `<strong>راهنمای متغیرهای خودکار در متن قالب قرارداد:</strong><br>` +
        `<span class="muted">متن قرارداد را دقیقاً مطابق نظر خود بنویسید. متغیرهای زیر هنگام صدور قرارداد خودکار جایگزین می‌شوند:</span>` +
        `<div dir="ltr" style="margin-top:6px;font-family:monospace;font-size:12px;color:#1e3a8a">` +
        `{applicant_name} · {national_code} · {phone} · {item_title} · {date} · {time_range} · {amount} · {discount_amount} · {final_amount} · {today_jalali}` +
        `</div></div><div id="tplCrud"></div>`;
      await crud($("#tplCrud", tabHost), {
        res: "contract-templates",
        addLabel: "قالب قرارداد جدید",
        addTitle: "ایجاد قالب قرارداد جدید",
        editTitle: "ویرایش قالب قرارداد",
        searchKeys: ["title", "target_type", "body"],
        columns: [
          { label: "عنوان قالب", cell: r => `<strong>${esc(r.title)}</strong>` },
          { label: "بخش مرتبط", cell: r => `<span class="badge">${esc(LABELS.target_type[r.target_type] || r.target_type)}</span>` },
          { label: "پیش‌نمایش متن", cell: r => `<div class="muted" style="max-width:340px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(r.body)}</div>` },
          { label: "وضعیت", cell: activeBadge },
        ],
        fields: [
          { name: "title", label: "عنوان قالب قرارداد", required: true, full: true },
          { name: "target_type", label: "مربوط به بخش", type: "select", required: true, options: [
            { value: "hall", label: "رزرو سالن (اجتماعات / کنفرانس / ورزشی)" },
            { value: "stay", label: "رزرو خوابگاه و اقامتگاه" },
            { value: "course", label: "دوره‌های آموزشی / ورزشی" },
            { value: "general", label: "عمومی (همه بخش‌ها)" },
          ] },
          { name: "is_active", label: "قالب فعال است", type: "checkbox" },
          { name: "body", label: "متن کامل قرارداد (نوشته مدیر)", type: "textarea", required: true, full: true, rows: 10 },
        ],
        defaults: { target_type: "hall", is_active: true },
        deleteMessage: r => `قالب قرارداد «${r.title}» حذف شود؟`,
      });
    } else {
      const data = await api.listContracts();
      const items = data.items || [];
      tabHost.innerHTML = tableHTML([
        { label: "متقاضی", cell: r => `<strong>${esc(r.applicant_name)}</strong><div class="muted num" dir="ltr" style="font-size:12px">${esc(r.applicant_phone)}</div>` },
        { label: "قالب / نوع", cell: r => `${esc(r.template_title || "—")}<div class="muted" style="font-size:12px">${esc(LABELS.target_type[r.target_type] || r.target_type)}</div>` },
        { label: "وضعیت قرارداد", cell: r => statusBadge(r.status, LABELS.contract_status) + (r.signed_at_jalali ? `<div class="muted" style="font-size:11px">امضا: ${esc(r.signed_at_jalali)}</div>` : "") },
        { label: "تاریخ صدور", cell: r => esc(r.created_at_jalali || "—") },
      ], items, r =>
        `<a class="btn btn--sm" href="${esc(r.contract_url)}" target="_blank" rel="noopener">مشاهده</a> ` +
        `<button class="btn btn--sm" data-copy-url="${esc(location.origin + r.contract_url)}" type="button">کپی لینک</button>`
      );
      tabHost.onclick = e => {
        const b = e.target.closest("[data-copy-url]");
        if (!b) return;
        navigator.clipboard?.writeText(b.dataset.copyUrl).then(() => toast("لینک قرارداد کپی شد.")).catch(() => toast("کپی انجام نشد."));
      };
    }
  };
  host.querySelector(".tabs").addEventListener("click", e => { const t = e.target.closest(".tab"); if (t) show(t.dataset.tab).catch(err => toast(err.message, true)); });
  await show(canEditTpl ? "templates" : "issued");
}

/* — discounts (20% cap for مدیر کانون + mandatory escalation > 20%) — */
async function viewDiscounts(host) {
  let statusFilter = "";
  const load = async () => {
    const data = await api.listDiscounts(statusFilter ? { status: statusFilter } : {});
    const items = data.items || [];
    const canApprove = !!data.can_approve;
    const isHigher = hasPerm("discounts_approve_higher");

    host.innerHTML =
      `<div class="card" style="margin-bottom:14px;background:#fffbeb;border-color:#fcd34d;font-size:13px">` +
      `<strong>قانون سقف تخفیف:</strong> <strong>مدیر کانون</strong> می‌تواند درخواست تخفیف ثبت کرده و تا سقف <strong>۲۰٪</strong> را به‌صورت مستقیم تأیید و اعمال کند. ` +
      `تخفیف‌های <strong>بیش از ۲۰٪</strong> منحصراً توسط نقش <strong>مسئول ناحیه ۱ (کارشناس اداری ناحیه ۱)</strong> قابل تأیید هستند و تمامی تخفیف‌های مصوب به‌صورت خودکار در گزارشات مالی محاسبه می‌شوند.` +
      `</div>` +
      `<div class="toolbar">` +
      `<label>فیلتر وضعیت<select id="discFilter">` +
      `<option value="">همه درخواست‌ها</option>` +
      Object.entries(LABELS.discount_status).map(([k, v]) => `<option value="${k}" ${statusFilter === k ? "selected" : ""}>${esc(v)}</option>`).join("") +
      `</select></label>` +
      `<span class="muted">${fa(items.length)} درخواست</span>` +
      `<span class="spacer"></span>` +
      `<button class="btn btn--primary" id="newDiscountBtn" type="button">+ ثبت درخواست تخفیف جدید</button>` +
      `<span class="badge ${canApprove ? "badge--ok" : "badge--warn"}">${isHigher ? "مسئول ناحیه ۱ (تأیید مستقیم تخفیف‌ها شامل بالای ۲۰٪)" : (canApprove ? "مدیر کانون (ثبت و تأیید مستقیم تا ۲۰٪)" : "کارشناس کانون (ثبت و ارجاع)")}</span>` +
      `</div>` +
      tableHTML([
        { label: "متقاضی", cell: r => `<strong>${esc(r.applicant_name)}</strong><div class="muted num" dir="ltr" style="font-size:12px">${esc(r.applicant_phone)}</div>` },
        {
          label: "مورد رزرو / دلیل",
          cell: r => `<strong>${esc(r.target_title || LABELS.target_type[r.target_type])}</strong>` +
            `<div class="muted" style="font-size:12px">${esc(r.reason || "—")}</div>` +
            (r.exceeds_manager_cap ? `<div style="margin-top:4px"><span class="badge badge--bad">بیش از سقف ۲۰٪ — نیازمند تأیید مسئول ناحیه ۱</span></div>` : ""),
        },
        { label: "مبلغ پایه / درخواست", cell: r => `${r.base_amount ? toman(r.base_amount) : "—"}<div class="muted" style="font-size:11px">${r.requested_percent ? `${fa(r.requested_percent)}٪` : ""}${r.requested_amount ? ` (${toman(r.requested_amount)})` : ""}</div>` },
        {
          label: "وضعیت و ارجاع",
          cell: r => statusBadge(r.status, LABELS.discount_status) +
            (r.referred_by_name ? `<div class="muted" style="font-size:11px">ارجاع: ${esc(r.referred_by_name)} (${esc(r.referred_at_jalali)})</div>` : "") +
            (r.referral_note ? `<div class="muted" style="font-size:11px">یادداشت: ${esc(r.referral_note)}</div>` : ""),
        },
        {
          label: "نتیجه نهایی",
          cell: r => r.status === "approved"
            ? `<strong style="color:#15803d">${toman(r.approved_amount)}</strong>${r.approved_percent ? ` (${fa(r.approved_percent)}٪)` : ""}` +
              (r.higher_authority_ref ? `<div class="muted" style="font-size:11px">مرجع تأیید: ${esc(r.higher_authority_ref)}</div>` : "") +
              `<div class="muted" style="font-size:11px">ثبت‌کننده: ${esc(r.reviewed_by_name)}</div>`
            : r.status === "rejected"
              ? `<span class="muted">رد توسط ${esc(r.reviewed_by_name)}</span>`
              : "<span class='muted'>در انتظار تصمیم</span>",
        },
      ], items, r => {
        const btns = [];
        if (hasPerm("discounts_refer") && r.status === "pending_review") {
          btns.push(`<button class="btn btn--sm" data-refer="${r.id}" type="button">ارجاع به مسئول ناحیه ۱</button>`);
        }
        if (canApprove && (r.status === "pending_review" || r.status === "referred_to_higher")) {
          btns.push(`<button class="btn btn--sm btn--primary" data-decide="${r.id}" type="button">بررسی و اعمال تخفیف</button>`);
        }
        return btns.join(" ") || `<span class="muted" style="font-size:12px">—</span>`;
      });

    $("#discFilter", host).onchange = e => { statusFilter = e.target.value; load().catch(err => toast(err.message, true)); };

    const newDiscBtn = $("#newDiscountBtn", host);
    if (newDiscBtn) {
      newDiscBtn.onclick = () => {
        formDialog({
          title: "ثبت درخواست تخفیف جدید",
          submitLabel: "ثبت درخواست تخفیف",
          fields: [
            { name: "target_type", label: "موضوع تخفیف", type: "select", required: true, options: [{ value: "course", label: "دوره آموزشی / ورزشی" }, { value: "hall", label: "رزرو سالن" }, { value: "stay", label: "رزرو خوابگاه" }] },
            { name: "applicant_name", label: "نام متقاضی / دانش‌آموز", required: true },
            { name: "applicant_phone", label: "شماره تماس", type: "tel", ltr: true },
            { name: "base_amount", label: "مبلغ پایه (تومان)", type: "number", required: true, min: 1 },
            { name: "requested_percent", label: "درصد تخفیف درخواستی (۰ تا ۱۰۰)", type: "number", min: 0, max: 100 },
            { name: "requested_amount", label: "یا مبلغ تخفیف (تومان)", type: "number", min: 0 },
            { name: "reason", label: "دلیل / توضیحات درخواست تخفیف", type: "textarea", full: true, rows: 2 },
          ],
          values: { target_type: "course", base_amount: 0, requested_percent: 10, requested_amount: 0 },
          onSubmit: async d => {
            const base = Number(d.base_amount || 0);
            const pct = Number(d.requested_percent || 0);
            let amt = Number(d.requested_amount || 0);
            if (amt <= 0 && pct > 0 && base > 0) amt = Math.round(base * pct / 100);
            await api.createDiscount({
              target_type: d.target_type,
              applicant_name: d.applicant_name,
              applicant_phone: d.applicant_phone || "",
              base_amount: base,
              requested_percent: pct,
              requested_amount: amt,
              reason: d.reason || "",
            });
            toast("درخواست تخفیف ثبت شد؛ اکنون می‌توانید آن را بررسی و اعمال کنید.");
            await load();
          },
        });
      };
    }

    host.onclick = e => {
      const refBtn = e.target.closest("[data-refer]");
      if (refBtn) {
        const id = Number(refBtn.dataset.refer);
        formDialog({
          title: "ارجاع درخواست تخفیف به مسئول ناحیه ۱",
          submitLabel: "ثبت ارجاع",
          fields: [
            { name: "referral_note", label: "توضیحات ارجاع برای مسئول ناحیه ۱", type: "textarea", required: true, full: true },
          ],
          onSubmit: async data => {
            await api.referDiscount(id, data);
            toast("درخواست تخفیف به مسئول ناحیه ۱ ارجاع داده شد.");
            await load();
          },
        });
        return;
      }
      const decBtn = e.target.closest("[data-decide]");
      if (decBtn) {
        const id = Number(decBtn.dataset.decide);
        const row = items.find(x => x.id === id);
        const initBase = Number(row.base_amount || 0);
        const initPct = Number(row.requested_percent || 0);
        const initAmt = initPct > 0 && initBase > 0 ? Math.round(initBase * initPct / 100) : Number(row.requested_amount || 0);
        const fields = [
          { name: "decision", label: "نتیجه بررسی", type: "select", required: true, options: [{ value: "approve", label: "تأیید و اعمال تخفیف" }, { value: "reject", label: "رد درخواست تخفیف" }] },
          { name: "base_amount", label: "مبلغ پایه (تومان)", type: "number", required: true, min: 1 },
          { name: "approved_percent", label: isHigher ? "درصد تخفیف (۰ تا ۱۰۰٪)" : "درصد تخفیف (حداکثر ۲۰٪ برای مدیر کانون)", type: "number", min: 0, max: isHigher ? 100 : 20 },
          { name: "approved_amount", label: "مبلغ تخفیف (تومان — محاسبه خودکار از درصد)", type: "number", min: 0 },
          { name: "review_note", label: "توضیحات", type: "textarea", full: true, rows: 2 },
        ];
        if (isHigher) {
          fields.splice(4, 0, { name: "higher_authority_ref", label: "شماره نامه / شناسه تأیید مسئول ناحیه ۱ (اختیاری)", full: true });
        }
        formDialog({
          title: `تصمیم‌گیری تخفیف (${row.applicant_name})`,
          submitLabel: "ثبت تصمیم",
          headerHtml: `<div id="capWarnBox" class="card" style="margin-bottom:12px;background:${isHigher ? "#ecfdf5" : "#fef2f2"};border-color:${isHigher ? "#86efac" : "#fca5a5"};font-size:12.5px">` +
            (isHigher
              ? `<strong>صلاحیت مسئول ناحیه ۱:</strong> شما مجاز به تأیید مستقیم هر درصد تخفیف (از جمله بیش از ۲۰٪) هستید.`
              : `<strong>سقف مجاز مدیر کانون:</strong> تا حداکثر <strong>۲۰٪</strong> مجاز به تأیید مستقیم هستید. برای تخفیف بیش از ۲۰٪، از دکمه «ارجاع به مسئول ناحیه ۱» استفاده کنید.`) +
            `</div>`,
          fields,
          values: {
            decision: "approve",
            base_amount: initBase,
            approved_percent: !isHigher && initPct > 20 ? 20 : initPct,
            approved_amount: !isHigher && initPct > 20 && initBase > 0 ? Math.round(initBase * 20 / 100) : initAmt,
            higher_authority_ref: row.higher_authority_ref || "",
          },
          onSubmit: async data => {
            const base = Number(data.base_amount || 0);
            const pct = Number(data.approved_percent || 0);
            const amt = Number(data.approved_amount || 0);
            const payload = {
              decision: data.decision,
              base_amount: base,
              review_note: data.review_note || "",
            };
            if (isHigher && data.higher_authority_ref) payload.higher_authority_ref = data.higher_authority_ref;
            if (data.decision === "approve") {
              if (pct > 0) {
                payload.approved_percent = pct;
                payload.approved_amount = base > 0 ? Math.round(base * pct / 100) : amt;
              } else {
                payload.approved_amount = amt;
              }
            }
            await api.decideDiscount(id, payload);
            toast("نتیجه بررسی تخفیف با موفقیت ثبت و در گزارشات مالی اعمال شد.");
            await load();
          },
        });
        // همگام‌سازی خودکار مبلغ پایه، درصد و مبلغ تخفیف هنگام تایپ برای جلوگیری از خطای تناقض
        const fEl = dlg.querySelector("form");
        if (fEl) {
          const bIn = fEl.querySelector('[name="base_amount"]');
          const pIn = fEl.querySelector('[name="approved_percent"]');
          const aIn = fEl.querySelector('[name="approved_amount"]');
          const syncFromPct = () => {
            const b = Number(bIn?.value || 0);
            const p = Number(pIn?.value || 0);
            if (b > 0 && p >= 0 && aIn) aIn.value = String(Math.round(b * p / 100));
          };
          const syncFromAmt = () => {
            const b = Number(bIn?.value || 0);
            const a = Number(aIn?.value || 0);
            if (b > 0 && a >= 0 && pIn) pIn.value = String(Math.min(100, Math.round(a * 100 / b)));
          };
          if (bIn) bIn.addEventListener("input", syncFromPct);
          if (pIn) pIn.addEventListener("input", syncFromPct);
          if (aIn) aIn.addEventListener("input", syncFromAmt);
        }
      }
    };
  };
  await load();
}

/* — payments, local POS & installments (مدیر کانون ONLY) — */
async function viewPayments(host) {
  host.innerHTML =
    `<div class="tabs" role="tablist">` +
    `<button class="tab" role="tab" data-tab="tx" aria-selected="true">تراکنش‌ها، درگاه و دستگاه پوز محلی</button>` +
    `<button class="tab" role="tab" data-tab="inst" aria-selected="false">مدیریت اقساط و سررسیدها</button>` +
    `</div><div id="payTabHost"></div>`;
  const tabHost = $("#payTabHost", host);

  const show = async tab => {
    host.querySelectorAll(".tab").forEach(t => t.setAttribute("aria-selected", String(t.dataset.tab === tab)));
    tabHost.onclick = null;
    if (tab === "tx") {
      const data = await api.listPayments();
      const items = data.items || [];
      const canWriteFin = !hasPerm("read_only_oversight");
      tabHost.innerHTML =
        `<div class="toolbar"><span class="muted">${fa(items.length)} تراکنش مالی</span><span class="spacer"></span>` +
        (canWriteFin
          ? `<button class="btn" id="newPosBtn" type="button">+ ثبت پرداخت دستگاه پوز محلی (POS)</button> ` +
            `<button class="btn btn--primary" id="newTxBtn" type="button">+ ثبت تراکنش / قسط‌بندی جدید</button>`
          : `<span class="badge badge--warn">دسترسی نظارتی (فقط خواندنی)</span>`) +
        `</div>` +
        tableHTML([
          { label: "کد پیگیری / عنوان", cell: r => `<strong dir="ltr" class="num">${esc(r.tracking_code)}</strong><div class="muted" style="font-size:12px">${esc(r.title || LABELS.target_type[r.target_type])}</div>${r.pos_trace_no ? `<div class="muted" style="font-size:11px">پیگیری پوز: ${esc(r.pos_trace_no)}</div>` : ""}` },
          { label: "پرداخت‌کننده", cell: r => `<strong>${esc(r.payer_name || "—")}</strong><div class="muted num" dir="ltr" style="font-size:12px">${esc(r.payer_phone || "")}</div>` },
          { label: "مبلغ کل / تخفیف", cell: r => `${toman(r.final_amount)}${r.discount_amount ? `<div class="muted" style="font-size:11px">تخفیف: ${toman(r.discount_amount)}</div>` : ""}` },
          { label: "وصولی / مانده", cell: r => `<strong style="color:#15803d">${toman(r.paid_amount)}</strong><div class="muted" style="font-size:11px">مانده: ${toman(r.remaining_amount)}</div>` },
          { label: "روش / وضعیت", cell: r => `${statusBadge(r.status, LABELS.payment_status)}<div class="muted" style="font-size:11px;margin-top:3px">${esc(LABELS.payment_method[r.payment_method] || r.payment_method)}${r.installments_count ? ` (${fa(r.installments_count)} قسط)` : ""}</div>` },
          { label: "تاریخ ثبت (شمسی)", cell: r => esc(r.created_at_jalali || "—") },
        ], items, r => {
          if (!canWriteFin) return `<span class="muted" style="font-size:12px">نظارتی</span>`;
          return (r.remaining_amount > 0 && r.installments_count === 0
            ? `<button class="btn btn--sm" data-split="${r.id}" type="button">قسط‌بندی</button> `
            : "") +
          (r.status !== "paid"
            ? `<button class="btn btn--sm btn--primary" data-mark-paid="${r.id}" type="button">تسویه کامل</button>`
            : `<span class="muted" style="font-size:12px">تسویه شده</span>`);
        });

      if ($("#newPosBtn", tabHost)) $("#newPosBtn", tabHost).onclick = () => openPosPaymentDialog(() => show("tx"));
      if ($("#newTxBtn", tabHost)) $("#newTxBtn", tabHost).onclick = () => {
        formDialog({
          title: "ثبت تراکنش مالی یا قسط‌بندی جدید",
          submitLabel: "ثبت تراکنش",
          fields: [
            { name: "title", label: "شرح درآمد / عنوان", required: true, full: true },
            { name: "target_type", label: "منبع درآمد", type: "select", required: true, options: Object.entries(LABELS.target_type).map(([value, label]) => ({ value, label })) },
            { name: "payer_name", label: "نام پرداخت‌کننده / متقاضی", required: true },
            { name: "payer_phone", label: "شماره تماس", ltr: true },
            { name: "base_amount", label: "مبلغ پایه (تومان)", type: "number", required: true, min: 0 },
            { name: "discount_amount", label: "تخفیف (تومان)", type: "number", min: 0 },
            { name: "paid_amount", label: "مبلغ پیش‌پرداخت / پرداخت‌شده (تومان)", type: "number", min: 0 },
            { name: "payment_method", label: "روش پرداخت", type: "select", required: true, options: Object.entries(LABELS.payment_method).map(([value, label]) => ({ value, label })) },
            { name: "installments_count", label: "تعداد اقساط (در صورت قسطی بودن)", type: "number", min: 0, hint: "برای غیرقسطی ۰ بگذارید." },
            { name: "first_due_date", label: "تاریخ سررسید اولین قسط (شمسی)", type: "date" },
            { name: "note", label: "توضیحات", type: "textarea", full: true, rows: 2 },
          ],
          values: { target_type: "hall", payment_method: "installment", discount_amount: 0, paid_amount: 0, installments_count: 0, first_due_date: todayISO() },
          onSubmit: async d => {
            await api.createPayment({
              ...d,
              base_amount: Number(d.base_amount || 0),
              discount_amount: Number(d.discount_amount || 0),
              paid_amount: Number(d.paid_amount || 0),
              installments_count: Number(d.installments_count || 0),
            });
            toast("تراکنش مالی با موفقیت ثبت شد.");
            await show("tx");
          },
        });
      };

      tabHost.onclick = async e => {
        const splitBtn = e.target.closest("[data-split]");
        if (splitBtn) {
          const id = Number(splitBtn.dataset.split);
          formDialog({
            title: "قسط‌بندی مانده بدهی (ویژه مدیر کانون)",
            submitLabel: "ایجاد برنامه اقساط",
            fields: [
              { name: "count", label: "تعداد اقساط", type: "number", required: true, min: 1 },
              { name: "first_due_date", label: "تاریخ سررسید اولین قسط (شمسی)", type: "date", required: true },
              { name: "interval_days", label: "فاصله بین اقساط (روز)", type: "number", required: true, min: 1 },
            ],
            values: { count: 3, first_due_date: todayISO(), interval_days: 30 },
            onSubmit: async d => {
              await api.createInstallments(id, { count: Number(d.count), first_due_date: d.first_due_date, interval_days: Number(d.interval_days) });
              toast("برنامه اقساط با موفقیت ایجاد شد.");
              await show("inst");
            },
          });
          return;
        }
        const paidBtn = e.target.closest("[data-mark-paid]");
        if (paidBtn) {
          const id = Number(paidBtn.dataset.markPaid);
          const row = items.find(x => x.id === id);
          if (await confirmBox(`کل مبلغ ${toman(row.final_amount)} به عنوان پرداخت‌شده ثبت شود؟`, "تأیید تسویه")) {
            await api.updatePayment(id, { paid_amount: row.final_amount, status: "paid" });
            toast("تراکنش به عنوان تسویه‌شده ثبت شد.");
            await show("tx");
          }
        }
      };
    } else {
      let instFilter = "";
      const loadInst = async () => {
        const data = await api.listInstallments(instFilter ? { status: instFilter } : {});
        const items = data.items || [];
        tabHost.innerHTML =
          `<div class="toolbar">` +
          `<label>وضعیت قسط<select id="instFilter"><option value="">همه اقساط</option>` +
          `<option value="pending" ${instFilter === "pending" ? "selected" : ""}>در انتظار سررسید</option>` +
          `<option value="overdue" ${instFilter === "overdue" ? "selected" : ""}>معوق (سررسید گذشته)</option>` +
          `<option value="paid" ${instFilter === "paid" ? "selected" : ""}>پرداخت شده</option>` +
          `</select></label><span class="muted">${fa(items.length)} قسط</span></div>` +
          tableHTML([
            { label: "شماره قسط / پرونده", cell: r => `<strong>قسط ${fa(r.installment_number)}</strong><div class="muted" style="font-size:12px">${esc(r.title || r.tracking_code_tx)}</div>` },
            { label: "پرداخت‌کننده", cell: r => `<strong>${esc(r.payer_name || "—")}</strong><div class="muted num" dir="ltr" style="font-size:12px">${esc(r.payer_phone || "")}</div>` },
            { label: "مبلغ قسط", cell: r => `<strong>${toman(r.amount)}</strong>` },
            { label: "تاریخ سررسید (شمسی)", cell: r => `<strong>${esc(r.due_date_jalali || faDate(r.due_date))}</strong>${r.paid_date_jalali ? `<div class="muted" style="font-size:11px">پرداخت: ${esc(r.paid_date_jalali)}</div>` : ""}` },
            { label: "وضعیت قسط", cell: r => statusBadge(r.status, LABELS.installment_status) },
          ], items, r => {
            const canWriteInst = !hasPerm("read_only_oversight");
            if (r.status === "paid") return `<span class="muted" style="font-size:12px">${esc(r.tracking_code || "تسویه شده")}</span>`;
            if (!canWriteInst) return `<span class="muted" style="font-size:12px">نظارتی</span>`;
            return `<button class="btn btn--sm btn--primary" data-pay-inst="${r.id}" type="button">ثبت پرداخت قسط</button> ` +
              (hasPerm("sms") ? `<button class="btn btn--sm" data-remind-inst="${r.id}" type="button">پیامک یادآوری</button>` : "");
          });

        $("#instFilter", tabHost).onchange = e => { instFilter = e.target.value; loadInst().catch(err => toast(err.message, true)); };
        tabHost.onclick = async e => {
          const pBtn = e.target.closest("[data-pay-inst]");
          if (pBtn) {
            const id = Number(pBtn.dataset.payInst);
            formDialog({
              title: "ثبت پرداخت قسط",
              submitLabel: "ثبت پرداخت",
              fields: [
                { name: "paid_date", label: "تاریخ پرداخت (شمسی)", type: "date", required: true },
                { name: "tracking_code", label: "شماره پیگیری / فیش بانکی", ltr: true },
                { name: "note", label: "یادداشت", type: "textarea", full: true, rows: 2 },
              ],
              values: { paid_date: todayISO() },
              onSubmit: async d => {
                await api.markInstallmentPaid(id, d);
                toast("پرداخت قسط ثبت شد.");
                await loadInst();
              },
            });
            return;
          }
          const rBtn = e.target.closest("[data-remind-inst]");
          if (rBtn) {
            const id = Number(rBtn.dataset.remindInst);
            try {
              const res = await api.remindInstallment(id);
              toast(res.message || "پیامک یادآوری سررسید قسط ارسال شد.");
            } catch (err) { toast(err.message, true); }
          }
        };
      };
      await loadInst();
    }
  };
  host.querySelector(".tabs").addEventListener("click", e => { const t = e.target.closest(".tab"); if (t) show(t.dataset.tab).catch(err => toast(err.message, true)); });
  await show("tx");
}

/* — SMS panel — */
async function viewSms(host) {
  host.innerHTML =
    `<div class="tabs" role="tablist">` +
    `<button class="tab" role="tab" data-tab="logs" aria-selected="true">تاریخچه پیامک‌ها</button>` +
    `<button class="tab" role="tab" data-tab="send" aria-selected="false">ارسال پیامک (تکی / گروهی)</button>` +
    `<button class="tab" role="tab" data-tab="templates" aria-selected="false">قالب‌های پیامک خودکار</button>` +
    `</div><div id="smsTabHost"></div>`;
  const tabHost = $("#smsTabHost", host);

  const show = async tab => {
    host.querySelectorAll(".tab").forEach(t => t.setAttribute("aria-selected", String(t.dataset.tab === tab)));
    tabHost.onclick = null;
    if (tab === "logs") {
      const data = await api.listSms();
      const items = data.items || [];
      tabHost.innerHTML =
        `<div class="toolbar"><span class="badge">سرویس پیامک فعال: ${esc(data.provider || "sandbox")}</span><span class="muted">${fa(items.length)} پیامک ثبت‌شده</span></div>` +
        tableHTML([
          { label: "گیرنده", cell: r => `<strong>${esc(r.recipient_name || "—")}</strong><div class="muted num" dir="ltr" style="font-size:12px">${esc(r.recipient_phone)}</div>` },
          { label: "متن پیامک", cell: r => `<div style="max-width:380px;font-size:13px">${esc(r.message)}</div>` },
          { label: "رویداد", cell: r => `<span class="badge">${esc(r.event_type || "manual")}</span>` },
          { label: "وضعیت", cell: r => statusBadge(r.status, LABELS.sms_status) },
          { label: "زمان ارسال (شمسی)", cell: r => esc(r.created_at_jalali || "—") },
        ], items);
    } else if (tab === "send") {
      const courses = await api.list("courses");
      tabHost.innerHTML =
        `<section class="card"><h2 style="margin-bottom:12px">ارسال پیامک به والدین و متقاضیان</h2>` +
        `<form id="smsSendForm" class="form-grid">` +
        `<label>نوع ارسال<select name="mode" id="smsMode">` +
        `<option value="single">ارسال تکی (به یک شماره موبایل)</option>` +
        `<option value="course">ارسال گروهی به والدین یک دوره</option>` +
        `<option value="all_users">ارسال همگانی به همه کاربران ثبت‌شده</option>` +
        `</select></label>` +
        `<label id="smsPhoneWrap">شماره موبایل گیرنده<input name="phone" dir="ltr" placeholder="09123456789"></label>` +
        `<label id="smsCourseWrap" hidden>انتخاب دوره<select name="course_id">${courses.map(c => `<option value="${c.id}">${esc(c.title)}</option>`).join("")}</select></label>` +
        `<label class="full">متن پیامک *<textarea name="message" rows="4" required placeholder="متن پیامک را وارد کنید…"></textarea></label>` +
        `<div class="full"><button class="btn btn--primary" type="submit">ارسال پیامک</button> <span id="smsFeedback" class="muted" style="margin-right:10px"></span></div>` +
        `</form></section>`;
      const modeSel = $("#smsMode", tabHost);
      const syncMode = () => {
        $("#smsPhoneWrap", tabHost).hidden = modeSel.value !== "single";
        $("#smsCourseWrap", tabHost).hidden = modeSel.value !== "course";
      };
      modeSel.onchange = syncMode;
      syncMode();
      $("#smsSendForm", tabHost).onsubmit = async e => {
        e.preventDefault();
        const fd = Object.fromEntries(new FormData(e.target));
        const fb = $("#smsFeedback", tabHost);
        fb.textContent = "در حال ارسال…";
        try {
          const res = await api.sendSms({
            mode: fd.mode,
            phone: fd.phone,
            course_id: fd.course_id ? Number(fd.course_id) : undefined,
            message: fd.message,
          });
          fb.textContent = res.message || "پیامک ارسال شد.";
          toast(res.message || "پیامک ارسال شد.");
          e.target.reset();
          syncMode();
        } catch (err) {
          fb.textContent = err.message;
          toast(err.message, true);
        }
      };
    } else {
      const data = await api.listSmsTemplates();
      const items = data.items || [];
      tabHost.innerHTML = tableHTML([
        { label: "کد رویداد", cell: r => `<code dir="ltr">${esc(r.code)}</code>` },
        { label: "عنوان", cell: r => `<strong>${esc(r.title)}</strong>` },
        { label: "متن قالب پیامک", cell: r => `<div style="max-width:400px;font-size:13px">${esc(r.body)}</div>` },
        { label: "وضعیت", cell: activeBadge },
      ], items, r => `<button class="btn btn--sm" data-edit-tpl="${r.id}" type="button">ویرایش</button>`);
      tabHost.onclick = e => {
        const b = e.target.closest("[data-edit-tpl]");
        if (!b) return;
        const row = items.find(x => x.id === Number(b.dataset.editTpl));
        formDialog({
          title: `ویرایش قالب پیامک: ${row.title}`,
          fields: [
            { name: "title", label: "عنوان قالب", required: true, full: true },
            { name: "body", label: "متن پیامک", type: "textarea", required: true, full: true, rows: 4 },
            { name: "is_active", label: "فعال", type: "checkbox" },
          ],
          values: row,
          onSubmit: async d => {
            await api.updateSmsTemplate(row.id, d);
            toast("قالب پیامک ذخیره شد.");
            await show("templates");
          },
        });
      };
    }
  };
  host.querySelector(".tabs").addEventListener("click", e => { const t = e.target.closest(".tab"); if (t) show(t.dataset.tab).catch(err => toast(err.message, true)); });
  await show("logs");
}

/* — attendance — */
async function viewAttendance(host) {
  const allCourses = await api.list("courses");
  const courses = allCourses.filter(c => c.is_active || c.enrolled > 0);
  if (!courses.length) {
    host.innerHTML = `<div class="card empty">ابتدا یک دوره فعال در بخش «مدیریت دوره‌ها» تعریف کنید.</div>`;
    return;
  }

  const preferredId = window.__preferredAttendanceCourseId;
  delete window.__preferredAttendanceCourseId;
  const defaultCourse =
    courses.find(c => String(c.id) === String(preferredId)) ||
    courses.find(c => Number(c.enrolled) > 0) ||
    courses[0];

  host.innerHTML =
    `<div class="toolbar">` +
    `<label style="min-width:260px">انتخاب کلاس / دوره<select id="atCourse">${courses.map(c => `<option value="${c.id}" ${c.id === defaultCourse.id ? "selected" : ""}>${esc(c.title)} (${fa(c.enrolled)} دانش‌آموز ثبت‌نامی)</option>`).join("")}</select></label>` +
    `<label>تاریخ جلسه (شمسی)<input id="atDate" type="date" value="${todayISO()}"></label>` +
    `</div><div id="atBody"></div>`;

  attachJalaliIn(host);
  const body = $("#atBody", host);
  const load = async () => {
    const courseId = Number($("#atCourse", host).value), date = $("#atDate", host).value;
    if (!date) return;
    body.innerHTML = `<div class="card muted">در حال بارگذاری لیست حضور و غیاب کلاس…</div>`;
    try {
      const recs = await api.getAttendance(courseId, date);
      if (!recs.length) {
        body.innerHTML = `<div class="card empty">هنوز دانش‌آموزی در این دوره ثبت‌نام نکرده است.</div>`;
        return;
      }
      body.innerHTML =
        `<div class="toolbar">` +
        `<button class="btn" id="allPresent" type="button">همه حاضر</button>` +
        `<span class="muted" id="atCount"></span>` +
        `<span class="spacer"></span>` +
        `<button class="btn btn--primary" id="atSave" type="button">ذخیره حضور و غیاب</button>` +
        `</div>` +
        `<div class="table-wrap"><table><thead><tr>` +
        `<th>#</th><th>نام و نام خانوادگی دانش‌آموز</th><th>کد ملی</th><th>شماره تماس والدین</th><th>پایه تحصیلی / مدرسه</th><th>وضعیت حضور</th>` +
        `</tr></thead><tbody>` +
        recs.map((r, i) =>
          `<tr data-s="${r.student}">` +
          `<td class="num">${fa(i + 1)}</td>` +
          `<td><strong>${esc(r.full_name || r.name)}</strong>${r.note ? `<div class="muted" style="font-size:11px">${esc(r.note)}</div>` : ""}</td>` +
          `<td class="num" dir="ltr">${esc(r.national_code || "—")}</td>` +
          `<td class="num" dir="ltr">${esc(r.phone || "—")}</td>` +
          `<td>${esc(r.grade || "—")}${r.school_name ? `<div class="muted" style="font-size:12px">${esc(r.school_name)}</div>` : ""}</td>` +
          `<td><div class="seg" role="radiogroup" aria-label="وضعیت ${esc(r.full_name || r.name)}">` +
          [["present", "p", "حاضر"], ["late", "l", "تأخیر"], ["absent", "a", "غایب"]].map(([v, cls, lab]) =>
            `<input type="radio" id="r${r.student}${v}" name="s${r.student}" value="${v}" ${(r.status || "present") === v ? "checked" : ""}><label class="${cls}" for="r${r.student}${v}">${lab}</label>`
          ).join("") +
          `</div></td></tr>`
        ).join("") +
        `</tbody></table></div>`;

      const tally = () => {
        const n = k => body.querySelectorAll(`input[value="${k}"]:checked`).length;
        $("#atCount", body).textContent = `کل دانش‌آموزان کلاس: ${fa(recs.length)} نفر · حاضر: ${fa(n("present"))} · تأخیر: ${fa(n("late"))} · غایب: ${fa(n("absent"))}`;
      };
      tally();
      body.addEventListener("change", tally);
      $("#allPresent", body).onclick = () => {
        body.querySelectorAll('input[value="present"]').forEach(i => { i.checked = true; });
        tally();
      };
      $("#atSave", body).onclick = async () => {
        const records = [];
        body.querySelectorAll("tbody tr").forEach(tr => {
          const c = tr.querySelector("input:checked");
          if (c) records.push({ student: Number(tr.dataset.s), status: c.value });
        });
        if (!records.length) { toast("وضعیتی انتخاب نشده است.", true); return; }
        try {
          await api.saveAttendance(courseId, date, records);
          toast("حضور و غیاب کلاس با موفقیت ذخیره شد.");
        } catch (err) { toast(err.message, true); }
      };
    } catch (err) {
      body.innerHTML = `<div class="card"><p class="form-error">${esc(err.message)}</p></div>`;
    }
  };
  $("#atCourse", host).addEventListener("change", load);
  $("#atDate", host).addEventListener("change", load);
  await load();
}

/* — overview (includes read-only financial summary for کارشناس "فقط در حد اطلاع") — */
const kpi = (label, value, sub) => `<div class="card kpi"><div class="kpi__label">${esc(label)}</div><div class="kpi__value num">${value}</div>${sub ? `<div class="kpi__sub">${sub}</div>` : ""}</div>`;

function dailyChart(daily) {
  return `<div class="cols-chart" role="img" aria-label="نمودار نرخ حضور ۱۴ روز اخیر">` + (daily || []).map(d => {
    const h = d.rate == null ? 4 : Math.max(4, d.rate);
    const labelDay = d.date_jalali ? d.date_jalali.slice(-2) : faDate(d.date).slice(0, 2);
    return `<div class="col" title="${esc(d.date_jalali || faDate(d.date))}: ${d.rate == null ? "بدون ثبت" : fa(d.rate) + "٪"}"><small>${d.rate == null ? "" : fa(d.rate)}</small><i class="${d.rate == null ? "none" : ""}" style="height:${h}%"></i><small>${esc(labelDay)}</small></div>`;
  }).join("") + `</div>`;
}

async function viewOverview(host) {
  const [r, finSum] = await Promise.all([
    api.reports({ period: "all" }),
    hasPerm("financial_summary") && !hasPerm("financial_reports") ? api.financialSummary().catch(() => null) : Promise.resolve(null),
  ]);
  const t = r.totals;
  const occPct = t.accommodation_capacity ? Math.round(t.accommodation_occupied * 100 / t.accommodation_capacity) : 0;
  const pendingTotal = Number(t.pending_stays || 0) + Number(t.pending_bookings || 0);

  const expertNotice = finSum
    ? `<section class="card" style="margin-bottom:14px"><h2>خلاصه وضعیت مالی (فقط در حد اطلاع کارشناس)</h2>` +
      `<div class="grid kpis" style="margin-top:8px">` +
      kpi("رزرو سالن تسویه‌شده", fa(finSum.paid_bookings), `${fa(finSum.unpaid_bookings)} مورد در انتظار پرداخت`) +
      kpi("رزرو خوابگاه تسویه‌شده", fa(finSum.paid_stays), `${fa(finSum.unpaid_stays)} مورد در انتظار پرداخت`) +
      kpi("تخفیف‌های در انتظار بررسی", fa(finSum.pending_discounts), "تصمیم‌گیری توسط مدیر کانون / مسئولان بالاتر") +
      `</div></section>`
    : "";

  host.innerHTML =
    `<div class="grid kpis">` +
    kpi("کاربران", fa(t.students), "دانش‌آموز و عضو") +
    kpi("دوره‌های فعال", fa(t.courses), `${fa(t.enrollments)} ثبت‌نام · ${fa(t.courses_completed || 0)} برگزارشده`) +
    kpi("مربیان فعال", fa(t.instructors), "مربیان کانون") +
    kpi("اشغال خوابگاه", fa(occPct) + "٪", `${fa(t.accommodation_occupied)} از ${fa(t.accommodation_capacity)} نفر`) +
    kpi("درخواست‌های در انتظار", fa(pendingTotal), `${fa(t.pending_stays || 0)} خوابگاه · ${fa(t.pending_bookings || 0)} سالن · ${fa(t.pending_discounts || 0)} تخفیف`) +
    `</div>` +
    expertNotice +
    `<div class="grid cols-2"><section class="card"><h2>نرخ حضور ۱۴ روز اخیر</h2>${dailyChart(r.daily_attendance)}</section>` +
    `<section class="card"><h2>پرشدن ظرفیت دوره‌ها</h2><div class="row-bars">` +
    (r.courses.filter(c => !c.is_deleted).slice(0, 10).map(c => `<div><div class="top"><span>${esc(c.title)}</span><span class="muted num">${fa(c.enrolled)} / ${fa(c.capacity)}</span></div>${bar(c.enrolled, c.capacity)}</div>`).join("") || '<div class="empty">هنوز دوره‌ای در پنل ثبت نشده است.</div>') +
    `</div></section></div>`;
}

/* — upgraded annual & monthly reports (including inactive & deleted courses + sessions held + financial performance) — */
function printOperationalReport(r, canFin) {
  const t = r.totals || {};
  const f = r.filter || {};
  const win = window.open("", "_blank");
  if (!win) { toast("لطفاً اجازه باز شدن پنجره چاپ (Popup) را فعال کنید.", true); return; }
  const html = `<!doctype html><html lang="fa" dir="rtl"><head><meta charset="utf-8"><title>گزارش جامع عملکردی کانون — ${esc(f.label || "")}</title>
  <style>body{font-family:Tahoma,Vazirmatn,sans-serif;padding:24px;color:#0f172a;line-height:1.75}h1,h2{margin:16px 0 8px;color:#101b35}table{width:100%;border-collapse:collapse;margin:10px 0 16px;font-size:12.5px}th,td{border:1px solid #cbd5e1;padding:6px 8px;text-align:right}th{background:#f1f5f9}.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:12px 0}.box{border:1px solid #cbd5e1;border-radius:8px;padding:10px}.lbl{font-size:11.5px;color:#475569}.val{font-size:16px;font-weight:700}@media print{button{display:none}}</style>
  </head><body>
  <button onclick="window.print()" style="padding:8px 16px;margin-bottom:14px;cursor:pointer">چاپ / ذخیره به صورت PDF</button>
  <h1>گزارش جامع عملکردی کانون دانش‌آموزی</h1>
  <div>بازه گزارش: <strong>${esc(f.label || "همه زمان‌ها")}</strong> | تاریخ تهیه: <strong>${esc(faDate(todayISO()))}</strong></div>
  <div class="grid">
    <div class="box"><div class="lbl">کل دوره‌ها (شامل آرشیو)</div><div class="val">${fa(t.courses_all || 0)}</div></div>
    <div class="box"><div class="lbl">کل ثبت‌نامی‌ها</div><div class="val">${fa(t.enrollments || 0)}</div></div>
    <div class="box"><div class="lbl">کل جلسات برگزارشده</div><div class="val">${fa(t.sessions_held_total || 0)} جلسه</div></div>
    <div class="box"><div class="lbl">رزرو سالن / خوابگاه</div><div class="val">${fa(t.hall_bookings_total || 0)} / ${fa(t.stays_total || 0)}</div></div>
  </div>
  <h2>عملکرد مربیان در بازه انتخابی</h2>
  <table><thead><tr><th>نام مربی</th><th>نوع همکاری</th><th>تعداد دوره</th><th>عناوین دوره‌ها</th><th>مجموع دانش‌آموز</th><th>مجموع جلسات</th><th>نرخ حضور</th></tr></thead><tbody>
  ${(r.instructors_performance || []).map(i => `<tr><td><strong>${esc(i.full_name)}</strong></td><td>${esc(i.employment_type_label)}</td><td>${fa(i.courses_count)}</td><td>${esc((i.course_titles || []).join("، ") || "—")}</td><td>${fa(i.total_students)}</td><td>${fa(i.total_sessions)}</td><td>${i.attendance_rate != null ? fa(i.attendance_rate) + "٪" : "—"}</td></tr>`).join("")}
  </tbody></table>
  <h2>آمار کامل دوره‌ها (شامل فعال، غیرفعال و حذف‌شده)</h2>
  <table><thead><tr><th>عنوان دوره</th><th>مربی</th><th>وضعیت</th><th>ثبت‌نامی / ظرفیت</th><th>جلسات</th><th>نرخ حضور</th>${canFin ? "<th>وصولی</th>" : ""}</tr></thead><tbody>
  ${(r.courses || []).map(c => `<tr><td>${esc(c.title)}</td><td>${esc(c.instructor_name || "—")}</td><td>${esc(LABELS.course_status[c.course_status] || c.course_status)}</td><td>${fa(c.enrolled)} از ${fa(c.capacity)}</td><td>${fa(c.sessions_held || 0)}</td><td>${c.attendance_rate != null ? fa(c.attendance_rate) + "٪" : "—"}</td>${canFin ? `<td>${toman(c.financial_collected || 0)}</td>` : ""}</tr>`).join("")}
  </tbody></table>
  </body></html>`;
  win.document.write(html);
  win.document.close();
}

async function viewReports(host) {
  const canFin = hasPerm("financial_reports");
  const state = { period: "annual", year: "", month: "", from: "", to: "", category: "all", delivery_mode: "all", course_state: "all", instructor_id: "" };

  const load = async () => {
    const r = await api.reports(state);
    const t = r.totals || {};
    const f = r.filter || {};
    if (!state.year && f.current_jalali_year) state.year = String(f.current_jalali_year);
    if (!state.month && f.current_jalali_month) state.month = String(f.current_jalali_month);
    const years = [];
    const curY = Number(f.current_jalali_year || 1405);
    for (let y = curY + 1; y >= curY - 4; y--) years.push(y);

    const courseCols = [
      { label: "عنوان دوره", cell: c => `<strong>${esc(c.title)}</strong>${c.is_deleted ? ` <span class="badge badge--bad">حذف‌شده</span>` : (!c.is_active ? ` <span class="badge badge--warn">غیرفعال</span>` : "")}` },
      { label: "مربی دوره", cell: c => esc(c.instructor_name || "—") },
      { label: "دسته / شیوه", cell: c => `${esc(LABELS.category[c.category] || c.category)} · ${esc(LABELS.delivery_mode[c.delivery_mode] || c.delivery_mode)}` },
      { label: "وضعیت", cell: c => statusBadge(c.course_status, LABELS.course_status) },
      { label: "ثبت‌نامی / ظرفیت", cell: c => `<strong>${fa(c.enrolled)}</strong> از ${fa(c.capacity)}` },
      { label: "جلسات برگزارشده", cell: c => `<strong>${fa(c.sessions_held || 0)}</strong> جلسه${c.attendance_rate != null ? `<div class="muted" style="font-size:11px">حضور: ${fa(c.attendance_rate)}٪</div>` : ""}` },
    ];
    if (canFin) {
      courseCols.push({
        label: "عملکرد مالی دوره",
        cell: c => `<strong>${toman(c.financial_collected || 0)}</strong><div class="muted" style="font-size:11px">شهریه مورد انتظار: ${toman(c.expected_tuition || 0)}${c.financial_discounts ? ` · تخفیف: ${toman(c.financial_discounts)}` : ""}</div>`,
      });
    }
    courseCols.push({ label: "تاریخ ایجاد (شمسی)", cell: c => esc(c.created_at_jalali || "—") });

    const instPerfCols = [
      { label: "نام مربی", cell: i => `<strong>${esc(i.full_name)}</strong>${i.specialty ? `<div class="muted" style="font-size:11px">${esc(i.specialty)}</div>` : ""}` },
      { label: "نوع همکاری", cell: i => `<span class="badge ${i.employment_type === "official_moe" ? "badge--ok" : "badge--warn"}">${esc(i.employment_type_label)}</span>` },
      { label: "تعداد دوره", cell: i => `<strong>${fa(i.courses_count)}</strong> دوره${i.deleted_courses_count ? `<div class="muted" style="font-size:11px">حذف‌شده: ${fa(i.deleted_courses_count)}</div>` : ""}` },
      { label: "عناوین دوره‌ها", cell: i => `<span style="font-size:12px">${esc((i.course_titles || []).join("، ") || "بدون دوره در این بازه")}</span>` },
      { label: "مجموع دانش‌آموز", cell: i => `<strong>${fa(i.total_students)}</strong> نفر` },
      { label: "جلسات برگزارشده", cell: i => `<strong>${fa(i.total_sessions)}</strong> جلسه` },
      { label: "نرخ حضور", cell: i => i.attendance_rate != null ? `<strong>${fa(i.attendance_rate)}٪</strong>` : "—" },
    ];
    if (canFin) {
      instPerfCols.push({ label: "وصولی کل", cell: i => `<strong>${toman(i.financial_collected || 0)}</strong>` });
    }

    host.innerHTML =
      `<section class="card" style="margin-bottom:14px">` +
      `<div class="toolbar" style="flex-wrap:wrap;gap:10px">` +
      `<label>بازه گزارش<select id="repPeriod">` +
      `<option value="all" ${state.period === "all" ? "selected" : ""}>همه زمان‌ها (آرشیو کل)</option>` +
      `<option value="annual" ${state.period === "annual" ? "selected" : ""}>سالانه (شمسی)</option>` +
      `<option value="monthly" ${state.period === "monthly" ? "selected" : ""}>ماهانه (شمسی)</option>` +
      `<option value="range" ${state.period === "range" ? "selected" : ""}>بازه زمانی دلخواه</option>` +
      `</select></label>` +
      `<label ${state.period === "all" || state.period === "range" ? "hidden" : ""}>سال شمسی<select id="repYear">${years.map(y => `<option value="${y}" ${String(state.year) === String(y) ? "selected" : ""}>${fa(y)}</option>`).join("")}</select></label>` +
      `<label ${state.period !== "monthly" ? "hidden" : ""}>ماه شمسی<select id="repMonth">${JALALI_MONTHS.map(m => `<option value="${m.value}" ${String(state.month) === String(m.value) ? "selected" : ""}>${m.label}</option>`).join("")}</select></label>` +
      `<label ${state.period !== "range" ? "hidden" : ""}>از تاریخ<input id="repFrom" type="date" value="${esc(state.from)}"></label>` +
      `<label ${state.period !== "range" ? "hidden" : ""}>تا تاریخ<input id="repTo" type="date" value="${esc(state.to)}"></label>` +
      `<label>فیلتر مربی<select id="repInst"><option value="">همه مربیان</option>${(r.instructors_list || []).map(i => `<option value="${i.id}" ${String(state.instructor_id) === String(i.id) ? "selected" : ""}>${esc(i.full_name)}</option>`).join("")}</select></label>` +
      `<label>دسته دوره<select id="repCat"><option value="all">همه دسته‌ها</option><option value="educational" ${state.category === "educational" ? "selected" : ""}>آموزشی</option><option value="sports" ${state.category === "sports" ? "selected" : ""}>ورزشی</option></select></label>` +
      `<label>شیوه برگزاری<select id="repMode"><option value="all">همه</option><option value="in_person" ${state.delivery_mode === "in_person" ? "selected" : ""}>حضوری</option><option value="online" ${state.delivery_mode === "online" ? "selected" : ""}>آنلاین</option></select></label>` +
      `<label>وضعیت دوره (آرشیو)<select id="repState">` +
      `<option value="all" ${state.course_state === "all" ? "selected" : ""}>همه (حتی غیرفعال و حذف‌شده)</option>` +
      `<option value="active" ${state.course_state === "active" ? "selected" : ""}>فقط فعال</option>` +
      `<option value="completed" ${state.course_state === "completed" ? "selected" : ""}>برگزار شده</option>` +
      `<option value="deleted" ${state.course_state === "deleted" ? "selected" : ""}>حذف شده (آرشیو)</option>` +
      `</select></label>` +
      `<button class="btn btn--primary" id="repApply" type="button">اعمال فیلتر</button>` +
      `<button class="btn" id="repCsv" type="button">خروجی CSV دوره‌ها</button>` +
      `<button class="btn" id="repInstCsv" type="button">خروجی CSV مربیان</button>` +
      `<button class="btn btn--primary" id="repPrint" type="button">چاپ / PDF رسمی</button>` +
      `</div>` +
      `<div class="muted" style="font-size:12px;margin-top:6px">بازه فعال: <strong>${esc(f.label || "")}</strong> — شامل آمار کامل دوره‌ها (حتی غیرفعال و حذف‌شده)، عملکرد تک‌تک مربیان، جلسات برگزارشده، رزروها، قراردادها و گزارش شفاف فعالیت‌ها.</div>` +
      `</section>` +
      `<div class="grid kpis">` +
      kpi("کل دوره‌های بازه", fa(t.courses_all || 0), `فعال: ${fa(t.courses || 0)} · برگزارشده: ${fa(t.courses_completed || 0)} · غیرفعال: ${fa(t.courses_inactive || 0)} · حذف‌شده: ${fa(t.courses_deleted || 0)}`) +
      kpi("ثبت‌نامی‌ها و جلسات", fa(t.enrollments || 0) + " ثبت‌نام", `مجموع جلسات: ${fa(t.sessions_held_total || 0)} · میانگین حضور: ${t.attendance_rate_avg != null ? fa(t.attendance_rate_avg) + "٪" : "—"}`) +
      kpi("رزرو سالن و خوابگاه", `${fa(t.hall_bookings_total || 0)} سالن · ${fa(t.stays_total || 0)} خوابگاه`, `تأییدشده: ${fa((t.hall_bookings_approved || 0) + (t.stays_approved || 0))} · در انتظار: ${fa((t.pending_bookings || 0) + (t.pending_stays || 0))}`) +
      kpi("قراردادها و پیامک‌ها", fa(t.contracts_signed || 0) + " قرارداد امضاشده", `کل قراردادها: ${fa(t.contracts_total || 0)} · پیامک ارسالی: ${fa(t.sms_sent || 0)}`) +
      `</div>` +
      `<section class="card" style="margin-bottom:14px"><h2>عملکرد جامع مربیان در بازه انتخابی (دوره‌ها، دانش‌آموزان و جلسات)</h2>` +
      tableHTML(instPerfCols, r.instructors_performance || []) +
      `</section>` +
      `<section class="card" style="margin-bottom:14px"><h2>آمار کامل دوره‌ها (ثبت‌نامی، جلسات برگزارشده و عملکرد مالی — شامل غیرفعال و حذف‌شده)</h2>` +
      tableHTML(courseCols, r.courses || []) +
      `</section>` +
      `<section class="card" style="margin-bottom:14px"><h2>تفکیک رزرواسیون سالن‌ها در بازه انتخابی</h2>` +
      tableHTML([
        { label: "نام سالن", cell: h => `<strong>${esc(h.hall)}</strong>` },
        { label: "کل درخواست‌ها", cell: h => fa(h.total) },
        { label: "تأییدشده", cell: h => `<span class="badge badge--ok">${fa(h.approved)}</span>` },
        { label: "در انتظار / جریان", cell: h => `<span class="badge badge--warn">${fa(h.pending)}</span>` },
        { label: "رد / لغوشده", cell: h => `<span class="badge badge--bad">${fa(h.rejected_or_cancelled)}</span>` },
      ], r.bookings_breakdown || []) +
      `</section>` +
      `<div class="grid cols-2">` +
      `<section class="card"><h2>عملکرد ماهانه سال ${fa(f.year || curY)} (شمسی)</h2>` +
      tableHTML([
        { label: "ماه", cell: m => `<strong>${esc(m.month_name)}</strong>` },
        { label: "ثبت‌نام دوره", cell: m => fa(m.enrollments) },
        { label: "رزرو سالن", cell: m => fa(m.hall_bookings) },
        { label: "رزرو خوابگاه", cell: m => fa(m.stays) },
      ], r.monthly_breakdown || []) +
      `</section>` +
      `<section class="card"><h2>تاریخچه شفاف فعالیت‌های ثبت‌شده (آرشیو)</h2>` +
      tableHTML([
        { label: "عملیات", cell: a => `<strong>${esc(a.title)}</strong>` },
        { label: "انجام‌دهنده", cell: a => esc(a.actor) },
        { label: "زمان (شمسی)", cell: a => esc(a.created_at_jalali) },
      ], (r.recent_activities || []).slice(0, 20)) +
      `</section></div>`;

    attachJalaliIn(host);
    $("#repPeriod", host).onchange = e => { state.period = e.target.value; load().catch(err => toast(err.message, true)); };
    $("#repApply", host).onclick = () => {
      state.period = $("#repPeriod", host).value;
      state.year = $("#repYear", host)?.value || state.year;
      state.month = $("#repMonth", host)?.value || state.month;
      state.from = $("#repFrom", host)?.value || "";
      state.to = $("#repTo", host)?.value || "";
      state.instructor_id = $("#repInst", host).value;
      state.category = $("#repCat", host).value;
      state.delivery_mode = $("#repMode", host).value;
      state.course_state = $("#repState", host).value;
      load().catch(err => toast(err.message, true));
    };
    $("#repPrint", host).onclick = () => printOperationalReport(r, canFin);
    $("#repCsv", host).onclick = () => {
      const header = ["عنوان دوره", "مربی", "دسته", "شیوه", "وضعیت", "فعال", "حذف‌شده", "تعداد ثبت‌نامی", "ظرفیت", "تعداد جلسات برگزارشده", "نرخ حضور (٪)"];
      if (canFin) header.push("وصولی دوره (تومان)", "تخفیف دوره (تومان)", "شهریه مورد انتظار (تومان)");
      const rows = [header].concat((r.courses || []).map(c => {
        const line = [
          c.title, c.instructor_name || "", LABELS.category[c.category] || c.category, LABELS.delivery_mode[c.delivery_mode] || c.delivery_mode,
          LABELS.course_status[c.course_status] || c.course_status, c.is_active ? "بله" : "خیر", c.is_deleted ? "بله" : "خیر",
          c.enrolled, c.capacity, c.sessions_held || 0, c.attendance_rate == null ? "" : c.attendance_rate,
        ];
        if (canFin) line.push(c.financial_collected || 0, c.financial_discounts || 0, c.expected_tuition || 0);
        return line;
      }));
      downloadCSV("nivad-courses-activity-report-" + todayISO() + ".csv", rows);
    };
    $("#repInstCsv", host).onclick = () => {
      const header = ["نام مربی", "نوع همکاری", "تخصص", "تعداد دوره", "عناوین دوره‌ها", "مجموع دانش‌آموز", "مجموع جلسات برگزارشده", "نرخ حضور (٪)"];
      if (canFin) header.push("وصولی کل (تومان)");
      const rows = [header].concat((r.instructors_performance || []).map(i => {
        const line = [i.full_name, i.employment_type_label, i.specialty, i.courses_count, (i.course_titles || []).join(" | "), i.total_students, i.total_sessions, i.attendance_rate == null ? "" : i.attendance_rate];
        if (canFin) line.push(i.financial_collected || 0);
        return line;
      }));
      downloadCSV("nivad-instructors-performance-" + todayISO() + ".csv", rows);
    };
  };
  await load();
}

/* — accurate financial reports (مدیر کانون ONLY: Gateway + Local POS + Discounts + Installments + Official Print/CSV Export) — */
function printFinancialStatement(r) {
  const s = r.summary || {};
  const f = r.filter || {};
  const win = window.open("", "_blank");
  if (!win) { toast("لطفاً اجازه باز شدن پنجره چاپ (Popup) را فعال کنید.", true); return; }
  const html = `<!doctype html><html lang="fa" dir="rtl"><head><meta charset="utf-8"><title>گزارش رسمی مالی کانون — ${esc(f.label || "")}</title>
  <style>body{font-family:Tahoma,Vazirmatn,sans-serif;padding:24px;color:#0f172a;line-height:1.8}h1,h2{margin:0 0 10px;color:#101b35}table{width:100%;border-collapse:collapse;margin:14px 0;font-size:13px}th,td{border:1px solid #cbd5e1;padding:7px 9px;text-align:right}th{background:#f1f5f9}.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin:12px 0}.box{border:1px solid #cbd5e1;border-radius:8px;padding:10px}.lbl{font-size:12px;color:#475569}.val{font-size:16px;font-weight:700}@media print{button{display:none}}</style>
  </head><body>
  <button onclick="window.print()" style="padding:8px 16px;margin-bottom:14px;cursor:pointer">چاپ / ذخیره به صورت PDF</button>
  <h1>گزارش جامع مالی کانون دانش‌آموزی</h1>
  <div>بازه گزارش: <strong>${esc(f.label || "همه زمان‌ها")}</strong> | تاریخ تهیه گزارش: <strong>${esc(faDate(todayISO()))}</strong></div>
  <div class="grid">
    <div class="box"><div class="lbl">ورودی درگاه پرداخت آنلاین (سامانه)</div><div class="val">${toman(s.gateway_collected || 0)}</div></div>
    <div class="box"><div class="lbl">ورودی دستگاه پوز محلی (POS)</div><div class="val">${toman(s.pos_collected || 0)}</div></div>
    <div class="box"><div class="lbl">مجموع تخفیف‌ها</div><div class="val">${toman(s.total_discounts || 0)}</div></div>
    <div class="box"><div class="lbl">درآمد ناخالص</div><div class="val">${toman(s.gross_revenue || 0)}</div></div>
    <div class="box"><div class="lbl">کل مبلغ وصول‌شده</div><div class="val">${toman(s.collected_revenue || 0)}</div></div>
    <div class="box"><div class="lbl">مانده مطالبات / اقساط</div><div class="val">${toman(s.remaining_receivables || 0)}</div></div>
  </div>
  <h2>تفکیک ورودی وجوه بر اساس کانال پرداخت</h2>
  <table><thead><tr><th>کانال پرداخت</th><th>تعداد تراکنش</th><th>ناخالص</th><th>تخفیف</th><th>وصول‌شده</th></tr></thead><tbody>
  ${(r.by_channel || []).map(c => `<tr><td>${esc(c.label)}</td><td>${fa(c.count)}</td><td>${toman(c.gross)}</td><td>${toman(c.discounts)}</td><td><strong>${toman(c.collected)}</strong></td></tr>`).join("")}
  </tbody></table>
  <h2>ریز درآمدها و تراکنش‌ها</h2>
  <table><thead><tr><th>کد پیگیری</th><th>شرح</th><th>پرداخت‌کننده</th><th>کانال</th><th>مرجع بانکی / پوز</th><th>پایه</th><th>تخفیف</th><th>وصولی</th><th>تاریخ شمسی</th></tr></thead><tbody>
  ${(r.itemized_revenues || []).map(x => `<tr><td>${esc(x.tracking_code)}</td><td>${esc(x.title || LABELS.target_type[x.target_type])}</td><td>${esc(x.payer_name)}</td><td>${esc(LABELS.payment_method[x.payment_method] || x.payment_method)}</td><td>${esc(x.pos_trace_no || x.ref_id || "—")}</td><td>${toman(x.base_amount)}</td><td>${toman(x.discount_amount)}</td><td>${toman(x.paid_amount)}</td><td>${esc(x.created_at_jalali || "—")}</td></tr>`).join("")}
  </tbody></table>
  </body></html>`;
  win.document.write(html);
  win.document.close();
}

async function viewFinancialReports(host) {
  const state = { period: "annual", year: "", month: "", from: "", to: "", source: "all", method: "all", status: "all" };

  const load = async () => {
    const r = await api.financialReports(state);
    const s = r.summary || {};
    const f = r.filter || {};
    const isum = r.installments_summary || {};
    if (!state.year && f.current_jalali_year) state.year = String(f.current_jalali_year);
    if (!state.month && f.current_jalali_month) state.month = String(f.current_jalali_month);
    const curY = Number(f.current_jalali_year || 1405);
    const years = [];
    for (let y = curY + 1; y >= curY - 4; y--) years.push(y);

    host.innerHTML =
      `<section class="card" style="margin-bottom:14px">` +
      `<div class="toolbar" style="flex-wrap:wrap;gap:10px">` +
      `<label>بازه مالی<select id="finPeriod">` +
      `<option value="all" ${state.period === "all" ? "selected" : ""}>همه زمان‌ها</option>` +
      `<option value="annual" ${state.period === "annual" ? "selected" : ""}>سالانه (شمسی)</option>` +
      `<option value="monthly" ${state.period === "monthly" ? "selected" : ""}>ماهانه (شمسی)</option>` +
      `<option value="range" ${state.period === "range" ? "selected" : ""}>بازه دلخواه شمسی</option>` +
      `</select></label>` +
      `<label ${state.period === "all" || state.period === "range" ? "hidden" : ""}>سال شمسی<select id="finYear">${years.map(y => `<option value="${y}" ${String(state.year) === String(y) ? "selected" : ""}>${fa(y)}</option>`).join("")}</select></label>` +
      `<label ${state.period !== "monthly" ? "hidden" : ""}>ماه شمسی<select id="finMonth">${JALALI_MONTHS.map(m => `<option value="${m.value}" ${String(state.month) === String(m.value) ? "selected" : ""}>${m.label}</option>`).join("")}</select></label>` +
      `<label ${state.period !== "range" ? "hidden" : ""}>از تاریخ<input id="finFrom" type="date" value="${esc(state.from)}"></label>` +
      `<label ${state.period !== "range" ? "hidden" : ""}>تا تاریخ<input id="finTo" type="date" value="${esc(state.to)}"></label>` +
      `<label>کانال پرداخت<select id="finMethod"><option value="all">همه کانال‌ها (درگاه + پوز + ...)</option><option value="online" ${state.method === "online" ? "selected" : ""}>درگاه پرداخت آنلاین سامانه</option><option value="pos" ${state.method === "pos" ? "selected" : ""}>دستگاه پوز محلی (POS)</option><option value="installment" ${state.method === "installment" ? "selected" : ""}>اقساطی</option><option value="cash" ${state.method === "cash" ? "selected" : ""}>نقدی</option></select></label>` +
      `<label>منبع درآمد<select id="finSource"><option value="all">همه منابع</option><option value="hall" ${state.source === "hall" ? "selected" : ""}>سالن‌ها</option><option value="stay" ${state.source === "stay" ? "selected" : ""}>خوابگاه</option><option value="course" ${state.source === "course" ? "selected" : ""}>دوره‌ها</option><option value="other" ${state.source === "other" ? "selected" : ""}>سایر</option></select></label>` +
      `<label>وضعیت پرداخت<select id="finStatus"><option value="all">همه</option><option value="paid" ${state.status === "paid" ? "selected" : ""}>پرداخت شده</option><option value="partial" ${state.status === "partial" ? "selected" : ""}>اقساطی / جزئی</option><option value="pending" ${state.status === "pending" ? "selected" : ""}>در انتظار</option></select></label>` +
      `<button class="btn btn--primary" id="finApply" type="button">اعمال فیلتر</button>` +
      (hasPerm("pos_payments") ? `<button class="btn" id="finAddPos" type="button">+ ثبت واریزی پوز محلی (POS)</button>` : "") +
      `<button class="btn" id="finCsv" type="button">خروجی اکسل (CSV دقیق)</button>` +
      `<button class="btn" id="finPrint" type="button">چاپ / PDF گزارش مالی</button>` +
      `</div>` +
      `<div class="muted" style="font-size:12px;margin-top:6px">بازه گزارش مالی: <strong>${esc(f.label || "")}</strong> — متصل به تراکنش‌های درگاه پرداخت آنلاین سامانه و ثبت‌های دستگاه پوز محلی (ویژه مدیر کانون و کارشناس اداری ناحیه ۱).</div>` +
      `</section>` +
      `<div class="grid kpis">` +
      kpi("ورودی درگاه پرداخت آنلاین", toman(s.gateway_collected || 0), "واریزی مستقیم از درگاه سامانه") +
      kpi("ورودی دستگاه پوز محلی (POS)", toman(s.pos_collected || 0), "ثبت‌شده از کارتخوان حضوری") +
      kpi("مجموع تخفیف‌ها", toman(s.total_discounts || 0), `${fa(s.approved_discounts_count || 0)} تخفیف مصوب`) +
      kpi("کل مبلغ وصول‌شده", toman(s.collected_revenue || 0), `از درآمد خالص ${toman(s.net_revenue || 0)}`) +
      kpi("مانده مطالبات", toman(s.remaining_receivables || 0), `${fa(s.transactions_count || 0)} تراکنش در بازه`) +
      `</div>` +
      `<div class="grid cols-2" style="margin-bottom:14px">` +
      `<section class="card"><h2>تفکیک ورودی پول (درگاه سامانه در برابر پوز محلی)</h2>` +
      tableHTML([
        { label: "کانال دریافت", cell: c => `<strong>${esc(c.label)}</strong>` },
        { label: "تعداد", cell: c => fa(c.count) },
        { label: "ناخالص", cell: c => toman(c.gross) },
        { label: "تخفیف", cell: c => toman(c.discounts) },
        { label: "وصول‌شده", cell: c => `<strong style="color:#15803d">${toman(c.collected)}</strong>` },
      ], r.by_channel || []) +
      `</section>` +
      `<section class="card"><h2>تفکیک درآمد بر اساس منبع</h2>` +
      tableHTML([
        { label: "منبع", cell: x => `<strong>${esc(x.label || LABELS.target_type[x.source] || x.source)}</strong>` },
        { label: "تعداد", cell: x => fa(x.count) },
        { label: "ناخالص", cell: x => toman(x.gross) },
        { label: "تخفیف", cell: x => toman(x.discounts ?? x.discount ?? 0) },
        { label: "وصول‌شده", cell: x => `<strong style="color:#15803d">${toman(x.collected)}</strong>` },
      ], r.by_source || []) +
      `</section></div>` +
      `<section class="card" style="margin-bottom:14px"><h2>وضعیت اقساط و سررسیدها در بازه</h2>` +
      `<div class="grid kpis" style="margin-bottom:10px">` +
      kpi("اقساط پرداخت‌شده", `${fa(isum.paid_count || 0)} قسط`, toman(isum.paid_amount || 0)) +
      kpi("اقساط در انتظار سررسید", `${fa(isum.pending_count || 0)} قسط`, toman(isum.pending_amount || 0)) +
      kpi("اقساط معوق (سررسید گذشته)", `${fa(isum.overdue_count || 0)} قسط`, toman(isum.overdue_amount || 0)) +
      `</div>` +
      tableHTML([
        { label: "قسط / پرداخت‌کننده", cell: i => `<strong>قسط ${fa(i.installment_number)}</strong> · ${esc(i.payer_name || "—")}` },
        { label: "مبلغ", cell: i => toman(i.amount) },
        { label: "سررسید (شمسی)", cell: i => esc(i.due_date_jalali || "—") },
        { label: "وضعیت", cell: i => statusBadge(i.status, LABELS.installment_status) },
      ], (r.installments || []).slice(0, 20)) +
      `</section>` +
      `<section class="card" style="margin-bottom:14px"><h2>فهرست تخفیف‌های مصوب در بازه (${fa((r.approved_discounts || []).length)} مورد)</h2>` +
      tableHTML([
        { label: "متقاضی", cell: d => `<strong>${esc(d.applicant_name || "—")}</strong>` },
        { label: "موضوع", cell: d => esc(d.target_title || LABELS.target_type[d.target_type] || "—") },
        { label: "مبلغ پایه", cell: d => toman(d.base_amount || 0) },
        { label: "تخفیف مصوب", cell: d => `<strong style="color:#b45309">${toman(d.approved_amount || 0)}</strong> (${fa(d.approved_percent || 0)}٪)` },
        { label: "تأییدکننده", cell: d => esc(d.reviewed_by_name || "—") },
      ], r.approved_discounts || []) +
      `</section>` +
      `<section class="card"><h2>ریز درآمدها و تراکنش‌ها (درگاه آنلاین، پوز محلی و اقساط)</h2>` +
      tableHTML([
        { label: "کد پیگیری", cell: x => `<span dir="ltr" class="num">${esc(x.tracking_code)}</span>` },
        { label: "منبع / شرح", cell: x => `<strong>${esc(x.title || LABELS.target_type[x.target_type])}</strong><div class="muted" style="font-size:11px">${esc(x.payer_name || "")}</div>` },
        { label: "کانال / مرجع", cell: x => `${esc(LABELS.payment_method[x.payment_method] || x.payment_method)}${x.pos_trace_no ? `<div class="muted" style="font-size:11px">پوز: ${esc(x.pos_trace_no)}</div>` : (x.ref_id ? `<div class="muted" style="font-size:11px">مرجع: ${esc(x.ref_id)}</div>` : "")}` },
        { label: "مبلغ پایه", cell: x => toman(x.base_amount) },
        { label: "تخفیف", cell: x => toman(x.discount_amount) },
        { label: "وصولی / مانده", cell: x => `<strong style="color:#15803d">${toman(x.paid_amount)}</strong> / <span class="muted">${toman(x.remaining_amount)}</span>` },
        { label: "وضعیت", cell: x => statusBadge(x.status, LABELS.payment_status) },
        { label: "تاریخ (شمسی)", cell: x => esc(x.created_at_jalali || "—") },
      ], r.itemized_revenues || []) +
      `</section>`;

    attachJalaliIn(host);
    $("#finPeriod", host).onchange = e => { state.period = e.target.value; load().catch(err => toast(err.message, true)); };
    if ($("#finAddPos", host)) $("#finAddPos", host).onclick = () => openPosPaymentDialog(load);
    $("#finPrint", host).onclick = () => printFinancialStatement(r);
    $("#finApply", host).onclick = () => {
      state.period = $("#finPeriod", host).value;
      state.year = $("#finYear", host)?.value || state.year;
      state.month = $("#finMonth", host)?.value || state.month;
      state.from = $("#finFrom", host)?.value || "";
      state.to = $("#finTo", host)?.value || "";
      state.source = $("#finSource", host).value;
      state.method = $("#finMethod", host).value;
      state.status = $("#finStatus", host).value;
      load().catch(err => toast(err.message, true));
    };
    $("#finCsv", host).onclick = () => {
      const rows = [
        ["خلاصه گزارش مالی کانون", f.label || ""],
        ["ورودی درگاه پرداخت آنلاین (تومان)", s.gateway_collected || 0],
        ["ورودی دستگاه پوز محلی (تومان)", s.pos_collected || 0],
        ["درآمد ناخالص (تومان)", s.gross_revenue || 0],
        ["مجموع تخفیف‌ها (تومان)", s.total_discounts || 0],
        ["درآمد خالص (تومان)", s.net_revenue || 0],
        ["کل وصول‌شده (تومان)", s.collected_revenue || 0],
        ["مانده مطالبات (تومان)", s.remaining_receivables || 0],
        [],
        ["کد پیگیری", "منبع", "شرح", "پرداخت‌کننده", "کانال پرداخت", "شماره ترمینال پوز", "شماره پیگیری پوز / مرجع بانکی", "مبلغ پایه", "تخفیف", "مبلغ خالص", "وصول‌شده", "مانده", "وضعیت", "تاریخ شمسی"],
      ].concat((r.itemized_revenues || []).map(x => [
        x.tracking_code, LABELS.target_type[x.target_type] || x.target_type, x.title, x.payer_name,
        LABELS.payment_method[x.payment_method] || x.payment_method,
        x.pos_terminal_id || "", x.pos_trace_no || x.ref_id || "",
        x.base_amount, x.discount_amount, x.final_amount, x.paid_amount, x.remaining_amount,
        LABELS.payment_status[x.status] || x.status, x.created_at_jalali || "",
      ]));
      downloadCSV("nivad-financial-report-" + todayISO() + ".csv", rows);
    };
  };
  await load();
}

/* ───────────── secure SMS password recovery modal (مدیر کانون و کارشناس) ───────────── */
function openPasswordResetModal() {
  openDialog({
    title: "بازیابی امن رمز عبور با پیامک",
    body:
      `<p class="muted" style="margin-bottom:12px;font-size:13px">نام کاربری و شماره موبایل ثبت‌شده در پروفایل خود را وارد کنید تا کد تأیید ۶ رقمی (با اعتبار ۵ دقیقه) برایتان پیامک شود.</p>` +
      `<form id="prStep1" class="form-grid">` +
      `<label>نام کاربری *<input name="username" dir="ltr" required></label>` +
      `<label>شماره موبایل ثبت‌شده *<input name="phone" dir="ltr" placeholder="09123456789" required></label>` +
      `<div class="full"><button class="btn btn--primary" type="submit">ارسال کد تأیید پیامکی</button></div>` +
      `</form>` +
      `<form id="prStep2" class="form-grid" hidden style="margin-top:12px;padding-top:12px;border-top:1px solid #e2e8f0">` +
      `<label>کد تأیید ۶ رقمی پیامک‌شده *<input name="otp_code" dir="ltr" maxlength="6" required></label>` +
      `<label>رمز عبور جدید (حداقل ۸ کاراکتر شامل حرف و عدد) *<input name="new_password" type="password" dir="ltr" required></label>` +
      `<label class="full">تکرار رمز عبور جدید *<input name="confirm_password" type="password" dir="ltr" required></label>` +
      `<div class="full"><button class="btn btn--primary" type="submit">تأیید کد و تغییر رمز عبور</button></div>` +
      `</form>` +
      `<p id="prMsg" class="form-error" role="alert" style="margin-top:10px"></p>`,
    foot: `<button class="btn" data-cancel type="button">بستن</button>`,
  });
  dlg.querySelector("[data-cancel]").onclick = () => dlg.close();
  let savedUser = "";
  const msg = $("#prMsg", dlg);

  $("#prStep1", dlg).onsubmit = async e => {
    e.preventDefault();
    msg.textContent = "";
    msg.style.color = "";
    const fd = Object.fromEntries(new FormData(e.target));
    const btn = e.target.querySelector('[type="submit"]');
    btn.disabled = true;
    try {
      await api.me().catch(() => {});
      const res = await api.requestPasswordReset(fd.username.trim(), fd.phone.trim());
      savedUser = fd.username.trim();
      msg.style.color = "#15803d";
      msg.textContent = res.message || "کد تأیید ارسال شد.";
      $("#prStep2", dlg).hidden = false;
    } catch (err) {
      msg.style.color = "";
      msg.textContent = err.message || "خطا در ارسال کد تأیید.";
    } finally {
      btn.disabled = false;
    }
  };

  $("#prStep2", dlg).onsubmit = async e => {
    e.preventDefault();
    msg.textContent = "";
    msg.style.color = "";
    const fd = Object.fromEntries(new FormData(e.target));
    if (fd.new_password !== fd.confirm_password) {
      msg.textContent = "رمز عبور جدید و تکرار آن مطابقت ندارند.";
      return;
    }
    const btn = e.target.querySelector('[type="submit"]');
    btn.disabled = true;
    try {
      const res = await api.confirmPasswordReset(savedUser, fd.otp_code.trim(), fd.new_password);
      toast(res.message || "رمز عبور با موفقیت تغییر یافت.");
      dlg.close();
    } catch (err) {
      msg.textContent = err.message || "خطا در تغییر رمز عبور.";
    } finally {
      btn.disabled = false;
    }
  };
}

/* ───────────── shell: nav, routing, boot ───────────── */
const nav = $("#nav"), view = $("#view"), sidebar = $("#sidebar"), scrim = $("#scrim");

function visibleViews() {
  return VIEWS.filter(v => !v.perm || hasPerm(v.perm));
}

function renderNav() {
  const allowed = visibleViews();
  nav.innerHTML = allowed.map(v => `<a class="nav__link" href="#/${v.id}" data-id="${v.id}"><svg viewBox="0 0 24 24" aria-hidden="true">${ICONS[v.id]}</svg>${esc(v.title)}</a>`).join("");
}

function setMenu(open) {
  sidebar.classList.toggle("open", open);
  scrim.hidden = !open;
  $("#menuBtn").setAttribute("aria-expanded", String(open));
}
$("#menuBtn").onclick = () => setMenu(!sidebar.classList.contains("open"));
scrim.onclick = () => setMenu(false);
document.addEventListener("keydown", e => { if (e.key === "Escape") setMenu(false); });

let renderToken = 0;
async function route() {
  if (!api || !currentUser) return;
  const allowed = visibleViews();
  const id = (location.hash.match(/^#\/(\w+)/) || [])[1];
  const v = allowed.find(x => x.id === id) || allowed[0] || VIEWS[0];
  const token = ++renderToken;
  nav.querySelectorAll(".nav__link").forEach(a => {
    if (a.dataset.id === v.id) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
  $("#pageTitle").textContent = v.title;
  document.title = v.title + " | پنل مدیریت کانون دانش‌آموزی";
  setMenu(false);
  view.innerHTML = `<div class="card muted">در حال بارگذاری…</div>`;
  const host = document.createElement("div");
  try {
    await v.render(host);
    if (token !== renderToken) return;
    view.replaceChildren(host);
  } catch (err) {
    if (token !== renderToken) return;
    if (err.status === 401) { showGate(); return; }
    view.innerHTML = `<div class="card"><p class="form-error">${esc(err.message || "خطا در بارگذاری.")}</p><button class="btn" id="retry" type="button">تلاش دوباره</button></div>`;
    $("#retry").onclick = route;
  }
  view.focus({ preventScroll: true });
}
window.addEventListener("hashchange", route);

function showGate() {
  $("#shell").hidden = true;
  $("#loginGate").hidden = false;
  if (dlg.open) dlg.close();
  $("#gateUser").focus();
}

function startApp(user) {
  currentUser = user;
  renderNav();
  $("#loginGate").hidden = true;
  $("#shell").hidden = false;
  const roleLabel = user.access_level_label || LABELS.access_level[user.access_level] || "";
  $("#whoami").textContent = (user.full_name || user.username) + (roleLabel ? ` (${roleLabel})` : "");
  const demo = api.mode === "demo";
  $("#modeBadge").hidden = !demo;
  $("#demoNote").hidden = !demo;
  $("#logoutBtn").hidden = demo;
  route();
}

$("#gateForm").addEventListener("submit", async e => {
  e.preventDefault();
  const msg = $("#gateMsg");
  msg.textContent = "";
  try {
    const { user } = await api.login($("#gateUser").value.trim(), $("#gatePass").value);
    if (user.role !== "admin") {
      await api.logout();
      msg.textContent = "این حساب دسترسی مدیریت ندارد.";
      return;
    }
    $("#gatePass").value = "";
    await api.me();
    startApp(user);
  } catch (err) {
    msg.textContent = err.message;
  }
});

const forgotBtn = $("#forgotPassBtn");
if (forgotBtn) forgotBtn.onclick = openPasswordResetModal;

$("#logoutBtn").onclick = async () => { try { await api.logout(); } catch (e) {} showGate(); };
$("#resetDemo").onclick = async () => {
  if (await confirmBox("همه تغییرات شما پاک و داده‌های نمونه دوباره ساخته شود؟", "بازنشانی")) {
    DemoAPI.reset();
    route();
    toast("داده‌های نمونه بازنشانی شد.");
  }
};

(async function boot() {
  if (await RemoteAPI.probe()) {
    api = RemoteAPI;
    try {
      const me = await api.me();
      if (me.authenticated && me.user.role === "admin") startApp(me.user);
      else showGate();
    } catch (e) {
      showGate();
    }
  } else {
    api = RemoteAPI;
    showGate();
    $("#gateMsg").textContent = "سرور Django در دسترس نیست. ابتدا سرور را اجرا کنید.";
  }
})();
