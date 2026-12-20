/* ابزار جامع تاریخ شمسی (جلالی) + تقویم انتخابگر شمسی بدون وابستگی خارجی
   - تبدیل دقیق میلادی <-> شمسی
   - تبدیل خودکار فیلدهای دارای data-jalali به ورودی تاریخ شمسی با تقویم بازشو
*/
(function (global) {
  "use strict";

  const MONTHS = [
    "", "فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
    "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"
  ];
  const WEEKDAYS_SHORT = ["ش", "ی", "د", "س", "چ", "پ", "ج"];

  function toAscii(s) {
    return String(s == null ? "" : s)
      .replace(/[۰-۹]/g, ch => String("۰۱۲۳۴۵۶۷۸۹".indexOf(ch)))
      .replace(/[٠-٩]/g, ch => String("٠١٢٣٤٥٦٧٨٩".indexOf(ch)))
      .trim();
  }

  function toFa(s) {
    return String(s == null ? "" : s).replace(/\d/g, d => "۰۱۲۳۴۵۶۷۸۹"[Number(d)]);
  }

  function pad2(n) { return String(n).padStart(2, "0"); }

  function g2j(gy, gm, gd) {
    const g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334];
    const gy2 = gm > 2 ? gy + 1 : gy;
    let days = 355666 + 365 * gy + Math.floor((gy2 + 3) / 4) - Math.floor((gy2 + 99) / 100) + Math.floor((gy2 + 399) / 400) + gd + g_d_m[gm - 1];
    let jy = -1595 + 33 * Math.floor(days / 12053);
    days %= 12053;
    jy += 4 * Math.floor(days / 1461);
    days %= 1461;
    if (days > 365) { jy += Math.floor((days - 1) / 365); days = (days - 1) % 365; }
    const jm = days < 186 ? 1 + Math.floor(days / 31) : 7 + Math.floor((days - 186) / 30);
    const jd = 1 + (days < 186 ? days % 31 : (days - 186) % 30);
    return [jy, jm, jd];
  }

  function j2g(jy, jm, jd) {
    jy += 1595;
    let days = -355668 + 365 * jy + Math.floor(jy / 33) * 8 + Math.floor(((jy % 33) + 3) / 4) + jd + (jm < 7 ? (jm - 1) * 31 : (jm - 7) * 30 + 186);
    let gy = 400 * Math.floor(days / 146097);
    days %= 146097;
    if (days > 36524) { days -= 1; gy += 100 * Math.floor(days / 36524); days %= 36524; if (days >= 365) days += 1; }
    gy += 4 * Math.floor(days / 1461);
    days %= 1461;
    if (days > 365) { gy += Math.floor((days - 1) / 365); days = (days - 1) % 365; }
    let gd = days + 1;
    const isLeap = (gy % 4 === 0 && gy % 100 !== 0) || gy % 400 === 0;
    const sal_a = [0, 31, isLeap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
    let gm = 1;
    for (; gm <= 12 && gd > sal_a[gm]; gm++) gd -= sal_a[gm];
    return [gy, gm, gd];
  }

  function isLeapJalali(jy) {
    const [g1y, g1m, g1d] = j2g(jy, 12, 29);
    const [g2y, g2m, g2d] = j2g(jy + 1, 1, 1);
    const d1 = new Date(g1y, g1m - 1, g1d);
    const d2 = new Date(g2y, g2m - 1, g2d);
    return Math.round((d2 - d1) / 86400000) === 2;
  }

  function monthDays(jy, jm) {
    if (jm <= 6) return 31;
    if (jm <= 11) return 30;
    return isLeapJalali(jy) ? 30 : 29;
  }

  function isoToJalali(iso, persian = false) {
    if (!iso) return "";
    const s = toAscii(iso).slice(0, 10);
    const m = s.match(/^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$/);
    if (!m) return iso;
    const y = Number(m[1]), mo = Number(m[2]), d = Number(m[3]);
    if (y >= 1200 && y <= 1600) {
      const out = `${y}/${pad2(mo)}/${pad2(d)}`;
      return persian ? toFa(out) : out;
    }
    const [jy, jm, jd] = g2j(y, mo, d);
    const out = `${jy}/${pad2(jm)}/${pad2(jd)}`;
    return persian ? toFa(out) : out;
  }

  function jalaliToISO(jstr) {
    if (!jstr) return "";
    const s = toAscii(jstr);
    const m = s.match(/^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$/);
    if (!m) return "";
    const y = Number(m[1]), mo = Number(m[2]), d = Number(m[3]);
    if (y >= 1900) return `${y}-${pad2(mo)}-${pad2(d)}`;
    if (mo < 1 || mo > 12 || d < 1 || d > monthDays(y, mo)) return "";
    const [gy, gm, gd] = j2g(y, mo, d);
    return `${gy}-${pad2(gm)}-${pad2(gd)}`;
  }

  function todayJalali() {
    const now = new Date();
    const [jy, jm, jd] = g2j(now.getFullYear(), now.getMonth() + 1, now.getDate());
    return `${jy}/${pad2(jm)}/${pad2(jd)}`;
  }

  function todayISO() {
    const now = new Date();
    return `${now.getFullYear()}-${pad2(now.getMonth() + 1)}-${pad2(now.getDate())}`;
  }

  // استایل سبک و غیرمخرب برای تقویم بازشو شمسی
  function ensurePickerStyles() {
    if (document.getElementById("jalaliPickerStyles")) return;
    const st = document.createElement("style");
    st.id = "jalaliPickerStyles";
    st.textContent = `
      .jp-popup {
        position: fixed; z-index: 99999; width: 278px; background: #ffffff; color: #1a2238;
        border: 1px solid #d5dfea; border-radius: 14px; box-shadow: 0 18px 46px rgba(16, 27, 53, 0.24);
        padding: 12px; font-family: "Vazirmatn", Tahoma, sans-serif; direction: rtl; font-size: 13px;
      }
      .jp-head { display: flex; align-items: center; justify-content: space-between; gap: 6px; margin-bottom: 10px; }
      .jp-head button {
        width: 30px; height: 30px; border: 1px solid #e3e6ee; border-radius: 8px;
        background: #f4f6fb; color: #101b35; cursor: pointer; font-weight: 700;
      }
      .jp-head button:hover { border-color: #d4af37; background: #fff9e6; }
      .jp-title { font-weight: 700; color: #101b35; font-size: 14px; }
      .jp-grid { display: grid; grid-template-columns: repeat(7, 1fr); gap: 4px; text-align: center; }
      .jp-wd { font-size: 11px; color: #667089; font-weight: 700; padding: 4px 0; }
      .jp-day {
        border: 0; border-radius: 8px; padding: 6px 0; background: transparent;
        color: #1a2238; cursor: pointer; font: inherit; font-size: 12px;
      }
      .jp-day:hover { background: #eef2fa; }
      .jp-day.is-today { border: 1px solid #d4af37; font-weight: 700; }
      .jp-day.is-selected { background: #101b35; color: #f5d76e; font-weight: 700; }
      .jp-day[disabled] { opacity: 0.3; cursor: not-allowed; }
      .jp-foot { display: flex; justify-content: space-between; margin-top: 8px; padding-top: 8px; border-top: 1px solid #eef1f6; }
      .jp-foot button { border: 0; background: none; color: #243b64; cursor: pointer; font-size: 12px; font-weight: 700; }
      .jp-foot button:hover { color: #8d6816; }
    `;
    document.head.appendChild(st);
  }

  let activePopup = null;
  function closePopup() {
    if (activePopup) { activePopup.remove(); activePopup = null; }
  }

  function openPicker(input) {
    ensurePickerStyles();
    closePopup();
    const now = new Date();
    const [ty, tm, td] = g2j(now.getFullYear(), now.getMonth() + 1, now.getDate());
    let curY = ty, curM = tm, selY = 0, selM = 0, selD = 0;

    const existing = toAscii(input.value);
    const m = existing.match(/^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$/);
    if (m) {
      const y = Number(m[1]), mo = Number(m[2]), d = Number(m[3]);
      if (y >= 1200 && y <= 1600) { curY = selY = y; curM = selM = mo; selD = d; }
      else { [curY, curM, selD] = g2j(y, mo, d); selY = curY; selM = curM; }
    }

    const minISO = input.dataset.minIso || "";
    const pop = document.createElement("div");
    pop.className = "jp-popup";

    function render() {
      const daysInM = monthDays(curY, curM);
      const [g1y, g1m, g1d] = j2g(curY, curM, 1);
      const firstWd = (new Date(g1y, g1m - 1, g1d).getDay() + 1) % 7; // شنبه = 0

      let cells = WEEKDAYS_SHORT.map(w => `<div class="jp-wd">${w}</div>`).join("");
      for (let i = 0; i < firstWd; i++) cells += `<div></div>`;
      for (let d = 1; d <= daysInM; d++) {
        const jStr = `${curY}/${pad2(curM)}/${pad2(d)}`;
        const iso = jalaliToISO(jStr);
        const disabled = minISO && iso < minISO;
        const isToday = curY === ty && curM === tm && d === td;
        const isSel = curY === selY && curM === selM && d === selD;
        cells += `<button type="button" class="jp-day ${isToday ? "is-today" : ""} ${isSel ? "is-selected" : ""}" data-d="${d}" ${disabled ? "disabled" : ""}>${toFa(d)}</button>`;
      }

      pop.innerHTML = `
        <div class="jp-head">
          <button type="button" data-nav="prev" aria-label="ماه قبل">›</button>
          <span class="jp-title">${MONTHS[curM]} ${toFa(curY)}</span>
          <button type="button" data-nav="next" aria-label="ماه بعد">‹</button>
        </div>
        <div class="jp-grid">${cells}</div>
        <div class="jp-foot">
          <button type="button" data-act="today">امروز (${toFa(ty)}/${toFa(pad2(tm))}/${toFa(pad2(td))})</button>
          <button type="button" data-act="close">بستن</button>
        </div>
      `;

      pop.querySelector('[data-nav="prev"]').onclick = () => {
        curM--; if (curM < 1) { curM = 12; curY--; } render();
      };
      pop.querySelector('[data-nav="next"]').onclick = () => {
        curM++; if (curM > 12) { curM = 1; curY++; } render();
      };
      pop.querySelector('[data-act="today"]').onclick = () => {
        const val = `${ty}/${pad2(tm)}/${pad2(td)}`;
        input.value = val;
        input.dispatchEvent(new Event("input", { bubbles: true }));
        input.dispatchEvent(new Event("change", { bubbles: true }));
        closePopup();
      };
      pop.querySelector('[data-act="close"]').onclick = closePopup;
      pop.querySelectorAll(".jp-day[data-d]").forEach(btn => {
        btn.onclick = () => {
          const d = Number(btn.dataset.d);
          input.value = `${curY}/${pad2(curM)}/${pad2(d)}`;
          input.dispatchEvent(new Event("input", { bubbles: true }));
          input.dispatchEvent(new Event("change", { bubbles: true }));
          closePopup();
        };
      });
    }

    render();
    document.body.appendChild(pop);
    activePopup = pop;

    const rect = input.getBoundingClientRect();
    const top = rect.bottom + 6 + 310 > window.innerHeight ? Math.max(8, rect.top - 310) : rect.bottom + 6;
    const left = Math.min(window.innerWidth - 286, Math.max(8, rect.left));
    pop.style.top = top + "px";
    pop.style.left = left + "px";
  }

  function formatJalaliTyping(raw) {
    const d = toAscii(raw).replace(/\D/g, "").slice(0, 8);
    if (d.length <= 4) return d;
    if (d.length <= 6) return d.slice(0, 4) + "/" + d.slice(4);
    return d.slice(0, 4) + "/" + d.slice(4, 6) + "/" + d.slice(6);
  }

  function attach(input) {
    if (!input || input.dataset.jalaliBound) return;
    input.dataset.jalaliBound = "1";
    if (input.type === "date") {
      const origVal = input.value;
      const origMin = input.min;
      input.type = "text";
      input.setAttribute("dir", "ltr");
      input.setAttribute("autocomplete", "off");
      input.placeholder = input.placeholder || "مثلاً 1405/09/25";
      if (origMin) input.dataset.minIso = origMin;
      if (origVal) input.value = isoToJalali(origVal);
    } else if (input.value && /^\d{4}-\d{2}-\d{2}$/.test(input.value)) {
      input.value = isoToJalali(input.value);
    }
    input.addEventListener("focus", () => openPicker(input));
    input.addEventListener("click", () => openPicker(input));
    input.addEventListener("input", e => {
      if (e.inputType && e.inputType.startsWith("delete")) return;
      input.value = formatJalaliTyping(input.value);
    });
  }

  function enhanceAll(root = document) {
    root.querySelectorAll('input[data-jalali], input[type="date"]').forEach(attach);
  }

  document.addEventListener("mousedown", e => {
    if (activePopup && !activePopup.contains(e.target) && !e.target.closest("input[data-jalali-bound]")) {
      closePopup();
    }
  });
  document.addEventListener("keydown", e => { if (e.key === "Escape") closePopup(); });
  document.addEventListener("DOMContentLoaded", () => enhanceAll(document));

  global.JalaliDate = {
    MONTHS,
    toAscii,
    toFa,
    g2j,
    j2g,
    isoToJalali,
    jalaliToISO,
    todayJalali,
    todayISO,
    attach,
    enhanceAll,
  };
})(window);
