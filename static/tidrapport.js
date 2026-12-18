/* global Chart */

/** Månadsnamn i samma ordning som i tidrapport.html */
const SWEDISH_MONTHS = [
  "Januari",
  "Februari",
  "Mars",
  "April",
  "Maj",
  "Juni",
  "Juli",
  "Augusti",
  "September",
  "Oktober",
  "November",
  "December",
];

/** Rubriker som räknas som «Orsak»/status (vissa exportformat använder t.ex. Bemanningstyp). */
const ORSAK_HEADER_ALIASES = [
  "Orsak",
  "Status",
  "Typ",
  "Bemanningstyp",
  "Bemaningstyp",
];

/** Kolumn som sätts vid «Skapa samlat diagram» så varje rad vet vilken kö-del den kommer från. */
const MERGE_SOURCE_COL = "Samlad del";
const MERGE_SOURCE_COL_FALLBACK = "__MxKälla";

/** Rubrikföljd vid vertikal klistring från vissa beslutslistor (en cell per rad, rader avgränsas ofta med «.....»). */
const BESLUTS_VERTICAL_HEADERS = [
  "Namn",
  "Datum Fom",
  "Datum Tom",
  "Kl Fom",
  "Kl Tom",
  "Tim/dag",
  "Orsak",
  "Omf",
  "Kto",
  "Avs",
  "Tst",
  "Bev",
  "Bvä",
  "BerM",
  "KvAn",
  "1:a Sjdag",
  "Med",
];

/**
 * Vertikal stämpel-/tidexport (Visma m.fl.): Namn, Datum, Kl Fom/Tom, Kl rast, Rast, Typ, Orsak…
 * Avgränsas med «.....» mellan poster.
 */
const STAMP_VERTICAL_HEADERS = [
  "Namn",
  "Datum",
  "Kl Fom",
  "Kl Tom",
  "Kl rast",
  "Rast",
  "Typ",
  "Orsak",
  "Bemanningstyp",
  "Proc",
  "Organisation",
  "Kto",
  "Tst",
  "Bev",
  "Bvä",
  "Med",
];

function isVerticalRecordSeparator(s) {
  return /^\.{4,}$/.test(cleanStr(s));
}

function matchVerticalHeaderBlock(lines, expected) {
  if (lines.length < expected.length + 2) return false;
  for (let h = 0; h < expected.length; h += 1) {
    if (normHeader(lines[h]) !== normHeader(expected[h])) return false;
  }
  return true;
}

function sortStatusesLikeOrder(statusSet) {
  const arr = [...statusSet];
  const head = ORSAK_ORDER.filter((s) => arr.includes(s));
  const tail = arr.filter((s) => !ORSAK_ORDER.includes(s)).sort((a, b) => a.localeCompare(b, "sv"));
  return [...head, ...tail];
}

function mergeSourceHeaderToUse(baseHeaders) {
  if (pickCol(baseHeaders, [MERGE_SOURCE_COL])) return MERGE_SOURCE_COL_FALLBACK;
  return MERGE_SOURCE_COL;
}

function collectMergeSourceOrder(rows, colMerge) {
  const order = [];
  const seen = new Set();
  for (const row of rows) {
    const s = cleanStr(row[colMerge]);
    if (!s || seen.has(s)) continue;
    seen.add(s);
    order.push(s);
  }
  return order;
}

function sortCompoundSeriesKeys(keys, seriesMeta, sourceOrder) {
  const rankSrc = new Map(sourceOrder.map((s, i) => [s, i]));
  const rankSt = (st) => {
    const i = ORSAK_ORDER.indexOf(st);
    return i >= 0 ? i : 999;
  };
  return [...keys].sort((a, b) => {
    const ma = seriesMeta.get(a);
    const mb = seriesMeta.get(b);
    if (!ma || !mb) return a.localeCompare(b, "sv");
    const ra = rankSrc.get(ma.source) ?? 999;
    const rb = rankSrc.get(mb.source) ?? 999;
    if (ra !== rb) return ra - rb;
    const sa = rankSt(ma.status);
    const sb = rankSt(mb.status);
    if (sa !== sb) return sa - sb;
    return a.localeCompare(b, "sv");
  });
}

function rgbaFromHex(hex, alpha) {
  const m = /^#?([a-f\d]{2})([a-f\d]{2})([a-f\d]{2})$/i.exec(hex || "");
  if (!m) return `rgba(148,163,184,${alpha})`;
  const r = parseInt(m[1], 16);
  const g = parseInt(m[2], 16);
  const b = parseInt(m[3], 16);
  return `rgba(${r},${g},${b},${alpha})`;
}

/** Kort månadstext på stapel i samlat läge (t.ex. Jan, Feb). */
function shortMergeSourceLabel(full) {
  const s = cleanStr(full);
  if (!s) return "?";
  const lower = s.toLowerCase();
  for (const m of SWEDISH_MONTHS) {
    if (lower.startsWith(m.toLowerCase())) {
      const abbr = m.slice(0, 3);
      return abbr.charAt(0).toUpperCase() + abbr.slice(1).toLowerCase();
    }
  }
  if (s.length <= 5) return s;
  return `${s.slice(0, 4)}…`;
}

const els = {
  pasteInput: document.getElementById("pasteInput"),
  btnGenerate: document.getElementById("btnGenerate"),
  btnDownload: document.getElementById("btnDownload"),
  btnExportExcel: document.getElementById("btnExportExcel"),
  chartBgSelect: document.getElementById("chartBgSelect"),
  overtimeChartBgSelect: document.getElementById("overtimeChartBgSelect"),
  sickManualChartBgSelect: document.getElementById("sickManualChartBgSelect"),
  overtimeChartSizeBox: document.getElementById("overtimeChartSizeBox"),
  sickManualChartSizeBox: document.getElementById("sickManualChartSizeBox"),
  btnDownloadAllSlides: document.getElementById("btnDownloadAllSlides"),
  chartSizeBox: document.getElementById("chartSizeBox"),
  chartSlideControls: document.getElementById("chartSlideControls"),
  chartSlideLabel: document.getElementById("chartSlideLabel"),
  btnSlidePrev: document.getElementById("btnSlidePrev"),
  btnSlideNext: document.getElementById("btnSlideNext"),
  chartSummaryStats: document.getElementById("chartSummaryStats"),
  namesPerSlideSelect: document.getElementById("namesPerSlideSelect"),
  btnClear: document.getElementById("btnClear"),
  btnClearNearGenerate: document.getElementById("btnClearNearGenerate"),
  btnAll: document.getElementById("btnAll"),
  btnNone: document.getElementById("btnNone"),
  monthSelect: document.getElementById("monthSelect"),
  yearInput: document.getElementById("yearInput"),
  titleInput: document.getElementById("titleInput"),
  omfModeSelect: document.getElementById("omfModeSelect"),
  chartMeasureSelect: document.getElementById("chartMeasureSelect"),
  chartGroupSelect: document.getElementById("chartGroupSelect"),
  fullTimeWeekHoursInput: document.getElementById("fullTimeWeekHoursInput"),
  workdaysPerWeekInput: document.getElementById("workdaysPerWeekInput"),
  omfFullDayHoursInput: document.getElementById("omfFullDayHoursInput"),
  nominalDayHoursHint: document.getElementById("nominalDayHoursHint"),
  titlePreview: document.getElementById("titlePreview"),
  colorLegend: document.getElementById("colorLegend"),
  orientationSelect: document.getElementById("orientationSelect"),
  verticalNamesSelect: document.getElementById("verticalNamesSelect"),
  layoutSelect: document.getElementById("layoutSelect"),
  statusFilters: document.getElementById("statusFilters"),
  statusText: document.getElementById("statusText"),
  employeeInput: document.getElementById("employeeInput"),
  employeeList: document.getElementById("employeeList"),
  btnClearEmployee: document.getElementById("btnClearEmployee"),
  tableBody: document.getElementById("tableBody"),
  chartCanvas: document.getElementById("chartCanvas"),
  layoutGrid: document.getElementById("layoutGrid"),
  analysisModeSelect: document.getElementById("analysisModeSelect"),
  forecastPanel: document.getElementById("forecastPanel"),
  forecastThroughDay: document.getElementById("forecastThroughDay"),
  forecastMonthInfo: document.getElementById("forecastMonthInfo"),
  tableHeadRow: document.getElementById("tableHeadRow"),
  mergeQueueList: document.getElementById("mergeQueueList"),
  btnAddToMerge: document.getElementById("btnAddToMerge"),
  btnMergePickFiles: document.getElementById("btnMergePickFiles"),
  mergeFileInput: document.getElementById("mergeFileInput"),
  btnClearMergeQueue: document.getElementById("btnClearMergeQueue"),
  btnApplyMerge: document.getElementById("btnApplyMerge"),
  mergeQueueFeedback: document.getElementById("mergeQueueFeedback"),

  // Tabs
  tabTidrapport: document.getElementById("tabTidrapport"),
  tabOvertime: document.getElementById("tabOvertime"),
  tabSickManual: document.getElementById("tabSickManual"),
  panelTidrapport: document.getElementById("panelTidrapport"),
  panelOvertime: document.getElementById("panelOvertime"),
  panelSickManual: document.getElementById("panelSickManual"),

  // Overtime (manual) tab
  overtimeMonth: document.getElementById("overtimeMonth"),
  overtimeYear: document.getElementById("overtimeYear"),
  overtimeHours: document.getElementById("overtimeHours"),
  btnOvertimeAdd: document.getElementById("btnOvertimeAdd"),
  btnOvertimeGenerate: document.getElementById("btnOvertimeGenerate"),
  btnOvertimeClear: document.getElementById("btnOvertimeClear"),
  overtimeStatusText: document.getElementById("overtimeStatusText"),
  overtimeTableBody: document.getElementById("overtimeTableBody"),
  btnOvertimeRemoveSelected: document.getElementById("btnOvertimeRemoveSelected"),
  overtimeChartCanvas: document.getElementById("overtimeChartCanvas"),
  btnOvertimeDownload: document.getElementById("btnOvertimeDownload"),
  btnOvertimeExportExcel: document.getElementById("btnOvertimeExportExcel"),
  overtimeTitlePreview: document.getElementById("overtimeTitlePreview"),
  overtimePaste: document.getElementById("overtimePaste"),
  btnOvertimePasteApply: document.getElementById("btnOvertimePasteApply"),
  btnOvertimePasteClear: document.getElementById("btnOvertimePasteClear"),
  overtimeChartMode: document.getElementById("overtimeChartMode"),

  // Övertid årskista (per person)
  otVaultYear: document.getElementById("otVaultYear"),
  otVaultMonth: document.getElementById("otVaultMonth"),
  otVaultChartScope: document.getElementById("otVaultChartScope"),
  otVaultPaste: document.getElementById("otVaultPaste"),
  btnOtVaultMerge: document.getElementById("btnOtVaultMerge"),
  btnOtVaultRefresh: document.getElementById("btnOtVaultRefresh"),
  btnOtVaultExportExcel: document.getElementById("btnOtVaultExportExcel"),
  btnOtVaultClearYear: document.getElementById("btnOtVaultClearYear"),
  btnOtVaultDownload: document.getElementById("btnOtVaultDownload"),
  otVaultStatusText: document.getElementById("otVaultStatusText"),
  otVaultMeta: document.getElementById("otVaultMeta"),
  otVaultHeadRow: document.getElementById("otVaultHeadRow"),
  otVaultTableBody: document.getElementById("otVaultTableBody"),
  otVaultChartCanvas: document.getElementById("otVaultChartCanvas"),
  otVaultChartSizeBox: document.getElementById("otVaultChartSizeBox"),
  otVaultTitlePreview: document.getElementById("otVaultTitlePreview"),
  otVaultChartBgSelect: document.getElementById("otVaultChartBgSelect"),

  // Sick hours (manual) tab
  sickManualName: document.getElementById("sickManualName"),
  sickManualHours: document.getElementById("sickManualHours"),
  sickManualDays: document.getElementById("sickManualDays"),
  sickEmploymentPct: document.getElementById("sickEmploymentPct"),
  sickRatePct: document.getElementById("sickRatePct"),
  sickWeekHours: document.getElementById("sickWeekHours"),
  sickWorkdaysPerWeek: document.getElementById("sickWorkdaysPerWeek"),
  sickManualFormulaHint: document.getElementById("sickManualFormulaHint"),
  btnSickManualAdd: document.getElementById("btnSickManualAdd"),
  btnSickManualGenerate: document.getElementById("btnSickManualGenerate"),
  btnSickManualClear: document.getElementById("btnSickManualClear"),
  sickManualStatusText: document.getElementById("sickManualStatusText"),
  sickManualTableBody: document.getElementById("sickManualTableBody"),
  btnSickManualRemoveSelected: document.getElementById("btnSickManualRemoveSelected"),
  sickManualChartCanvas: document.getElementById("sickManualChartCanvas"),
  sickManualOrientation: document.getElementById("sickManualOrientation"),
  sickManualNameLimit: document.getElementById("sickManualNameLimit"),
  btnSickManualDownload: document.getElementById("btnSickManualDownload"),
  btnSickManualExportExcel: document.getElementById("btnSickManualExportExcel"),
  sickManualTitlePreview: document.getElementById("sickManualTitlePreview"),
  sickManualPaste: document.getElementById("sickManualPaste"),
  btnSickManualPasteApply: document.getElementById("btnSickManualPasteApply"),
  btnSickManualPasteClear: document.getElementById("btnSickManualPasteClear"),
};

/** Råtext per del för sammanslagen period (jan–mars m.m.) — sparas även i utkast (localStorage) */
const mergeQueue = [];

/** Utkast i webbläsaren (som schemaläggaren) — överlever stängt fönster / omladdning */
const DRAFT_LS_KEY = "mx_tidrapport_draft_v3";
let __draftSaveTimer = null;
let __draftReady = false;
let __draftRestoring = false;

function collectDraftSnapshot() {
  const st = window.__tidrapport_state;
  return {
    savedAt: Date.now(),
    paste: els.pasteInput?.value || "",
    month: els.monthSelect?.value || "",
    year: els.yearInput?.value || "",
    title: els.titleInput?.value || "",
    omfMode: els.omfModeSelect?.value || "",
    chartMeasure: els.chartMeasureSelect?.value || "",
    chartGroup: els.chartGroupSelect?.value || "",
    fullTimeWeekHours: els.fullTimeWeekHoursInput?.value || "",
    omfFullDayHours: els.omfFullDayHoursInput?.value || "",
    workdaysPerWeek: els.workdaysPerWeekInput?.value || "",
    orientation: els.orientationSelect?.value || "",
    verticalNames: els.verticalNamesSelect?.value || "",
    layout: els.layoutSelect?.value || "",
    namesPerSlide: els.namesPerSlideSelect?.value || "",
    analysisMode: els.analysisModeSelect?.value || "",
    forecastThroughDay: els.forecastThroughDay?.value || "",
    chartBg: els.chartBgSelect?.value || "",
    employee: els.employeeInput?.value || "",
    mergeQueue: mergeQueue.map((q) => ({
      label: String(q?.label || ""),
      text: String(q?.text || ""),
    })),
    selectedStatuses: st?.selectedStatuses instanceof Set ? [...st.selectedStatuses] : [],
    chartNameFilterEnabled: !!st?.chartNameFilterEnabled,
    chartNameFilter: st?.chartNameFilter instanceof Set ? [...st.chartNameFilter] : [],
  };
}

function saveDraftNow() {
  if (!__draftReady || __draftRestoring) return;
  try {
    const snap = collectDraftSnapshot();
    const hasWork =
      String(snap.paste || "").trim() ||
      (Array.isArray(snap.mergeQueue) && snap.mergeQueue.length > 0) ||
      String(snap.title || "").trim() ||
      String(snap.employee || "").trim();
    if (!hasWork) {
      localStorage.removeItem(DRAFT_LS_KEY);
      return;
    }
    localStorage.setItem(DRAFT_LS_KEY, JSON.stringify(snap));
  } catch (e) {
    console.warn("tidrapport draft save failed", e);
  }
}

function scheduleDraftSave() {
  if (!__draftReady || __draftRestoring) return;
  if (__draftSaveTimer) clearTimeout(__draftSaveTimer);
  __draftSaveTimer = setTimeout(() => {
    __draftSaveTimer = null;
    saveDraftNow();
  }, 400);
}

function clearDraftStorage() {
  if (__draftSaveTimer) {
    clearTimeout(__draftSaveTimer);
    __draftSaveTimer = null;
  }
  try {
    localStorage.removeItem(DRAFT_LS_KEY);
  } catch (e) {
    console.warn("tidrapport draft clear failed", e);
  }
}

function loadDraftSnapshot() {
  try {
    const raw = localStorage.getItem(DRAFT_LS_KEY);
    if (!raw) return null;
    const data = JSON.parse(raw);
    if (!data || typeof data !== "object") return null;
    return data;
  } catch (e) {
    console.warn("tidrapport draft load failed", e);
    return null;
  }
}

function formatDraftSavedAt(ts) {
  const n = Number(ts);
  if (!Number.isFinite(n) || n <= 0) return "";
  try {
    return new Date(n).toLocaleString("sv-SE", {
      year: "numeric",
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return "";
  }
}

function applyDraftSnapshot(draft) {
  if (!draft || typeof draft !== "object") return false;
  __draftRestoring = true;
  try {
    const setVal = (el, v) => {
      if (!el || v == null || v === "") return;
      el.value = String(v);
    };
    setVal(els.monthSelect, draft.month);
    setVal(els.yearInput, draft.year);
    setVal(els.titleInput, draft.title);
    setVal(els.omfModeSelect, draft.omfMode);
    setVal(els.chartMeasureSelect, draft.chartMeasure);
    setVal(els.chartGroupSelect, draft.chartGroup);
    setVal(els.fullTimeWeekHoursInput, draft.fullTimeWeekHours);
    setVal(els.omfFullDayHoursInput, draft.omfFullDayHours);
    setVal(els.workdaysPerWeekInput, draft.workdaysPerWeek);
    setVal(els.orientationSelect, draft.orientation);
    setVal(els.verticalNamesSelect, draft.verticalNames);
    setVal(els.layoutSelect, draft.layout);
    setVal(els.namesPerSlideSelect, draft.namesPerSlide);
    setVal(els.analysisModeSelect, draft.analysisMode);
    setVal(els.forecastThroughDay, draft.forecastThroughDay);
    setVal(els.chartBgSelect, draft.chartBg);
    setVal(els.employeeInput, draft.employee);
    if (els.pasteInput) els.pasteInput.value = String(draft.paste || "");

    mergeQueue.length = 0;
    if (Array.isArray(draft.mergeQueue)) {
      for (const q of draft.mergeQueue) {
        if (!q || typeof q !== "object") continue;
        const text = String(q.text || "");
        if (!text.trim()) continue;
        mergeQueue.push({
          label: cleanStr(q.label) || `Del ${mergeQueue.length + 1}`,
          text,
        });
      }
    }
    renderMergeQueueList();

    updateNominalDayHoursHint();
    updateForecastMonthInfo();
    updateAnalysisPanels();
    if (els.layoutSelect) applyLayoutMode(cleanStr(els.layoutSelect.value) || "side");

    const paste = String(draft.paste || "");
    const selected = Array.isArray(draft.selectedStatuses)
      ? draft.selectedStatuses.map((s) => String(s)).filter(Boolean)
      : null;
    if (paste.trim()) {
      regenerateFromText(paste, selected && selected.length ? selected : null);
      if (window.__tidrapport_state) {
        if (draft.chartNameFilterEnabled && Array.isArray(draft.chartNameFilter)) {
          window.__tidrapport_state.chartNameFilterEnabled = true;
          window.__tidrapport_state.chartNameFilter = new Set(
            draft.chartNameFilter.map((n) => String(n)).filter(Boolean)
          );
        }
        const emp = cleanStr(els.employeeInput?.value);
        window.__tidrapport_state.employeeName = emp || null;
        if (els.orientationSelect) {
          window.__tidrapport_state.orientation =
            cleanStr(els.orientationSelect.value) || "horizontal";
        }
        if (els.verticalNamesSelect) {
          window.__tidrapport_state.verticalNames =
            cleanStr(els.verticalNamesSelect.value) || "20";
        }
        if (els.layoutSelect) {
          window.__tidrapport_state.layout = cleanStr(els.layoutSelect.value) || "side";
        }
        safeRenderAll(window.__tidrapport_state);
      }
    }

    const when = formatDraftSavedAt(draft.savedAt);
    const parts = [];
    if (paste.trim()) parts.push("data i rutan");
    if (mergeQueue.length) parts.push(`${mergeQueue.length} del(ar) i kö`);
    const what = parts.length ? parts.join(" + ") : "inställningar";
    if (els.statusText) {
      els.statusText.textContent = when
        ? `Återställde utkast (${what}) från ${when}.`
        : `Återställde utkast (${what}).`;
    }
    return true;
  } finally {
    __draftRestoring = false;
  }
}

let __mergeFeedbackTimer = null;
/** Meddelande direkt under sammanslagningsknapparna (användaren ser sällan statusraden längre ner). */
function setMergeFeedback(msg, kind) {
  const el = els.mergeQueueFeedback || document.getElementById("mergeQueueFeedback");
  if (!el) return;
  const tone =
    kind === "err"
      ? "text-red-400"
      : kind === "ok"
        ? "text-emerald-400"
        : "text-slate-400";
  el.className = `text-xs mt-1 min-h-[1.25rem] font-medium ${tone}`;
  el.textContent = msg || "";
  if (__mergeFeedbackTimer) {
    clearTimeout(__mergeFeedbackTimer);
    __mergeFeedbackTimer = null;
  }
  if (msg) {
    __mergeFeedbackTimer = setTimeout(() => {
      el.textContent = "";
      el.className = "text-xs mt-1 min-h-[1.25rem] font-medium text-slate-400";
      __mergeFeedbackTimer = null;
    }, 16000);
  }
}

/** Tabelltext från Excel/Sheets — behåll radbrytningar och tabbar (cleanStr på hela strängen förstör strukturen). */
function normalizePastedTableString(raw) {
  let s = String(raw ?? "").replace(/^\uFEFF/, "");
  s = s.replace(/\r\n/g, "\n").replace(/\r/g, "\n");
  s = s.replace(/[\u00A0\u2007\u202F]/g, " ");
  return s.trim();
}

function rawPasteFromInput() {
  return normalizePastedTableString(els.pasteInput?.value);
}

function setActiveTab(tab) {
  const isOvertime = tab === "overtime";
  const isSickManual = tab === "sickManual";
  const isTidrapport = !isOvertime && !isSickManual;
  if (els.panelTidrapport) els.panelTidrapport.classList.toggle("hidden", !isTidrapport);
  if (els.panelOvertime) els.panelOvertime.classList.toggle("hidden", !isOvertime);
  if (els.panelSickManual) els.panelSickManual.classList.toggle("hidden", !isSickManual);

  const setBtn = (btn, active) => {
    if (!btn) return;
    btn.setAttribute("aria-selected", active ? "true" : "false");
    btn.className = active
      ? "px-4 py-2 rounded-lg text-sm font-semibold bg-slate-800 text-slate-100"
      : "px-4 py-2 rounded-lg text-sm font-semibold text-slate-300 hover:bg-slate-800/70";
  };
  setBtn(els.tabTidrapport, isTidrapport);
  setBtn(els.tabOvertime, isOvertime);
  setBtn(els.tabSickManual, isSickManual);
}

// -----------------------
// Overtime (manual) tab
// -----------------------

const OVERTIME_LS_KEY = "mx_overtime_v1";
let overtimeChart = null;
let overtimeRows = [];

const OVERTIME_SETTINGS_LS_KEY = "mx_overtime_settings_v1";
let overtimeChartMode = "timeline";

function overtimeLabelFromParts(year, month1to12) {
  const m = SWEDISH_MONTHS[month1to12 - 1] || "";
  const abbr = m ? m.slice(0, 3) : "?";
  const nice = abbr ? abbr.charAt(0).toUpperCase() + abbr.slice(1).toLowerCase() : "?";
  return `${nice} ${year}`;
}

function overtimeKey(year, month1to12) {
  return `${year}-${String(month1to12).padStart(2, "0")}`;
}

function overtimeMonthAbbr(month1to12) {
  const m = SWEDISH_MONTHS[month1to12 - 1] || "";
  const abbr = m ? m.slice(0, 3) : "?";
  return abbr ? abbr.charAt(0).toUpperCase() + abbr.slice(1).toLowerCase() : "?";
}

function parseOvertimeHours(raw) {
  const n = parseHourNumber(raw);
  return n != null && Number.isFinite(n) ? n : null;
}

function loadOvertimeSettings() {
  try {
    const raw = localStorage.getItem(OVERTIME_SETTINGS_LS_KEY);
    if (!raw) return { chartMode: "timeline" };
    const obj = JSON.parse(raw);
    const cm = cleanStr(obj?.chartMode);
    if (cm === "compare_years_by_month" || cm === "timeline") return { chartMode: cm };
    return { chartMode: "timeline" };
  } catch {
    return { chartMode: "timeline" };
  }
}

function saveOvertimeSettings() {
  try {
    localStorage.setItem(OVERTIME_SETTINGS_LS_KEY, JSON.stringify({ chartMode: overtimeChartMode }));
  } catch {
    // ignore
  }
}

function loadOvertimeFromStorage() {
  try {
    const raw = localStorage.getItem(OVERTIME_LS_KEY);
    if (!raw) return [];
    const arr = JSON.parse(raw);
    if (!Array.isArray(arr)) return [];
    return arr
      .map((r) => ({
        key: cleanStr(r?.key),
        label: cleanStr(r?.label),
        hours: typeof r?.hours === "number" ? r.hours : Number(r?.hours),
      }))
      .filter((r) => r.key && r.label && Number.isFinite(r.hours));
  } catch {
    return [];
  }
}

function saveOvertimeToStorage(rows) {
  try {
    localStorage.setItem(OVERTIME_LS_KEY, JSON.stringify(rows));
  } catch {
    // ignore
  }
}

function sortOvertimeRows(rows) {
  return [...rows].sort((a, b) => a.key.localeCompare(b.key, "sv"));
}

function renderOvertimeTable() {
  if (!els.overtimeTableBody) return;
  els.overtimeTableBody.innerHTML = "";
  const rows = sortOvertimeRows(overtimeRows);
  for (const r of rows) {
    const tr = document.createElement("tr");
    tr.className = "border-b border-slate-800";
    const tdCb = document.createElement("td");
    tdCb.className = "px-3 py-2";
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.className = "accent-amber-500";
    cb.dataset.key = r.key;
    tdCb.appendChild(cb);

    const tdP = document.createElement("td");
    tdP.className = "px-3 py-2 whitespace-nowrap";
    tdP.textContent = r.label;

    const tdH = document.createElement("td");
    tdH.className = "px-3 py-2 text-right tabular-nums";
    tdH.textContent = round2(r.hours).toFixed(2).replace(/\.00$/, "");

    tr.appendChild(tdCb);
    tr.appendChild(tdP);
    tr.appendChild(tdH);
    els.overtimeTableBody.appendChild(tr);
  }
}

function ensureOvertimeChart() {
  if (!els.overtimeChartCanvas) return null;
  if (overtimeChart) return overtimeChart;
  if (typeof Chart === "undefined") return null;
  const ctx = els.overtimeChartCanvas.getContext("2d");
  overtimeChart = new Chart(ctx, {
    type: "bar",
    data: { labels: [], datasets: [] },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      events: [],
      animation: false,
      plugins: {
        legend: { display: false, labels: { color: "#e2e8f0", font: { size: 12 } } },
        tooltip: { enabled: false },
        title: { display: true, text: "Övertid per månad (manuell)", color: "#e2e8f0", font: { size: 14 } },
        tidrapportValueLabels: { enabled: true, mode: "each", integerLabels: false, fontSize: 11, pad: 6, color: "#f8fafc", strokeColor: "rgba(15, 23, 42, 0.85)" },
      },
      scales: {
        x: { ticks: { color: "#cbd5e1", font: { size: 12 } }, grid: { color: "rgba(148,163,184,0.12)" } },
        y: { beginAtZero: true, ticks: { color: "#cbd5e1", font: { size: 12 } }, grid: { color: "rgba(148,163,184,0.10)" } },
      },
    },
  });
  return overtimeChart;
}

function renderOvertimeChart() {
  const c = ensureOvertimeChart();
  if (!c) return;
  const rows = sortOvertimeRows(overtimeRows);

  const mode = overtimeChartMode === "compare_years_by_month" ? "compare_years_by_month" : "timeline";
  if (mode === "compare_years_by_month") {
    // X = months, datasets = years; bars side-by-side per month.
    const parsed = rows
      .map((r) => {
        const m = /^(\d{4})-(\d{2})$/.exec(r.key);
        if (!m) return null;
        const y = parseInt(m[1], 10);
        const mo = parseInt(m[2], 10);
        if (!Number.isFinite(y) || !Number.isFinite(mo) || mo < 1 || mo > 12) return null;
        return { y, mo, hours: round2(r.hours) };
      })
      .filter(Boolean);

    const years = [...new Set(parsed.map((p) => p.y))].sort((a, b) => a - b);
    const monthHas = new Array(12).fill(false);
    for (const p of parsed) monthHas[p.mo - 1] = true;
    const monthIdxs = monthHas
      .map((has, idx) => ({ has, idx }))
      .filter((x) => x.has)
      .map((x) => x.idx);
    const labels = monthIdxs.map((idx) => overtimeMonthAbbr(idx + 1));
    c.data.labels = labels;

    const singleYear = years.length === 1;
    const datasets = years.map((y, yi) => {
      const bg = singleYear
        ? monthIdxs.map((idx) => rgbaFromHex(palette(idx), 0.78))
        : rgbaFromHex(palette(yi), 0.78);
      const bd = singleYear
        ? monthIdxs.map((idx) => rgbaFromHex(palette(idx), 1))
        : rgbaFromHex(palette(yi), 1);
      const data = monthIdxs.map((idx) => {
        const mo = idx + 1;
        const hit = parsed.find((p) => p.y === y && p.mo === mo);
        return hit ? hit.hours : 0;
      });
      return { label: String(y), data, backgroundColor: bg, borderColor: bd, borderWidth: 1 };
    });

    c.data.datasets = datasets;
    c.options.plugins.legend.display = !singleYear;
    c.options.plugins.tidrapportValueLabels.mode = "each";
    c.options.plugins.tidrapportValueLabels.integerLabels = false;
    c.options.scales.x.stacked = false;
    c.options.scales.y.stacked = false;

    const ttl = rows.length ? `Övertid per månad — jämför år (staplar: ${rows.length})` : "Övertid per månad — jämför år";
    c.options.plugins.title.text = ttl;
    if (els.overtimeTitlePreview) els.overtimeTitlePreview.textContent = ttl;
    if (c.options.plugins.tidrapportValueLabels) {
      c.options.plugins.tidrapportValueLabels.pad = 10;
      c.options.plugins.tidrapportValueLabels.rotateVertical = true;
    }
    applyChartThemeToInstance(c);
    return;
  }

  // timeline mode: one bar per row, unique color per bar
  const labels = rows.map((r) => r.label);
  const data = rows.map((r) => round2(r.hours));
  const barColors = rows.map((_, i) => palette(i));
  c.data.labels = labels;
  c.data.datasets = [
    {
      label: "Övertid",
      data,
      backgroundColor: barColors.map((hex) => rgbaFromHex(hex, 0.78)),
      borderColor: barColors.map((hex) => rgbaFromHex(hex, 1)),
      borderWidth: 1,
    },
  ];
  c.options.plugins.legend.display = false;
  c.options.plugins.tidrapportValueLabels.mode = "each";
  c.options.plugins.tidrapportValueLabels.integerLabels = false;
  c.options.scales.x.stacked = false;
  c.options.scales.y.stacked = false;

  const ttl = rows.length ? `Övertid per månad (manuell) · Staplar: ${rows.length}` : "Övertid per månad (manuell)";
  c.options.plugins.title.text = ttl;
  c.options.plugins.tidrapportValueLabels.enabled = true;
  if (c.options.plugins.tidrapportValueLabels) {
    c.options.plugins.tidrapportValueLabels.pad = 10;
    c.options.plugins.tidrapportValueLabels.rotateVertical = true;
  }
  if (els.overtimeTitlePreview) els.overtimeTitlePreview.textContent = ttl;
  applyChartThemeToInstance(c);
}

function setOvertimeStatus(msg) {
  if (els.overtimeStatusText) els.overtimeStatusText.textContent = msg || "";
}

function addOvertimeRowFromInputs() {
  const y = parseInt(cleanStr(els.overtimeYear?.value), 10);
  const mIdx = SWEDISH_MONTHS.indexOf(cleanStr(els.overtimeMonth?.value));
  const h = parseOvertimeHours(els.overtimeHours?.value);
  if (!Number.isFinite(y) || y < 1900 || y > 2100 || mIdx < 0 || h == null) {
    setOvertimeStatus("Fyll i månad, år och timmar.");
    return;
  }
  const month = mIdx + 1;
  const key = overtimeKey(y, month);
  const label = overtimeLabelFromParts(y, month);

  const existingIdx = overtimeRows.findIndex((r) => r.key === key);
  const row = { key, label, hours: h };
  if (existingIdx >= 0) overtimeRows[existingIdx] = row;
  else overtimeRows.push(row);

  saveOvertimeToStorage(overtimeRows);
  renderOvertimeTable();
  renderOvertimeChart();
  setOvertimeStatus(existingIdx >= 0 ? `Uppdaterade ${label}.` : `Lade till ${label}.`);
}

function applyOvertimePaste() {
  const raw = normalizePastedTableString(els.overtimePaste?.value || "");
  if (!raw) {
    setOvertimeStatus("Klistringsrutan är tom.");
    return;
  }
  const lines = raw.split("\n").map((l) => l.trim()).filter(Boolean);
  let added = 0;
  let skipped = 0;
  for (const line of lines) {
    const parts = line.split(/\t|;|,|\s{2,}/).map((p) => p.trim()).filter(Boolean);
    if (parts.length < 2) {
      skipped += 1;
      continue;
    }
    const ym = parts[0];
    const m = ym.match(/^(\d{4})-(\d{2})$/);
    if (!m) {
      skipped += 1;
      continue;
    }
    const y = parseInt(m[1], 10);
    const month = parseInt(m[2], 10);
    const h = parseOvertimeHours(parts[1]);
    if (!Number.isFinite(y) || y < 1900 || y > 2100 || !Number.isFinite(month) || month < 1 || month > 12 || h == null) {
      skipped += 1;
      continue;
    }
    const key = overtimeKey(y, month);
    const label = overtimeLabelFromParts(y, month);
    const existingIdx = overtimeRows.findIndex((r) => r.key === key);
    const row = { key, label, hours: h };
    if (existingIdx >= 0) overtimeRows[existingIdx] = row;
    else overtimeRows.push(row);
    added += 1;
  }
  saveOvertimeToStorage(overtimeRows);
  renderOvertimeTable();
  renderOvertimeChart();
  setOvertimeStatus(`Klart: ${added} rad(er) inlagda${skipped ? `, ${skipped} hoppades över` : ""}.`);
}

// ------------------------------
// Övertid årskista (per person) — sparas lokalt, fylls på månadsvis
// ------------------------------

const OT_VAULT_LS_KEY = "mx_overtime_people_v1";
/** @type {{ years: Record<string, Record<string, Record<string, number>>> }} */
let otVault = { years: {} };
let otVaultChart = null;

function loadOtVault() {
  try {
    const raw = localStorage.getItem(OT_VAULT_LS_KEY);
    if (!raw) return { years: {} };
    const obj = JSON.parse(raw);
    if (!obj || typeof obj !== "object") return { years: {} };
    return { years: obj.years && typeof obj.years === "object" ? obj.years : {} };
  } catch {
    return { years: {} };
  }
}

function saveOtVault() {
  try {
    localStorage.setItem(OT_VAULT_LS_KEY, JSON.stringify(otVault));
  } catch (e) {
    console.warn("Kunde inte spara övertidskista", e);
  }
}

function getOtVaultYear() {
  const y = parseInt(cleanStr(els.otVaultYear?.value), 10);
  if (Number.isFinite(y) && y >= 2000 && y <= 2100) return y;
  return new Date().getFullYear();
}

function getOtVaultMonth1to12() {
  const mIdx = SWEDISH_MONTHS.indexOf(cleanStr(els.otVaultMonth?.value));
  return mIdx >= 0 ? mIdx + 1 : new Date().getMonth() + 1;
}

function ensureOtVaultYear(year) {
  const key = String(year);
  if (!otVault.years[key]) otVault.years[key] = {};
  return otVault.years[key];
}

function setOtVaultStatus(msg) {
  if (els.otVaultStatusText) els.otVaultStatusText.textContent = msg || "";
}

function otVaultPeopleSorted(yearMap) {
  return Object.keys(yearMap || {}).sort((a, b) => a.localeCompare(b, "sv"));
}

function otVaultPersonTotal(monthsMap) {
  let t = 0;
  for (let m = 1; m <= 12; m += 1) {
    const v = Number(monthsMap?.[String(m)]);
    if (Number.isFinite(v)) t += v;
  }
  return t;
}

function otVaultActiveMonths(yearMap) {
  const has = new Array(12).fill(false);
  for (const name of Object.keys(yearMap || {})) {
    const mm = yearMap[name] || {};
    for (let m = 1; m <= 12; m += 1) {
      const v = Number(mm[String(m)]);
      if (Number.isFinite(v) && v !== 0) has[m - 1] = true;
    }
  }
  // Visa även vald månad även om 0, så kunden ser kolumnen
  const sel = getOtVaultMonth1to12();
  if (sel >= 1 && sel <= 12) has[sel - 1] = true;
  return has;
}

function mergeOtVaultMonthHours(year, month1to12, pairs) {
  const yMap = ensureOtVaultYear(year);
  let updated = 0;
  for (const { name, hours } of pairs) {
    const nm = cleanStr(name);
    if (!nm || hours == null || !Number.isFinite(hours)) continue;
    if (!yMap[nm]) yMap[nm] = {};
    yMap[nm][String(month1to12)] = round2(hours);
    updated += 1;
  }
  saveOtVault();
  return updated;
}

function mergeOtVaultMatrix(year, byNameMonths) {
  const yMap = ensureOtVaultYear(year);
  let people = 0;
  let cells = 0;
  for (const [name, months] of Object.entries(byNameMonths || {})) {
    const nm = cleanStr(name);
    if (!nm) continue;
    if (!yMap[nm]) yMap[nm] = {};
    people += 1;
    for (const [m, h] of Object.entries(months || {})) {
      if (!Number.isFinite(Number(h))) continue;
      yMap[nm][String(m)] = round2(Number(h));
      cells += 1;
    }
  }
  saveOtVault();
  return { people, cells };
}

/** Tolka klistring: antingen Namn+Summa (en månad) eller Namn+månadskolumner. */
function parseOtVaultPaste(raw) {
  const text = normalizePastedTableString(raw || "");
  if (!text.trim()) return { kind: "empty" };

  const lines = splitRows(text);
  if (lines.length < 2) return { kind: "empty" };

  const delims = ["\t", ";", ","];
  for (let start = 0; start < Math.min(lines.length, 6); start += 1) {
    for (const delim of delims) {
      const headers = trimTrailingEmptyCells(splitCellsForTable(lines[start], delim));
      if (headers.length < 2) continue;
      const colName = pickCol(headers, ["Namn", "Name"]);
      if (!colName) continue;

      const monthCols = [];
      const used = new Set();
      for (const h of headers) {
        if (normHeader(h) === normHeader(colName)) continue;
        if (["totalt", "total", "summa", "summa (h)", "summa h", "år", "year"].includes(normHeader(h))) {
          continue;
        }
        const m = monthHeaderToNumber(h);
        if (m == null || used.has(m)) continue;
        used.add(m);
        monthCols.push({ header: h, month: m });
      }

      if (monthCols.length >= 2) {
        const byName = {};
        for (let i = start + 1; i < lines.length; i += 1) {
          const cells = splitCellsForTable(lines[i], delim);
          if (!cells.length) continue;
          const row = {};
          headers.forEach((h, idx) => {
            row[h] = cells[idx] ?? "";
          });
          const name = cleanStr(row[colName]);
          if (!name || /^totalt$/i.test(name)) continue;
          if (!byName[name]) byName[name] = {};
          for (const mc of monthCols) {
            const h = parseOvertimeHours(row[mc.header]);
            if (h == null) continue;
            byName[name][String(mc.month)] = h;
          }
        }
        return { kind: "matrix", byName };
      }

      // En månad: Namn + Summa / Timmar / värde
      const colHours =
        pickCol(headers, [
          "Summa (h)",
          "Summa",
          "Timmar",
          "Övertid",
          "Overtid",
          "Hours",
          "Totalt",
          "Total",
        ]) || (headers.length === 2 ? headers.find((h) => normHeader(h) !== normHeader(colName)) : null);
      if (!colHours) continue;

      const pairs = [];
      for (let i = start + 1; i < lines.length; i += 1) {
        const cells = splitCellsForTable(lines[i], delim);
        if (!cells.length) continue;
        const row = {};
        headers.forEach((h, idx) => {
          row[h] = cells[idx] ?? "";
        });
        const name = cleanStr(row[colName]);
        if (!name || /^totalt$/i.test(name)) continue;
        const hours = parseOvertimeHours(row[colHours]);
        if (hours == null) continue;
        pairs.push({ name, hours });
      }
      if (pairs.length) return { kind: "month", pairs };
    }
  }

  // Fallback: två kolumner utan rubrik
  const pairs = [];
  for (const line of lines) {
    const parts = line.split(/\t|;|,|\s{2,}/).map((p) => p.trim()).filter(Boolean);
    if (parts.length < 2) continue;
    if (/^namn$/i.test(parts[0])) continue;
    const hours = parseOvertimeHours(parts[parts.length - 1]);
    if (hours == null) continue;
    const name = parts.slice(0, -1).join(" ");
    if (!name || /^totalt$/i.test(name)) continue;
    pairs.push({ name, hours });
  }
  if (pairs.length) return { kind: "month", pairs };
  return { kind: "unknown" };
}

function applyOtVaultPaste() {
  const year = getOtVaultYear();
  if (els.otVaultYear) els.otVaultYear.value = String(year);
  const parsed = parseOtVaultPaste(els.otVaultPaste?.value || "");
  if (parsed.kind === "empty") {
    setOtVaultStatus("Klistringsrutan är tom.");
    return;
  }
  if (parsed.kind === "matrix") {
    const { people, cells } = mergeOtVaultMatrix(year, parsed.byName);
    setOtVaultStatus(`Matris sparad: ${people} personer, ${cells} månadsvärden (${year}).`);
    refreshOtVaultUi();
    return;
  }
  if (parsed.kind === "month") {
    const month = getOtVaultMonth1to12();
    const n = mergeOtVaultMonthHours(year, month, parsed.pairs);
    const mName = SWEDISH_MONTHS[month - 1] || "?";
    setOtVaultStatus(`Fyllde på ${mName} ${year}: ${n} personer. Övriga månader orörda.`);
    refreshOtVaultUi();
    return;
  }
  setOtVaultStatus("Kände inte igen formatet. Klistra Namn+Summa eller Namn+månadskolumner.");
}

function renderOtVaultTable() {
  if (!els.otVaultHeadRow || !els.otVaultTableBody) return;
  const year = getOtVaultYear();
  const yMap = otVault.years[String(year)] || {};
  const names = otVaultPeopleSorted(yMap);
  const active = otVaultActiveMonths(yMap);
  const months = active
    .map((on, idx) => (on ? idx + 1 : null))
    .filter(Boolean);

  els.otVaultHeadRow.innerHTML = "";
  const hr = document.createElement("tr");
  const thName = document.createElement("th");
  thName.className = "text-left px-2 py-2 sticky left-0 bg-slate-950";
  thName.textContent = "Namn";
  hr.appendChild(thName);
  for (const m of months) {
    const th = document.createElement("th");
    th.className = "text-right px-2 py-2 whitespace-nowrap";
    th.textContent = overtimeMonthAbbr(m);
    hr.appendChild(th);
  }
  const thTot = document.createElement("th");
  thTot.className = "text-right px-2 py-2";
  thTot.textContent = "Totalt";
  hr.appendChild(thTot);
  els.otVaultHeadRow.appendChild(hr);

  els.otVaultTableBody.innerHTML = "";
  const ranked = names
    .map((name) => ({ name, total: otVaultPersonTotal(yMap[name]) }))
    .sort((a, b) => b.total - a.total || a.name.localeCompare(b.name, "sv"));

  for (const { name, total } of ranked) {
    const tr = document.createElement("tr");
    tr.className = "border-b border-slate-800/80";
    const tdN = document.createElement("td");
    tdN.className = "text-left px-2 py-1.5 sticky left-0 bg-slate-950 whitespace-nowrap";
    tdN.textContent = name;
    tr.appendChild(tdN);
    for (const m of months) {
      const td = document.createElement("td");
      td.className = "text-right px-2 py-1.5 tabular-nums";
      const v = Number(yMap[name]?.[String(m)] || 0);
      td.textContent = v ? String(round2(v)).replace(".", ",") : "0";
      tr.appendChild(td);
    }
    const tdT = document.createElement("td");
    tdT.className = "text-right px-2 py-1.5 font-semibold tabular-nums";
    tdT.textContent = String(round2(total)).replace(".", ",");
    tr.appendChild(tdT);
    els.otVaultTableBody.appendChild(tr);
  }

  if (els.otVaultMeta) {
    els.otVaultMeta.textContent = names.length
      ? `${year} · ${names.length} personer · sparat i webbläsaren`
      : `${year} · tomt — klistra första månaden`;
  }
}

function ensureOtVaultChart() {
  if (!els.otVaultChartCanvas || typeof Chart === "undefined") return null;
  if (otVaultChart) return otVaultChart;
  otVaultChart = new Chart(els.otVaultChartCanvas.getContext("2d"), {
    type: "bar",
    data: { labels: [], datasets: [] },
    options: {
      indexAxis: "y",
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      plugins: {
        legend: { display: false },
        title: { display: true, text: "Övertid per person", color: "#e2e8f0", font: { size: 14 } },
        tidrapportValueLabels: {
          enabled: true,
          mode: "each",
          integerLabels: false,
          fontSize: 11,
          pad: 6,
          color: "#f8fafc",
          strokeColor: "rgba(15, 23, 42, 0.85)",
        },
      },
      scales: {
        x: { beginAtZero: true, ticks: { color: "#cbd5e1" }, grid: { color: "rgba(148,163,184,0.12)" } },
        y: { ticks: { color: "#cbd5e1", font: { size: 11 } }, grid: { display: false } },
      },
    },
  });
  return otVaultChart;
}

function renderOtVaultChart() {
  const c = ensureOtVaultChart();
  if (!c) return;
  const year = getOtVaultYear();
  const yMap = otVault.years[String(year)] || {};
  const scope = cleanStr(els.otVaultChartScope?.value) === "month" ? "month" : "ytd";
  const month = getOtVaultMonth1to12();

  const rows = otVaultPeopleSorted(yMap)
    .map((name) => {
      const hours =
        scope === "month"
          ? Number(yMap[name]?.[String(month)] || 0)
          : otVaultPersonTotal(yMap[name]);
      return { name, hours: round2(hours) };
    })
    .filter((r) => r.hours > 0)
    .sort((a, b) => b.hours - a.hours);

  const limit = 40;
  const shown = rows.slice(0, limit);
  c.data.labels = shown.map((r) => r.name);
  const colors = shown.map((_, i) => palette(i));
  c.data.datasets = [
    {
      label: "Övertid",
      data: shown.map((r) => r.hours),
      backgroundColor: colors.map((hex) => rgbaFromHex(hex, 0.78)),
      borderColor: colors.map((hex) => rgbaFromHex(hex, 1)),
      borderWidth: 1,
    },
  ];

  const scopeLabel =
    scope === "month"
      ? `${SWEDISH_MONTHS[month - 1] || "?"} ${year}`
      : `Hittills ${year}`;
  const ttl = shown.length
    ? `Övertid per person — ${scopeLabel} · ${shown.length}${rows.length > limit ? `/${rows.length}` : ""}`
    : `Övertid per person — ${scopeLabel}`;
  c.options.plugins.title.text = ttl;
  if (els.otVaultTitlePreview) els.otVaultTitlePreview.textContent = ttl;

  // Höjd efter antal namn
  if (els.otVaultChartSizeBox) {
    const h = Math.max(320, 28 * shown.length + 80);
    els.otVaultChartSizeBox.style.height = `${h}px`;
  }
  applyChartThemeToInstance(c);
  c.update();
}

function refreshOtVaultUi() {
  renderOtVaultTable();
  renderOtVaultChart();
}

function clearOtVaultYear() {
  const year = getOtVaultYear();
  const ok = window.confirm(`Töm hela övertidskistan för ${year}? Detta går inte att ångra.`);
  if (!ok) return;
  delete otVault.years[String(year)];
  saveOtVault();
  setOtVaultStatus(`Tömde ${year}.`);
  refreshOtVaultUi();
}

function exportOtVaultExcel() {
  const year = getOtVaultYear();
  const yMap = otVault.years[String(year)] || {};
  const names = otVaultPeopleSorted(yMap);
  if (!names.length) {
    alert("Inget sparat för året ännu.");
    return;
  }
  const active = otVaultActiveMonths(yMap);
  const months = active.map((on, idx) => (on ? idx + 1 : null)).filter(Boolean);
  const headers = ["Namn", ...months.map((m) => SWEDISH_MONTHS[m - 1]), "Totalt (h)"];
  const ranked = names
    .map((name) => ({ name, total: otVaultPersonTotal(yMap[name]) }))
    .sort((a, b) => b.total - a.total || a.name.localeCompare(b.name, "sv"));

  const rows = ranked.map(({ name, total }) => {
    const cells = [name];
    for (const m of months) {
      const v = Number(yMap[name]?.[String(m)] || 0);
      cells.push(String(round2(v)).replace(".", ","));
    }
    cells.push(String(round2(total)).replace(".", ","));
    return cells;
  });

  // TOTALT-rad
  const totRow = ["TOTALT"];
  for (const m of months) {
    let s = 0;
    for (const name of names) s += Number(yMap[name]?.[String(m)] || 0);
    totRow.push(String(round2(s)).replace(".", ","));
  }
  let grand = 0;
  for (const name of names) grand += otVaultPersonTotal(yMap[name]);
  totRow.push(String(round2(grand)).replace(".", ","));
  rows.push(totRow);

  renderOtVaultChart();
  let pngUrl = "";
  try {
    const c = ensureOtVaultChart();
    if (c) pngUrl = c.toBase64Image("image/png", 1);
  } catch (e) {
    console.warn("Övertid vault PNG failed", e);
  }

  const title = `Övertid ${year}`;
  downloadMhtmlExcel({
    title,
    headers,
    rows,
    pngDataUrl: pngUrl,
    filenameBase: title,
  });
  setOtVaultStatus(`Excel sparad för ${year} (${names.length} personer).`);
}

otVault = loadOtVault();
if (els.otVaultYear && !els.otVaultYear.value) {
  els.otVaultYear.value = String(new Date().getFullYear());
}
if (els.otVaultMonth && !els.otVaultMonth.value) {
  els.otVaultMonth.value = SWEDISH_MONTHS[new Date().getMonth()] || "Januari";
}

// ------------------------------
// Sick hours (manual calculation)
// ------------------------------

const SICK_MANUAL_LS_KEY = "mx_sick_manual_v1";
let sickManualChart = null;
let sickManualRows = [];

function parsePct(raw, fallback = null) {
  const n = parseHourNumber(raw);
  if (n == null || !Number.isFinite(n)) return fallback;
  return Math.max(0, Math.min(100, n));
}

function sickManualDefaults() {
  const employmentPct = parsePct(els.sickEmploymentPct?.value, 100);
  const sickPct = parsePct(els.sickRatePct?.value, 100);
  const weekHours = parseHourNumber(els.sickWeekHours?.value) ?? 36.33;
  const workdaysPerWeek = parseInt(cleanStr(els.sickWorkdaysPerWeek?.value), 10);
  return {
    employmentPct,
    sickPct,
    weekHours: Number.isFinite(weekHours) && weekHours > 0 ? weekHours : 36.33,
    workdaysPerWeek:
      Number.isFinite(workdaysPerWeek) && workdaysPerWeek >= 1 && workdaysPerWeek <= 7 ? workdaysPerWeek : 5,
  };
}

function calculateSickManualHours(days, employmentPct, sickPct, weekHours, workdaysPerWeek) {
  if (!(Number(days) >= 0) || !(Number(weekHours) > 0) || !(Number(workdaysPerWeek) > 0)) return null;
  return (days * weekHours / workdaysPerWeek * employmentPct * sickPct) / 10000;
}

function sickManualRowHours(row) {
  if (Number.isFinite(row?.hours)) return Number(row.hours);
  return calculateSickManualHours(
    row.days,
    row.employmentPct,
    row.sickPct,
    row.weekHours,
    row.workdaysPerWeek
  );
}

function loadSickManualFromStorage() {
  try {
    const raw = localStorage.getItem(SICK_MANUAL_LS_KEY);
    if (!raw) return [];
    const arr = JSON.parse(raw);
    if (!Array.isArray(arr)) return [];
    return arr
      .map((r) => ({
        id: cleanStr(r?.id) || `sick_${Date.now()}_${Math.random().toString(16).slice(2)}`,
        name: cleanStr(r?.name),
        days: Number(r?.days),
        employmentPct: Number(r?.employmentPct),
        sickPct: Number(r?.sickPct),
        weekHours: Number(r?.weekHours),
        workdaysPerWeek: Number(r?.workdaysPerWeek),
        hours: Number.isFinite(Number(r?.hours)) ? Number(r.hours) : null,
      }))
      .filter((r) => r.name && Number.isFinite(r.days) && Number.isFinite(sickManualRowHours(r)));
  } catch {
    return [];
  }
}

function saveSickManualToStorage(rows) {
  try {
    localStorage.setItem(SICK_MANUAL_LS_KEY, JSON.stringify(rows));
  } catch {
    // ignore
  }
}

function setSickManualStatus(msg) {
  if (els.sickManualStatusText) els.sickManualStatusText.textContent = msg || "";
}

function getSickManualOrientation() {
  return cleanStr(els.sickManualOrientation?.value) === "vertical" ? "vertical" : "horizontal";
}

function getSickManualNameLimit() {
  const raw = cleanStr(els.sickManualNameLimit?.value) || "all";
  if (raw === "all") return null;
  const n = parseInt(raw, 10);
  return Number.isFinite(n) && n > 0 ? n : null;
}

function sickManualScalesForOrientation(orientation) {
  if (orientation === "vertical") {
    return {
      x: {
        type: "category",
        ticks: {
          autoSkip: false,
          maxRotation: 60,
          minRotation: 35,
          color: "#cbd5e1",
          font: { size: 10 },
        },
        grid: { color: "rgba(148,163,184,0.10)" },
      },
      y: {
        type: "linear",
        beginAtZero: true,
        ticks: { color: "#cbd5e1", font: { size: 12 } },
        grid: { color: "rgba(148,163,184,0.15)" },
      },
    };
  }

  return {
    x: {
      type: "linear",
      beginAtZero: true,
      ticks: { color: "#cbd5e1", font: { size: 12 } },
      grid: { color: "rgba(148,163,184,0.15)" },
    },
    y: {
      type: "category",
      ticks: { autoSkip: false, color: "#cbd5e1", font: { size: 11 } },
      grid: { color: "rgba(148,163,184,0.10)" },
    },
  };
}

function updateSickManualFormulaHint() {
  if (!els.sickManualFormulaHint) return;
  const d = sickManualDefaults();
  const dayHours = d.weekHours / d.workdaysPerWeek;
  const sickDayHours = calculateSickManualHours(1, d.employmentPct, d.sickPct, d.weekHours, d.workdaysPerWeek);
  els.sickManualFormulaHint.textContent =
    `Formel om du anger dagar: dagar × (${String(d.weekHours).replace(".", ",")} ÷ ${d.workdaysPerWeek}) × ${d.employmentPct}% syss × ${d.sickPct}% sjuk = ${round2(sickDayHours || 0)} h per sjukdag. ` +
    `Långtidssjuk / månadsbryt: fyll «Sjuktimmar (färdiga)» i stället — eller ändra i tabellen.`;
}

function renderSickManualTable() {
  if (!els.sickManualTableBody) return;
  els.sickManualTableBody.innerHTML = "";
  const rows = [...sickManualRows].sort((a, b) => a.name.localeCompare(b.name, "sv"));
  for (const r of rows) {
    const tr = document.createElement("tr");
    tr.className = "border-b border-slate-800";

    const tdCb = document.createElement("td");
    tdCb.className = "px-3 py-2";
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.className = "accent-rose-500";
    cb.dataset.id = r.id;
    tdCb.appendChild(cb);

    const tdName = document.createElement("td");
    tdName.className = "px-3 py-2 whitespace-nowrap";
    tdName.textContent = r.name;

    const tdDays = document.createElement("td");
    tdDays.className = "px-3 py-2 text-right tabular-nums";
    tdDays.textContent = round2(r.days).toFixed(2).replace(/\.00$/, "");

    const tdEmp = document.createElement("td");
    tdEmp.className = "px-3 py-2 text-right tabular-nums";
    tdEmp.textContent = `${round2(r.employmentPct)}`;

    const tdSick = document.createElement("td");
    tdSick.className = "px-3 py-2 text-right tabular-nums";
    tdSick.textContent = `${round2(r.sickPct)}`;

    const tdHours = document.createElement("td");
    tdHours.className = "px-3 py-2 text-right";
    const hoursInput = document.createElement("input");
    hoursInput.type = "text";
    hoursInput.inputMode = "decimal";
    hoursInput.className =
      "w-24 ml-auto block rounded-md bg-slate-950 border border-rose-900/50 px-2 py-1 text-right text-sm tabular-nums";
    hoursInput.value = round2(sickManualRowHours(r) || 0).toFixed(2);
    hoursInput.title = "Ändra till rätt antal sjuktimmar för perioden";
    hoursInput.addEventListener("change", () => {
      const h = parseHourNumber(hoursInput.value);
      if (!Number.isFinite(h) || h < 0) {
        hoursInput.value = round2(sickManualRowHours(r) || 0).toFixed(2);
        setSickManualStatus("Ogiltiga timmar — återställde värdet.");
        return;
      }
      r.hours = h;
      saveSickManualToStorage(sickManualRows);
      renderSickManualChart();
      setSickManualStatus(`Uppdaterade timmar för ${r.name}: ${round2(h).toFixed(2)} h.`);
    });
    tdHours.appendChild(hoursInput);

    tr.appendChild(tdCb);
    tr.appendChild(tdName);
    tr.appendChild(tdDays);
    tr.appendChild(tdEmp);
    tr.appendChild(tdSick);
    tr.appendChild(tdHours);
    els.sickManualTableBody.appendChild(tr);
  }
}

function resetSickManualChartIfOrientationChanged(orientation) {
  if (!sickManualChart) return;
  const want = orientation === "vertical" ? "x" : "y";
  const cur = sickManualChart.options?.indexAxis || "y";
  if (cur !== want) {
    try {
      sickManualChart.destroy();
    } catch (e) {
      console.warn("Failed to destroy sick chart cleanly", e);
    }
    sickManualChart = null;
  }
}

function setSickManualChartSize(orientation, labelCount) {
  const container = els.sickManualChartCanvas?.parentElement;
  if (!container) return;
  if (orientation === "vertical") {
    const h = labelCount > 30 ? 620 : labelCount > 18 ? 560 : 480;
    container.style.height = `${h}px`;
    container.style.width = "100%";
  } else {
    container.style.height = `${Math.max(280, Math.min(680, 70 + labelCount * 22))}px`;
    container.style.width = "";
  }
}

function ensureSickManualChart(orientation = "horizontal") {
  if (!els.sickManualChartCanvas) return null;
  if (sickManualChart) return sickManualChart;
  if (typeof Chart === "undefined") return null;
  const ctx = els.sickManualChartCanvas.getContext("2d");
  const indexAxis = orientation === "vertical" ? "x" : "y";
  sickManualChart = new Chart(ctx, {
    type: "bar",
    data: { labels: [], datasets: [] },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      // Chart.js behöver rätt indexAxis redan vid create — byt via destroy/recreate.
      indexAxis,
      events: [],
      animation: false,
      plugins: {
        legend: { display: false },
        tooltip: { enabled: false },
        title: { display: true, text: "Sjuktimmar per person (manuell)", color: "#e2e8f0", font: { size: 14 } },
        tidrapportCornerTotal: {
          enabled: true,
          label: "Totalt",
          value: 0,
          suffix: " h",
          position: orientation === "vertical" ? "top-right" : "bottom-right",
        },
        tidrapportValueLabels: {
          enabled: true,
          mode: "each",
          integerLabels: false,
          fontSize: 11,
          pad: 6,
          color: "#f8fafc",
          strokeColor: "rgba(15, 23, 42, 0.85)",
          rotateVertical: orientation === "vertical",
        },
      },
      scales: sickManualScalesForOrientation(orientation),
    },
  });
  return sickManualChart;
}

function renderSickManualChart() {
  const orientation = getSickManualOrientation();
  resetSickManualChartIfOrientationChanged(orientation);
  const c = ensureSickManualChart(orientation);
  if (!c) return;
  const byName = new Map();
  for (const r of sickManualRows) {
    const h = sickManualRowHours(r);
    if (!(Number(h) >= 0)) continue;
    byName.set(r.name, (byName.get(r.name) || 0) + h);
  }
  const allRows = [...byName.entries()]
    .map(([name, hours]) => ({ name, hours: round2(hours) }))
    .sort((a, b) => (b.hours - a.hours) || a.name.localeCompare(b.name, "sv"));
  const limit = getSickManualNameLimit();
  const rows = limit ? allRows.slice(0, limit) : allRows;
  const labels = rows.map((r) => r.name);
  const colors = rows.map((_, i) => palette(i));
  setSickManualChartSize(orientation, labels.length || 1);
  c.data.labels = labels;
  c.data.datasets = [
    {
      label: "Sjuktimmar",
      data: rows.map((r) => r.hours),
      backgroundColor: colors.map((hex) => rgbaFromHex(hex, 0.78)),
      borderColor: colors.map((hex) => rgbaFromHex(hex, 1)),
      borderWidth: 1,
    },
  ];
  const countText = allRows.length > rows.length ? `${rows.length}/${allRows.length}` : `${rows.length}`;
  const ttl = rows.length ? `Sjuktimmar per person (manuell) · Personer: ${countText}` : "Sjuktimmar per person (manuell)";
  const totalHours = round2(rows.reduce((sum, r) => sum + r.hours, 0));
  c.options.plugins.title.text = ttl;
  c.options.plugins.tidrapportCornerTotal.enabled = rows.length > 0;
  c.options.plugins.tidrapportCornerTotal.value = totalHours;
  c.options.plugins.tidrapportCornerTotal.position = orientation === "vertical" ? "top-right" : "bottom-right";
  c.options.plugins.tidrapportValueLabels.enabled = true;
  c.options.plugins.tidrapportValueLabels.mode = "each";
  c.options.plugins.tidrapportValueLabels.integerLabels = false;
  c.options.plugins.tidrapportValueLabels.rotateVertical = orientation === "vertical";
  if (els.sickManualTitlePreview) {
    els.sickManualTitlePreview.textContent = rows.length ? `${ttl} · Totalt: ${totalHours.toFixed(2)} h` : ttl;
  }
  applyChartThemeToInstance(c);
  try {
    c.resize();
  } catch (_) {
    /* ignore */
  }
}

function addSickManualRow(name, days, defaults = sickManualDefaults()) {
  const cleanName = cleanStr(name);
  const d = Number(days);
  if (!cleanName || !Number.isFinite(d) || d < 0) return false;
  const row = {
    id: `sick_${Date.now()}_${Math.random().toString(16).slice(2)}`,
    name: cleanName,
    days: d,
    employmentPct: defaults.employmentPct,
    sickPct: defaults.sickPct,
    weekHours: defaults.weekHours,
    workdaysPerWeek: defaults.workdaysPerWeek,
  };
  sickManualRows.push(row);
  return true;
}

function addSickManualFixedHoursRow(name, hours, meta = {}, defaults = sickManualDefaults()) {
  const cleanName = cleanStr(name);
  const h = Number(hours);
  if (!cleanName || !Number.isFinite(h) || h < 0) return false;
  const days = Number(meta.days);
  const employmentPct = Number(meta.employmentPct);
  const sickPct = Number(meta.sickPct);
  sickManualRows.push({
    id: `sick_${Date.now()}_${Math.random().toString(16).slice(2)}`,
    name: cleanName,
    days: Number.isFinite(days) && days >= 0 ? days : 0,
    employmentPct: Number.isFinite(employmentPct) ? employmentPct : defaults.employmentPct,
    sickPct: Number.isFinite(sickPct) ? sickPct : defaults.sickPct,
    weekHours: defaults.weekHours,
    workdaysPerWeek: defaults.workdaysPerWeek,
    hours: h,
  });
  return true;
}

function isSickManualSickStatus(raw) {
  const low = cleanStr(raw).toLowerCase();
  if (!low) return true;
  return low.includes("sjuk") || low.includes("sj/") || low.startsWith("sj");
}

function addSickManualExcelHoursRowsFromText(raw) {
  const lines = String(raw ?? "")
    .replace(/^\uFEFF/, "")
    .replace(/\r\n/g, "\n")
    .replace(/\r/g, "\n")
    .replace(/[\u00A0\u2007\u202F]/g, " ")
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean);
  if (!lines.length) return null;

  const defaults = sickManualDefaults();
  let added = 0;
  let skipped = 0;
  let detected = 0;

  for (const line of lines) {
    const cells = line.includes("\t")
      ? line.split("\t").map((c) => cleanStr(c))
      : line.split(";").map((c) => cleanStr(c));
    if (cells.length < 7) continue;

    const name = cells[0];
    const d0 = parseIsoDate(cells[1]);
    const d1 = parseIsoDate(cells[2]);
    const statusIdx = cells.findIndex((c, idx) => {
      const low = cleanStr(c).toLowerCase();
      return idx > 2 && (low.includes("sjuk") || low.includes("sj/") || low.startsWith("sj"));
    });
    if (!name || !d0 || !d1 || statusIdx < 0) continue;
    detected += 1;

    const numericAfterStatus = cells
      .slice(statusIdx + 1)
      .map((value, relIdx) => ({ value, idx: statusIdx + 1 + relIdx, n: parseHourNumber(value) }))
      .filter((x) => x.value && Number.isFinite(x.n));

    // Kundens Excel-lista: Omf, sysselsättning, sjukdagar, sjuktimmar. Använd timkolumnen som facit.
    if (numericAfterStatus.length < 4) {
      skipped += 1;
      continue;
    }

    const omf = parseOmfFactor(numericAfterStatus[0].value);
    const employmentPct = parsePct(numericAfterStatus[1].value, defaults.employmentPct);
    const days = numericAfterStatus[2].n;
    const hours = numericAfterStatus[numericAfterStatus.length - 1].n;

    if (!addSickManualFixedHoursRow(name, hours, {
      days,
      employmentPct,
      sickPct: Number.isFinite(omf) ? Math.max(0, Math.min(100, omf * 100)) : defaults.sickPct,
    }, defaults)) {
      skipped += 1;
    } else {
      added += 1;
    }
  }

  if (!detected || added === 0) return null;
  return { added, skipped, mode: "excelHours" };
}

function addSickManualAbsenceRow(name, d0, d1, omf, defaults) {
  const cleanName = cleanStr(name);
  if (!cleanName || !d0 || !d1 || !(Number(omf) > 0)) return false;
  const days = workdaysInclusive(d0, d1, defaults.workdaysPerWeek);
  if (!(days > 0)) return false;
  sickManualRows.push({
    id: `sick_${Date.now()}_${Math.random().toString(16).slice(2)}`,
    name: cleanName,
    days,
    employmentPct: defaults.employmentPct,
    sickPct: Math.max(0, Math.min(100, omf * 100)),
    weekHours: defaults.weekHours,
    workdaysPerWeek: defaults.workdaysPerWeek,
  });
  return true;
}

function addSickManualLooseAbsenceRowsFromText(raw) {
  const defaults = sickManualDefaults();
  const text = String(raw ?? "")
    .replace(/[\u00A0\u2007\u202F]/g, " ")
    .replace(/\r\n/g, "\n")
    .replace(/\r/g, "\n");
  const chunks = text.split(/\.{4,}/g).map((c) => c.trim()).filter(Boolean);
  if (!chunks.length) return null;

  let added = 0;
  let skipped = 0;
  const dateRe = /\d{4}-\d{2}-\d{2}/g;

  for (const chunk of chunks) {
    const s = cleanStr(chunk.replace(/\n/g, " "));
    if (!s || !/\d{4}-\d{2}-\d{2}/.test(s)) continue;

    const dates = [...s.matchAll(dateRe)];
    if (dates.length < 2) {
      skipped += 1;
      continue;
    }

    let name = cleanStr(s.slice(0, dates[0].index));
    // Om rubrikraden följde med i första blocket: kasta allt fram till sista rubriken.
    name = cleanStr(name.replace(/^.*\bMed\b/i, "").replace(/^.*\bOmf\b/i, ""));

    const d0 = parseIsoDate(dates[0][0]);
    const d1 = parseIsoDate(dates[1][0]);
    const tail = s.slice((dates[1].index || 0) + dates[1][0].length);
    if (!isSickManualSickStatus(tail)) {
      skipped += 1;
      continue;
    }

    const sickIdx = tail.toLowerCase().search(/sjuk|sj\//);
    const afterStatus = sickIdx >= 0 ? tail.slice(sickIdx) : tail;
    const numMatches = [...afterStatus.matchAll(/(?:^|\s)([01](?:[.,]\d{1,3})?)(?=\s|$)/g)];
    const omf = numMatches.length ? parseOmfFactor(numMatches[0][1]) : null;

    if (!addSickManualAbsenceRow(name, d0, d1, omf, defaults)) skipped += 1;
    else added += 1;
  }

  return { added, skipped };
}

function addSickManualAbsenceRowsFromText(raw) {
  let parsed;
  try {
    parsed = parseTable(raw);
  } catch {
    return addSickManualLooseAbsenceRowsFromText(raw);
  }
  const headers = parsed?.headers || [];
  const rows = parsed?.rows || [];
  if (!headers.length || !rows.length) return addSickManualLooseAbsenceRowsFromText(raw);

  const colName = pickCol(headers, ["Namn", "Name"]);
  const { colDatumFom, colDatumTom } = resolveDatumCols(headers);
  const colOmf = pickCol(headers, ["Omf", "Omfattning"]);
  const colOrsak = pickCol(headers, ORSAK_HEADER_ALIASES);
  if (!colName || !colDatumFom || !colOmf) return addSickManualLooseAbsenceRowsFromText(raw);

  const defaults = sickManualDefaults();
  let added = 0;
  let skipped = 0;
  for (const row of rows) {
    const name = cleanStr(row[colName]);
    if (!name) {
      skipped += 1;
      continue;
    }
    if (colOrsak && !isSickManualSickStatus(row[colOrsak])) {
      skipped += 1;
      continue;
    }
    const d0 = parseIsoDate(row[colDatumFom]);
    let d1 = colDatumTom ? parseIsoDate(row[colDatumTom]) : null;
    if (d0 && !d1) d1 = d0;
    if (!d0 || !d1) {
      skipped += 1;
      continue;
    }
    const omf = parseOmfFactor(row[colOmf]);
    if (!(Number(omf) > 0)) {
      skipped += 1;
      continue;
    }
    if (!addSickManualAbsenceRow(name, d0, d1, omf, defaults)) skipped += 1;
    else added += 1;
  }

  if (added > 0) return { added, skipped };
  return addSickManualLooseAbsenceRowsFromText(raw) || { added, skipped };
}

function addSickManualRowFromInputs() {
  const name = cleanStr(els.sickManualName?.value);
  const hours = parseHourNumber(els.sickManualHours?.value);
  const days = parseHourNumber(els.sickManualDays?.value);

  // Färdiga timmar vinner — det är rätt väg för långtidssjuk / månadsbryt.
  if (Number.isFinite(hours) && hours >= 0 && cleanStr(els.sickManualHours?.value)) {
    if (!addSickManualFixedHoursRow(name, hours, { days: Number.isFinite(days) ? days : 0 })) {
      setSickManualStatus("Fyll i namn och sjuktimmar (färdiga).");
      return;
    }
    if (els.sickManualHours) els.sickManualHours.value = "";
    if (els.sickManualDays) els.sickManualDays.value = "";
    saveSickManualToStorage(sickManualRows);
    renderSickManualTable();
    renderSickManualChart();
    setSickManualStatus(`Lade till ${name} med ${round2(hours).toFixed(2)} h (manuellt).`);
    return;
  }

  if (!addSickManualRow(name, days)) {
    setSickManualStatus("Fyll i namn + sjuktimmar (färdiga), eller namn + antal dagar.");
    return;
  }
  if (els.sickManualDays) els.sickManualDays.value = "";
  saveSickManualToStorage(sickManualRows);
  renderSickManualTable();
  renderSickManualChart();
  setSickManualStatus(`Lade till ${name} (beräknat från dagar).`);
}

function applySickManualPaste() {
  const raw = normalizePastedTableString(els.sickManualPaste?.value || "");
  if (!raw) {
    setSickManualStatus("Klistringsrutan är tom.");
    return;
  }

  const excelHoursResult = addSickManualExcelHoursRowsFromText(raw);
  if (excelHoursResult && (excelHoursResult.added > 0 || excelHoursResult.skipped > 0)) {
    saveSickManualToStorage(sickManualRows);
    renderSickManualTable();
    renderSickManualChart();
    setSickManualStatus(
      `Excel-lista: ${excelHoursResult.added} rad(er) inlagda med färdiga timmar${excelHoursResult.skipped ? `, ${excelHoursResult.skipped} hoppades över` : ""}.`
    );
    return;
  }

  const absenceResult = addSickManualAbsenceRowsFromText(raw);
  if (absenceResult && (absenceResult.added > 0 || absenceResult.skipped > 0)) {
    saveSickManualToStorage(sickManualRows);
    renderSickManualTable();
    renderSickManualChart();
    setSickManualStatus(
      `Frånvarorader: ${absenceResult.added} rad(er) inlagda${absenceResult.skipped ? `, ${absenceResult.skipped} hoppades över` : ""}.`
    );
    return;
  }

  const fallbackName = cleanStr(els.sickManualName?.value);
  const defaults = sickManualDefaults();
  let added = 0;
  let skipped = 0;
  raw.split("\n").map((l) => l.trim()).filter(Boolean).forEach((line, idx) => {
    const tabParts = line.split(/\t|;/).map((p) => p.trim()).filter(Boolean);
    let name = "";
    let daysRaw = "";
    if (tabParts.length >= 2) {
      daysRaw = tabParts[tabParts.length - 1];
      name = tabParts.slice(0, -1).join(" ");
    } else {
      const m = line.match(/(-?\d[\d\s.,]*)\s*$/);
      if (m) {
        daysRaw = m[1];
        name = line.slice(0, m.index).trim();
      }
    }
    const days = parseHourNumber(daysRaw);
    const finalName = cleanStr(name) || fallbackName || `Rad ${idx + 1}`;
    if (!addSickManualRow(finalName, days, defaults)) skipped += 1;
    else added += 1;
  });
  saveSickManualToStorage(sickManualRows);
  renderSickManualTable();
  renderSickManualChart();
  setSickManualStatus(`Klart: ${added} rad(er) inlagda${skipped ? `, ${skipped} hoppades över` : ""}.`);
}

function refreshSickManual() {
  updateSickManualFormulaHint();
  renderSickManualTable();
  renderSickManualChart();
}

function flashMergeQueueList() {
  if (!els.mergeQueueList) return;
  els.mergeQueueList.classList.remove("ring-2", "ring-teal-500/50");
  // reflow så animationen kan triggas igen
  void els.mergeQueueList.offsetWidth;
  els.mergeQueueList.classList.add("ring-2", "ring-teal-500/50", "transition-shadow", "duration-300");
  setTimeout(() => {
    els.mergeQueueList?.classList.remove("ring-2", "ring-teal-500/50", "transition-shadow", "duration-300");
  }, 900);
}

function getAnalysisMode() {
  return cleanStr(els.analysisModeSelect?.value) || "normal";
}

function updateFilterContextBanner() {
  const el = document.getElementById("filterContextBanner");
  if (!el) return;
  const mode = getAnalysisMode();
  const base =
    "ring-1 ring-inset transition-colors";
  if (mode === "forecast") {
    el.className = `text-xs rounded-lg px-3 py-2.5 mb-4 border ${base} bg-sky-950/40 border-sky-800/70 text-sky-100/95`;
    el.textContent =
      "Prognosläge: status och namn styrs här först; därefter skalas timmarna upp mot hela månaden enligt «Data fram till dag» i avsnittet «Vy-läge».";
  } else {
    el.className = `text-xs rounded-lg px-3 py-2.5 mb-4 border ${base} bg-emerald-950/35 border-emerald-800/50 text-emerald-50/95`;
    el.textContent =
      "Vanlig vy: välj statusar och valfritt namn. Gäller datan i huvudrutan (en månad eller redan sammanslagen period). Prognos: öppna «Vy-läge» längre ned.";
  }
}

function updateAnalysisPanels() {
  const m = getAnalysisMode();
  els.forecastPanel?.classList.toggle("hidden", m !== "forecast");
  updateFilterContextBanner();
}

function cleanStr(v) {
  if (v == null) return "";
  // Normalize "weird" whitespace from Excel/Sheets copy (NBSP, thin NBSP, figure space, etc.)
  return String(v)
    .replace(/[\u00A0\u2007\u202F]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function normHeader(s) {
  return cleanStr(s).toLowerCase();
}

function parseRastMinutes(raw) {
  const s = cleanStr(raw).replace(",", ".");
  if (!s) return 0;
  const n = Number(s);
  return Number.isFinite(n) ? n : 0;
}

function parseTimeToHours(raw) {
  const s = cleanStr(raw);
  if (!s) return null;

  // Common when copying from Excel/Sheets: "06:30" or "6:30"
  const m = s.match(/^(\d{1,2})[:.](\d{2})$/);
  if (m) {
    const h = Number(m[1]);
    const mi = Number(m[2]);
    if (Number.isFinite(h) && Number.isFinite(mi)) return h + mi / 60;
  }

  // Sometimes: "06:30:00"
  const m2 = s.match(/^(\d{1,2})[:.](\d{2})[:.](\d{2})$/);
  if (m2) {
    const h = Number(m2[1]);
    const mi = Number(m2[2]);
    const se = Number(m2[3]);
    if (Number.isFinite(h) && Number.isFinite(mi) && Number.isFinite(se)) return h + mi / 60 + se / 3600;
  }

  return null;
}

function parseHourNumber(raw) {
  let s = cleanStr(raw);
  if (!s) return null;

  // Extract the first number-like token (supports: 1.000, 1,5, 1 000, 1.000,5, etc.)
  const m = s.match(/-?\d[\d\s.,]*/);
  if (!m) return null;
  const token = m[0];
  s = token.replace(/\s+/g, "");

  const hasComma = s.includes(",");
  const hasDot = s.includes(".");

  if (hasComma && hasDot) {
    // Assume: dot = thousands, comma = decimal
    s = s.replace(/\./g, "").replace(",", ".");
  } else if (hasComma && !hasDot) {
    // Assume comma = decimal
    s = s.replace(",", ".");
  } else if (!hasComma && hasDot) {
    // Dot can be thousands (12.500 → 12500) or decimal (0.500, 1.000 dagar, 10.5 tim).
    const parts = s.split(".");
    if (parts.length === 2 && parts[1].length === 3) {
      const dec = parts[1];
      const intPart = parts[0];
      const decIsOnlyZeros = /^0+$/.test(dec);
      if (decIsOnlyZeros || intPart === "0") {
        s = `${intPart}.${dec}`;
      } else {
        s = parts[0] + parts[1];
      }
    }
  }

  let n = Number(s);
  if (!Number.isFinite(n)) return null;
  // Tusentals-tolkning kan ge absurda timmar; prova decimal om token ser ut som tidsdecimal.
  if (n > 48 && hasDot && !hasComma) {
    const parts = token.replace(/\s+/g, "").split(".");
    if (parts.length === 2) {
      const alt = Number(`${parts[0]}.${parts[1]}`);
      if (Number.isFinite(alt) && alt > 0 && alt <= 24) return alt;
    }
  }
  return n;
}

/**
 * Omf / dagsandel från beslutslista: punkt är nästan alltid decimal (1.000 = en hel dag), aldrig tusental.
 */
function parseOmfFactor(raw) {
  let s = cleanStr(raw);
  if (!s) return null;
  const m = s.match(/-?\d[\d\s.,]*/);
  if (!m) return null;
  s = m[0].replace(/\s+/g, "");
  if (s.includes(",") && s.includes(".")) {
    s = s.replace(/\./g, "").replace(",", ".");
  } else if (s.includes(",")) {
    s = s.replace(",", ".");
  }
  const n = Number(s);
  if (!Number.isFinite(n) || n < 0) return null;
  return n;
}

/** Om veckoarvode/arbetsdagar saknas eller är ogiltiga. */
const FALLBACK_HOURS_PER_WORKDAY = 8;

/**
 * Timmar per «heltidsarbetsdag» när Omf tolkas som dagdel (inte när Omf = rena timmar).
 * Om «Timmar vid Omf=1» är ifyllt (t.ex. 10,25 för natt) används det.
 * Annars: veckoarvode heltid ÷ arbetsdagar (t.ex. 36,33 / 5 ≈ 7,27 h).
 */
function getNominalHoursPerWorkday() {
  const override = parseHourNumber(els.omfFullDayHoursInput?.value);
  if (override != null && override > 0 && override <= 24) return override;
  const rawW = cleanStr(els.fullTimeWeekHoursInput?.value).replace(",", ".");
  const w = parseFloat(rawW);
  const d = getConfiguredWorkdaysPerWeek();
  if (!Number.isFinite(w) || w <= 0 || !Number.isFinite(d) || d < 1 || d > 7) return FALLBACK_HOURS_PER_WORKDAY;
  return w / d;
}

function getConfiguredWorkdaysPerWeek() {
  const d = parseInt(cleanStr(els.workdaysPerWeekInput?.value), 10);
  return Number.isFinite(d) ? d : 5;
}

function updateNominalDayHoursHint() {
  const el = els.nominalDayHoursHint;
  if (!el) return;
  const h = getNominalHoursPerWorkday();
  const override = parseHourNumber(els.omfFullDayHoursInput?.value);
  if (override != null && override > 0) {
    el.textContent = `Omf=1 räknas som ${round2(h)} h/dag (manuell heldag — bra för nattpass 10,25).`;
    return;
  }
  const rawW = cleanStr(els.fullTimeWeekHoursInput?.value).replace(",", ".");
  const ww = parseFloat(rawW);
  const dd = parseInt(cleanStr(els.workdaysPerWeekInput?.value), 10);
  if (Number.isFinite(ww) && ww > 0 && Number.isFinite(dd) && dd >= 1 && dd <= 7) {
    const wLabel = String(ww).replace(".", ",");
    el.textContent = `Heltidsdag ≈ ${round2(h)} h (${wLabel} ÷ ${dd} dgr/vecka). Natt? Fyll «Timmar vid Omf=1».`;
  } else {
    el.textContent = `Ogiltig veckoarvode/dagar — använder ${FALLBACK_HOURS_PER_WORKDAY} h/dag tills vidare.`;
  }
}

/** Visma «TV» / tillsvidare / tomt slutdatum. */
function isOpenEndedTomToken(raw) {
  const s = cleanStr(raw).toLowerCase().replace(/\.$/, "");
  if (!s) return true;
  return /^(tv|t\s*\.?\s*v\.?|tillsvidare|tills\s*vidare|pågående|pagaende|pagående|open|ongoing|-|–|—)$/i.test(
    s,
  );
}

/** Antal dagar att multiplicera Omf-timmar med: arbetsdagar, men helg om det är enda överlappet. */
function countedDaysForOmfHours(workOv, calendarOv) {
  if (workOv > 0) return workOv;
  if (calendarOv > 0) return calendarOv;
  return 0;
}

function getOmfMode() {
  const v = cleanStr(els.omfModeSelect?.value);
  return v === "hours" ? "hours" : "days";
}

/** Vad staplar och tabell summerar: timmar | kalenderdagar i vald månad | antal rader/tillfällen */
function getChartMeasureMode() {
  const v = cleanStr(els.chartMeasureSelect?.value);
  if (v === "days" || v === "occasions") return v;
  return "hours";
}

function getChartGroupMode() {
  const v = cleanStr(els.chartGroupSelect?.value);
  return v === "month" ? "month" : "person";
}

/** yyyy-mm-dd (eller vanliga Visma/Excel-varianter) → lokalt datum (midnatt) */
function parseIsoDate(raw) {
  const s0 = cleanStr(raw);
  if (!s0) return null;
  // Tillåt tidstämpel: 2026-09-01 00:00:00 / 2026-09-01T00:00:00
  const s = s0.split(/[T\s]/)[0];
  let y;
  let mo;
  let d;
  let m = /^(\d{4})-(\d{1,2})-(\d{1,2})$/.exec(s);
  if (m) {
    y = Number(m[1]);
    mo = Number(m[2]);
    d = Number(m[3]);
  } else {
    // 1/9/2026, 01.09.2026, 1-9-2026
    m = /^(\d{1,2})[./-](\d{1,2})[./-](\d{4})$/.exec(s);
    if (!m) return null;
    d = Number(m[1]);
    mo = Number(m[2]);
    y = Number(m[3]);
  }
  if (!Number.isFinite(y) || !Number.isFinite(mo) || !Number.isFinite(d)) return null;
  if (mo < 1 || mo > 12 || d < 1 || d > 31) return null;
  const dt = new Date(y, mo - 1, d);
  if (dt.getFullYear() !== y || dt.getMonth() !== mo - 1 || dt.getDate() !== d) return null;
  return dt;
}

function dateAtMidnight(y, month1to12, day) {
  return new Date(y, month1to12 - 1, day);
}

function daysInclusiveUtc(d0, d1) {
  if (!d0 || !d1) return 0;
  const t0 = Date.UTC(d0.getFullYear(), d0.getMonth(), d0.getDate());
  const t1 = Date.UTC(d1.getFullYear(), d1.getMonth(), d1.getDate());
  return Math.floor((t1 - t0) / 86400000) + 1;
}

function isConfiguredWorkday(d, workdaysPerWeek) {
  if (!d) return false;
  if (workdaysPerWeek >= 7) return true;
  const jsDay = d.getDay(); // 0=sön, 1=mån ... 6=lör
  if (jsDay === 0) return false;
  if (workdaysPerWeek >= 6) return jsDay <= 6;
  // Default/common case: 5 arbetsdagar = måndag-fredag. Lägre värden är en förenklad mån–tors osv.
  return jsDay <= Math.max(1, Math.min(5, workdaysPerWeek));
}

function workdaysInclusive(d0, d1, workdaysPerWeek = getConfiguredWorkdaysPerWeek()) {
  if (!d0 || !d1) return 0;
  const totalDays = daysInclusiveUtc(d0, d1);
  if (totalDays <= 0) return 0;
  let count = 0;
  for (let i = 0; i < totalDays; i += 1) {
    const d = new Date(d0.getFullYear(), d0.getMonth(), d0.getDate() + i);
    if (isConfiguredWorkday(d, workdaysPerWeek)) count += 1;
  }
  return count;
}

function overlapDaysInMonth(dStart, dEnd, year, month1to12) {
  if (!dStart || !dEnd) return 0;
  const ms = dateAtMidnight(year, month1to12, 1);
  const me = dateAtMidnight(year, month1to12 + 1, 0);
  const a = Math.max(Date.UTC(dStart.getFullYear(), dStart.getMonth(), dStart.getDate()), Date.UTC(ms.getFullYear(), ms.getMonth(), ms.getDate()));
  const b = Math.min(Date.UTC(dEnd.getFullYear(), dEnd.getMonth(), dEnd.getDate()), Date.UTC(me.getFullYear(), me.getMonth(), me.getDate()));
  if (a > b) return 0;
  const da = new Date(a);
  const db = new Date(b);
  return daysInclusiveUtc(da, db);
}

function overlapWorkdaysInMonth(dStart, dEnd, year, month1to12) {
  if (!dStart || !dEnd) return 0;
  const ms = dateAtMidnight(year, month1to12, 1);
  const me = dateAtMidnight(year, month1to12 + 1, 0);
  const a = Math.max(Date.UTC(dStart.getFullYear(), dStart.getMonth(), dStart.getDate()), Date.UTC(ms.getFullYear(), ms.getMonth(), ms.getDate()));
  const b = Math.min(Date.UTC(dEnd.getFullYear(), dEnd.getMonth(), dEnd.getDate()), Date.UTC(me.getFullYear(), me.getMonth(), me.getDate()));
  if (a > b) return 0;
  return workdaysInclusive(new Date(a), new Date(b));
}

function dateInSelectedMonth(d, year, month1to12) {
  return d.getFullYear() === year && d.getMonth() === month1to12 - 1;
}

function getUiMonthYearFilter() {
  const y = parseInt(cleanStr(els.yearInput?.value), 10);
  const mIdx = SWEDISH_MONTHS.indexOf(cleanStr(els.monthSelect?.value));
  if (!Number.isFinite(y) || mIdx < 0) return null;
  return { year: y, month: mIdx + 1 };
}

function parseMonthYearFromLabel(label) {
  const s = cleanStr(label);
  if (!s) return null;
  const yMatch = s.match(/\b(19\d{2}|20\d{2})\b/);
  if (!yMatch) return null;
  const year = parseInt(yMatch[1], 10);
  const low = s.toLowerCase();
  const mIdx = SWEDISH_MONTHS.map((m) => m.toLowerCase()).findIndex((m) => low.includes(m));
  if (mIdx < 0) return null;
  return { year, month: mIdx + 1 };
}

function monthLabelShort(month1to12) {
  const m = SWEDISH_MONTHS[month1to12 - 1] || "?";
  const abbr = m.slice(0, 3);
  return abbr.charAt(0).toUpperCase() + abbr.slice(1).toLowerCase();
}

function perDayHoursFromRow(row, hourCols) {
  const timDag = hourCols.colTimDag ? parseHourNumber(row[hourCols.colTimDag]) : null;
  if (timDag != null && timDag > 0) return timDag;
  const omf = hourCols.colOmf ? parseOmfFactor(row[hourCols.colOmf]) : null;
  if (omf != null && omf > 0) return getOmfMode() === "hours" ? omf : omf * getNominalHoursPerWorkday();
  return null;
}

/**
 * En rad ger timmar, kalenderdagar (inom vald månad / intervall) och antal tillfällen (1 om raden räknas).
 * Klockrader: 1 dag + 1 tillfälle när timmar räknas in — men flerdygnsperioder (t.ex. sjuk 1/9–31/12)
 * klipps mot vald månad via överlapp, inte «startdatum måste ligga i månaden».
 */
function firstParsedDateInRow(row, colsInOrder) {
  const seen = new Set();
  for (const col of colsInOrder) {
    if (!col || seen.has(col)) continue;
    seen.add(col);
    const d = parseIsoDate(row[col]);
    if (d) return d;
  }
  return null;
}

function rowContributionBreakdown(row, hourCols, colDatumFom, colDatumTom, filtOverride, colDatumOnly) {
  // Viktigt: explicit null betyder «ingen månadsfilter» (månadsmall Jan–Jul).
  // `filtOverride || getUi…` skulle annars falla tillbaka till UI-månaden.
  const filt = arguments.length >= 5 ? filtOverride : getUiMonthYearFilter();

  const tf = hourCols.colFom ? parseTimeToHours(row[hourCols.colFom]) : null;
  const tt = hourCols.colTom ? parseTimeToHours(row[hourCols.colTom]) : null;
  const hasClock = tf != null && tt != null;
  const tomRaw = colDatumTom ? row[colDatumTom] : "";
  let d0 = firstParsedDateInRow(row, [colDatumFom, colDatumOnly, colDatumTom]);
  // Tomt slutdatum = TV för sjuk/Omf-rader, men stämpexport med Kl Fom/Tom = en enskild dag (inte × hela månaden).
  let openEnded = !colDatumTom || isOpenEndedTomToken(tomRaw);
  if (hasClock && !cleanStr(tomRaw)) openEnded = false;
  let d1 = openEnded ? null : parseIsoDate(tomRaw);

  // Öppen period (TV / tillsvidare / tom Tom): räkna t.o.m. vald månads slut (eller årets slut).
  if (d0 && !d1) {
    if (filt) {
      const monthEnd = dateAtMidnight(filt.year, filt.month + 1, 0);
      if (d0.getTime() <= monthEnd.getTime()) d1 = monthEnd;
    } else {
      const yHint = parseInt(cleanStr(els.yearInput?.value), 10);
      const y = Number.isFinite(yHint) ? yHint : Math.max(d0.getFullYear(), new Date().getFullYear());
      d1 = new Date(y, 11, 31);
      if (d1.getTime() < d0.getTime()) d1 = new Date(d0.getFullYear(), 11, 31);
    }
  }
  if (d0 && !d1) d1 = d0;
  if (!d0 && d1) d0 = d1;
  if (hasClock && d0 && !parseIsoDate(tomRaw)) {
    d1 = d0;
    openEnded = false;
  }

  const spanDays = d0 && d1 ? daysInclusiveUtc(d0, d1) : 0;
  const isMultiDay = spanDays > 1 || (openEnded && !hasClock);

  if (hasClock) {
    const h = resolveRowNetHours(row, hourCols);
    if (!(Number(h) > 0)) return { hours: null, days: 0, occ: 0 };

    // Flerdygnsperiod med klockslag (schema/sjuk över månader): räkna per dag i överlapp.
    if (isMultiDay) {
      const pd = perDayHoursFromRow(row, hourCols);
      const dayHours = Number(pd) > 0 ? pd : h;
      if (!filt) {
        const workSpan = Math.max(1, workdaysInclusive(d0, d1));
        const calSpan = Math.max(1, spanDays);
        return {
          hours: dayHours * countedDaysForOmfHours(workSpan, calSpan),
          days: calSpan,
          occ: 1,
        };
      }
      const ov = overlapDaysInMonth(d0, d1, filt.year, filt.month);
      if (ov <= 0) return { hours: 0, days: 0, occ: 0 };
      const workOv = overlapWorkdaysInMonth(d0, d1, filt.year, filt.month);
      return {
        hours: dayHours * countedDaysForOmfHours(workOv, ov),
        days: ov,
        occ: 1,
      };
    }

    if (!filt || !d0) return { hours: h, days: 1, occ: 1 };
    return dateInSelectedMonth(d0, filt.year, filt.month)
      ? { hours: h, days: 1, occ: 1 }
      : { hours: 0, days: 0, occ: 0 };
  }

  const pd = perDayHoursFromRow(row, hourCols);
  if (!(Number(pd) > 0)) return { hours: null, days: 0, occ: 0 };

  if (!filt) {
    if (d0 && d1) {
      const span = Math.max(1, daysInclusiveUtc(d0, d1));
      const workSpan = Math.max(1, workdaysInclusive(d0, d1));
      return {
        hours: pd * countedDaysForOmfHours(workSpan, span),
        days: span,
        occ: 1,
      };
    }
    return { hours: pd, days: 1, occ: 1 };
  }

  if (!d0 || !d1) return { hours: pd, days: 1, occ: 1 };
  const ov = overlapDaysInMonth(d0, d1, filt.year, filt.month);
  if (ov <= 0) return { hours: 0, days: 0, occ: 0 };
  const workOv = overlapWorkdaysInMonth(d0, d1, filt.year, filt.month);
  // Helgsjuk / nattpass på lör–sön: workOv=0 men ov>0 → räkna kalenderdagar.
  return {
    hours: pd * countedDaysForOmfHours(workOv, ov),
    days: ov,
    occ: 1,
  };
}

/**
 * Timmar som ska räknas in i diagrammet för en rad.
 * Om UI har vald månad/år: klipper långa datumintervall till den månaden.
 * Klockrader räknas bara om startdatum ligger i vald månad (om filter finns).
 */
function rowContributionHours(row, hourCols, colDatumFom, colDatumTom) {
  const b = rowContributionBreakdown(row, hourCols, colDatumFom, colDatumTom);
  if (b.hours == null) return null;
  return b.hours;
}

function resolveRowNetHours(row, cols) {
  const fom = parseTimeToHours(row[cols.colFom]);
  const tom = parseTimeToHours(row[cols.colTom]);
  if (fom != null && tom != null) {
    const rastMin = cols.colRast ? parseRastMinutes(row[cols.colRast]) : 0;
    const gross = durationHours(fom, tom);
    return Math.max(0, gross - rastMin / 60);
  }

  const timDag = cols.colTimDag ? parseHourNumber(row[cols.colTimDag]) : null;
  if (timDag != null && timDag > 0) return timDag;

  const omf = cols.colOmf ? parseOmfFactor(row[cols.colOmf]) : null;
  if (omf != null && omf > 0) {
    // Some leave exports have no clock times; Omf can mean either day-fraction or hours.
    // Let user choose how it should be interpreted.
    return getOmfMode() === "hours" ? omf : omf * getNominalHoursPerWorkday();
  }

  return null;
}

function durationHours(fom, tom) {
  if (fom == null || tom == null) return 0;
  let delta = tom - fom;
  if (delta <= 0) delta += 24;
  return delta;
}

const ORSAK_ORDER = [
  "Poäng inst kort ledig",
  "Poäng åter StBy/Förskj",
  "Arbtid kontering",
  "Stand by schema",
  "Stand by ledig",
];

function normalizeOrsak(raw) {
  const r = cleanStr(raw);
  if (!r) return "Övrigt";
  const low = r.toLowerCase();
  if (low.includes("poäng inst") || low.includes("pong inst") || low.includes("kort ledig")) return ORSAK_ORDER[0];
  if (low.includes("stby") || low.includes("förskj") || low.includes("forskj") || low.includes("ater st"))
    return ORSAK_ORDER[1];
  if (low.includes("kontering") || low.includes("arbtid")) return ORSAK_ORDER[2];
  if (low.includes("stand by schema") || (low.includes("stand") && low.includes("schema"))) return ORSAK_ORDER[3];
  if (low.includes("stand by ledig") || (low.includes("stand") && low.includes("ledig"))) return ORSAK_ORDER[4];
  return r || "Övrigt";
}

function splitRows(text) {
  const rawLines = text.replace(/\r\n/g, "\n").split("\n");
  return rawLines.map((l) => l.trimEnd()).filter((l) => l.trim().length > 0);
}

function splitCellsForTable(line, delim) {
  if (delim == null) return line.split(/\s{2,}/).map(cleanStr);
  return line.split(delim).map(cleanStr);
}

function trimTrailingEmptyCells(cells) {
  const out = [...cells];
  while (out.length > 0 && !out[out.length - 1]) out.pop();
  return out;
}

function lineDelimFromContent(headerLine) {
  if (headerLine.includes("\t")) return "\t";
  if (headerLine.includes(";")) return ";";
  if (headerLine.includes(",")) return ",";
  return null;
}

function buildTableFromHeaderRow(lines, headerRowIndex, delim, headers) {
  const rows = [];
  for (let i = headerRowIndex + 1; i < lines.length; i += 1) {
    const parts = splitCellsForTable(lines[i], delim);
    while (parts.length < headers.length) parts.push("");
    const row = {};
    for (let c = 0; c < headers.length; c += 1) row[headers[c]] = parts[c] ?? "";
    rows.push(row);
  }
  return { headers, rows };
}

function parseBeslutslistaVerticalChunk(linesIn) {
  const lines = linesIn.map(cleanStr).filter((l) => l && !/^\.{3,}$/.test(l));
  if (lines.length < 2) return null;

  const dateRe = /^\d{4}-\d{2}-\d{2}$/;
  const timeRe = /^\d{1,2}:\d{2}$/;

  let i = 0;
  const name = cleanStr(lines[i++]);
  if (!name) return null;

  const dates = [];
  while (i < lines.length && dateRe.test(lines[i])) {
    dates.push(lines[i]);
    i += 1;
  }
  if (dates.length === 0) return null;
  const dFom = dates[0];
  let dTom = dates.length >= 2 ? dates[1] : "";
  // Visma: «TV» / tillsvidare efter startdatum (inte ett andra datum)
  if (dates.length === 1 && i < lines.length && isOpenEndedTomToken(lines[i])) {
    dTom = "TV";
    i += 1;
  } else if (dates.length === 1) {
    dTom = dFom;
  }

  const times = [];
  while (i < lines.length && timeRe.test(lines[i])) {
    times.push(lines[i]);
    i += 1;
  }

  let timDag = "";
  if (i < lines.length) {
    const t = lines[i];
    const onlyNum = /^[\d\s.,]+$/.test(cleanStr(t).replace(/\s/g, ""));
    if (onlyNum && parseHourNumber(t) != null) {
      timDag = t;
      i += 1;
    }
  }

  const orsakParts = [];
  while (i < lines.length) {
    const l = lines[i];
    const onlyNum = /^[\d\s.,]+$/.test(cleanStr(l).replace(/\s/g, ""));
    if (onlyNum && parseOmfFactor(l) != null) break;
    orsakParts.push(l);
    i += 1;
  }

  let omf = "";
  if (i < lines.length) {
    omf = lines[i];
    i += 1;
  }

  let firstSickDay = "";
  if (i < lines.length && lines.length - i === 1 && dateRe.test(lines[i])) {
    firstSickDay = lines[i];
    i += 1;
  }

  return {
    Namn: name,
    "Datum Fom": dFom,
    "Datum Tom": dTom,
    "Kl Fom": times[0] || "",
    "Kl Tom": times[1] || "",
    "Tim/dag": timDag,
    Orsak: orsakParts.join(" ").trim(),
    Omf: omf,
    "1:a Sjdag": firstSickDay,
  };
}

function tryParseVerticalBeslutslista(raw) {
  const lines = String(raw ?? "")
    .replace(/^\uFEFF/, "")
    .replace(/\r\n/g, "\n")
    .split("\n")
    .map((l) => cleanStr(l));

  if (!matchVerticalHeaderBlock(lines, BESLUTS_VERTICAL_HEADERS)) return null;

  const headers = [...BESLUTS_VERTICAL_HEADERS];
  let i = BESLUTS_VERTICAL_HEADERS.length;
  const rows = [];

  while (i < lines.length) {
    while (i < lines.length && !lines[i]) i += 1;
    if (i >= lines.length) break;
    if (isVerticalRecordSeparator(lines[i])) {
      i += 1;
      continue;
    }
    const chunk = [];
    while (i < lines.length && !isVerticalRecordSeparator(lines[i])) {
      if (lines[i]) chunk.push(lines[i]);
      i += 1;
    }
    const parsed = parseBeslutslistaVerticalChunk(chunk);
    if (parsed) {
      const row = {};
      for (const k of headers) row[k] = parsed[k] ?? "";
      rows.push(row);
    }
  }

  return rows.length ? { headers, rows } : null;
}

/** Första raden namn + andra datum (Visma-stämpel utan rubrikblock). */
function looksLikeStampVerticalRecordStart(lines) {
  const name = cleanStr(lines[0]);
  const d = cleanStr(lines[1]);
  if (!name || name.length < 3 || normHeader(name) === "namn") return false;
  return /^\d{4}-\d{2}-\d{2}$/.test(d);
}

/**
 * Visma hoppar ibland en tom rad (Bemanningstyp/Proc/Org) → «A» hamnar i Orsak och orsakstexten i Bemanningstyp.
 */
function repairStampVerticalRow(row) {
  const typ = cleanStr(row.Typ);
  let orsak = cleanStr(row.Orsak);
  const bem = cleanStr(row.Bemanningstyp);
  const proc = cleanStr(row.Proc);

  if ((orsak === "A" || orsak === "a") && bem.length > 1) {
    row.Typ = typ || "A";
    row.Orsak = bem;
    row.Bemanningstyp = "";
    orsak = bem;
  } else if ((orsak === "A" || orsak === "a") && proc.length > 1) {
    row.Typ = typ || "A";
    row.Orsak = proc;
    orsak = proc;
  }
  if (!orsak && bem.length > 2 && !/^\d[\d\sA-Za-z-]*$/.test(bem)) {
    row.Orsak = bem;
    row.Bemanningstyp = "";
  }
  return row;
}

function parseStampVerticalRecords(lines, startIdx) {
  const headers = [...STAMP_VERTICAL_HEADERS];
  const nFields = headers.length;
  let i = startIdx;
  const rows = [];

  while (i < lines.length) {
    while (i < lines.length && !lines[i] && !isVerticalRecordSeparator(lines[i])) i += 1;
    if (i >= lines.length) break;
    if (isVerticalRecordSeparator(lines[i])) {
      i += 1;
      continue;
    }

    const vals = [];
    while (vals.length < nFields && i < lines.length && !isVerticalRecordSeparator(lines[i])) {
      vals.push(lines[i] || "");
      i += 1;
    }
    while (i < lines.length && !isVerticalRecordSeparator(lines[i]) && !lines[i]) i += 1;
    if (i < lines.length && isVerticalRecordSeparator(lines[i])) i += 1;

    while (vals.length < nFields) vals.push("");
    const row = {};
    for (let c = 0; c < nFields; c += 1) row[headers[c]] = vals[c] || "";

    repairStampVerticalRow(row);

    const name = cleanStr(row.Namn);
    const datum = cleanStr(row.Datum);
    if (!name || !/^\d{4}-\d{2}-\d{2}$/.test(datum)) continue;
    row["Datum Fom"] = datum;
    row["Datum Tom"] = datum;
    rows.push(row);
  }

  return rows;
}

/**
 * Vertikal stämpelexport: behåll tomma fält (positionsbaserat) så Kl rast / Rast / Typ landar rätt.
 */
function tryParseVerticalStampLista(raw) {
  const lines = String(raw ?? "")
    .replace(/^\uFEFF/, "")
    .replace(/\r\n/g, "\n")
    .split("\n")
    .map((l) => cleanStr(l));

  let start = 0;
  if (matchVerticalHeaderBlock(lines, STAMP_VERTICAL_HEADERS)) {
    start = STAMP_VERTICAL_HEADERS.length;
  } else if (!looksLikeStampVerticalRecordStart(lines)) {
    return null;
  }

  const rows = parseStampVerticalRecords(lines, start);
  const headersOut = [...STAMP_VERTICAL_HEADERS, "Datum Fom", "Datum Tom"];
  return rows.length ? { headers: headersOut, rows } : null;
}

function parseTable(text) {
  const raw = String(text ?? "").replace(/^\uFEFF/, "");
  const monthTpl = tryParseMonthHoursTemplate(raw);
  if (monthTpl?.headers?.length && monthTpl.rows?.length) return monthTpl;

  const stamp = tryParseVerticalStampLista(raw);
  if (stamp?.headers?.length && stamp.rows?.length) return stamp;

  const vert = tryParseVerticalBeslutslista(raw);
  if (vert?.headers?.length && vert.rows?.length) return vert;

  const lines = splitRows(raw);
  if (lines.length === 0) return { headers: [], rows: [] };

  const delims = ["\t", ";", ",", null];
  const maxStart = Math.min(lines.length, 35);

  for (let start = 0; start < maxStart; start += 1) {
    const line = lines[start];
    for (const delim of delims) {
      const headers = trimTrailingEmptyCells(splitCellsForTable(line, delim));
      if (headers.length < 3) continue;
      if (validateHeadersForAggregate(headers).length === 0) {
        return buildTableFromHeaderRow(lines, start, delim, headers);
      }
    }
  }

  const delim = lineDelimFromContent(lines[0]);
  const headers = trimTrailingEmptyCells(splitCellsForTable(lines[0], delim));
  return buildTableFromHeaderRow(lines, 0, delim, headers);
}

/**
 * Enkel kundmall: Namn + månadskolumner (Januari… / Jan…) → expanderas till Tidrapport-rader.
 * Valfritt: År, Orsak/Projekt/Kund.
 */
function monthHeaderToNumber(raw) {
  const s = normHeader(raw).replace(/\.$/, "");
  if (!s) return null;
  const full = {
    januari: 1,
    februari: 2,
    mars: 3,
    april: 4,
    maj: 5,
    juni: 6,
    juli: 7,
    augusti: 8,
    september: 9,
    oktober: 10,
    november: 11,
    december: 12,
  };
  if (full[s] != null) return full[s];
  const abbr = {
    jan: 1,
    feb: 2,
    mar: 3,
    apr: 4,
    maj: 5,
    jun: 6,
    jul: 7,
    aug: 8,
    sep: 9,
    sept: 9,
    okt: 10,
    oct: 10,
    nov: 11,
    dec: 12,
  };
  if (abbr[s] != null) return abbr[s];
  // 01 / 1 / 2026-01
  const ym = s.match(/^(?:20\d{2}[-/])?(\d{1,2})$/);
  if (ym) {
    const n = Number(ym[1]);
    if (n >= 1 && n <= 12) return n;
  }
  return null;
}

function tryParseMonthHoursTemplate(raw) {
  const lines = splitRows(String(raw ?? ""));
  if (lines.length < 2) return null;

  const delims = ["\t", ";", ","];
  let best = null;

  for (let start = 0; start < Math.min(lines.length, 8); start += 1) {
    for (const delim of delims) {
      const headers = trimTrailingEmptyCells(splitCellsForTable(lines[start], delim));
      if (headers.length < 3) continue;
      const colName = pickCol(headers, ["Namn", "Name"]);
      if (!colName) continue;

      const monthCols = []; // { header, month1to12 }
      const usedMonths = new Set();
      for (const h of headers) {
        if (normHeader(h) === normHeader(colName)) continue;
        if (["år", "year", "orsak", "status", "typ", "projekt", "kund", "kommentar", "comment"].includes(normHeader(h))) {
          continue;
        }
        const m = monthHeaderToNumber(h);
        if (m == null || usedMonths.has(m)) continue;
        usedMonths.add(m);
        monthCols.push({ header: h, month: m });
      }
      if (monthCols.length < 2) continue;
      best = { start, delim, headers, colName, monthCols };
      break;
    }
    if (best) break;
  }
  if (!best) return null;

  const { start, delim, headers, colName, monthCols } = best;
  const colYear = pickCol(headers, ["År", "Year"]);
  const colOrsak = pickCol(headers, [...ORSAK_HEADER_ALIASES, "Projekt", "Kund"]);

  const uiYear = (() => {
    const y = Number(cleanStr(els.yearInput?.value));
    return Number.isFinite(y) && y >= 2000 && y <= 2100 ? y : new Date().getFullYear();
  })();

  const outHeaders = ["Namn", "Tim/dag", "Orsak", "Datum Fom", "Datum Tom"];
  const outRows = [];

  for (let i = start + 1; i < lines.length; i += 1) {
    const parts = splitCellsForTable(lines[i], delim);
    while (parts.length < headers.length) parts.push("");
    const row = {};
    for (let c = 0; c < headers.length; c += 1) row[headers[c]] = parts[c] ?? "";

    const name = cleanStr(row[colName]);
    if (!name) continue;
    // hoppa över exempelrad i tom mall om namnet är placeholder
    if (/^exempel\b/i.test(name) && monthCols.every(({ header }) => !parseHourNumber(row[header]))) {
      continue;
    }

    let year = uiYear;
    if (colYear) {
      const yRaw = cleanStr(row[colYear]);
      const yNum = Number(yRaw);
      if (Number.isFinite(yNum) && yNum >= 2000 && yNum <= 2100) year = yNum;
    }
    const orsak = cleanStr(colOrsak ? row[colOrsak] : "") || "Månadsmall";

    for (const { header, month } of monthCols) {
      const h = parseHourNumber(row[header]);
      if (!(h > 0)) continue;
      const d = `${year}-${String(month).padStart(2, "0")}-01`;
      outRows.push({
        Namn: name,
        "Tim/dag": String(round2(h)),
        Orsak: orsak,
        "Datum Fom": d,
        "Datum Tom": d,
      });
    }
  }

  if (!outRows.length) return null;
  return { headers: outHeaders, rows: outRows, fromMonthTemplate: true };
}

function pickCol(headers, wanted) {
  const low = headers.map(normHeader);
  for (const w of wanted) {
    const idx = low.indexOf(String(w).toLowerCase());
    if (idx >= 0) return headers[idx];
  }
  return null;
}

/** Som pickCol men hoppar över en redan vald kolumn (t.ex. Datum Tom ≠ Datum Fom). */
function pickColExcept(headers, wanted, exceptHeader) {
  if (!exceptHeader) return pickCol(headers, wanted);
  return pickCol(
    headers.filter((h) => h !== exceptHeader),
    wanted,
  );
}

function resolveDatumCols(headers) {
  const colDatumFom = pickCol(headers, [
    "Datum Fom",
    "Datum Från",
    "Datum From",
    "Från datum",
    "Startdatum",
    "Datum",
  ]);
  let colDatumTom = pickColExcept(
    headers,
    ["Datum Tom", "Datum Till", "Datum To", "Till datum", "Slutdatum", "T.o.m", "Tom"],
    colDatumFom,
  );
  // Stämpexport med enbart «Datum» (saknar Datum Tom): enstaka dag per rad — inte TV till månadsslut.
  // Utan detta multipliceras t.ex. nattpass i feb med alla kvarvarande arbetsdagar (~205 h istället för ~30 h).
  const colDatumOnly = pickCol(headers, ["Datum"]);
  if (colDatumFom && !colDatumTom && normHeader(colDatumFom) === "datum") {
    colDatumTom = colDatumFom;
  }
  return { colDatumFom, colDatumTom, colDatumOnly };
}

function validateHeadersForAggregate(headers) {
  const errors = [];
  if (!headers.length) {
    errors.push("Saknar rubrikrad.");
    return errors;
  }
  const colName = pickCol(headers, ["Namn", "Name"]);
  const colFom = pickCol(headers, ["Kl Fom", "Kl. Fom", "Från", "From", "Fom", "F.o.m"]);
  const colTom = pickCol(headers, ["Kl Tom", "Kl. Tom", "Till", "To", "Tom"]);
  const colTimDag = pickCol(headers, ["Tim/dag", "Tim dag", "Timmar/dag", "Hours/day", "Hours per day"]);
  const colOmf = pickCol(headers, ["Omf", "Omfattning"]);
  const colOrsak = pickCol(headers, ORSAK_HEADER_ALIASES);
  if (!colName) errors.push("Hittar inte kolumnen «Namn».");
  if ((!colFom || !colTom) && !colTimDag && !colOmf) {
    errors.push("Hittar inte tidkolumner. Kräver antingen «Kl Fom» + «Kl Tom», eller «Tim/dag», eller «Omf».");
  }
  if (!colOrsak) errors.push("Hittar inte kolumnen «Orsak»/«Status» (t.ex. Bemanningstyp).");
  return errors;
}

function aggregateParsed(headers, rows, opts = null) {
  const emptyMeta = {
    seriesMeta: null,
    mergedSourceSplit: false,
    baseStatuses: null,
    mergeSourceOrder: null,
  };
  const errors = validateHeadersForAggregate(headers);
  if (errors.length) {
    return {
      totals: new Map(),
      totalsDays: new Map(),
      totalsOcc: new Map(),
      statuses: [],
      errors,
      stats: null,
      ...emptyMeta,
    };
  }

  const colName = pickCol(headers, ["Namn", "Name"]);
  const colFom = pickCol(headers, ["Kl Fom", "Kl. Fom", "Från", "From", "Fom", "F.o.m"]);
  const colTom = pickCol(headers, ["Kl Tom", "Kl. Tom", "Till", "To", "Tom"]);
  const colRast = pickCol(headers, ["Rast", "Kl rast", "Break"]);
  const colTimDag = pickCol(headers, ["Tim/dag", "Tim dag", "Timmar/dag", "Hours/day", "Hours per day"]);
  const colOmf = pickCol(headers, ["Omf", "Omfattning"]);
  const colOrsak = pickCol(headers, ORSAK_HEADER_ALIASES);
  const colMerge = pickCol(headers, [MERGE_SOURCE_COL, MERGE_SOURCE_COL_FALLBACK]);
  const { colDatumFom, colDatumTom, colDatumOnly } = resolveDatumCols(headers);
  const colFirstSickDay = pickCol(headers, ["1:a Sjdag", "1:a sjukdag", "Första sjukdag", "Forsta sjukdag", "1a sjdag"]);
  const hourCols = { colFom, colTom, colRast, colTimDag, colOmf };

  const totals = new Map();
  const totalsDays = new Map();
  const totalsOcc = new Map();
  let usedRows = 0;
  let skippedNoName = 0;
  let skippedNoTime = 0;
  const debugSamples = [];
  const DEBUG_LIMIT = 5;

  // Månadsmall: räkna alla månader i filen (UI-månad används bara som tip/år för mall utan År-kolumn).
  const filt = opts?.ignoreMonthFilter ? null : getUiMonthYearFilter();
  const isSickLikeStatus = (s) => {
    const low = cleanStr(s).toLowerCase();
    return low.includes("sjuk") || low.includes("sj/") || low.startsWith("sj");
  };
  const occSeen = new Set();

  if (colMerge) {
    const seriesMeta = new Map();
    const baseStatusSet = new Set();

    for (let ri = 0; ri < rows.length; ri += 1) {
      const row = rows[ri];
      const name = cleanStr(row[colName]);
      if (!name) {
        skippedNoName += 1;
        continue;
      }
      const source = cleanStr(row[colMerge]) || "Okänd del";
      // IMPORTANT: vid «Samlad period» klipper vi per del/månad (label), inte efter UI:s nuvarande Månad/År.
      const rowFilt = parseMonthYearFromLabel(source) || filt;
      const b = rowContributionBreakdown(row, hourCols, colDatumFom, colDatumTom, rowFilt, colDatumOnly);
      if (b.hours === 0 && b.days === 0 && b.occ === 0) continue;
      if (b.hours == null || (!(Number(b.hours) > 0) && !(Number(b.days) > 0) && !(Number(b.occ) > 0))) {
        skippedNoTime += 1;
        if (debugSamples.length < DEBUG_LIMIT) {
          debugSamples.push({
            row: ri + 1,
            name,
            datumFomRaw: colDatumFom ? row[colDatumFom] : "",
            datumTomRaw: colDatumTom ? row[colDatumTom] : "",
            fomRaw: colFom ? row[colFom] : "",
            tomRaw: colTom ? row[colTom] : "",
            timDagRaw: hourCols.colTimDag ? row[hourCols.colTimDag] : "",
            omfRaw: hourCols.colOmf ? row[hourCols.colOmf] : "",
            // parsed fallbacks
            timDagParsed: hourCols.colTimDag ? parseHourNumber(row[hourCols.colTimDag]) : null,
            omfParsed: hourCols.colOmf ? parseOmfFactor(row[hourCols.colOmf]) : null,
            fomParsed: colFom ? parseTimeToHours(row[colFom]) : null,
            tomParsed: colTom ? parseTimeToHours(row[colTom]) : null,
          });
        }
        continue;
      }
      const status = normalizeOrsak(colOrsak ? row[colOrsak] : "");
      const seriesKey = `${source} — ${status}`;

      baseStatusSet.add(status);
      if (!seriesMeta.has(seriesKey)) seriesMeta.set(seriesKey, { source, status });

      if (!totals.has(name)) totals.set(name, new Map());
      const bySeries = totals.get(name);
      bySeries.set(seriesKey, (bySeries.get(seriesKey) || 0) + b.hours);
      if (!totalsDays.has(name)) totalsDays.set(name, new Map());
      totalsDays.get(name).set(seriesKey, (totalsDays.get(name).get(seriesKey) || 0) + b.days);
      if (!totalsOcc.has(name)) totalsOcc.set(name, new Map());
      let occAdd = b.occ;
      if (occAdd > 0 && isSickLikeStatus(status)) {
        // For sjukperioder: räkna tillfälle på periodstart (1:a Sjdag). Om den saknas, fall back till Datum Fom.
        const dFirst = colFirstSickDay ? parseIsoDate(row[colFirstSickDay]) : null;
        const dFallback = colDatumFom ? parseIsoDate(row[colDatumFom]) : null;
        const dOcc = dFirst || dFallback;
        if (!dOcc) {
          occAdd = 0;
        } else if (rowFilt && !dateInSelectedMonth(dOcc, rowFilt.year, rowFilt.month)) {
          occAdd = 0;
        } else {
          const occIso = `${dOcc.getFullYear()}-${String(dOcc.getMonth() + 1).padStart(2, "0")}-${String(dOcc.getDate()).padStart(2, "0")}`;
          const k = `${name}\u0000${seriesKey}\u0000${occIso}`;
          if (occSeen.has(k)) occAdd = 0;
          else occSeen.add(k);
        }
      }
      totalsOcc.get(name).set(seriesKey, (totalsOcc.get(name).get(seriesKey) || 0) + occAdd);
      usedRows += 1;
    }

    const mergeSourceOrder = collectMergeSourceOrder(rows, colMerge);
    const compoundKeys = [...seriesMeta.keys()];
    const statuses = sortCompoundSeriesKeys(compoundKeys, seriesMeta, mergeSourceOrder);
    const baseStatuses = sortStatusesLikeOrder(baseStatusSet);

    return {
      totals,
      totalsDays,
      totalsOcc,
      statuses,
      errors: [],
      stats: {
        rawRows: rows.length,
        usedRows,
        skippedNoName,
        skippedNoTime,
      },
      seriesMeta,
      mergedSourceSplit: true,
      baseStatuses,
      mergeSourceOrder,
    };
  }

  const statusSet = new Set();
  for (let ri = 0; ri < rows.length; ri += 1) {
    const row = rows[ri];
    const name = cleanStr(row[colName]);
    if (!name) {
      skippedNoName += 1;
      continue;
    }
    const b = rowContributionBreakdown(row, hourCols, colDatumFom, colDatumTom, filt, colDatumOnly);
    if (b.hours === 0 && b.days === 0 && b.occ === 0) continue;
    if (b.hours == null || (!(Number(b.hours) > 0) && !(Number(b.days) > 0) && !(Number(b.occ) > 0))) {
      skippedNoTime += 1;
      if (debugSamples.length < DEBUG_LIMIT) {
        debugSamples.push({
          row: ri + 1,
          name,
          datumFomRaw: colDatumFom ? row[colDatumFom] : "",
          datumTomRaw: colDatumTom ? row[colDatumTom] : "",
          fomRaw: colFom ? row[colFom] : "",
          tomRaw: colTom ? row[colTom] : "",
          timDagRaw: hourCols.colTimDag ? row[hourCols.colTimDag] : "",
          omfRaw: hourCols.colOmf ? row[hourCols.colOmf] : "",
          timDagParsed: hourCols.colTimDag ? parseHourNumber(row[hourCols.colTimDag]) : null,
          omfParsed: hourCols.colOmf ? parseOmfFactor(row[hourCols.colOmf]) : null,
          fomParsed: colFom ? parseTimeToHours(row[colFom]) : null,
          tomParsed: colTom ? parseTimeToHours(row[colTom]) : null,
        });
      }
      continue;
    }
    const status = normalizeOrsak(colOrsak ? row[colOrsak] : "");

    statusSet.add(status);
    if (!totals.has(name)) totals.set(name, new Map());
    const byStatus = totals.get(name);
    byStatus.set(status, (byStatus.get(status) || 0) + b.hours);
    if (!totalsDays.has(name)) totalsDays.set(name, new Map());
    totalsDays.get(name).set(status, (totalsDays.get(name).get(status) || 0) + b.days);
    if (!totalsOcc.has(name)) totalsOcc.set(name, new Map());
    let occAdd = b.occ;
    if (occAdd > 0 && isSickLikeStatus(status)) {
      const dFirst = colFirstSickDay ? parseIsoDate(row[colFirstSickDay]) : null;
      const dFallback = colDatumFom ? parseIsoDate(row[colDatumFom]) : null;
      const dOcc = dFirst || dFallback;
      if (!dOcc) {
        occAdd = 0;
      } else if (filt && !dateInSelectedMonth(dOcc, filt.year, filt.month)) {
        occAdd = 0;
      } else {
        const occIso = `${dOcc.getFullYear()}-${String(dOcc.getMonth() + 1).padStart(2, "0")}-${String(dOcc.getDate()).padStart(2, "0")}`;
        const k = `${name}\u0000${status}\u0000${occIso}`;
        if (occSeen.has(k)) occAdd = 0;
        else occSeen.add(k);
      }
    }
    totalsOcc.get(name).set(status, (totalsOcc.get(name).get(status) || 0) + occAdd);
    usedRows += 1;
  }

  const statuses = [
    ...ORSAK_ORDER.filter((s) => statusSet.has(s)),
    ...[...statusSet].filter((s) => !ORSAK_ORDER.includes(s)).sort((a, b) => a.localeCompare(b, "sv")),
  ];

  return {
    totals,
    totalsDays,
    totalsOcc,
    statuses,
    errors: [],
    stats: {
      rawRows: rows.length,
      usedRows,
      skippedNoName,
      skippedNoTime,
    },
    ...emptyMeta,
    debug: {
      debugSamples,
      debugMeta: {
        colDatumFom: colDatumFom || null,
        colDatumTom: colDatumTom || null,
        colFom: colFom || null,
        colTom: colTom || null,
        colRast: colRast || null,
        colTimDag: colTimDag || null,
        colOmf: colOmf || null,
        hadClockTimes: !!(colFom && colTom),
        hadTimDag: !!colTimDag,
        hadOmf: !!colOmf,
      },
    },
  };
}

function aggregate(text) {
  const parsed = parseTable(text);
  const { headers, rows } = parsed;
  if (!headers.length) {
    return {
      totals: new Map(),
      totalsDays: new Map(),
      totalsOcc: new Map(),
      statuses: [],
      errors: ["Ingen data."],
      stats: null,
      seriesMeta: null,
      mergedSourceSplit: false,
      baseStatuses: null,
      mergeSourceOrder: null,
      fromMonthTemplate: false,
    };
  }
  const result = aggregateParsed(headers, rows, {
    ignoreMonthFilter: !!parsed.fromMonthTemplate,
  });
  result.fromMonthTemplate = !!parsed.fromMonthTemplate;
  return result;
}

function remapRowToBaseHeaders(row, sourceHeaders, baseHeaders) {
  const newRow = {};
  for (const bh of baseHeaders) {
    const match = sourceHeaders.find((sh) => normHeader(sh) === normHeader(bh));
    newRow[bh] = match ? row[match] ?? "" : "";
  }
  return newRow;
}

function mergeParsedTablesFromQueue(mergeQueue) {
  if (!mergeQueue.length) {
    return { headers: [], rows: [], errors: ["Inga tabeller att slå ihop."] };
  }
  const parsedList = mergeQueue.map((q) => parseTable(q.text));
  const base = parsedList[0];
  if (!base.headers.length) {
    return { headers: [], rows: [], errors: ["Första delen saknar rubrikrad."] };
  }
  const v0 = validateHeadersForAggregate(base.headers);
  if (v0.length) return { headers: [], rows: [], errors: v0 };

  const srcHeader = mergeSourceHeaderToUse(base.headers);
  const headersOut = [...base.headers];
  if (!pickCol(headersOut, [srcHeader])) headersOut.push(srcHeader);

  const allRows = [];
  for (let i = 0; i < parsedList.length; i += 1) {
    const p = parsedList[i];
    if (!p.headers.length) {
      return { headers: [], rows: [], errors: [`Del ${i + 1}: saknar rubrikrad.`] };
    }
    const ve = validateHeadersForAggregate(p.headers);
    if (ve.length) {
      return { headers: [], rows: [], errors: [`Del ${i + 1}: ${ve.join(" ")}`] };
    }
    const label = cleanStr(mergeQueue[i]?.label) || `Del ${i + 1}`;
    for (const row of p.rows) {
      const r = remapRowToBaseHeaders(row, p.headers, base.headers);
      r[srcHeader] = label;
      allRows.push(r);
    }
  }
  return { headers: headersOut, rows: allRows, errors: [] };
}

function tableToTsv(headers, rows) {
  const esc = (v) => {
    const s = v == null ? "" : String(v);
    if (s.includes("\t") || s.includes("\n") || s.includes('"')) return `"${s.replace(/"/g, '""')}"`;
    return s;
  };
  const lines = [headers.map(esc).join("\t")];
  for (const row of rows) {
    lines.push(headers.map((h) => esc(row[h] ?? "")).join("\t"));
  }
  return lines.join("\n");
}

function renderMergeQueueList() {
  if (!els.mergeQueueList) return;
  els.mergeQueueList.innerHTML = "";
  if (mergeQueue.length === 0) {
    const li = document.createElement("li");
    li.className = "text-slate-500 italic px-1";
    li.textContent = "Inget tillagt ännu.";
    els.mergeQueueList.appendChild(li);
    return;
  }
  mergeQueue.forEach((item, idx) => {
    const li = document.createElement("li");
    li.className = "flex items-center justify-between gap-2 border-b border-slate-800/60 py-1.5";
    const span = document.createElement("span");
    const dataRows = Math.max(0, splitRows(item.text).length - 1);
    span.textContent = `${idx + 1}. ${item.label} (${dataRows} rader)`;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "shrink-0 px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-xs";
    btn.textContent = "Ta bort";
    btn.addEventListener("click", () => {
      mergeQueue.splice(idx, 1);
      renderMergeQueueList();
      scheduleDraftSave();
    });
    li.appendChild(span);
    li.appendChild(btn);
    els.mergeQueueList.appendChild(li);
  });
}

function round2(n) {
  return Math.round(n * 100) / 100;
}

function buildStatusColorMap(statuses) {
  const m = new Map();
  statuses.forEach((st, idx) => m.set(st, palette(idx)));
  return m;
}

/** After Orsak change: auto-check everyone who has hours for the current selection. */
function resetNameChecksToPeopleWithHours(state) {
  if (!state?.totals) return;
  const totalsView = sliceTotalsByEmployee(state.totals, state.employeeName);
  const people = computePeopleSorted(
    totalsView,
    state.selectedStatuses instanceof Set ? state.selectedStatuses : new Set(),
    state
  );
  state.chartNameFilterEnabled = true;
  state.chartNameFilter = new Set(people.map((p) => p.name));
}

function buildStatusFilters(statuses, selected) {
  els.statusFilters.innerHTML = "";
  const colorByStatus = buildStatusColorMap(statuses);
  for (const st of statuses) {
    const id = `st_${btoa(unescape(encodeURIComponent(st))).replace(/=/g, "")}`;
    const label = document.createElement("label");
    label.className =
      "inline-flex items-center gap-2 px-3 py-1.5 rounded-lg bg-slate-800/70 hover:bg-slate-700/70 cursor-pointer select-none border border-slate-700";
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.id = id;
    cb.checked = selected.has(st);
    cb.className = "accent-emerald-500";
    cb.addEventListener("change", () => {
      if (cb.checked) selected.add(st);
      else selected.delete(st);
      const stState = window.__tidrapport_state;
      if (stState) resetNameChecksToPeopleWithHours(stState);
      safeRenderAll(stState);
      scheduleDraftSave();
    });
    const sw = document.createElement("span");
    sw.className = "inline-block w-3 h-3 rounded-sm border border-slate-900";
    sw.style.background = colorByStatus.get(st) || "#94a3b8";
    const span = document.createElement("span");
    span.textContent = st;
    span.className = "text-xs text-slate-100";
    label.appendChild(cb);
    label.appendChild(sw);
    label.appendChild(span);
    els.statusFilters.appendChild(label);
  }
}

let chart = null;

function drawChartValueText(ctx, txt, x, y, vertical) {
  if (vertical) {
    ctx.save();
    ctx.translate(x, y);
    ctx.rotate(-Math.PI / 2);
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.strokeText(txt, 0, 0);
    ctx.fillText(txt, 0, 0);
    ctx.restore();
    return;
  }
  ctx.strokeText(txt, x, y);
  ctx.fillText(txt, x, y);
}

(() => {
  if (typeof Chart === "undefined" || window.__tidrapport_canvas_bg_plugin) return;
  window.__tidrapport_canvas_bg_plugin = true;
  Chart.register({
    id: "tidrapportCanvasBg",
    beforeDraw(chartInstance) {
      const bg = (typeof getChartTheme === "function" ? getChartTheme() : null)?.bg || "#0f172a";
      const { ctx } = chartInstance;
      ctx.save();
      ctx.fillStyle = bg;
      ctx.fillRect(0, 0, chartInstance.width, chartInstance.height);
      ctx.restore();
    },
  });
})();

(() => {
  if (typeof Chart === "undefined" || window.__tidrapport_merge_bar_plugin) return;
  window.__tidrapport_merge_bar_plugin = true;
  Chart.register({
    id: "tidrapportMergeBarLabels",
    afterDatasetsDraw(chart) {
      const plug = chart.options.plugins?.tidrapportMergeBarLabels;
      if (!plug?.enabled || !plug.shortLabels?.length) return;
      const { ctx } = chart;
      ctx.save();
      ctx.font = "600 11px system-ui, Segoe UI, sans-serif";
      chart.data.datasets.forEach((ds, di) => {
        const meta = chart.getDatasetMeta(di);
        if (meta.hidden) return;
        const short = plug.shortLabels[di];
        if (!short) return;
        meta.data.forEach((el, i) => {
          const v = ds.data[i];
          if (v == null || !(Number(v) > 0) || !el || typeof el.getProps !== "function") return;
          const props = el.getProps(["x", "y", "base", "horizontal"], true);
          const horiz = !!props.horizontal;
          if (horiz) {
            const left = Math.min(props.x, props.base) + 5;
            ctx.textAlign = "left";
            ctx.textBaseline = "middle";
            ctx.lineWidth = 3;
            ctx.strokeStyle = "rgba(15, 23, 42, 0.85)";
            ctx.fillStyle = "#f8fafc";
            ctx.strokeText(short, left, props.y);
            ctx.fillText(short, left, props.y);
          } else {
            const top = Math.min(props.y, props.base) - 4;
            ctx.textAlign = "center";
            ctx.textBaseline = "middle";
            ctx.lineWidth = 3;
            ctx.strokeStyle = "rgba(15, 23, 42, 0.85)";
            ctx.fillStyle = "#f8fafc";
            drawChartValueText(ctx, short, props.x, top, true);
          }
        });
      });
      ctx.restore();
    },
  });
})();

(() => {
  if (typeof Chart === "undefined" || window.__tidrapport_value_labels_plugin) return;
  window.__tidrapport_value_labels_plugin = true;
  Chart.register({
    id: "tidrapportValueLabels",
    afterDatasetsDraw(chart) {
      const plug = chart.options.plugins?.tidrapportValueLabels;
      if (!plug?.enabled) return;
      const mode = plug.mode === "each" ? "each" : "total";

      const { ctx } = chart;
      const ix = chart.options.indexAxis || "y";
      const isHorizontal = ix === "y";

      const fontSize = Number(plug.fontSize) > 0 ? Number(plug.fontSize) : 11;
      const fill = cleanStr(plug.color) || "#f8fafc";
      const stroke = cleanStr(plug.strokeColor) || "rgba(15, 23, 42, 0.85)";
      const pad = Number(plug.pad) >= 0 ? Number(plug.pad) : 6;

      ctx.save();
      ctx.font = `700 ${fontSize}px system-ui, Segoe UI, sans-serif`;
      ctx.lineWidth = 3;
      ctx.strokeStyle = stroke;
      ctx.fillStyle = fill;

      const intLabels = !!plug.integerLabels;
      const rotateVertical = plug.rotateVertical != null ? !!plug.rotateVertical : !isHorizontal;
      const fmt = (n) => {
        if (!(Number(n) > 0)) return "";
        if (intLabels) return String(Math.round(n));
        // Hours can be decimals; keep it readable.
        const s = n >= 100 ? n.toFixed(0) : n >= 10 ? n.toFixed(1) : n.toFixed(2);
        return s.replace(/\.0$/, "");
      };

      const visibleDatasetIndices = chart.data.datasets
        .map((_, di) => di)
        .filter((di) => !chart.getDatasetMeta(di)?.hidden);

      const labelCount = Array.isArray(chart.data.labels) ? chart.data.labels.length : 0;
      for (let i = 0; i < labelCount; i += 1) {
        if (mode === "each") {
          for (const di of visibleDatasetIndices) {
            const meta = chart.getDatasetMeta(di);
            const el = meta?.data?.[i];
            const vRaw = chart.data.datasets?.[di]?.data?.[i];
            const v = typeof vRaw === "number" ? vRaw : Number(vRaw);
            if (!el || typeof el.getProps !== "function" || !(Number(v) > 0)) continue;
            const props = el.getProps(["x", "y", "base", "horizontal"], true);
            const txt = fmt(v);
            if (!txt) continue;

            if (isHorizontal) {
              const right = Math.max(props.x, props.base) + pad;
              ctx.textAlign = "left";
              ctx.textBaseline = "middle";
              ctx.strokeText(txt, right, props.y);
              ctx.fillText(txt, right, props.y);
            } else {
              const top = Math.min(props.y, props.base) - pad;
              ctx.textAlign = "center";
              ctx.textBaseline = "middle";
              drawChartValueText(ctx, txt, props.x, top, rotateVertical);
            }
          }
          continue;
        }

        // mode === "total": sum stacks per label and place label at stack end.
        let sum = 0;
        let anchorEl = null;
        let anchorProps = null;

        for (const di of visibleDatasetIndices) {
          const meta = chart.getDatasetMeta(di);
          const el = meta?.data?.[i];
          if (!el || typeof el.getProps !== "function") continue;
          const props = el.getProps(["x", "y", "base", "horizontal"], true);
          const vRaw = chart.data.datasets?.[di]?.data?.[i];
          const v = typeof vRaw === "number" ? vRaw : Number(vRaw);
          if (Number.isFinite(v)) sum += v;
          if (!anchorEl) {
            anchorEl = el;
            anchorProps = props;
            continue;
          }
          if (isHorizontal) {
            if (Math.max(props.x, props.base) > Math.max(anchorProps.x, anchorProps.base)) {
              anchorProps = props;
            }
          } else {
            if (Math.min(props.y, props.base) < Math.min(anchorProps.y, anchorProps.base)) {
              anchorProps = props;
            }
          }
        }

        if (!(Number(sum) > 0) || !anchorProps) continue;
        const txt = fmt(sum);
        if (!txt) continue;

        if (isHorizontal) {
          const right = Math.max(anchorProps.x, anchorProps.base) + pad;
          ctx.textAlign = "left";
          ctx.textBaseline = "middle";
          ctx.strokeText(txt, right, anchorProps.y);
          ctx.fillText(txt, right, anchorProps.y);
        } else {
          const top = Math.min(anchorProps.y, anchorProps.base) - pad;
          ctx.textAlign = "center";
          ctx.textBaseline = "middle";
          drawChartValueText(ctx, txt, anchorProps.x, top, rotateVertical);
        }
      }

      ctx.restore();
    },
  });
})();

(() => {
  if (typeof Chart === "undefined" || window.__tidrapport_corner_total_plugin) return;
  window.__tidrapport_corner_total_plugin = true;
  Chart.register({
    id: "tidrapportCornerTotal",
    afterDraw(chart) {
      const plug = chart.options.plugins?.tidrapportCornerTotal;
      if (!plug?.enabled || !(Number(plug.value) > 0)) return;
      const area = chart.chartArea;
      if (!area) return;

      const label = cleanStr(plug.label) || "Totalt";
      const suffix = plug.suffix == null ? "" : String(plug.suffix);
      const value = Number(plug.value);
      const formatted = value.toFixed(2).replace(/\.00$/, "");
      const text = `${label}: ${formatted}${suffix}`;

      const { ctx } = chart;
      const fontSize = Number(plug.fontSize) > 0 ? Number(plug.fontSize) : 13;
      const padX = 10;
      const padY = 7;
      const x = area.right - 10;
      const position = cleanStr(plug.position) || "bottom-right";
      const y = position === "top-right" ? area.top + 10 : area.bottom - 10;

      ctx.save();
      ctx.font = `700 ${fontSize}px system-ui, Segoe UI, sans-serif`;
      const metrics = ctx.measureText(text);
      const boxW = metrics.width + padX * 2;
      const boxH = fontSize + padY * 2;
      const boxX = x - boxW;
      const boxY = position === "top-right" ? y : y - boxH;

      ctx.fillStyle = "rgba(15, 23, 42, 0.78)";
      ctx.strokeStyle = "rgba(148, 163, 184, 0.35)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      if (typeof ctx.roundRect === "function") ctx.roundRect(boxX, boxY, boxW, boxH, 8);
      else ctx.rect(boxX, boxY, boxW, boxH);
      ctx.fill();
      ctx.stroke();

      ctx.fillStyle = cleanStr(plug.color) || "#f8fafc";
      ctx.textAlign = "right";
      ctx.textBaseline = "middle";
      ctx.fillText(text, x - padX, boxY + boxH / 2);
      ctx.restore();
    },
  });
})();

function resetChartFully() {
  if (chart) {
    try {
      chart.destroy();
    } catch (e) {
      console.warn("resetChartFully", e);
    }
    chart = null;
  }
}

/** Diagramläge (alltid staplad status i denna vy) */
window.__chart_kind = "normal";

function desiredIndexAxis(mode) {
  return mode === "vertical" ? "x" : "y";
}

function resetChartIfOrientationChanged(mode) {
  if (!chart) return;
  const want = desiredIndexAxis(mode);
  const cur = chart?.options?.indexAxis || "y";
  if (cur !== want) {
    try {
      chart.destroy();
    } catch (e) {
      console.warn("Failed to destroy chart cleanly", e);
    }
    chart = null;
  }
}

function ensureChart(mode = "horizontal") {
  if (typeof Chart === "undefined") {
    throw new Error("Chart.js laddades inte. Ladda om sidan och testa igen.");
  }
  if (chart) return chart;
  const ctx = els.chartCanvas.getContext("2d");
  const indexAxis = desiredIndexAxis(mode);
  chart = new Chart(ctx, {
    type: "bar",
    data: { labels: [], datasets: [] },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      // IMPORTANT: create the chart in the right orientation from start.
      indexAxis,
      // Workaround: some environments/plugins try to bind DOM events and can crash.
      // We don't need hover/click interactions for this report chart.
      events: [],
      animation: false,
      plugins: {
        legend: {
          position: "right",
          labels: { color: "#e2e8f0", boxWidth: 14, boxHeight: 14, padding: 14, font: { size: 12 } },
        },
        tooltip: { enabled: false },
        title: { display: true, text: "Timmar per person (per status)", color: "#e2e8f0", font: { size: 14 } },
        tidrapportMergeBarLabels: { enabled: false, shortLabels: [] },
        tidrapportValueLabels: {
          enabled: true,
          mode: "total",
          fontSize: 11,
          pad: 6,
          color: "#f8fafc",
          strokeColor: "rgba(15, 23, 42, 0.85)",
        },
      },
      scales: {
        x: { stacked: true, ticks: { color: "#cbd5e1", font: { size: 12 } }, grid: { color: "rgba(148,163,184,0.15)" } },
        y: {
          stacked: true,
          beginAtZero: true,
          ticks: { color: "#cbd5e1", font: { size: 12 } },
          grid: { color: "rgba(148,163,184,0.10)" },
        },
      },
    },
  });
  applyChartBackgroundUi();
  return chart;
}

function showUiError(err) {
  const msg = err && err.message ? String(err.message) : String(err || "Okänt fel");
  els.statusText.textContent = `Fel: ${msg}`;
}

function safeRenderAll(state) {
  try {
    if (state?.layout) applyLayoutMode(state.layout);
    renderAll(state);
  } catch (e) {
    console.error(e);
    showUiError(e);
  }
}

function getMonthYearLabel() {
  const month = cleanStr(els.monthSelect?.value) || "";
  const y = cleanStr(els.yearInput?.value) || "";
  const year = y || String(new Date().getFullYear());
  if (!month) return year;
  return `${month} ${year}`;
}

/** Fullständigt månadsnamn (Januari …) från 1–12. */
function monthLabelFull(month1to12) {
  return SWEDISH_MONTHS[month1to12 - 1] || "?";
}

/**
 * Hitta första/sista månad med timmar i hoursByMonth (Map 1..12 → hours).
 * Returnerar t.ex. «Januari–Juli 2026» eller null.
 */
function monthSpanLabelFromHoursByMonth(hoursByMonth, yearHint) {
  if (!(hoursByMonth instanceof Map) || !hoursByMonth.size) return null;
  const months = [];
  for (const [m1, h] of hoursByMonth.entries()) {
    if (Number(h) > 0) months.push(Number(m1));
  }
  if (!months.length) return null;
  months.sort((a, b) => a - b);
  const y =
    (Number.isFinite(Number(yearHint)) && Number(yearHint)) ||
    Number(cleanStr(els.yearInput?.value)) ||
    new Date().getFullYear();
  const a = monthLabelFull(months[0]);
  const b = monthLabelFull(months[months.length - 1]);
  if (months.length === 1) return `${a} ${y}`;
  // List contiguous span as A–B; if gaps, still show first–last (tydligast för kundmall).
  return `${a}–${b} ${y}`;
}

function getSelectedEmployeeName(totals) {
  const v = cleanStr(els.employeeInput?.value);
  if (!v) return null;
  for (const name of totals.keys()) {
    if (cleanStr(name).toLowerCase() === v.toLowerCase()) return name;
  }
  return null;
}

function buildTitleText(state) {
  const custom = cleanStr(els.titleInput?.value);
  // Om användaren valt en specifik månad: använd den i rubriken (inte hela exportens spann).
  const monthFilt = getUiMonthYearFilter();
  const span = monthFilt
    ? null
    : monthSpanLabelFromHoursByMonth(state?.hoursByMonth, cleanStr(els.yearInput?.value));
  const base = custom || (monthFilt ? getMonthYearLabel() : null) || span || getMonthYearLabel();
  const employee = state.employeeName ? ` — ${state.employeeName}` : "";
  const selected = [...(state.selectedStatuses || [])];
  const allCount =
    state.mergedSourceSplit && state.baseStatuses?.length
      ? state.baseStatuses.length
      : (state.statuses || []).length;
  let statusFilt = "";
  if (selected.length === 0) {
    statusFilt = " — (inga statusar)";
  } else if (allCount > 0 && selected.length !== allCount) {
    const shown = selected.slice(0, 3).join(", ");
    const more = selected.length > 3 ? ` (+${selected.length - 3})` : "";
    statusFilt = ` — ${shown}${more}`;
  }
  let out = `${base}${employee}${statusFilt}`;
  if (state.mergedSourceSplit) {
    out = `${out} · Samlat: grupperade staplar per månad/del (valda orsaker summerade)`;
  }
  return out;
}

/** Statusfilter (kryssrutor): vid sammanslagning är det «Orsak»-typer, inte en rad per månad. */
function filterStatusesForUi(state) {
  if (state?.mergedSourceSplit && state.baseStatuses?.length) return state.baseStatuses;
  return state?.statuses ?? [];
}

function palette(i) {
  // High-contrast, colorblind-friendlier palette
  const colors = [
    "#22c55e", // green
    "#3b82f6", // blue
    "#f59e0b", // amber
    "#ef4444", // red
    "#a855f7", // purple
    "#06b6d4", // cyan
    "#f97316", // orange
    "#14b8a6", // teal
    "#eab308", // yellow
    "#ec4899", // pink
  ];
  return colors[i % colors.length];
}

function setChartHeightByLabels(labelCount) {
  const container = els.chartCanvas?.parentElement;
  if (!container) return;
  // Mer höjd per namn så staplarna syns; slides håller listan kort.
  const h = Math.max(340, Math.min(900, 100 + labelCount * 30));
  container.style.height = `${h}px`;
  container.style.width = "";
  container.style.minWidth = "";
  container.style.maxWidth = "";
}

function setChartHeightByMode(mode, labelCount) {
  const container = els.chartCanvas?.parentElement;
  if (!container) return;
  if (mode === "vertical") {
    // Stående: stabil höjd. Använd sidor (namn/sida) i stället för milbred PNG.
    const h = labelCount > 30 ? 640 : labelCount > 18 ? 580 : 520;
    container.style.height = `${h}px`;
    container.style.width = "";
    container.style.minWidth = "";
    container.style.maxWidth = "";
    return;
  }
  setChartHeightByLabels(labelCount);
}

function applyOrientation(mode, opts = {}) {
  const c = ensureChart(mode);
  const isVertical = mode === "vertical";
  const verticalLimit = String(opts.verticalLimit || "");
  // Viktigt: ändra INTE indexAxis här — bara vid create/destroy (resetChartIfOrientationChanged).
  // Viktigt: tilldela aldrig om c.options.datasets (Chart.js-proxy → stack overflow).

  if (isVertical) {
    c.options.plugins.legend.position = "top";
    c.options.plugins.legend.labels.font = { size: 11 };
    c.options.layout = {
      padding: { top: 8, right: 8, bottom: 12, left: 4 },
    };
    if (!c.options.datasets) c.options.datasets = {};
    if (!c.options.datasets.bar) c.options.datasets.bar = {};
    c.options.datasets.bar.categoryPercentage = 0.85;
    c.options.datasets.bar.barPercentage = 0.9;

    const forceAllLabels = verticalLimit === "all";
    c.options.scales.x.ticks.autoSkip = !forceAllLabels;
    c.options.scales.x.ticks.maxRotation = 90;
    c.options.scales.x.ticks.minRotation = forceAllLabels ? 90 : 45;
    c.options.scales.x.ticks.font = { size: forceAllLabels ? 8 : 10 };
    c.options.scales.y.beginAtZero = true;
    c.options.scales.y.ticks.precision = 0;
    if (c.options.plugins.tidrapportValueLabels) {
      c.options.plugins.tidrapportValueLabels.rotateVertical = true;
      c.options.plugins.tidrapportValueLabels.fontSize = forceAllLabels ? 8 : 9;
    }
  } else {
    c.options.plugins.legend.position = "right";
    c.options.plugins.legend.labels.font = { size: 12 };
    c.options.layout = {
      padding: { top: 4, right: 4, bottom: 4, left: 4 },
    };
    if (c.options.datasets?.bar) {
      c.options.datasets.bar.categoryPercentage = 0.9;
      c.options.datasets.bar.barPercentage = 0.9;
    }
    if (c.options.plugins.tidrapportValueLabels) {
      c.options.plugins.tidrapportValueLabels.rotateVertical = false;
      c.options.plugins.tidrapportValueLabels.fontSize = 11;
    }
    c.options.scales.x.ticks.maxRotation = 0;
    c.options.scales.x.ticks.minRotation = 0;
    c.options.scales.x.ticks.autoSkip = true;
    c.options.scales.x.ticks.font = { size: 12 };
    c.options.scales.x.beginAtZero = true;
  }
}

function limitForVerticalIfNeeded(mode, sortedPeople, hasEmployeeFilter, verticalLimit) {
  if (mode !== "vertical") return sortedPeople;
  if (hasEmployeeFilter) return sortedPeople;
  // Slides hanterar uppdelning — vid «all» begränsar vi inte här.
  if (verticalLimit === "all") return sortedPeople;
  const maxN = Number(verticalLimit || 20);
  const MAX = Number.isFinite(maxN) ? maxN : 20;
  if (sortedPeople.length <= MAX) return sortedPeople;
  return sortedPeople.slice(0, MAX);
}

function getNamesPerSlide() {
  const n = Number(cleanStr(els.namesPerSlideSelect?.value));
  if (!Number.isFinite(n) || n <= 0) return 0; // 0 = ingen uppdelning
  return Math.max(5, Math.min(100, Math.floor(n)));
}

function getSlidePeople(sortedPeople, state) {
  const per = getNamesPerSlide();
  const total = sortedPeople.length;
  if (!per || total <= per) {
    return {
      people: sortedPeople,
      slideIndex: 0,
      slideCount: 1,
      perSlide: per || total,
      totalNames: total,
    };
  }
  const slideCount = Math.ceil(total / per);
  let slideIndex = Number(state?.chartSlideIndex || 0);
  if (!Number.isFinite(slideIndex) || slideIndex < 0) slideIndex = 0;
  if (slideIndex >= slideCount) slideIndex = slideCount - 1;
  const start = slideIndex * per;
  return {
    people: sortedPeople.slice(start, start + per),
    slideIndex,
    slideCount,
    perSlide: per,
    totalNames: total,
  };
}

function updateSlideControls(slideMeta) {
  const multi = slideMeta && slideMeta.slideCount > 1;
  if (els.chartSlideControls) {
    els.chartSlideControls.classList.toggle("hidden", !multi);
    els.chartSlideControls.classList.toggle("flex", !!multi);
  }
  if (els.btnDownloadAllSlides) {
    els.btnDownloadAllSlides.classList.toggle("hidden", !multi);
  }
  if (els.chartSlideLabel && slideMeta) {
    els.chartSlideLabel.textContent = multi
      ? `Sida ${slideMeta.slideIndex + 1}/${slideMeta.slideCount}`
      : "Sida 1/1";
  }
  if (els.btnSlidePrev) els.btnSlidePrev.disabled = !multi || slideMeta.slideIndex <= 0;
  if (els.btnSlideNext) {
    els.btnSlideNext.disabled = !multi || slideMeta.slideIndex >= slideMeta.slideCount - 1;
  }
}

function fmtHoursSv(n) {
  return round2(n).toLocaleString("sv-SE", {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  });
}

/**
 * Bygg månadssummor från inklistrad text (för «högsta månad» i summeringen).
 */
function computeHoursByMonthFromPaste(text) {
  const byMonth = new Map(); // 1..12 -> hours
  try {
    const { headers, rows } = parseTable(text);
    if (!headers?.length || !rows?.length) return byMonth;
    const { colDatumFom, colDatumTom, colDatumOnly } = resolveDatumCols(headers);
    const colTimDag = pickCol(headers, ["Tim/dag", "Tim dag", "Timmar/dag", "Hours/day", "Hours per day"]);
    const colOmf = pickCol(headers, ["Omf", "Omfattning"]);
    const colFom = pickCol(headers, ["Kl Fom", "Kl. Fom", "Från", "From", "Fom", "F.o.m"]);
    const colTom = pickCol(headers, ["Kl Tom", "Kl. Tom", "Till", "To", "Tom"]);
    const colRast = pickCol(headers, ["Rast", "Kl rast", "Break"]);
    const hourCols = { colFom, colTom, colRast, colTimDag, colOmf };
    for (const row of rows) {
      const d0 = firstParsedDateInRow(row, [colDatumFom, colDatumOnly, colDatumTom]);
      if (!d0) continue;
      const y = d0.getFullYear();
      for (let m1 = 1; m1 <= 12; m1 += 1) {
        const b = rowContributionBreakdown(row, hourCols, colDatumFom, colDatumTom, {
          year: y,
          month: m1,
        }, colDatumOnly);
        if (!(Number(b.hours) > 0)) continue;
        byMonth.set(m1, (byMonth.get(m1) || 0) + b.hours);
      }
    }
  } catch (e) {
    console.warn("computeHoursByMonthFromPaste", e);
  }
  return byMonth;
}

function computeSummaryFromPeople(sortedPeople, state) {
  if (!sortedPeople?.length) return null;
  const total = sortedPeople.reduce((acc, p) => acc + (p.sum || 0), 0);
  const people = sortedPeople.length;
  const top = sortedPeople[0];
  const byMonth = state?.hoursByMonth instanceof Map ? state.hoursByMonth : null;
  const filt = getUiMonthYearFilter();
  const period = filt
    ? getMonthYearLabel()
    : monthSpanLabelFromHoursByMonth(byMonth, cleanStr(els.yearInput?.value)) || getMonthYearLabel();
  return {
    period,
    total,
    people,
    topName: top?.name || "",
    topHours: top?.sum || 0,
  };
}

function renderSummaryStats(sortedPeople, state) {
  const box = els.chartSummaryStats;
  if (!box) return;
  const summary = computeSummaryFromPeople(sortedPeople, state);
  if (state) state.lastSummary = summary;
  if (!summary) {
    box.classList.add("hidden");
    box.innerHTML = "";
    return;
  }
  const cards = [
    { label: "Period", value: summary.period },
    { label: "Totalt timmar", value: `${fmtHoursSv(summary.total)} h` },
    { label: "Personer", value: String(summary.people) },
    {
      label: "Flest timmar",
      value: summary.topName || "—",
      sub: summary.topName ? `${fmtHoursSv(summary.topHours)} h` : "",
      title: summary.topName ? `${summary.topName}: ${fmtHoursSv(summary.topHours)} h` : "",
    },
  ];

  box.classList.remove("hidden");
  box.className = "mt-3 grid grid-cols-2 md:grid-cols-4 gap-2";
  box.innerHTML = "";
  for (const c of cards) {
    const el = document.createElement("div");
    el.className = "rounded-lg border border-slate-700 bg-slate-950/70 px-3 py-2 min-w-0";
    if (c.title) el.title = c.title;
    el.innerHTML =
      `<div class="text-[10px] uppercase tracking-wide text-slate-500">${c.label}</div>` +
      `<div class="text-sm font-semibold text-slate-100 tabular-nums truncate">${c.value}</div>` +
      (c.sub
        ? `<div class="text-[11px] text-slate-400 tabular-nums truncate">${c.sub}</div>`
        : "");
    box.appendChild(el);
  }
}

const CHART_BG_KEY = "mx_tidrapport_chart_bg";
const CHART_THEMES = {
  dark: {
    bg: "#0f172a",
    title: "#e2e8f0",
    tick: "#cbd5e1",
    label: "#f8fafc",
    labelStroke: "rgba(15, 23, 42, 0.85)",
    grid: "rgba(148,163,184,0.15)",
    gridSoft: "rgba(148,163,184,0.10)",
    cardBg: "#1e293b",
    cardBorder: "#334155",
    cardLabel: "#94a3b8",
    cardValue: "#f1f5f9",
    headerTitle: "#f8fafc",
    muted: "#94a3b8",
  },
  light: {
    bg: "#ffffff",
    title: "#0f172a",
    tick: "#334155",
    label: "#0f172a",
    labelStroke: "rgba(255, 255, 255, 0.95)",
    grid: "rgba(100,116,139,0.25)",
    gridSoft: "rgba(100,116,139,0.15)",
    cardBg: "#f8fafc",
    cardBorder: "#cbd5e1",
    cardLabel: "#64748b",
    cardValue: "#0f172a",
    headerTitle: "#0f172a",
    muted: "#64748b",
  },
  soft: {
    bg: "#f1f5f9",
    title: "#0f172a",
    tick: "#334155",
    label: "#0f172a",
    labelStroke: "rgba(241, 245, 249, 0.95)",
    grid: "rgba(100,116,139,0.22)",
    gridSoft: "rgba(100,116,139,0.12)",
    cardBg: "#ffffff",
    cardBorder: "#cbd5e1",
    cardLabel: "#64748b",
    cardValue: "#0f172a",
    headerTitle: "#0f172a",
    muted: "#64748b",
  },
};

function getChartThemeId() {
  const raw = (
    els.chartBgSelect?.value ||
    els.otVaultChartBgSelect?.value ||
    els.overtimeChartBgSelect?.value ||
    els.sickManualChartBgSelect?.value ||
    localStorage.getItem(CHART_BG_KEY) ||
    "dark"
  ).trim();
  return CHART_THEMES[raw] ? raw : "dark";
}

function getChartTheme() {
  return CHART_THEMES[getChartThemeId()] || CHART_THEMES.dark;
}

function applyChartThemeToInstance(c) {
  if (!c?.options) return;
  const t = getChartTheme();
  if (c.options.plugins?.legend?.labels) c.options.plugins.legend.labels.color = t.title;
  if (c.options.plugins?.title) c.options.plugins.title.color = t.title;
  if (c.options.plugins?.tidrapportValueLabels) {
    c.options.plugins.tidrapportValueLabels.color = t.label;
    c.options.plugins.tidrapportValueLabels.strokeColor = t.labelStroke;
  }
  if (c.options.scales?.x?.ticks) c.options.scales.x.ticks.color = t.tick;
  if (c.options.scales?.y?.ticks) c.options.scales.y.ticks.color = t.tick;
  if (c.options.scales?.x?.grid) c.options.scales.x.grid.color = t.grid;
  if (c.options.scales?.y?.grid) c.options.scales.y.grid.color = t.gridSoft;
  try {
    c.update("none");
  } catch (_) {}
}

function _setChartBoxTheme(boxEl, themeId, theme) {
  if (!boxEl) return;
  boxEl.style.backgroundColor = theme.bg;
  boxEl.style.borderColor = themeId === "dark" ? "" : "#cbd5e1";
}

function applyChartBackgroundUi() {
  const id = getChartThemeId();
  const t = getChartTheme();
  try {
    localStorage.setItem(CHART_BG_KEY, id);
  } catch (_) {}
  for (const sel of [
    els.chartBgSelect,
    els.otVaultChartBgSelect,
    els.overtimeChartBgSelect,
    els.sickManualChartBgSelect,
  ]) {
    if (sel && sel.value !== id) sel.value = id;
  }
  _setChartBoxTheme(els.chartSizeBox, id, t);
  _setChartBoxTheme(els.otVaultChartSizeBox, id, t);
  _setChartBoxTheme(els.overtimeChartSizeBox, id, t);
  _setChartBoxTheme(els.sickManualChartSizeBox, id, t);
  if (chart) applyChartThemeToInstance(chart);
  if (otVaultChart) applyChartThemeToInstance(otVaultChart);
  if (overtimeChart) applyChartThemeToInstance(overtimeChart);
  if (sickManualChart) applyChartThemeToInstance(sickManualChart);
}

function exportVisibleTableExcel() {
  const head = els.tableHeadRow;
  const body = els.tableBody;
  if (!head || !body || !body.querySelector("tr")) {
    alert("Ingen tabell att exportera ännu. Skapa diagram först.");
    return;
  }
  const headers = [...head.querySelectorAll("th")].map((th) => (th.textContent || "").trim());
  const rows = [...body.querySelectorAll("tr")].map((tr) =>
    [...tr.querySelectorAll("td")].map((td) => {
      const span = td.querySelector("span");
      return ((span ? span.textContent : td.textContent) || "").trim();
    })
  );
  const esc = (v) => `"${String(v).replace(/"/g, '""')}"`;
  const lines = [headers.map(esc).join(";")].concat(rows.map((r) => r.map(esc).join(";")));
  const title =
    (buildTitleText(window.__tidrapport_state || { statuses: [], selectedStatuses: new Set() }) || "tidrapport")
      .replace(/[^\w\-åäöÅÄÖ ]+/gi, "")
      .trim()
      .slice(0, 60) || "tidrapport";
  const blob = new Blob(["\ufeff" + lines.join("\r\n")], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${title.replace(/\s+/g, "_")}.csv`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
  return title.replace(/\s+/g, "_");
}

function tableCellExportText(td) {
  if (!td) return "";
  const input = td.querySelector("input:not([type='checkbox']):not([type='radio'])");
  if (input) return cleanStr(input.value);
  const span = td.querySelector("span");
  if (span) return cleanStr(span.textContent);
  return cleanStr(td.textContent);
}

/** Excel öppnar HTML-.xls men stödjer INTE data:-bilder. MHTML bäddar in PNG. */
function downloadMhtmlExcel({ title, headers, rows, pngDataUrl, filenameBase }) {
  const escHtml = (s) =>
    String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  const safeBase =
    String(filenameBase || title || "export")
      .replace(/[^\w\-åäöÅÄÖ ]+/gi, "")
      .trim()
      .slice(0, 60)
      .replace(/\s+/g, "_") || "export";
  const tableHtml = [
    "<table border='1' cellspacing='0' cellpadding='4'>",
    "<thead><tr>" + (headers || []).map((h) => `<th>${escHtml(h)}</th>`).join("") + "</tr></thead>",
    "<tbody>" +
      (rows || [])
        .map((r) => "<tr>" + r.map((c) => `<td>${escHtml(c)}</td>`).join("") + "</tr>")
        .join("") +
      "</tbody>",
    "</table>",
  ].join("");

  const boundary = "----=_NextPart_Tidrapport";
  const hasPng = !!(pngDataUrl && String(pngDataUrl).startsWith("data:image/png;base64,"));
  const imgHtml = hasPng
    ? '<p><img src="diagram.png" alt="Diagram"></p>'
    : "<p><em>(Diagram saknas — använd «Spara PNG»)</em></p>";
  const html = `<html xmlns:o="urn:schemas-microsoft-com:office:office"
xmlns:x="urn:schemas-microsoft-com:office:excel"
xmlns="http://www.w3.org/TR/REC-html40">
<head>
<meta http-equiv="Content-Type" content="text/html; charset=utf-8">
<title>${escHtml(title)}</title>
</head>
<body>
<h1>${escHtml(title)}</h1>
${imgHtml}
${tableHtml}
</body>
</html>`;

  let mhtml =
    `MIME-Version: 1.0\r\n` +
    `Content-Type: multipart/related; boundary="${boundary}"\r\n\r\n` +
    `--${boundary}\r\n` +
    `Content-Type: text/html; charset="utf-8"\r\n` +
    `Content-Transfer-Encoding: 8bit\r\n` +
    `Content-Location: tidrapport.htm\r\n\r\n` +
    `${html}\r\n`;

  if (hasPng) {
    const b64 = String(pngDataUrl).slice("data:image/png;base64,".length).replace(/\s+/g, "");
    const wrapped = b64.replace(/.{1,76}/g, "$&\r\n");
    mhtml +=
      `--${boundary}\r\n` +
      `Content-Type: image/png\r\n` +
      `Content-Transfer-Encoding: base64\r\n` +
      `Content-Location: diagram.png\r\n\r\n` +
      `${wrapped}\r\n`;
  }
  mhtml += `--${boundary}--\r\n`;

  const blob = new Blob([mhtml], { type: "application/vnd.ms-excel;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${safeBase}.xls`;
  a.rel = "noopener";
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
  return hasPng;
}

async function exportExcelAndChart() {
  const st = window.__tidrapport_state;
  const hasPeople = st?.totals instanceof Map && st.totals.size > 0;
  const hasTable = !!(els.tableBody && els.tableBody.querySelector("tr"));
  if (!hasPeople && !hasTable) {
    alert("Skapa diagram först (klistra in data → Skapa / uppdatera diagram).");
    return;
  }

  const title =
    buildTitleText(st || { statuses: [], selectedStatuses: new Set() }) || "tidrapport";

  const head = els.tableHeadRow;
  const body = els.tableBody;
  const headers = head
    ? [...head.querySelectorAll("th")].map((th) => (th.textContent || "").trim())
    : ["Namn", "Summa"];
  const rows = body
    ? [...body.querySelectorAll("tr")].map((tr) =>
        [...tr.querySelectorAll("td")].map((td) => tableCellExportText(td))
      )
    : [];

  let pngUrl = "";
  try {
    if ((hasPeople || chart) && typeof Chart !== "undefined") {
      const c = ensureChart();
      if (c) {
        applyChartThemeToInstance(c);
        pngUrl = await exportChartPngDataUrl(c, st, window.__tidrapport_slide_meta);
      }
    }
  } catch (e) {
    console.warn("PNG for excel export failed", e);
  }

  const hasPng = downloadMhtmlExcel({
    title,
    headers,
    rows,
    pngDataUrl: pngUrl,
    filenameBase: title,
  });

  if (els.statusText) {
    els.statusText.textContent = hasPng
      ? "Export sparad (.xls) med tabell + inbäddat diagram. Öppna i Excel (inte i webbläsaren)."
      : "Export sparad (.xls) med tabell. Diagram saknas — prova «Spara diagram PNG».";
  }
}

function exportOvertimeExcelAndChart() {
  if (!overtimeRows.length) {
    alert("Lägg till minst en stapel först.");
    return;
  }
  renderOvertimeChart();
  const c = ensureOvertimeChart();
  const title =
    cleanStr(els.overtimeTitlePreview?.textContent) ||
    cleanStr(c?.options?.plugins?.title?.text) ||
    "Övertid per månad";
  const rows = sortOvertimeRows(overtimeRows).map((r) => [
    r.label,
    String(round2(r.hours)).replace(".", ","),
  ]);
  let pngUrl = "";
  try {
    if (c) pngUrl = c.toBase64Image("image/png", 1);
  } catch (e) {
    console.warn("Övertid PNG for excel failed", e);
  }
  const hasPng = downloadMhtmlExcel({
    title,
    headers: ["Period", "Timmar"],
    rows,
    pngDataUrl: pngUrl,
    filenameBase: title,
  });
  setOvertimeStatus(
    hasPng
      ? "Export sparad (.xls) med tabell + diagram. Öppna i Excel."
      : "Export sparad (.xls) med tabell. Diagram saknas — prova Spara PNG."
  );
}

function exportSickManualExcelAndChart() {
  if (!sickManualRows.length) {
    alert("Lägg till minst en rad först.");
    return;
  }
  renderSickManualChart();
  const c = ensureSickManualChart();
  const title =
    cleanStr(els.sickManualTitlePreview?.textContent) ||
    cleanStr(c?.options?.plugins?.title?.text) ||
    "Sjuktimmar";
  const rows = [...sickManualRows]
    .map((r) => ({ r, h: sickManualRowHours(r) || 0 }))
    .sort((a, b) => b.h - a.h)
    .map(({ r, h }) => [
      r.name || "",
      String(r.days ?? "").replace(".", ","),
      String(r.employmentPct ?? "").replace(".", ","),
      String(r.sickPct ?? "").replace(".", ","),
      String(round2(h)).replace(".", ","),
    ]);
  let pngUrl = "";
  try {
    if (c) pngUrl = c.toBase64Image("image/png", 1);
  } catch (e) {
    console.warn("Sjuktimmar PNG for excel failed", e);
  }
  const hasPng = downloadMhtmlExcel({
    title,
    headers: ["Namn", "Dagar", "Syss %", "Sjuk %", "Sjuktimmar"],
    rows,
    pngDataUrl: pngUrl,
    filenameBase: title,
  });
  setSickManualStatus(
    hasPng
      ? "Export sparad (.xls) med tabell + diagram. Öppna i Excel."
      : "Export sparad (.xls) med tabell. Diagram saknas — prova Spara PNG."
  );
}

/** Bygg PNG med summeringsrad (period, totalt, personer …) ovanför diagrammet. */
function exportChartPngDataUrl(chartInstance, state, slideMeta) {
  applyChartThemeToInstance(chartInstance);
  const theme = getChartTheme();
  const chartUrl = chartInstance.toBase64Image("image/png", 1);
  const summary = state?.lastSummary || null;
  const title = buildTitleText(state || { statuses: [], selectedStatuses: new Set(), employeeName: null });
  const slideLine =
    slideMeta && slideMeta.slideCount > 1
      ? `Sida ${slideMeta.slideIndex + 1} / ${slideMeta.slideCount}`
      : "";

  return new Promise((resolve) => {
    const img = new Image();
    img.onload = () => {
      // Matcha diagrammets bredd exakt — tvinga inte min-bredd (skapade tomma sidomarginaler i Excel).
      const padX = 16;
      const padBottom = 16;
      const headerH = summary ? 110 : 48;
      let W = Math.max(img.width, padX * 2);
      let chartH = img.height;
      let chartW = img.width;
      // Cap total PNG-höjd så Excel-klister inte blir "8 mil"
      const MAX_TOTAL_H = 820;
      const maxChartH = Math.max(280, MAX_TOTAL_H - headerH - padBottom);
      if (chartH > maxChartH) {
        const s = maxChartH / chartH;
        chartH = Math.round(chartH * s);
        chartW = Math.round(chartW * s);
        W = Math.max(chartW, padX * 2);
      }
      const H = headerH + chartH + padBottom;
      const canvas = document.createElement("canvas");
      canvas.width = W;
      canvas.height = H;
      const ctx = canvas.getContext("2d");
      // bakgrund
      ctx.fillStyle = theme.bg;
      ctx.fillRect(0, 0, W, H);

      // titel
      ctx.fillStyle = theme.headerTitle;
      ctx.font = "bold 20px system-ui, Segoe UI, sans-serif";
      ctx.fillText(String(title || "Tidrapport").slice(0, 90), padX, 30);

      if (slideLine) {
        ctx.fillStyle = theme.muted;
        ctx.font = "13px system-ui, Segoe UI, sans-serif";
        ctx.fillText(slideLine, W - padX - ctx.measureText(slideLine).width, 30);
      }

      if (summary) {
        const cards = [
          { label: "PERIOD", value: summary.period },
          { label: "TOTALT", value: `${fmtHoursSv(summary.total)} h` },
          { label: "PERSONER", value: String(summary.people) },
          {
            label: "FLEST",
            value: summary.topName
              ? `${summary.topName.split(" ").slice(0, 2).join(" ")} ${fmtHoursSv(summary.topHours)} h`
              : "—",
          },
        ];
        const gap = 10;
        const cardW = (W - padX * 2 - gap * (cards.length - 1)) / cards.length;
        const cardY = 42;
        const cardH = 52;
        cards.forEach((card, i) => {
          const x = padX + i * (cardW + gap);
          ctx.fillStyle = theme.cardBg;
          ctx.strokeStyle = theme.cardBorder;
          ctx.lineWidth = 1;
          roundRectPath(ctx, x, cardY, cardW, cardH, 8);
          ctx.fill();
          ctx.stroke();
          ctx.fillStyle = theme.cardLabel;
          ctx.font = "bold 11px system-ui, Segoe UI, sans-serif";
          ctx.fillText(card.label, x + 10, cardY + 16);
          ctx.fillStyle = theme.cardValue;
          ctx.font = "bold 14px system-ui, Segoe UI, sans-serif";
          const val = String(card.value);
          // trim if needed
          let draw = val;
          while (ctx.measureText(draw).width > cardW - 20 && draw.length > 4) {
            draw = draw.slice(0, -2);
          }
          if (draw !== val) draw = `${draw}…`;
          ctx.fillText(draw, x + 10, cardY + 40);
        });
      }

      // Diagram under header (skalat om det var för högt)
      const dx = Math.max(0, Math.floor((W - chartW) / 2));
      ctx.drawImage(img, dx, headerH, chartW, chartH);
      resolve(canvas.toDataURL("image/png"));
    };
    img.onerror = () => resolve(chartUrl);
    img.src = chartUrl;
  });
}

function roundRectPath(ctx, x, y, w, h, r) {
  const rr = Math.min(r, w / 2, h / 2);
  ctx.beginPath();
  ctx.moveTo(x + rr, y);
  ctx.arcTo(x + w, y, x + w, y + h, rr);
  ctx.arcTo(x + w, y + h, x, y + h, rr);
  ctx.arcTo(x, y + h, x, y, rr);
  ctx.arcTo(x, y, x + w, y, rr);
  ctx.closePath();
}

function downloadDataUrl(url, filename) {
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
}

function safePngFilename(state, slideMeta) {
  const slideSuffix =
    slideMeta && slideMeta.slideCount > 1
      ? `_sida${slideMeta.slideIndex + 1}av${slideMeta.slideCount}`
      : "";
  const safeTitle = (buildTitleText(state || { statuses: [], selectedStatuses: new Set(), employeeName: null }) || "tidrapport")
    .replace(/[^\w\s\-ÅÄÖåäö]/g, "")
    .trim()
    .replace(/\s+/g, "_")
    .slice(0, 80);
  return `${safeTitle || "tidrapport"}${slideSuffix}_${new Date().toISOString().slice(0, 10)}.png`;
}

function renderColorLegend(datasets) {
  if (!els.colorLegend) return;
  if (!datasets || datasets.length === 0) {
    els.colorLegend.innerHTML = "";
    return;
  }
  const wrap = document.createElement("div");
  wrap.className = "flex flex-wrap gap-2";
  for (const ds of datasets) {
    const pill = document.createElement("div");
    pill.className = "inline-flex items-center gap-2 px-2.5 py-1.5 rounded-lg bg-slate-800/60 border border-slate-700";
    const sw = document.createElement("span");
    sw.className = "inline-block w-3.5 h-3.5 rounded-sm border border-slate-900";
    sw.style.background = ds.backgroundColor;
    const tx = document.createElement("span");
    tx.className = "text-xs text-slate-100";
    tx.textContent = ds.label;
    pill.appendChild(sw);
    pill.appendChild(tx);
    wrap.appendChild(pill);
  }
  els.colorLegend.innerHTML = "";
  els.colorLegend.appendChild(wrap);
}

function computePeopleSorted(totals, selectedStatuses, splitState) {
  let measure = getChartMeasureMode();
  if (getAnalysisMode() === "forecast") measure = "hours";
  const totalsDays = splitState?.totalsDays;
  const totalsOcc = splitState?.totalsOcc;
  const rows = [];
  const merged = splitState?.mergedSourceSplit && splitState?.seriesMeta;
  for (const [name, byHours] of totals.entries()) {
    const byDays = totalsDays?.get(name);
    const byOcc = totalsOcc?.get(name);
    const by =
      measure === "hours" ? byHours : measure === "days" ? byDays || byHours : byOcc || byHours;
    let sum = 0;
    if (merged) {
      for (const [seriesKey, val] of by.entries()) {
        const meta = splitState.seriesMeta.get(seriesKey);
        if (meta && selectedStatuses.has(meta.status)) sum += val;
      }
    } else {
      for (const st of selectedStatuses) sum += by.get(st) || 0;
    }
    const sumOut = measure === "hours" ? round2(sum) : Math.round(sum);
    // Skip zero after Orsak/measure filter — PERSONER/tabell/PNG ska bara räkna dem med tid.
    if (!(Number(sumOut) > 0)) continue;
    rows.push({ name, sum: sumOut });
  }
  rows.sort((a, b) => (b.sum - a.sum) || a.name.localeCompare(b.name, "sv"));
  return rows;
}

function tableSumColumnLabel() {
  const m = getChartMeasureMode();
  if (m === "days") return "Summa (dagar)";
  if (m === "occasions") return "Summa (tillfällen)";
  return "Summa (h)";
}

function ensureNormalTableHeader() {
  if (!els.tableHeadRow) return;
  els.tableHeadRow.innerHTML = "";
  const th1 = document.createElement("th");
  th1.className = "text-left px-3 py-2";
  th1.textContent = "Namn";
  const th2 = document.createElement("th");
  th2.className = "text-right px-3 py-2";
  th2.textContent = tableSumColumnLabel();
  els.tableHeadRow.appendChild(th1);
  els.tableHeadRow.appendChild(th2);
}

function fmtHoursForUi(n) {
  if (!Number.isFinite(n)) return "0";
  return round2(n).toFixed(2);
}

function setTableHeaderTotalsNormal(totalSum) {
  if (!els.tableHeadRow) return;
  const th = els.tableHeadRow.children?.[1];
  if (!th) return;
  const m = getChartMeasureMode();
  th.textContent =
    m === "hours"
      ? `${tableSumColumnLabel()} · Totalt: ${fmtHoursForUi(totalSum)}`
      : `${tableSumColumnLabel()} · Totalt: ${Math.round(totalSum)}`;
}

function setTableHeaderTotalsForecast(totalAck, totalForecast) {
  if (!els.tableHeadRow) return;
  const thAck = els.tableHeadRow.children?.[1];
  const thFor = els.tableHeadRow.children?.[2];
  if (thAck) thAck.textContent = `Ack. (h) · Totalt: ${fmtHoursForUi(totalAck)}`;
  if (thFor) thFor.textContent = `Prognos (h) · Totalt: ${fmtHoursForUi(totalForecast)}`;
}

function renderTable(sortedPeople) {
  els.tableBody.innerHTML = "";
  for (const r of sortedPeople) {
    const tr = document.createElement("tr");
    tr.className = "border-b border-slate-800";
    const tdName = document.createElement("td");
    tdName.className = "px-3 py-2 whitespace-nowrap";
    const wrap = document.createElement("label");
    wrap.className = "inline-flex items-center gap-2 cursor-pointer select-none";
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.className = "accent-emerald-500";
    const st0 = window.__tidrapport_state;
    const enabled = !!st0?.chartNameFilterEnabled;
    const set0 = st0?.chartNameFilter instanceof Set ? st0.chartNameFilter : new Set();
    cb.checked = enabled ? set0.has(r.name) : true;
    cb.addEventListener("change", () => {
      const st = window.__tidrapport_state;
      if (!st) return;
      if (!(st.chartNameFilter instanceof Set)) st.chartNameFilter = new Set();
      st.chartNameFilterEnabled = true;
      if (cb.checked) st.chartNameFilter.add(r.name);
      else st.chartNameFilter.delete(r.name);
      safeRenderAll(st);
      scheduleDraftSave();
    });
    const nm = document.createElement("span");
    nm.textContent = r.name;
    wrap.appendChild(cb);
    wrap.appendChild(nm);
    tdName.appendChild(wrap);
    const tdSum = document.createElement("td");
    tdSum.className = "px-3 py-2 text-right tabular-nums";
    const tm = getChartMeasureMode();
    tdSum.textContent = tm === "hours" ? r.sum.toFixed(2) : String(r.sum);
    tr.appendChild(tdName);
    tr.appendChild(tdSum);
    els.tableBody.appendChild(tr);
  }
}

function filterTotalsByNames(totalsView, namesSet) {
  if (!(namesSet instanceof Set) || namesSet.size === 0) return totalsView;
  const out = new Map();
  for (const name of namesSet) {
    if (totalsView.has(name)) out.set(name, totalsView.get(name));
  }
  return out;
}

function sliceTotalsByEmployee(fullTotals, employeeName) {
  if (!employeeName) return fullTotals;
  return new Map([[employeeName, fullTotals.get(employeeName) || new Map()]]);
}

function renderMonthChart(monthTotals, statuses, selectedStatuses, year, measure) {
  const mode = "vertical";
  resetChartIfOrientationChanged(mode);
  const c = ensureChart(mode);
  applyOrientation(mode);
  c.options.plugins.legend.position = "top";
  c.options.plugins.legend.labels.font = { size: 11 };
  c.options.scales.x.ticks.maxRotation = 0;
  c.options.scales.x.ticks.minRotation = 0;
  c.options.scales.x.ticks.autoSkip = false;

  const labels = SWEDISH_MONTHS.map((_, i) => monthLabelShort(i + 1));
  const colorByStatus = buildStatusColorMap(statuses);
  const datasets = [];
  for (const st of statuses) {
    if (!selectedStatuses.has(st)) continue;
    datasets.push({
      label: st,
      data: labels.map((_, mi) => {
        const by = monthTotals.get(mi + 1);
        const v = by ? (by.get(st) || 0) : 0;
        return measure === "hours" ? round2(v) : Math.round(v);
      }),
      backgroundColor: colorByStatus.get(st) || "#94a3b8",
      borderWidth: 0,
    });
  }

  c.data.labels = labels;
  c.data.datasets = datasets;
  c.options.scales.x.stacked = true;
  c.options.scales.y.stacked = true;
  c.options.plugins.tidrapportValueLabels.enabled = true;
  c.options.plugins.tidrapportValueLabels.mode = "total";
  c.options.plugins.tidrapportValueLabels.integerLabels = measure !== "hours";
  const ttlSuffix = measure === "days" ? "dagar" : measure === "occasions" ? "tillfällen" : "timmar";
  c.options.plugins.title.text = `Helår ${year} — per månad (${ttlSuffix})`;
  renderColorLegend(datasets);
  c.update();
  window.__chart_kind = "normal";
}

function renderChart(totals, statuses, selectedStatuses, sortedPeople, chartOpts = {}) {
  const scale = typeof chartOpts.scale === "number" && chartOpts.scale > 0 ? chartOpts.scale : 1;
  const titleSuffix = chartOpts.titleSuffix || "";
  const previewNote = chartOpts.previewNote;
  const measure = chartOpts.measure || getChartMeasureMode();

  const state = window.__tidrapport_state;
  const mode = state?.orientation || "horizontal";
  resetChartIfOrientationChanged(mode);
  const c = ensureChart(mode);
  applyOrientation(mode);

  const merged = state?.mergedSourceSplit;
  const seriesMeta = state?.seriesMeta;
  const sourceOrder = state?.mergeSourceOrder || [];
  const useMergedGrouped = !!(merged && seriesMeta && sourceOrder.length);

  const limitedPeople = limitForVerticalIfNeeded(
    mode,
    sortedPeople,
    !!state?.employeeName,
    state?.verticalNames || "20"
  );
  const slideMeta = getSlidePeople(limitedPeople, state);
  if (state) state.chartSlideIndex = slideMeta.slideIndex;
  updateSlideControls(slideMeta);
  const pagePeople = slideMeta.people;
  const labels = pagePeople.map((p) => p.name);

  if (useMergedGrouped && mode === "horizontal") {
    const nk = sourceOrder.length;
    const perRow = 26 + Math.max(0, nk - 1) * 5;
    const container = els.chartCanvas?.parentElement;
    if (container) {
      const h = Math.max(400, Math.min(2000, 160 + labels.length * perRow));
      container.style.height = `${h}px`;
    }
  } else {
    setChartHeightByMode(mode, labels.length);
  }

  const stackScales = !useMergedGrouped;
  // Chart.js: stacked value-axis + stacked category-axis for proper stacks
  c.options.scales.x.stacked = stackScales;
  c.options.scales.y.stacked = stackScales;

  const datasets = [];
  let shortLabelsForPlugin = [];

  if (useMergedGrouped) {
    sourceOrder.forEach((source, srcIdx) => {
      const bg = palette(srcIdx);
      const row = labels.map((name) => {
        let sum = 0;
        const by = totals.get(name);
        if (!by) return 0;
        for (const [seriesKey, hours] of by.entries()) {
          const meta = seriesMeta.get(seriesKey);
          if (meta && meta.source === source && selectedStatuses.has(meta.status)) sum += hours;
        }
        return round2(sum * scale);
      });
      datasets.push({
        label: source,
        data: row,
        backgroundColor: bg,
        borderWidth: 1,
        borderColor: "rgba(15,23,42,0.5)",
      });
      shortLabelsForPlugin.push(shortMergeSourceLabel(source));
    });
  } else {
    const colorByStatus = buildStatusColorMap(statuses);
    for (const st of statuses) {
      if (!selectedStatuses.has(st)) continue;
      datasets.push({
        label: st,
        data: labels.map((name) => round2((totals.get(name)?.get(st) || 0) * scale)),
        backgroundColor: colorByStatus.get(st) || "#94a3b8",
        borderWidth: 0,
      });
    }
  }

  c.data.labels = labels;
  c.data.datasets = datasets;

  if (!c.options.plugins.tidrapportMergeBarLabels) {
    c.options.plugins.tidrapportMergeBarLabels = { enabled: false, shortLabels: [] };
  }
  c.options.plugins.tidrapportMergeBarLabels.enabled = useMergedGrouped;
  c.options.plugins.tidrapportMergeBarLabels.shortLabels = useMergedGrouped ? shortLabelsForPlugin : [];

  if (!c.options.plugins.tidrapportValueLabels) {
    c.options.plugins.tidrapportValueLabels = { enabled: true, mode: "total" };
  }
  c.options.plugins.tidrapportValueLabels.enabled = true;
  c.options.plugins.tidrapportValueLabels.mode = useMergedGrouped ? "each" : "total";
  c.options.plugins.tidrapportValueLabels.integerLabels = measure !== "hours";

  const valueAxis = desiredIndexAxis(mode) === "y" ? c.options.scales.x : c.options.scales.y;
  valueAxis.ticks.precision = measure === "hours" ? undefined : 0;
  valueAxis.beginAtZero = true;

  if (state) {
    let titleText = buildTitleText(state);
    if (titleSuffix) titleText = `${titleText} — ${titleSuffix}`;
    else if (measure === "days") titleText = `${titleText} · Kalenderdagar (vald månad)`;
    else if (measure === "occasions") titleText = `${titleText} · Antal tillfällen (rader)`;
    if (slideMeta.slideCount > 1) {
      titleText = `${titleText} · Sida ${slideMeta.slideIndex + 1}/${slideMeta.slideCount}`;
    }
    c.options.plugins.title.text = titleText;
    if (els.titlePreview) els.titlePreview.textContent = previewNote != null ? previewNote : titleText;
  }
  renderColorLegend(datasets);
  applyOrientation(mode, { verticalLimit: state?.verticalNames || "20" });
  if (useMergedGrouped) {
    if (!c.options.datasets) c.options.datasets = {};
    if (!c.options.datasets.bar) c.options.datasets.bar = {};
    c.options.datasets.bar.categoryPercentage = Math.max(0.48, 0.9 - sourceOrder.length * 0.055);
    c.options.datasets.bar.barPercentage = 0.85;
  }
  c.update("none");
  window.__chart_kind = "normal";
  window.__tidrapport_slide_meta = slideMeta;
}

function getForecastParams() {
  const y = parseInt(cleanStr(els.yearInput?.value), 10) || new Date().getFullYear();
  const mIdx = SWEDISH_MONTHS.indexOf(cleanStr(els.monthSelect?.value));
  const dim = mIdx >= 0 ? new Date(y, mIdx + 1, 0).getDate() : 30;
  let through = parseInt(cleanStr(els.forecastThroughDay?.value), 10);
  if (!Number.isFinite(through) || through < 1) {
    const now = new Date();
    const sameMonth = now.getFullYear() === y && now.getMonth() === mIdx;
    through = sameMonth ? now.getDate() : Math.min(15, dim);
  }
  through = Math.max(1, Math.min(through, dim));
  const factor = dim / through;
  const note = `Prognos: jämn fördelning — ${dim} dagar i månaden, data till dag ${through} (× ${dim}/${through} = ${round2(factor)}).`;
  return { factor, through, dim, note, y, mIdx };
}

function updateForecastMonthInfo() {
  if (!els.forecastMonthInfo) return;
  const y = parseInt(cleanStr(els.yearInput?.value), 10) || new Date().getFullYear();
  const mIdx = SWEDISH_MONTHS.indexOf(cleanStr(els.monthSelect?.value));
  if (mIdx < 0) {
    els.forecastMonthInfo.textContent = "Välj månad och år ovan.";
    return;
  }
  const dim = new Date(y, mIdx + 1, 0).getDate();
  els.forecastMonthInfo.textContent = `${SWEDISH_MONTHS[mIdx]} ${y}: ${dim} kalenderdagar.`;
  if (els.forecastThroughDay) els.forecastThroughDay.max = String(dim);
}

function renderForecastAll(state) {
  updateAnalysisPanels();
  const layout = state?.layout || cleanStr(els.layoutSelect?.value) || "side";
  applyLayoutMode(layout);

  if (!state?.totals || state.totals.size === 0) {
    ensureNormalTableHeader();
    els.tableBody.innerHTML = "";
    els.statusText.textContent = "Prognos: ingen data — klistra in och skapa diagram först.";
    resetChartFully();
    return;
  }

  const { factor, through, dim, note } = getForecastParams();
  const { totals, statuses, selectedStatuses } = state;
  const totalsDaysAll = state.totalsDays instanceof Map ? state.totalsDays : new Map();
  const totalsOccAll = state.totalsOcc instanceof Map ? state.totalsOcc : new Map();
  const totalsView = sliceTotalsByEmployee(totals, state.employeeName);
  const totalsDaysView = sliceTotalsByEmployee(totalsDaysAll, state.employeeName);
  const totalsOccView = sliceTotalsByEmployee(totalsOccAll, state.employeeName);
  const sortedPeople = computePeopleSorted(totalsView, selectedStatuses, state);
  const chartEnabled = !!state.chartNameFilterEnabled;
  const chartNameFilter = state.chartNameFilter instanceof Set ? state.chartNameFilter : new Set();
  const chartTotalsH = chartEnabled ? filterTotalsByNames(totalsView, chartNameFilter) : totalsView;
  const chartPeople = chartEnabled ? sortedPeople.filter((r) => chartNameFilter.has(r.name)) : sortedPeople;
  const totalAck = sortedPeople.reduce((acc, r) => acc + (r.sum || 0), 0);
  const totalForecast = totalAck * factor;

  if (!els.tableHeadRow) return;
  els.tableHeadRow.innerHTML = "";
  const th1 = document.createElement("th");
  th1.className = "text-left px-3 py-2";
  th1.textContent = "Namn";
  const th2 = document.createElement("th");
  th2.className = "text-right px-3 py-2";
  th2.textContent = "Ack. (h)";
  const th3 = document.createElement("th");
  th3.className = "text-right px-3 py-2";
  th3.textContent = "Prognos (h)";
  els.tableHeadRow.appendChild(th1);
  els.tableHeadRow.appendChild(th2);
  els.tableHeadRow.appendChild(th3);
  setTableHeaderTotalsForecast(totalAck, totalForecast);

  els.tableBody.innerHTML = "";
  for (const r of sortedPeople) {
    const tr = document.createElement("tr");
    tr.className = "border-b border-slate-800";
    const tdN = document.createElement("td");
    tdN.className = "px-3 py-2 whitespace-nowrap";
    const wrap = document.createElement("label");
    wrap.className = "inline-flex items-center gap-2 cursor-pointer select-none";
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.className = "accent-emerald-500";
    cb.checked = chartEnabled ? chartNameFilter.has(r.name) : true;
    cb.addEventListener("change", () => {
      if (!(state.chartNameFilter instanceof Set)) state.chartNameFilter = new Set();
      state.chartNameFilterEnabled = true;
      if (cb.checked) state.chartNameFilter.add(r.name);
      else state.chartNameFilter.delete(r.name);
      safeRenderAll(state);
      scheduleDraftSave();
    });
    const nm = document.createElement("span");
    nm.textContent = r.name;
    wrap.appendChild(cb);
    wrap.appendChild(nm);
    tdN.appendChild(wrap);
    const tdA = document.createElement("td");
    tdA.className = "px-3 py-2 text-right tabular-nums";
    tdA.textContent = r.sum.toFixed(2);
    const tdP = document.createElement("td");
    tdP.className = "px-3 py-2 text-right tabular-nums";
    tdP.textContent = round2(r.sum * factor).toFixed(2);
    tr.appendChild(tdN);
    tr.appendChild(tdA);
    tr.appendChild(tdP);
    els.tableBody.appendChild(tr);
  }

  const titleSuffix = `Prognos linjär till dag ${through}/${dim} (×${round2(factor)})`;
  renderChart(chartTotalsH, statuses, selectedStatuses, chartPeople, {
    scale: factor,
    titleSuffix,
    previewNote: note,
    measure: "hours",
  });

  const totalNames = totals.size;
  const stats = state.stats;
  const statsText = stats
    ? ` • Rader: ${stats.usedRows}/${stats.rawRows} (skip: tid=${stats.skippedNoTime}, namn=${stats.skippedNoName})`
    : "";
  const emp = state.employeeName ? ` • Anställd: ${state.employeeName}` : "";
  const chartNote = chartEnabled && chartPeople.length === 0 ? " • Diagram: 0 markerade namn" : "";
  els.statusText.textContent = `Prognos • Namn: ${totalNames} • Visar: ${selectedStatuses.size}${emp}${statsText}${chartNote}`;
}

function renderAll(state) {
  const mode = getAnalysisMode();
  if (mode === "forecast") {
    renderForecastAll(state);
    return;
  }

  const groupMode = getChartGroupMode();
  ensureNormalTableHeader();
  const { totals, statuses, selectedStatuses } = state;
  const totalsDaysAll = state.totalsDays instanceof Map ? state.totalsDays : new Map();
  const totalsOccAll = state.totalsOcc instanceof Map ? state.totalsOcc : new Map();
  const measure = getChartMeasureMode();

  if (groupMode === "month") {
    // Aggregation per month across all people (or a single person if employee filter is set).
    const year = parseInt(cleanStr(els.yearInput?.value), 10) || new Date().getFullYear();
    const monthTotals = new Map(); // month1to12 -> Map(status -> value)
    const isSickLikeStatus = (s) => {
      const low = cleanStr(s).toLowerCase();
      return low.includes("sjuk") || low.includes("sj/") || low.startsWith("sj");
    };
    const occSeen = new Set();

    for (const [name, by] of totals.entries()) {
      if (state.employeeName && name !== state.employeeName) continue;
      for (const [st] of by.entries()) {
        // Iterate rows is required for proper month overlap; we reuse raw rows via parsed data not kept.
        // Fallback: use the already aggregated maps for hours/days when possible is not safe for month splits.
      }
    }
    // Re-parse from current paste input to compute month splits deterministically.
    const text = rawPasteFromInput();
    const parsed = parseTable(text);
    const headers = parsed.headers;
    const rows = parsed.rows;
    const colName = pickCol(headers, ["Namn", "Name"]);
    const colFom = pickCol(headers, ["Kl Fom", "Kl. Fom", "Från", "From", "Fom", "F.o.m"]);
    const colTom = pickCol(headers, ["Kl Tom", "Kl. Tom", "Till", "To", "Tom"]);
    const colRast = pickCol(headers, ["Rast", "Kl rast", "Break"]);
    const colTimDag = pickCol(headers, ["Tim/dag", "Tim dag", "Timmar/dag", "Hours/day", "Hours per day"]);
    const colOmf = pickCol(headers, ["Omf", "Omfattning"]);
    const colOrsak = pickCol(headers, ORSAK_HEADER_ALIASES);
    const { colDatumFom, colDatumTom, colDatumOnly } = resolveDatumCols(headers);
    const colFirstSickDay = pickCol(headers, ["1:a Sjdag", "1:a sjukdag", "Första sjukdag", "Forsta sjukdag", "1a sjdag"]);
    const hourCols = { colFom, colTom, colRast, colTimDag, colOmf };

    if (!colDatumFom && !colDatumTom && !colDatumOnly) {
      els.statusText.textContent =
        "Helår-läget behöver en datumkolumn (t.ex. «Datum Fom»/«Datum Tom» eller «Datum»). Byt tillbaka till «Per person» eller klistra in exporten som innehåller datum.";
      return;
    }

    for (const row of rows) {
      const nm = cleanStr(colName ? row[colName] : "");
      if (!nm) continue;
      if (state.employeeName && nm !== state.employeeName) continue;
      const st = normalizeOrsak(colOrsak ? row[colOrsak] : "");
      if (!selectedStatuses.has(st)) continue;

      if (measure === "occasions") {
        const dFirst = colFirstSickDay ? parseIsoDate(row[colFirstSickDay]) : null;
        const dFallback = colDatumFom ? parseIsoDate(row[colDatumFom]) : null;
        const dOcc = isSickLikeStatus(st) ? (dFirst || dFallback) : dFallback;
        if (!dOcc || dOcc.getFullYear() !== year) continue;
        const m1 = dOcc.getMonth() + 1;
        const k = `${nm}\u0000${st}\u0000${dOcc.toISOString().slice(0, 10)}`;
        if (occSeen.has(k)) continue;
        occSeen.add(k);
        if (!monthTotals.has(m1)) monthTotals.set(m1, new Map());
        monthTotals.get(m1).set(st, (monthTotals.get(m1).get(st) || 0) + 1);
        continue;
      }

      for (let m1 = 1; m1 <= 12; m1 += 1) {
        const b = rowContributionBreakdown(row, hourCols, colDatumFom, colDatumTom, { year, month: m1 }, colDatumOnly);
        const v = measure === "days" ? b.days : b.hours;
        if (!(Number(v) > 0)) continue;
        if (!monthTotals.has(m1)) monthTotals.set(m1, new Map());
        monthTotals.get(m1).set(st, (monthTotals.get(m1).get(st) || 0) + v);
      }
    }

    // Table: show months as rows
    if (els.tableHeadRow) {
      els.tableHeadRow.innerHTML = "";
      const th1 = document.createElement("th");
      th1.className = "text-left px-3 py-2";
      th1.textContent = "Månad";
      const th2 = document.createElement("th");
      th2.className = "text-right px-3 py-2";
      th2.textContent = measure === "days" ? "Summa (dagar)" : measure === "occasions" ? "Summa (tillfällen)" : "Summa (h)";
      els.tableHeadRow.appendChild(th1);
      els.tableHeadRow.appendChild(th2);
    }
    if (els.tableBody) {
      els.tableBody.innerHTML = "";
      let totalSum = 0;
      for (let m1 = 1; m1 <= 12; m1 += 1) {
        const by = monthTotals.get(m1) || new Map();
        let sum = 0;
        for (const st of selectedStatuses) sum += by.get(st) || 0;
        totalSum += sum;
        const tr = document.createElement("tr");
        tr.className = "border-b border-slate-800";
        const tdM = document.createElement("td");
        tdM.className = "px-3 py-2 whitespace-nowrap";
        tdM.textContent = `${monthLabelShort(m1)} ${year}`;
        const tdS = document.createElement("td");
        tdS.className = "px-3 py-2 text-right tabular-nums";
        tdS.textContent = measure === "hours" ? round2(sum).toFixed(2) : String(Math.round(sum));
        tr.appendChild(tdM);
        tr.appendChild(tdS);
        els.tableBody.appendChild(tr);
      }
      setTableHeaderTotalsNormal(totalSum);
    }

    renderMonthChart(monthTotals, statuses, selectedStatuses, year, measure);
    updateSlideControls({ slideIndex: 0, slideCount: 1, perSlide: 0, totalNames: 0 });
    if (els.chartSummaryStats) {
      // Månadsläge: totalt + antal månader (ingen «högsta månad» — vilseledande)
      let totalH = 0;
      let monthsWithData = 0;
      for (let m1 = 1; m1 <= 12; m1 += 1) {
        const by = monthTotals.get(m1) || new Map();
        let sum = 0;
        for (const st of selectedStatuses) sum += by.get(st) || 0;
        totalH += sum;
        if (sum > 0) monthsWithData += 1;
      }
      els.chartSummaryStats.classList.remove("hidden");
      els.chartSummaryStats.className = "mt-3 grid grid-cols-2 md:grid-cols-3 gap-2";
      els.chartSummaryStats.innerHTML = "";
      const cards = [
        { label: "Totalt", value: measure === "hours" ? `${fmtHoursSv(totalH)} h` : String(Math.round(totalH)) },
        { label: "Månader med data", value: String(monthsWithData) },
        { label: "År", value: String(year) },
      ];
      for (const c of cards) {
        const el = document.createElement("div");
        el.className = "rounded-lg border border-slate-700 bg-slate-950/70 px-3 py-2";
        el.innerHTML =
          `<div class="text-[10px] uppercase tracking-wide text-slate-500">${c.label}</div>` +
          `<div class="text-sm font-semibold text-slate-100 tabular-nums truncate">${c.value}</div>`;
        els.chartSummaryStats.appendChild(el);
      }
    }
    els.statusText.textContent = `Helår ${year} • Statusar: ${statuses.length} • Visar: ${selectedStatuses.size}`;
    return;
  }

  const totalsView = sliceTotalsByEmployee(totals, state.employeeName);
  const totalsDaysView = sliceTotalsByEmployee(totalsDaysAll, state.employeeName);
  const totalsOccView = sliceTotalsByEmployee(totalsOccAll, state.employeeName);
  const sortedPeople = computePeopleSorted(totalsView, selectedStatuses, state);
  const chartEnabled = !!state.chartNameFilterEnabled;
  const chartNameFilter = state.chartNameFilter instanceof Set ? state.chartNameFilter : new Set();
  const chartTotalsH = chartEnabled ? filterTotalsByNames(totalsView, chartNameFilter) : totalsView;
  const chartTotalsD = chartEnabled ? filterTotalsByNames(totalsDaysView, chartNameFilter) : totalsDaysView;
  const chartTotalsO = chartEnabled ? filterTotalsByNames(totalsOccView, chartNameFilter) : totalsOccView;
  const chartData = measure === "hours" ? chartTotalsH : measure === "days" ? chartTotalsD : chartTotalsO;
  const chartPeople = chartEnabled ? sortedPeople.filter((r) => chartNameFilter.has(r.name)) : sortedPeople;
  const totalSum = sortedPeople.reduce((acc, r) => acc + (r.sum || 0), 0);
  renderTable(sortedPeople);
  setTableHeaderTotalsNormal(totalSum);
  renderSummaryStats(sortedPeople, state);
  renderChart(chartData, statuses, selectedStatuses, chartPeople, { measure });

  const totalNames = totals.size;
  const totalStatusKinds =
    state.mergedSourceSplit && state.baseStatuses?.length ? state.baseStatuses.length : statuses.length;
  const stats = state.stats;
  const statsText = stats
    ? ` • Rader: ${stats.usedRows}/${stats.rawRows} (skip: tid=${stats.skippedNoTime}, namn=${stats.skippedNoName})`
    : "";
  const emp = state.employeeName ? ` • Anställd: ${state.employeeName}` : "";
  const slideMeta = window.__tidrapport_slide_meta;
  const slideText =
    slideMeta && slideMeta.slideCount > 1
      ? ` • Sida ${slideMeta.slideIndex + 1}/${slideMeta.slideCount} (${slideMeta.perSlide} namn/sida)`
      : "";
  const nSrc = state.mergeSourceOrder?.length || 0;
  const mergeHint = state.mergedSourceSplit
    ? ` · Samlat: ${nSrc} staplar sida-vid-sida per person · ${totalStatusKinds} orsak-typer i filter · kort månad på stapeln.`
    : "";
  const chartNote = chartEnabled && chartPeople.length === 0 ? " • Diagram: 0 markerade namn" : "";
  els.statusText.textContent = `Namn: ${totalNames} • Statusar: ${totalStatusKinds} • Visar: ${selectedStatuses.size}${emp}${slideText}${statsText}${mergeHint}${chartNote}`;
}

function regenerateFromText(text, selectedOverride) {
  try {
    console.log("[tidrapport] regenerateFromText() start", {
      textLen: String(text ?? "").length,
      analysisMode: getAnalysisMode(),
      textPreview: String(text ?? "")
        .replace(/\s+/g, " ")
        .slice(0, 140),
    });
  } catch {
    // ignore console issues
  }
  const agg = aggregate(text);
  if (agg.errors.length) {
    const errMsg = agg.errors.join(" ");
    try {
      console.error("[tidrapport] aggregate() errors", errMsg);
      const parsed = parseTable(text);
      console.log("[tidrapport] parseTable(headers)", parsed?.headers?.slice?.(0, 40));
      if (parsed?.rows?.[0]) console.log("[tidrapport] parseTable(firstRow)", parsed.rows[0]);
    } catch {
      // ignore console issues
    }
    els.statusText.textContent = errMsg;
    window.__tidrapport_state = {
      totals: new Map(),
      totalsDays: new Map(),
      totalsOcc: new Map(),
      statuses: [],
      selectedStatuses: new Set(),
      employeeName: null,
      stats: null,
      seriesMeta: null,
      mergedSourceSplit: false,
      baseStatuses: null,
      mergeSourceOrder: null,
    };
    safeRenderAll(window.__tidrapport_state);
    // safeRenderAll() renderar och kan annars överstyra feltexten.
    els.statusText.textContent = errMsg;
    return;
  }

  const {
    totals,
    totalsDays,
    totalsOcc,
    statuses,
    stats,
    seriesMeta,
    mergedSourceSplit,
    baseStatuses,
    mergeSourceOrder,
    debug,
    fromMonthTemplate,
  } = agg;

  if (fromMonthTemplate) {
    // Liggande + slides är läsbart när många namn; summering visar totalt/topp/månad.
    if (els.orientationSelect) els.orientationSelect.value = "horizontal";
    if (els.verticalNamesSelect) els.verticalNamesSelect.value = "all";
    if (els.namesPerSlideSelect && (!els.namesPerSlideSelect.value || els.namesPerSlideSelect.value === "0")) {
      els.namesPerSlideSelect.value = "18";
    }
    // Fyll rubrik med period om användaren inte skrivit egen.
    if (els.titleInput && !cleanStr(els.titleInput.value)) {
      const yHint = cleanStr(els.yearInput?.value) || String(new Date().getFullYear());
      // hoursByMonth beräknas strax under — sätt efter
      window.__tidrapport_pending_period_title = true;
    }
  }

  if (stats && stats.usedRows === 0) {
    const samples = debug?.debugSamples || [];
    const s0 = samples[0];
    const ex =
      s0
        ? ` Exempel rad ${s0.row}: Namn="${s0.name}" • Omf="${s0.omfRaw}"→${s0.omfParsed} • Tim/dag="${s0.timDagRaw}"→${s0.timDagParsed} • Kl Fom="${s0.fomRaw}"→${s0.fomParsed} • Kl Tom="${s0.tomRaw}"→${s0.tomParsed}`
        : "";
    const filt = getUiMonthYearFilter();
    let dateHint = "";
    try {
      const parsed = parseTable(text);
      const dates = (parsed?.rows || [])
        .map((r) => cleanStr(r["Datum Fom"] || r.Datum || ""))
        .filter((d) => /^\d{4}-\d{2}-\d{2}$/.test(d))
        .sort();
      if (dates.length) {
        dateHint = ` Datum i klistringen: ${dates[0]} … ${dates[dates.length - 1]}.`;
      }
      if (filt && dates.length) {
        dateHint += ` Du har valt filter ${SWEDISH_MONTHS[filt.month - 1]} ${filt.year} — prova «Alla månader» eller rätt månad/år.`;
      }
    } catch {
      // ignore
    }
    const msg =
      `Hittade tabellen, men kunde inte räkna ut timmar. Rader: ${stats.rawRows} • Använda: ${stats.usedRows} • Skip: tid=${stats.skippedNoTime}, namn=${stats.skippedNoName}.${dateHint}${ex} ` +
      `Kontrollera månad/år-filter, eller att «Omf»/«Tim/dag» innehåller tal (t.ex. 1.000) eller att «Kl Fom»/«Kl Tom» har klockslag. Klicka sedan «Skapa / uppdatera diagram».`;

    // Devtools log: gör det lätt att se i konsolen exakt vad som inte parsades.
    const debugMeta = debug?.debugMeta || null;
    try {
      console.warn("[tidrapport] usedRows=0", {
        rawRows: stats.rawRows,
        skippedNoTime: stats.skippedNoTime,
        skippedNoName: stats.skippedNoName,
        debugMeta,
        ex,
        sample0: s0 || null,
      });
    } catch {
      // ignore console issues
    }
    // Extra: logga rubriker + första rad så vi kan se exakt vilka kolumner texten gav oss.
    try {
      const parsed = parseTable(text);
      console.log("[tidrapport] parseTable(headers)", parsed?.headers?.slice?.(0, 40));
      if (parsed?.rows?.[0]) console.log("[tidrapport] parseTable(firstRow)", parsed.rows[0]);
    } catch {
      // ignore parse issues
    }

    const orientation = cleanStr(els.orientationSelect?.value) || "horizontal";
    const verticalNames = cleanStr(els.verticalNamesSelect?.value) || "20";
    const layout = cleanStr(els.layoutSelect?.value) || "side";

    window.__tidrapport_state = {
      totals: new Map(),
      totalsDays: new Map(),
      totalsOcc: new Map(),
      statuses: [],
      selectedStatuses: new Set(),
      employeeName: null,
      stats,
      seriesMeta,
      orientation,
      verticalNames,
      layout,
      mergedSourceSplit: !!mergedSourceSplit,
      baseStatuses,
      mergeSourceOrder,
    };
    buildStatusFilters([], new Set());
    safeRenderAll(window.__tidrapport_state);
    els.statusText.textContent = msg;
    // Lägg även en tydlig felrad i tabellen (så den inte kan döljas/överskrivas av render-flödet).
    if (els.tableBody) {
      els.tableBody.innerHTML = "";
      const tr = document.createElement("tr");
      tr.className = "border-b border-slate-800";
      const td = document.createElement("td");
      td.colSpan = 2;
      td.className = "px-3 py-3 text-sm text-slate-300";
      td.textContent = msg;
      tr.appendChild(td);
      els.tableBody.appendChild(tr);
    }
    return;
  }

  const filterStatuses =
    mergedSourceSplit && baseStatuses?.length ? baseStatuses : statuses;
  const selectedStatuses = new Set();
  const preferred = Array.isArray(selectedOverride) ? selectedOverride : filterStatuses;
  for (const st of preferred) if (filterStatuses.includes(st)) selectedStatuses.add(st);

  const employeeName = getSelectedEmployeeName(totals);

  const orientation = cleanStr(els.orientationSelect?.value) || "horizontal";
  const verticalNames = cleanStr(els.verticalNamesSelect?.value) || "20";
  const layout = cleanStr(els.layoutSelect?.value) || "side";
  const hoursByMonth = computeHoursByMonthFromPaste(text);
  if (window.__tidrapport_pending_period_title && els.titleInput && !cleanStr(els.titleInput.value)) {
    const span = monthSpanLabelFromHoursByMonth(hoursByMonth, cleanStr(els.yearInput?.value));
    if (span) els.titleInput.value = span;
  }
  window.__tidrapport_pending_period_title = false;
  window.__tidrapport_state = {
    totals,
    totalsDays: totalsDays instanceof Map ? totalsDays : new Map(),
    totalsOcc: totalsOcc instanceof Map ? totalsOcc : new Map(),
    statuses,
    selectedStatuses,
    employeeName,
    stats,
    orientation,
    verticalNames,
    layout,
    seriesMeta,
    mergedSourceSplit: !!mergedSourceSplit,
    baseStatuses,
    mergeSourceOrder,
    hoursByMonth,
    chartSlideIndex: 0,
    fromMonthTemplate: !!fromMonthTemplate,
  };
  // update datalist with names
  if (els.employeeList) {
    els.employeeList.innerHTML = "";
    [...totals.keys()].sort((a, b) => a.localeCompare(b, "sv")).forEach((n) => {
      const opt = document.createElement("option");
      opt.value = n;
      els.employeeList.appendChild(opt);
    });
  }
  buildStatusFilters(filterStatuses, selectedStatuses);

  // Många personer → dela diagram automatiskt (annars blir staplarna oläsliga / "inget diagram").
  const peopleCount = totals instanceof Map ? totals.size : 0;
  if (peopleCount > 14 && els.namesPerSlideSelect) {
    const cur = cleanStr(els.namesPerSlideSelect.value);
    if (!cur || cur === "0") {
      els.namesPerSlideSelect.value = "12";
    }
  }
  if (peopleCount > 8 && els.orientationSelect) {
    els.orientationSelect.value = "horizontal";
  }
  if (window.__tidrapport_state) {
    window.__tidrapport_state.orientation = cleanStr(els.orientationSelect?.value) || "horizontal";
  }

  safeRenderAll(window.__tidrapport_state);
  if (fromMonthTemplate && els.statusText) {
    const cur = els.statusText.textContent || "";
    els.statusText.textContent = cur.startsWith("Månadsmall")
      ? cur
      : `Månadsmall · ${cur} · Tips: «Helår: per månad» för Jan–Dec-staplar.`;
  }
  if (peopleCount > 14 && els.statusText) {
    const per = getNamesPerSlide() || 12;
    const pages = Math.ceil(peopleCount / per);
    const tip =
      pages > 1
        ? ` Diagram: ${peopleCount} personer uppdelat på ${pages} sidor (◀ ▶). Spara med «Spara PNG» eller «Spara alla sidor» — «Exportera Excel» är bara tabellen.`
        : ` Diagram klart. Spara med «Spara PNG». «Exportera Excel» är bara tabellen.`;
    els.statusText.textContent = `${els.statusText.textContent || ""}${tip}`;
  }
}

els.btnGenerate.addEventListener("click", () => {
  const text = els.pasteInput.value || "";
  regenerateFromText(text, null);
  saveDraftNow();
});

els.pasteInput?.addEventListener("input", () => {
  scheduleDraftSave();
});
els.pasteInput?.addEventListener("paste", () => {
  setTimeout(() => scheduleDraftSave(), 0);
});

function regenerateCurrentTextPreservingSelection() {
  const st = window.__tidrapport_state;
  const text = els.pasteInput?.value || "";
  if (!String(text).trim()) {
    if (st) safeRenderAll(st);
    return;
  }
  const selected = st?.selectedStatuses instanceof Set ? [...st.selectedStatuses] : null;
  const chartNameFilterEnabled = !!st?.chartNameFilterEnabled;
  const chartNameFilter = st?.chartNameFilter instanceof Set ? new Set(st.chartNameFilter) : new Set();

  regenerateFromText(text, selected);

  if (window.__tidrapport_state && chartNameFilterEnabled) {
    window.__tidrapport_state.chartNameFilterEnabled = true;
    window.__tidrapport_state.chartNameFilter = chartNameFilter;
    safeRenderAll(window.__tidrapport_state);
  }
  scheduleDraftSave();
}

function clearPasteAndChart() {
  els.pasteInput.value = "";
  regenerateFromText("", null);
  // Behåll merge-kö + inställningar; spara om (eller rensa utkast om allt är tomt)
  saveDraftNow();
  if (els.statusText) {
    const kept = mergeQueue.length
      ? ` Kön (${mergeQueue.length} delar) finns kvar.`
      : " Lokalt utkast uppdaterat.";
    els.statusText.textContent = `Rutan tömd.${kept}`;
  }
}

els.btnClear.addEventListener("click", clearPasteAndChart);
els.btnClearNearGenerate?.addEventListener("click", clearPasteAndChart);

els.btnAll.addEventListener("click", () => {
  const st = window.__tidrapport_state;
  const fs = filterStatusesForUi(st);
  st.selectedStatuses = new Set(fs);
  buildStatusFilters(fs, st.selectedStatuses);
  resetNameChecksToPeopleWithHours(st);
  safeRenderAll(st);
  scheduleDraftSave();
});

els.btnNone.addEventListener("click", () => {
  const st = window.__tidrapport_state;
  st.selectedStatuses = new Set();
  buildStatusFilters(filterStatusesForUi(st), st.selectedStatuses);
  resetNameChecksToPeopleWithHours(st);
  safeRenderAll(st);
  scheduleDraftSave();
});

els.btnClearEmployee?.addEventListener("click", () => {
  if (els.employeeInput) els.employeeInput.value = "";
  if (window.__tidrapport_state) {
    window.__tidrapport_state.employeeName = null;
    safeRenderAll(window.__tidrapport_state);
  }
  scheduleDraftSave();
});

els.employeeInput?.addEventListener("input", () => {
  if (!window.__tidrapport_state) return;
  const nm = getSelectedEmployeeName(window.__tidrapport_state.totals);
  window.__tidrapport_state.employeeName = nm;
  safeRenderAll(window.__tidrapport_state);
  scheduleDraftSave();
});

els.omfModeSelect?.addEventListener("change", () => {
  if (window.__tidrapport_state) regenerateCurrentTextPreservingSelection();
});

els.chartMeasureSelect?.addEventListener("change", () => {
  if (window.__tidrapport_state) safeRenderAll(window.__tidrapport_state);
  scheduleDraftSave();
});

els.chartGroupSelect?.addEventListener("change", () => {
  if (window.__tidrapport_state) safeRenderAll(window.__tidrapport_state);
  scheduleDraftSave();
});

// Tabs
els.tabTidrapport?.addEventListener("click", () => setActiveTab("tidrapport"));
els.tabOvertime?.addEventListener("click", () => {
  setActiveTab("overtime");
  refreshOtVaultUi();
  renderOvertimeTable();
  renderOvertimeChart();
});
els.tabSickManual?.addEventListener("click", () => {
  setActiveTab("sickManual");
  refreshSickManual();
});

// Overtime: actions
els.overtimeChartMode?.addEventListener("change", () => {
  overtimeChartMode = cleanStr(els.overtimeChartMode.value) || "timeline";
  saveOvertimeSettings();
  renderOvertimeChart();
});
els.btnOtVaultMerge?.addEventListener("click", applyOtVaultPaste);
els.btnOtVaultRefresh?.addEventListener("click", () => {
  refreshOtVaultUi();
  setOtVaultStatus("Uppdaterade diagram och tabell.");
});
els.btnOtVaultExportExcel?.addEventListener("click", exportOtVaultExcel);
els.btnOtVaultClearYear?.addEventListener("click", clearOtVaultYear);
els.btnOtVaultDownload?.addEventListener("click", () => {
  const c = ensureOtVaultChart();
  if (!c) return;
  renderOtVaultChart();
  const url = c.toBase64Image("image/png", 1);
  const a = document.createElement("a");
  a.href = url;
  a.download = `overtid_personer_${getOtVaultYear()}.png`;
  a.click();
});
els.otVaultYear?.addEventListener("change", refreshOtVaultUi);
els.otVaultMonth?.addEventListener("change", refreshOtVaultUi);
els.otVaultChartScope?.addEventListener("change", renderOtVaultChart);

els.btnOvertimeAdd?.addEventListener("click", addOvertimeRowFromInputs);
els.btnOvertimeGenerate?.addEventListener("click", () => {
  renderOvertimeTable();
  renderOvertimeChart();
  setOvertimeStatus("Uppdaterade diagrammet.");
});
els.btnOvertimeClear?.addEventListener("click", () => {
  overtimeRows = [];
  saveOvertimeToStorage(overtimeRows);
  renderOvertimeTable();
  renderOvertimeChart();
  setOvertimeStatus("Rensat.");
});
els.btnOvertimeRemoveSelected?.addEventListener("click", () => {
  if (!els.overtimeTableBody) return;
  const keys = [...els.overtimeTableBody.querySelectorAll("input[type='checkbox']")]
    .filter((cb) => cb.checked)
    .map((cb) => cb.dataset.key)
    .filter(Boolean);
  if (!keys.length) {
    setOvertimeStatus("Inget markerat.");
    return;
  }
  overtimeRows = overtimeRows.filter((r) => !keys.includes(r.key));
  saveOvertimeToStorage(overtimeRows);
  renderOvertimeTable();
  renderOvertimeChart();
  setOvertimeStatus(`Tog bort ${keys.length} rad(er).`);
});
els.btnOvertimePasteApply?.addEventListener("click", applyOvertimePaste);
els.btnOvertimePasteClear?.addEventListener("click", () => {
  if (els.overtimePaste) els.overtimePaste.value = "";
  setOvertimeStatus("Tömt klistringsrutan.");
});
els.btnOvertimeDownload?.addEventListener("click", () => {
  const c = ensureOvertimeChart();
  if (!c) return;
  const url = c.toBase64Image("image/png", 1);
  const a = document.createElement("a");
  a.href = url;
  a.download = `overtid_${new Date().toISOString().slice(0, 10)}.png`;
  a.click();
});
els.btnOvertimeExportExcel?.addEventListener("click", () => {
  exportOvertimeExcelAndChart();
});

// Sick hours (manual): actions
els.btnSickManualAdd?.addEventListener("click", addSickManualRowFromInputs);
els.btnSickManualGenerate?.addEventListener("click", () => {
  refreshSickManual();
  setSickManualStatus("Uppdaterade diagrammet.");
});
els.btnSickManualClear?.addEventListener("click", () => {
  sickManualRows = [];
  saveSickManualToStorage(sickManualRows);
  refreshSickManual();
  setSickManualStatus("Rensat.");
});
els.btnSickManualRemoveSelected?.addEventListener("click", () => {
  if (!els.sickManualTableBody) return;
  const ids = [...els.sickManualTableBody.querySelectorAll("input[type='checkbox']")]
    .filter((cb) => cb.checked)
    .map((cb) => cb.dataset.id)
    .filter(Boolean);
  if (!ids.length) {
    setSickManualStatus("Inget markerat.");
    return;
  }
  sickManualRows = sickManualRows.filter((r) => !ids.includes(r.id));
  saveSickManualToStorage(sickManualRows);
  refreshSickManual();
  setSickManualStatus(`Tog bort ${ids.length} rad(er).`);
});
els.btnSickManualPasteApply?.addEventListener("click", applySickManualPaste);
els.btnSickManualPasteClear?.addEventListener("click", () => {
  if (els.sickManualPaste) els.sickManualPaste.value = "";
  setSickManualStatus("Tömt klistringsrutan.");
});
els.sickManualOrientation?.addEventListener("change", renderSickManualChart);
els.sickManualNameLimit?.addEventListener("change", renderSickManualChart);
for (const el of [els.sickEmploymentPct, els.sickRatePct, els.sickWeekHours, els.sickWorkdaysPerWeek]) {
  el?.addEventListener("input", updateSickManualFormulaHint);
}
els.btnSickManualDownload?.addEventListener("click", () => {
  const c = ensureSickManualChart();
  if (!c) return;
  const url = c.toBase64Image("image/png", 1);
  const a = document.createElement("a");
  a.href = url;
  a.download = `sjuktimmar_${new Date().toISOString().slice(0, 10)}.png`;
  a.click();
});
els.btnSickManualExportExcel?.addEventListener("click", () => {
  exportSickManualExcelAndChart();
});

for (const el of [els.fullTimeWeekHoursInput, els.workdaysPerWeekInput, els.omfFullDayHoursInput]) {
  el?.addEventListener("input", () => {
    updateNominalDayHoursHint();
    if (window.__tidrapport_state) regenerateCurrentTextPreservingSelection();
  });
}

for (const el of [els.monthSelect, els.yearInput]) {
  el?.addEventListener("input", () => {
    updateForecastMonthInfo();
    if (!window.__tidrapport_state) return;
    regenerateCurrentTextPreservingSelection();
  });
}

els.titleInput?.addEventListener("input", () => {
  if (window.__tidrapport_state) safeRenderAll(window.__tidrapport_state);
  scheduleDraftSave();
});

els.analysisModeSelect?.addEventListener("change", () => {
  updateAnalysisPanels();
  const m = getAnalysisMode();
  resetChartFully();
  window.__chart_kind = "normal";
  if (!window.__tidrapport_state) return;
  if (m === "forecast") {
    safeRenderAll(window.__tidrapport_state);
    scheduleDraftSave();
    return;
  }
  buildStatusFilters(
    filterStatusesForUi(window.__tidrapport_state),
    window.__tidrapport_state.selectedStatuses
  );
  safeRenderAll(window.__tidrapport_state);
  scheduleDraftSave();
});

els.forecastThroughDay?.addEventListener("input", () => {
  if (getAnalysisMode() === "forecast" && window.__tidrapport_state) safeRenderAll(window.__tidrapport_state);
  scheduleDraftSave();
});

els.orientationSelect?.addEventListener("change", () => {
  if (!window.__tidrapport_state) return;
  window.__tidrapport_state.orientation = cleanStr(els.orientationSelect.value) || "horizontal";
  safeRenderAll(window.__tidrapport_state);
  scheduleDraftSave();
});

els.verticalNamesSelect?.addEventListener("change", () => {
  if (!window.__tidrapport_state) return;
  window.__tidrapport_state.verticalNames = cleanStr(els.verticalNamesSelect.value) || "20";
  safeRenderAll(window.__tidrapport_state);
  scheduleDraftSave();
});

function applyLayoutMode(mode) {
  if (!els.layoutGrid) return;
  const isStack = mode === "stack";
  els.layoutGrid.classList.toggle("lg:grid-cols-2", !isStack);
  els.layoutGrid.classList.toggle("lg:grid-cols-1", isStack);
}

els.layoutSelect?.addEventListener("change", () => {
  if (!window.__tidrapport_state) return;
  window.__tidrapport_state.layout = cleanStr(els.layoutSelect.value) || "side";
  applyLayoutMode(window.__tidrapport_state.layout);
  safeRenderAll(window.__tidrapport_state);
  scheduleDraftSave();
});

els.btnAddToMerge?.addEventListener("click", () => {
  const text = rawPasteFromInput();
  if (!text) {
    const m = "Rutan ovanför är tom — klistra in tabellen där först, sedan klicka igen.";
    els.statusText.textContent = m;
    setMergeFeedback(m, "err");
    return;
  }
  const parsed = parseTable(text);
  const ve = validateHeadersForAggregate(parsed.headers);
  if (ve.length) {
    const m = ve.join(" ");
    els.statusText.textContent = m;
    setMergeFeedback(m, "err");
    return;
  }
  if (!parsed.rows.length) {
    const m = "Inga datarader (bara rubrik?). Kontrollera att du kopierat hela tabellen med rubrikrad.";
    els.statusText.textContent = m;
    setMergeFeedback(m, "err");
    return;
  }
  const month = cleanStr(els.monthSelect?.value);
  const year = cleanStr(els.yearInput?.value);
  const label = [month, year].filter(Boolean).join(" ").trim() || `Del ${mergeQueue.length + 1}`;
  mergeQueue.push({ label, text });
  renderMergeQueueList();
  flashMergeQueueList();
  const ok = `Tillagt «${label}» — ${mergeQueue.length} del${mergeQueue.length === 1 ? "" : "ar"} i kön.`;
  els.statusText.textContent = ok;
  setMergeFeedback(ok, "ok");
  saveDraftNow();
});

els.btnMergePickFiles?.addEventListener("click", () => {
  els.mergeFileInput?.click();
});

els.mergeFileInput?.addEventListener("change", async (e) => {
  const files = e.target?.files ? [...e.target.files] : [];
  e.target.value = "";
  if (!files.length) return;
  let added = 0;
  for (const f of files) {
    try {
      const text = await f.text();
      const label = f.name.replace(/\.[^/.]+$/, "") || f.name || "Fil";
      const parsed = parseTable(text);
      const ve = validateHeadersForAggregate(parsed.headers);
      if (ve.length) {
        const m = `${f.name}: ${ve.join(" ")}`;
        els.statusText.textContent = m;
        setMergeFeedback(m, "err");
        continue;
      }
      if (!parsed.rows.length) {
        const m = `${f.name}: inga datarader.`;
        els.statusText.textContent = m;
        setMergeFeedback(m, "err");
        continue;
      }
      mergeQueue.push({ label, text });
      added += 1;
    } catch {
      const m = `Kunde inte läsa ${f.name}.`;
      els.statusText.textContent = m;
      setMergeFeedback(m, "err");
    }
  }
  renderMergeQueueList();
  if (added > 0) {
    flashMergeQueueList();
    const ok = `Tillagde ${added} fil(er). Kö: ${mergeQueue.length} delar.`;
    els.statusText.textContent = ok;
    setMergeFeedback(ok, "ok");
    saveDraftNow();
  }
});

els.btnClearMergeQueue?.addEventListener("click", () => {
  mergeQueue.length = 0;
  renderMergeQueueList();
  const m = "Kön är tömd.";
  els.statusText.textContent = m;
  setMergeFeedback(m, "ok");
  saveDraftNow();
});

els.btnApplyMerge?.addEventListener("click", () => {
  if (mergeQueue.length < 2) {
    const m =
      "Lägg till minst två delar i listan nedan (samma knapp flera gånger med ny data, eller lägg till filer).";
    els.statusText.textContent = m;
    setMergeFeedback(m, "err");
    return;
  }
  const { headers, rows, errors } = mergeParsedTablesFromQueue(mergeQueue);
  if (errors.length) {
    const m = errors.join(" ");
    els.statusText.textContent = m;
    setMergeFeedback(m, "err");
    return;
  }
  const agg = aggregateParsed(headers, rows);
  if (agg.errors.length) {
    const m = agg.errors.join(" ");
    els.statusText.textContent = m;
    setMergeFeedback(m, "err");
    return;
  }
  const tsv = tableToTsv(headers, rows);
  els.pasteInput.value = tsv;
  const labels = mergeQueue.map((q) => q.label).join(", ");
  if (els.titleInput) els.titleInput.value = `Samlat: ${labels}`;
  if (els.analysisModeSelect) {
    els.analysisModeSelect.value = "normal";
    updateAnalysisPanels();
  }
  resetChartFully();
  window.__chart_kind = "normal";
  regenerateFromText(tsv, null);
  const ok = `Klart: samlat diagram — ${mergeQueue.length} delar, ${rows.length} rader, ${agg.totals.size} personer. (Kolla diagrammet nedan.)`;
  els.statusText.textContent = ok;
  setMergeFeedback(ok, "ok");
  saveDraftNow();
});

els.btnDownload.addEventListener("click", async () => {
  const st = window.__tidrapport_state;
  if (!st && !chart) {
    alert("Skapa diagram först (klistra in data → Skapa / uppdatera diagram).");
    return;
  }
  const c = ensureChart();
  if (!c) {
    alert("Diagrammet kunde inte skapas. Ladda om sidan och försök igen.");
    return;
  }
  const slideMeta = window.__tidrapport_slide_meta;
  const url = await exportChartPngDataUrl(c, st, slideMeta);
  downloadDataUrl(url, safePngFilename(st, slideMeta));
});

els.btnExportExcel?.addEventListener("click", () => {
  exportExcelAndChart();
});

els.chartBgSelect?.addEventListener("change", () => {
  applyChartBackgroundUi();
  scheduleDraftSave();
});
els.overtimeChartBgSelect?.addEventListener("change", () => {
  if (els.chartBgSelect) els.chartBgSelect.value = els.overtimeChartBgSelect.value;
  applyChartBackgroundUi();
  scheduleDraftSave();
});
els.otVaultChartBgSelect?.addEventListener("change", () => {
  if (els.chartBgSelect) els.chartBgSelect.value = els.otVaultChartBgSelect.value;
  applyChartBackgroundUi();
  scheduleDraftSave();
});
els.sickManualChartBgSelect?.addEventListener("change", () => {
  if (els.chartBgSelect) els.chartBgSelect.value = els.sickManualChartBgSelect.value;
  applyChartBackgroundUi();
  scheduleDraftSave();
});

try {
  const savedBg = localStorage.getItem(CHART_BG_KEY);
  if (savedBg && CHART_THEMES[savedBg]) {
    for (const sel of [
      els.chartBgSelect,
      els.otVaultChartBgSelect,
      els.overtimeChartBgSelect,
      els.sickManualChartBgSelect,
    ]) {
      if (sel) sel.value = savedBg;
    }
  }
  applyChartBackgroundUi();
} catch (_) {}

function goChartSlide(delta) {
  const st = window.__tidrapport_state;
  if (!st) return;
  const meta = window.__tidrapport_slide_meta;
  if (!meta || meta.slideCount <= 1) return;
  const next = Math.max(0, Math.min(meta.slideCount - 1, (meta.slideIndex || 0) + delta));
  if (next === meta.slideIndex) return;
  st.chartSlideIndex = next;
  safeRenderAll(st);
}

els.btnSlidePrev?.addEventListener("click", () => goChartSlide(-1));
els.btnSlideNext?.addEventListener("click", () => goChartSlide(1));

els.namesPerSlideSelect?.addEventListener("change", () => {
  const st = window.__tidrapport_state;
  if (!st) return;
  st.chartSlideIndex = 0;
  safeRenderAll(st);
  scheduleDraftSave();
});

els.btnDownloadAllSlides?.addEventListener("click", async () => {
  const st = window.__tidrapport_state;
  const meta = window.__tidrapport_slide_meta;
  if (!st || !meta || meta.slideCount <= 1) return;
  const start = meta.slideIndex || 0;
  for (let i = 0; i < meta.slideCount; i += 1) {
    st.chartSlideIndex = i;
    safeRenderAll(st);
    await new Promise((r) => setTimeout(r, 120));
    const c = ensureChart();
    const slideMeta = window.__tidrapport_slide_meta;
    const url = await exportChartPngDataUrl(c, st, slideMeta);
    downloadDataUrl(url, safePngFilename(st, slideMeta));
    await new Promise((r) => setTimeout(r, 180));
  }
  st.chartSlideIndex = start;
  safeRenderAll(st);
  if (els.statusText) {
    els.statusText.textContent = `Laddade ner ${meta.slideCount} PNG-sidor (med summering).`;
  }
});

// Boot: rensa gamla nycklar, ladda utkast (localStorage), visa diagram igen
(() => {
  try {
    localStorage.removeItem("mx_tidrapport_v1");
    localStorage.removeItem("mx_tidrapport_v2");
  } catch (e) {
    console.warn("tidrapport localStorage cleanup", e);
  }
  // Overtime (manual): load saved rows
  overtimeRows = loadOvertimeFromStorage();
  const s = loadOvertimeSettings();
  overtimeChartMode = s.chartMode || "timeline";
  if (els.overtimeChartMode) els.overtimeChartMode.value = overtimeChartMode;
  if (els.overtimeYear && !els.overtimeYear.value) els.overtimeYear.value = String(new Date().getFullYear());
  // Sick hours (manual): load saved rows/defaults
  sickManualRows = loadSickManualFromStorage();
  if (els.sickWeekHours && !els.sickWeekHours.value) els.sickWeekHours.value = "36.33";
  if (els.sickWorkdaysPerWeek && !els.sickWorkdaysPerWeek.value) els.sickWorkdaysPerWeek.value = "5";
  if (els.sickEmploymentPct && !els.sickEmploymentPct.value) els.sickEmploymentPct.value = "100";
  if (els.sickRatePct && !els.sickRatePct.value) els.sickRatePct.value = "100";
  updateSickManualFormulaHint();
  // Default tab = tidrapport
  setActiveTab("tidrapport");
  if (els.analysisModeSelect?.value === "compare") els.analysisModeSelect.value = "normal";
  renderMergeQueueList();
  updateForecastMonthInfo();
  updateAnalysisPanels();
  if (els.yearInput && !els.yearInput.value) els.yearInput.value = String(new Date().getFullYear());
  if (els.fullTimeWeekHoursInput && !els.fullTimeWeekHoursInput.value) els.fullTimeWeekHoursInput.value = "36.33";
  if (els.workdaysPerWeekInput && !els.workdaysPerWeekInput.value) els.workdaysPerWeekInput.value = "5";
  updateNominalDayHoursHint();
  window.__tidrapport_state = {
    totals: new Map(),
    totalsDays: new Map(),
    totalsOcc: new Map(),
    statuses: [],
    selectedStatuses: new Set(),
    employeeName: null,
    stats: null,
    orientation: "horizontal",
    verticalNames: "20",
    layout: "side",
    seriesMeta: null,
    mergedSourceSplit: false,
    baseStatuses: null,
    mergeSourceOrder: null,
  };
  ensureChart();

  const draft = loadDraftSnapshot();
  const restored = draft ? applyDraftSnapshot(draft) : false;
  __draftReady = true;
  if (!restored) {
    els.statusText.textContent =
      "Klistra in data och klicka på «Skapa / uppdatera diagram». Utkast sparas lokalt i webbläsaren.";
  }

  window.addEventListener("beforeunload", () => {
    saveDraftNow();
  });
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "hidden") saveDraftNow();
  });
})();

