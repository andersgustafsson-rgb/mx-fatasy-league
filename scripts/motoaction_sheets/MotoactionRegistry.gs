/**
 * Motoaction checklist — Google Sheets only (lösenord + lägg-till-formulär).
 * 1) Klistra in denna fil som Code.gs (ersätt gammal kod).
 * 2) Tillägg → Apps Script → + → HTML → filnamn exakt: AddEntry
 *    Klistra in innehållet från AddEntry.html.
 * 3) Spara, kör setupSheetsDropdowns en gång, ladda om arket.
 */

function onOpen() {
  // Always clear unlock + mask any plain passwords left in the search grid.
  lockPasswordsSilent_();
  try {
    revealOrMaskSearchPasswords_(false);
    updatePasswordStatusCell_();
  } catch (e) {}
  var ui = SpreadsheetApp.getUi();

  var passwordMenu = ui
    .createMenu('Lösenord')
    .addItem('Sök lösenord (pop-up)', 'searchPasswordPopup')
    .addItem('Visa lösenord för markerad rad', 'peekSelectedRowPassword')
    .addSeparator()
    .addItem('Lås upp tabeller 60 sek', 'unlockFor60Seconds')
    .addItem('Lås nu', 'lockNow');

  var goMenu = ui
    .createMenu('Gå till')
    .addItem('Leverantörer', 'goToLeverantorer')
    .addItem('Frakt & Logistik', 'goToFrakt')
    .addItem('E-post & System', 'goToEpost')
    .addItem('Personal & Säkerhet', 'goToPersonal')
    .addItem('Installation', 'goToInstallation')
    .addItem('Översikt & Sök', 'goToOversikt');

  var underhallMenu = ui
    .createMenu('Underhåll')
    .addItem('Reparera formler på markerad rad', 'repairSelectedLeverantorRow')
    .addItem('Uppdatera sök + fraktkalkyl', 'fixSearchAndFreightNow')
    .addItem('Aktivera skript-sök', 'activateScriptSearch')
    .addItem('Förnya översiktens utseende', 'polishOverviewLook')
    .addItem('Aktivera klick på lösenordsruta', 'enableClickUnlock')
    .addSeparator()
    .addItem('Lås arket för team', 'lockWorkbookForTeam')
    .addItem('Ta bort formelskydd', 'unlockWorkbookProtections');

  ui.createMenu('Motoaction')
    .addItem('+ Ny post', 'openAddEntryDialog')
    .addItem('Radera markerad rad', 'deleteSelectedEntry')
    .addSeparator()
    .addSubMenu(goMenu)
    .addSubMenu(passwordMenu)
    .addSubMenu(underhallMenu)
    .addToUi();
}

/**
 * Simple trigger: when B9 on Översikt changes, refresh dashboard search results.
 * (Formula-based _Sökindex search is unreliable after Excel→Sheets import.)
 */
function onEdit(e) {
  try {
    if (!e || !e.range) return;
    var sh = e.range.getSheet();
    if (sh.getName() !== 'Översikt & Sök') return;

    // Checkbox G7 → unlock / lock (more reliable than selection triggers)
    if (e.range.getA1Notation() === 'G7' || (e.range.getRow() === 7 && e.range.getColumn() === 7)) {
      if (e.range.getValue() === true) {
        e.range.setValue(false);
        handlePasswordStatusClick_();
      }
      return;
    }

    if (e.range.getA1Notation() !== 'B9' && e.range.getRow() !== 9) return;
    if (e.range.getColumn() !== 2 && e.range.getA1Notation() !== 'B9') {
      if (!(e.range.getRow() <= 9 && e.range.getLastRow() >= 9 && e.range.getColumn() <= 2 && e.range.getLastColumn() >= 2)) {
        return;
      }
    }
    runDashboardSearch();
  } catch (err) {
    console.error(err);
  }
}

/** Menu: clear broken formula search UI and run script search once. */
function activateScriptSearch() {
  var ss = SpreadsheetApp.getActive();
  var ov = ss.getSheetByName('Översikt & Sök');
  if (!ov) {
    SpreadsheetApp.getUi().alert('Saknar Översikt & Sök');
    return;
  }
  // Replace fragile INDEX/MATCH result block with values written by script
  ov.getRange('A11:F17').clearContent();
  ov.getRange('C9').setValue('Skriv i B9 — sök körs automatiskt (skript).');
  runDashboardSearch();
  SpreadsheetApp.getUi().alert(
    'Skript-sök är aktiv.\n\nSkriv t.ex. kalleanka i B9 och tryck Enter — träffarna fylls i rad 11–17.'
  );
}

/**
 * Scan register sheets and write top hits to Översikt A11:F17.
 * Fast path: one batch read per sheet + vault map (no per-cell API calls).
 */
function runDashboardSearch() {
  var ss = SpreadsheetApp.getActive();
  var ov = ss.getSheetByName('Översikt & Sök');
  if (!ov) return;
  var q = String(ov.getRange('B9').getValue() || '')
    .trim()
    .toLowerCase();

  if (!q) {
    ov.getRange('C9').setValue('Skriv valfritt sökord i B9 (vänster)');
    ov.getRange('A11:F17').clearContent();
    ov.getRange('A11').setValue('<- Skriv valfritt sökord i blå rutan B9');
    return;
  }

  // Immediate feedback (otherwise UI looks frozen for several seconds)
  ov.getRange('C9').setValue('Söker…');
  ov.getRange('A11:F17').clearContent();
  ov.getRange('A11').setValue('Laddar träffar…');
  SpreadsheetApp.flush();

  var vaultMap = buildVaultPasswordMap_(ss);
  var out = [];
  out = out.concat(scanLeverantorerHits_(ss, q, vaultMap));
  out = out.concat(scanSimpleSheetHits_(ss, 'Frakt & Logistik', 'Frakt', 5, 25, q, vaultMap));
  out = out.concat(scanSimpleSheetHits_(ss, 'E-post & System', 'IT/Mail', 5, 25, q, vaultMap));
  out = out.concat(scanPersonalHits_(ss, q, vaultMap));

  var total = out.length;
  var show = out.slice(0, 7);
  ov.getRange('C9').setValue(
    'Visar ' + show.length + ' av ' + total + " träffar för '" + q + "'"
  );

  ov.getRange('A11:F17').clearContent();
  if (!show.length) {
    ov.getRange('A11').setValue('Inga träffar');
    return;
  }

  var unlocked = isVaultUnlocked_();
  var rows = show.map(function (h) {
    var pwCell = '************';
    if (unlocked) {
      pwCell = h.password ? String(h.password) : '— (ej i valv)';
    }
    return [h.name, h.category, h.login, pwCell, h.transport, h.note];
  });
  // A1-notation (unambiguous) — avoids empty results after unlock refresh
  ov.getRange('A11:F' + (10 + rows.length)).setValues(rows);
}

var VAULT_UNLOCK_CACHE_KEY_ = 'vault_unlocked_until_ms';

function isVaultUnlocked_() {
  // 1) Script cache set by unlockFor60Seconds (most reliable for frisök)
  try {
    var cached = CacheService.getScriptCache().get(VAULT_UNLOCK_CACHE_KEY_);
    if (cached && Number(cached) > Date.now()) return true;
  } catch (e) {}

  var vault = SpreadsheetApp.getActive().getSheetByName('_Lösenordsvalv');
  if (!vault) return false;
  var v = vault.getRange('B5').getValue();
  if (v === '' || v === null || v === undefined || v === 0) return false;
  if (Object.prototype.toString.call(v) === '[object Date]') {
    return v.getTime() > Date.now();
  }
  if (typeof v === 'number' && v > 1) {
    // Sheets serial date
    var asDate = new Date(Math.round((v - 25569) * 86400 * 1000));
    return asDate.getTime() > Date.now();
  }
  var parsed = Date.parse(String(v));
  return !isNaN(parsed) && parsed > Date.now();
}

/**
 * Only flip password column in existing search hits (do not clear the table).
 * forceUnlocked: true/false overrides B5/cache for immediate UI update.
 */
function refreshDashboardSearchIfNeeded_(forceUnlocked) {
  try {
    revealOrMaskSearchPasswords_(forceUnlocked);
  } catch (e) {
    console.error(e);
  }
}

function revealOrMaskSearchPasswords_(forceUnlocked) {
  var ss = SpreadsheetApp.getActive();
  var ov = ss.getSheetByName('Översikt & Sök');
  if (!ov) return [];
  var names = ov.getRange('A11:A17').getDisplayValues();
  var unlocked =
    forceUnlocked === true
      ? true
      : forceUnlocked === false
        ? false
        : isVaultUnlocked_();
  var vaultMap = unlocked ? buildVaultPasswordMap_(ss) : {};
  var pwCol = [];
  var revealed = [];
  var anyHit = false;
  for (var i = 0; i < names.length; i++) {
    var name = String(names[i][0] || '').trim();
    if (
      !name ||
      name.indexOf('Skriv') === 0 ||
      name.indexOf('<-') === 0 ||
      name.indexOf('Laddar') === 0 ||
      name.indexOf('Inga träff') === 0
    ) {
      pwCol.push(['']);
      continue;
    }
    anyHit = true;
    if (!unlocked) {
      pwCol.push(['************']);
    } else {
      var pw = vaultMap[name.toLowerCase()];
      if (pw === undefined || pw === null || pw === '') {
        pwCol.push(['(saknas i valv)']);
        revealed.push(name + ':\n(saknas i valv)');
      } else {
        pwCol.push([String(pw)]);
        revealed.push(name + ':\n' + String(pw));
      }
    }
  }
  if (anyHit) {
    ov.getRange('D11:D17').setValues(pwCol);
  }
  return revealed;
}

/** One read of vault → { lowercaseActor: password } */
function buildVaultPasswordMap_(ss) {
  var vault = ss.getSheetByName('_Lösenordsvalv');
  var map = {};
  if (!vault) return map;
  var last = Math.max(vault.getLastRow(), 8);
  if (last < 8) return map;
  var data = vault.getRange(8, 3, last - 7, 2).getValues(); // C:D, numRows=last-7
  // getRange(row, column, numRows, numColumns): from r8 c3, (last-7) rows, 2 cols
  for (var i = 0; i < data.length; i++) {
    var actor = String(data[i][0] || '').trim().toLowerCase();
    if (!actor) continue;
    map[actor] = String(data[i][1] || '');
  }
  return map;
}

function scanLeverantorerHits_(ss, q, vaultMap) {
  var sh = ss.getSheetByName('Leverantörer');
  if (!sh) return [];
  // A–N for rows 5–39 in one shot
  var data = sh.getRange(5, 1, 35, 14).getDisplayValues();
  var hits = [];
  for (var i = 0; i < data.length; i++) {
    var row = data[i];
    var name = String(row[0] || '').trim();
    if (!name) continue;
    var cat = String(row[1] || '');
    var portal = String(row[2] || '');
    var login = String(row[3] || '');
    var transport = String(row[8] || '');
    var stop = String(row[9] || '');
    var note = String(row[13] || '');
    var blob = [name, cat, portal, login, transport, stop, note].join(' ').toLowerCase();
    if (blob.indexOf(q) === -1) continue;
    hits.push({
      name: name,
      category: 'Leverantör | ' + cat,
      login: login,
      password: vaultMap[name.toLowerCase()] || '',
      transport: transport + (stop ? ' | Stopp: ' + stop : ''),
      note: note,
    });
  }
  return hits;
}

function scanSimpleSheetHits_(ss, sheetName, label, fromRow, toRow, q, vaultMap) {
  var sh = ss.getSheetByName(sheetName);
  if (!sh) return [];
  var numRows = toRow - fromRow + 1;
  var lastCol = Math.min(Math.max(sh.getLastColumn(), 6), 8);
  var data = sh.getRange(fromRow, 1, numRows, lastCol).getDisplayValues();
  var hits = [];
  for (var i = 0; i < data.length; i++) {
    var vals = data[i];
    var name = String(vals[0] || '').trim();
    if (!name) continue;
    var blob = vals.join(' ').toLowerCase();
    if (blob.indexOf(q) === -1) continue;
    hits.push({
      name: name,
      category: label + ' | ' + String(vals[1] || ''),
      login: String(vals[3] || ''),
      password: vaultMap[name.toLowerCase()] || '',
      transport: String(vals[5] || vals[2] || ''),
      note: String(vals[lastCol - 1] || ''),
    });
  }
  return hits;
}

function scanPersonalHits_(ss, q, vaultMap) {
  var sh = ss.getSheetByName('Personal & Säkerhet');
  if (!sh) return [];
  // Only real personalkonton (approx rows 6–10). Rows 12+ are e-post-knutpunkter
  // (COUNTIF) without own passwords — those wrongly showed **** on unlock.
  var data = sh.getRange(6, 1, 5, 6).getDisplayValues();
  var hits = [];
  for (var i = 0; i < data.length; i++) {
    var name = String(data[i][0] || '').trim();
    if (!name) continue;
    if (name.indexOf('@') !== -1) continue; // skip email hub rows if any
    var role = String(data[i][4] || '');
    var note = String(data[i][5] || '');
    var blob = [name, role, note].join(' ').toLowerCase();
    if (blob.indexOf(q) === -1) continue;
    hits.push({
      name: name,
      category: 'Personal | ' + role,
      login: name,
      password: vaultMap[name.toLowerCase()] || '',
      transport: '',
      note: note,
    });
  }
  return hits;
}

/**
 * Visual refresh of Översikt & Sök — brand header, cleaner KPI/search chrome.
 * Keeps formulas in place (row 4 alert, KPI counts, search status if still formula).
 */
function polishOverviewLook() {
  var ss = SpreadsheetApp.getActive();
  var ov = ss.getSheetByName('Översikt & Sök');
  if (!ov) {
    SpreadsheetApp.getUi().alert('Saknar Översikt & Sök');
    return;
  }

  var NAVY = '#0b1220';
  var NAVY2 = '#152238';
  var ACCENT = '#e85d04';
  var SLATE = '#e8eef6';
  var MUTED = '#94a3b8';
  var WHITE = '#ffffff';
  var CARD = '#f1f5f9';
  var LINE = '#cbd5e1';

  // --- Header band (rows 1–3) ---
  try {
    ov.getRange('A1:F3').breakApart();
  } catch (e) {}
  ov.getRange('A1:F1').merge();
  ov.getRange('A2:F2').merge();
  ov.getRange('A3:F3').merge();

  ov.getRange('A1')
    .setValue('MOTOACTION')
    .setFontFamily('Arial')
    .setFontSize(28)
    .setFontWeight('bold')
    .setFontColor(WHITE)
    .setBackground(NAVY)
    .setHorizontalAlignment('left')
    .setVerticalAlignment('bottom');
  ov.setRowHeight(1, 44);

  ov.getRange('A2')
    .setValue('Leverantörer · konton · frakt · orderstopp')
    .setFontFamily('Arial')
    .setFontSize(12)
    .setFontWeight('normal')
    .setFontColor(MUTED)
    .setBackground(NAVY)
    .setHorizontalAlignment('left')
    .setVerticalAlignment('top');
  ov.setRowHeight(2, 22);

  ov.getRange('A3')
    .setValue('Meny: Motoaction  →  Gå till / Lösenord / Ny post     ·     Flikar längst ner i arket')
    .setFontFamily('Arial')
    .setFontSize(10)
    .setFontColor('#ffedd5')
    .setBackground(ACCENT)
    .setHorizontalAlignment('left')
    .setVerticalAlignment('middle');
  ov.setRowHeight(3, 26);

  // Accent underline under brand
  ov.getRange('A1:F2').setBorder(false, false, true, false, false, false, ACCENT, SpreadsheetApp.BorderStyle.SOLID_MEDIUM);

  // --- Alert strip (keep formula in A4) ---
  ov.getRange('A4:F4').setBackground('#fff7ed').setFontColor('#9a3412').setFontWeight('bold');
  ov.setRowHeight(4, 36);

  // --- KPI labels ---
  var kpiLabels = [
    [1, 'LEVERANTÖRER'],
    [2, 'ÖPPNA STOPP'],
    [3, 'FRAKT / MAIL / IT'],
    [4, 'SÖKBARA POSTER'],
    [5, 'LÖSENORD'],
  ];
  kpiLabels.forEach(function (pair) {
    var cell = ov.getRange(6, pair[0]);
    cell.setValue(pair[1]);
    cell.setFontSize(9).setFontWeight('bold').setFontColor('#475569').setBackground(CARD);
    cell.setHorizontalAlignment('center');
  });
  ov.getRange('A6:F6').setBorder(true, true, false, true, true, false, LINE, SpreadsheetApp.BorderStyle.SOLID);

  // KPI values row
  ov.getRange('A7:D7')
    .setFontSize(22)
    .setFontWeight('bold')
    .setFontColor(NAVY2)
    .setBackground(WHITE)
    .setHorizontalAlignment('center')
    .setVerticalAlignment('middle');
  ov.setRowHeight(7, 40);

  // Password status — Sheets-accurate copy (keep formula if present)
  var e7 = ov.getRange('E7');
  ov.getRange('E6:F6').merge();
  try {
    ov.getRange('E7:F7').merge();
  } catch (e2) {}
  updatePasswordStatusCell_();

  // --- Search chrome ---
  ov.getRange('A9')
    .setValue('SÖK')
    .setFontWeight('bold')
    .setFontColor(WHITE)
    .setBackground(NAVY2)
    .setHorizontalAlignment('center')
    .setVerticalAlignment('middle');
  ov.getRange('B9')
    .setBackground('#fffbeb')
    .setFontSize(12)
    .setFontWeight('bold')
    .setBorder(true, true, true, true, false, false, ACCENT, SpreadsheetApp.BorderStyle.SOLID_MEDIUM);
  ov.getRange('C9')
    .setBackground('#eff6ff')
    .setFontColor('#1e3a8a')
    .setWrap(true);
  ov.getRange('D9:F9')
    .setBackground(SLATE)
    .setFontColor('#64748b')
    .setFontSize(9);
  // Soft tip without shouting
  if (!ov.getRange('D9').getFormula()) {
    ov.getRange('D9').setValue('Tips: dbc · knobby · postnord · sales · shipmondo');
  }
  ov.setRowHeight(9, 32);

  // Result headers
  ov.getRange('A10:F10')
    .setBackground(NAVY)
    .setFontColor(WHITE)
    .setFontWeight('bold')
    .setFontSize(10)
    .setHorizontalAlignment('center');
  ov.setRowHeight(10, 28);

  // Column widths — readable dashboard
  ov.setColumnWidth(1, 200);
  ov.setColumnWidth(2, 170);
  ov.setColumnWidth(3, 220);
  ov.setColumnWidth(4, 140);
  ov.setColumnWidth(5, 200);
  ov.setColumnWidth(6, 260);

  // Freight section header if present
  try {
    var fraktHdr = ov.getRange('A19');
    var v = String(fraktHdr.getDisplayValue() || '');
    if (v.indexOf('FRAKT') !== -1 || v.indexOf('Frakt') !== -1) {
      ov.getRange('A19:C19')
        .setBackground(NAVY2)
        .setFontColor(WHITE)
        .setFontWeight('bold');
    }
    var stopHdr = ov.getRange('D19');
    var v2 = String(stopHdr.getDisplayValue() || '');
    if (v2.indexOf('ORDER') !== -1 || v2.indexOf('Order') !== -1 || v2.indexOf('KRONO') !== -1) {
      ov.getRange('D19:F19')
        .setBackground(NAVY2)
        .setFontColor(WHITE)
        .setFontWeight('bold');
    }
  } catch (e3) {}

  try {
    setupUnlockCheckbox_();
  } catch (eBox) {
    console.error(eBox);
  }

  SpreadsheetApp.flush();
  SpreadsheetApp.getUi().alert(
    'Översikten är uppdaterad.\n\n' +
      'Byt flik: Motoaction → Gå till.\n' +
      'Lås upp: bocka i rutan till höger om LÖSENORD,\n' +
      'eller kör Underhåll → Aktivera klick på lösenordsruta (en gång).'
  );
}

/** @deprecated alias — kept so old menu text still works if cached */
function fixOverviewNavLinks() {
  polishOverviewLook();
}

function goToSheetByName_(name) {
  var ss = SpreadsheetApp.getActive();
  var sh = ss.getSheetByName(name);
  if (!sh) {
    SpreadsheetApp.getUi().alert('Saknar fliken: ' + name);
    return;
  }
  ss.setActiveSheet(sh);
}

/** Pink status cell E7 — clickable unlock/lock via onSelectionChange. */
function updatePasswordStatusCell_() {
  var ov = SpreadsheetApp.getActive().getSheetByName('Översikt & Sök');
  if (!ov) return;
  var cell = ov.getRange('E7');
  // Clear old Excel formula so clickable text works
  if (cell.getFormula()) cell.setFormula('');
  try {
    ov.getRange('E7:F7').merge();
  } catch (e) {}
  if (isVaultUnlocked_()) {
    cell.setValue('UPPLÅST — bocka i rutan till höger för att låsa');
    ov.getRange('E7:F7')
      .setFontSize(10)
      .setFontWeight('bold')
      .setFontColor('#166534')
      .setBackground('#dcfce7')
      .setWrap(true)
      .setVerticalAlignment('middle')
      .setHorizontalAlignment('center');
  } else {
    cell.setValue('LÅST — bocka i rutan till höger →');
    ov.getRange('E7:F7')
      .setFontSize(10)
      .setFontWeight('bold')
      .setFontColor('#9f1239')
      .setBackground('#fff1f2')
      .setWrap(true)
      .setVerticalAlignment('middle')
      .setHorizontalAlignment('center');
  }
  try {
    setupUnlockCheckbox_();
  } catch (e) {}
}

/**
 * Selection triggers can't be installed (no .onSelectionChange on TriggerBuilder).
 * Use a checkbox in G7 + onEdit instead.
 */
function enableClickUnlock() {
  setupUnlockCheckbox_();
  installUnlockEditTrigger_();
  updatePasswordStatusCell_();
  SpreadsheetApp.getUi().alert(
    'Klart.\n\n' +
      'Bocka i rutan till höger om LÖSENORD (kolumn G, rad 7).\n' +
      'PIN-rutan ska öppnas.\n\n' +
      'Godkänn behörighet om Google frågar.'
  );
}

function setupUnlockCheckbox_() {
  var ov = SpreadsheetApp.getActive().getSheetByName('Översikt & Sök');
  if (!ov) return;
  ov.setColumnWidth(7, 36);
  ov.getRange('G6')
    .setValue('☐')
    .setFontSize(11)
    .setFontWeight('bold')
    .setHorizontalAlignment('center')
    .setBackground('#f1f5f9')
    .setFontColor('#475569');
  var box = ov.getRange('G7');
  box.insertCheckboxes();
  box.setValue(false);
  box.setBackground('#fff1f2');
  box.setHorizontalAlignment('center');
}

function installUnlockEditTrigger_() {
  var ss = SpreadsheetApp.getActive();
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (t.getHandlerFunction() === 'onUnlockCheckboxEdit_') {
      ScriptApp.deleteTrigger(t);
    }
  });
  ScriptApp.newTrigger('onUnlockCheckboxEdit_').forSpreadsheet(ss).onEdit().create();
}

/** Installable onEdit — can show PIN UI reliably. */
function onUnlockCheckboxEdit_(e) {
  try {
    if (!e || !e.range) return;
    if (e.range.getSheet().getName() !== 'Översikt & Sök') return;
    if (e.range.getA1Notation() !== 'G7') return;
    if (e.range.getValue() !== true) return;
    e.range.setValue(false);
    handlePasswordStatusClick_();
  } catch (err) {
    console.error(err);
  }
}

function handlePasswordStatusClick_() {
  if (isVaultUnlocked_()) {
    var ui = SpreadsheetApp.getUi();
    var ans = ui.alert('Lås lösenord?', 'Vill du låsa lösenorden igen nu?', ui.ButtonSet.YES_NO);
    if (ans === ui.Button.YES) lockNow();
    return;
  }
  unlockFor60Seconds();
}

function goToLeverantorer() {
  goToSheetByName_('Leverantörer');
}
function goToFrakt() {
  goToSheetByName_('Frakt & Logistik');
}
function goToEpost() {
  goToSheetByName_('E-post & System');
}
function goToPersonal() {
  goToSheetByName_('Personal & Säkerhet');
}
function goToInstallation() {
  goToSheetByName_('Installation Lås (1 min)');
}
function goToOversikt() {
  goToSheetByName_('Översikt & Sök');
}


function openAddEntryDialog() {
  var tpl = HtmlService.createTemplateFromFile('AddEntry');
  tpl.tabs = getFormTabsConfig_();
  tpl.defaultTab = 'leverantor';
  var html = tpl.evaluate().setWidth(920).setHeight(720);
  SpreadsheetApp.getUi().showModalDialog(html, ' ');
}

var PROTECT_PREFIX_ = 'Motoaction-skydd:';

/**
 * Lock formula / structure cells so colleagues get a warning before editing.
 * Input cells stay free: B9 (sök), B20/B21 (frakt), A11:F17/C9 (skript-sök),
 * and normal data columns on register sheets (form writes there).
 *
 * Note: Google Sheets cannot hard-block editors without also blocking Apps Script
 * saves for those users — so we use warning-only + hidden helper sheets.
 */
function lockWorkbookForTeam() {
  var ui = SpreadsheetApp.getUi();
  var ss = SpreadsheetApp.getActive();
  unlockWorkbookProtections_(ss, true);

  // Hide helper sheets (no warning-protect — form/script must write here silently)
  ['_Sökindex', '_Lösenordsvalv', '_Listor'].forEach(function (name) {
    var sh = ss.getSheetByName(name);
    if (!sh) return;
    try {
      sh.hideSheet();
    } catch (e) {}
  });

  var ov = ss.getSheetByName('Översikt & Sök');
  if (ov) {
    // Protect almost everything; punch holes for inputs + script output
    protectRangesWarning_(ov, [
      'A1:F8', // headers / KPI
      'A9',
      'D9:F9',
      'A10:F10',
      'A18:F19',
      'A20',
      'C20:F28', // orderstopp block + labels (not B20/B21)
      'A22:A27',
      'C21',
      'B22:B27', // freight lookup formulas
      'A28:F40',
    ], 'Översikt formler/layout');
  }

  var lev = ss.getSheetByName('Leverantörer');
  if (lev) {
    protectRangesWarning_(lev, ['A1:N4', 'E5:E39', 'K5:K39', 'M5:M39'], 'Leverantörer formler');
  }

  var frakt = ss.getSheetByName('Frakt & Logistik');
  if (frakt) {
    protectRangesWarning_(frakt, ['A1:H4', 'E5:E30'], 'Frakt formler');
  }

  var mail = ss.getSheetByName('E-post & System');
  if (mail) {
    protectRangesWarning_(mail, ['A1:F4', 'E5:E30'], 'E-post formler');
  }

  var per = ss.getSheetByName('Personal & Säkerhet');
  if (per) {
    protectRangesWarning_(per, ['A1:F5', 'B6:D30'], 'Personal formler');
  }

  var ins = ss.getSheetByName('Installation Lås (1 min)');
  if (ins) {
    protectSheetWarning_(ins, 'Installation (ändra ej)');
  }

  ui.alert(
    'Ark skyddat för team.\n\n' +
      '• Formler/layout: varning om någon försöker ändra\n' +
      '• Fritt: sök (B9), frakt (B20/B21), data via Motoaction-menyn\n' +
      '• Hjälpark dolda (_Sökindex, _Listor, _Lösenordsvalv)\n\n' +
      'Obs: Google kan inte hårdlåsa formler för redigerare utan att även blockera skriptet.\n' +
      'Varning + dolda ark är bästa praktiska skyddet vid Drive-delning.\n\n' +
      'Dela som Redigerare. Säg åt teamet: använd menyn, pilla inte i formler.'
  );
}

function unlockWorkbookProtections() {
  var ss = SpreadsheetApp.getActive();
  var n = unlockWorkbookProtections_(ss, false);
  SpreadsheetApp.getUi().alert('Tog bort ' + n + ' Motoaction-skydd.');
}

function unlockWorkbookProtections_(ss, silent) {
  var count = 0;
  ss.getProtections(SpreadsheetApp.ProtectionType.SHEET).forEach(function (p) {
    if (String(p.getDescription() || '').indexOf(PROTECT_PREFIX_) === 0) {
      p.remove();
      count++;
    }
  });
  ss.getProtections(SpreadsheetApp.ProtectionType.RANGE).forEach(function (p) {
    if (String(p.getDescription() || '').indexOf(PROTECT_PREFIX_) === 0) {
      p.remove();
      count++;
    }
  });
  return count;
}

function protectRangesWarning_(sheet, a1List, label) {
  a1List.forEach(function (a1) {
    try {
      var p = sheet.getRange(a1).protect().setDescription(PROTECT_PREFIX_ + ' ' + label + ' ' + a1);
      p.setWarningOnly(true);
    } catch (e) {
      console.error('protect ' + a1, e);
    }
  });
}

function protectSheetWarning_(sheet, label) {
  try {
    var p = sheet.protect().setDescription(PROTECT_PREFIX_ + ' ' + label);
    p.setWarningOnly(true);
  } catch (e) {
    console.error('protect sheet', e);
  }
}

function getFormTabsConfig_() {
  return [
    {
      id: 'leverantor',
      label: 'Leverantör',
      fields: [
        { id: 'name', label: 'Leverantörsnamn', type: 'text', ph: 't.ex. Duells', opts: null },
        { id: 'category', label: 'Kategori / Typ', type: 'select', ph: null,
          opts: ['MC & Tillbehör', 'Verktyg & Skydd', 'El & Belysning', 'Dropship & Övrigt'] },
        { id: 'portal', label: 'Portal / Visningsnamn', type: 'text', ph: 't.ex. Webbshop (Öppna)', opts: null },
        { id: 'url', label: 'Länk / URL (valfritt)', type: 'text', ph: 'https://...', opts: null, full: false },
        { id: 'login', label: 'Inloggning / E-post / Kundnr', type: 'text', ph: 'sales@motoaction.se', opts: null },
        { id: 'password', label: 'Lösenord / Kod', type: 'password', ph: '', opts: null },
        { id: 'freightFree', label: 'Fraktfri gräns', type: 'text', ph: 't.ex. 2000', opts: null },
        { id: 'freightCost', label: 'Ord. fraktkostnad', type: 'text', ph: 't.ex. 120', opts: null },
        { id: 'valuta', label: 'Valuta', type: 'select', ph: null, opts: ['SEK', 'EUR', '-'] },
        { id: 'transport', label: 'Transportör', type: 'select', ph: null,
          opts: ['PostNord', 'DHL', 'UPS', 'Schenker', 'DSV', 'PostNord / UPS', '-'] },
        { id: 'stopType', label: 'Typ av orderstopp', type: 'select', ph: null,
          opts: ['Fast tid (HH:MM)', 'ASAP (Morgon)', '-'] },
        { id: 'stopTime', label: 'Klockslag stopp', type: 'time', ph: null, opts: null, value: '15:00' },
        { id: 'note', label: 'Notering / Reklamation / Villkor', type: 'textarea', ph: '', opts: null, full: true },
      ],
    },
    {
      id: 'frakt',
      label: 'Frakt/Logistik',
      fields: [
        { id: 'name', label: 'Tjänst / Aktör', type: 'text', ph: 't.ex. Shipmondo', opts: null },
        { id: 'category', label: 'Kategori', type: 'text', ph: 'Fraktportal', opts: null },
        { id: 'portal', label: 'Portal / Länk', type: 'text', ph: 'shipmondo.com', opts: null },
        { id: 'login', label: 'Användarnamn / Kundnr', type: 'text', ph: '', opts: null },
        { id: 'password', label: 'Lösenord / Kod', type: 'password', ph: '', opts: null },
        { id: 'phone', label: 'Telefon / Direktkontakt', type: 'text', ph: '-', opts: null },
        { id: 'email', label: 'E-post / Bokningsadress', type: 'text', ph: '-', opts: null },
        { id: 'note', label: 'Notering & Rutin', type: 'textarea', ph: '', opts: null, full: true },
      ],
    },
    {
      id: 'mail',
      label: 'Mail & System',
      fields: [
        { id: 'name', label: 'System / Konto', type: 'text', ph: 'Gmail — Sales', opts: null },
        { id: 'category', label: 'Typ', type: 'text', ph: 'E-post (Gmail)', opts: null },
        { id: 'portal', label: 'Adress / Portal', type: 'text', ph: 'https://mail.google.com', opts: null },
        { id: 'login', label: 'Användarnamn / ID', type: 'text', ph: '', opts: null },
        { id: 'password', label: 'Lösenord', type: 'password', ph: '', opts: null },
        { id: 'note', label: 'Användningsområde & Notering', type: 'textarea', ph: '', opts: null, full: true },
      ],
    },
    {
      id: 'personal',
      label: 'Personal',
      fields: [
        { id: 'name', label: 'Användarnamn', type: 'text', ph: '', opts: null },
        { id: 'password', label: 'Lösenord', type: 'password', ph: '', opts: null },
        { id: 'role', label: 'Roll / Avdelning', type: 'text', ph: 'Medarbetare', opts: null },
        { id: 'note', label: 'Notering', type: 'textarea', ph: '', opts: null, full: true },
      ],
    },
    {
      id: 'epostkoll',
      label: 'E-postkoll',
      fields: [
        { id: 'name', label: 'E-post / konto att bevaka', type: 'text', ph: 'info@motoaction.se', opts: null },
        { id: 'login', label: 'Inloggning / alias', type: 'text', ph: '', opts: null },
        { id: 'password', label: 'Lösenord / app-lösen', type: 'password', ph: '', opts: null },
        { id: 'note', label: 'Vad ska kontrolleras?', type: 'textarea', ph: '', opts: null, full: true },
      ],
    },
  ];
}

function saveNewEntry(payload) {
  if (!payload || !payload.tab) throw new Error('Ogiltig data.');
  if (String(payload.pin || '').trim() !== getMasterPin_()) {
    throw new Error('Fel PIN-kod.');
  }
  var name = String(payload.name || '').trim();
  if (!name) throw new Error('Namn / aktör måste fyllas i.');

  var ss = SpreadsheetApp.getActive();
  var vault = ss.getSheetByName('_Lösenordsvalv');
  if (!vault) throw new Error('Saknar fliken _Lösenordsvalv.');

  var vaultRow = nextVaultRow_(vault);
  var secId = nextSecId_(vault);
  var password = String(payload.password || '');
  var group = tabToGroup_(payload.tab);

  vault.getRange(vaultRow, 1, 1, 4).setValues([[secId, group, name, password]]);

  if (payload.tab === 'leverantor') {
    return saveLeverantor_(ss, vaultRow, payload);
  }
  if (payload.tab === 'frakt') {
    return saveFrakt_(ss, vaultRow, payload);
  }
  if (payload.tab === 'mail' || payload.tab === 'epostkoll') {
    return saveMail_(ss, vaultRow, payload, payload.tab === 'epostkoll');
  }
  if (payload.tab === 'personal') {
    return savePersonal_(ss, vaultRow, payload);
  }
  throw new Error('Okänd flik: ' + payload.tab);
}

function tabToGroup_(tab) {
  var map = {
    leverantor: 'Leverantörer',
    frakt: 'Frakt & Logistik',
    mail: 'E-post & System',
    epostkoll: 'E-post & System',
    personal: 'Personal & Säkerhet',
  };
  return map[tab] || tab;
}

function saveLeverantor_(ss, vaultRow, p) {
  var sh = ss.getSheetByName('Leverantörer');
  if (!sh) throw new Error('Saknar fliken Leverantörer.');
  var row = firstEmptyRow_(sh, 1, 5, 39);
  var portal = String(p.portal || '').trim();
  var url = String(p.url || '').trim();
  if (url) portal = portal ? portal + ' — ' + url : url;

  sh.getRange(row, 1).setValue(String(p.name).trim());
  sh.getRange(row, 2).setValue(p.category || '');
  sh.getRange(row, 3).setValue(portal);
  sh.getRange(row, 4).setValue(String(p.login || '').trim());
  sh.getRange(row, 6).setValue(parseNumOrDash_(p.freightFree));
  sh.getRange(row, 7).setValue(parseNumOrDash_(p.freightCost));
  sh.getRange(row, 8).setValue(p.valuta || 'SEK');
  sh.getRange(row, 9).setValue(p.transport || '-');
  setOrderStopCell_(sh.getRange(row, 10), p.stopType, p.stopTime);
  sh.getRange(row, 12).setValue(0);
  sh.getRange(row, 14).setValue(String(p.note || '').trim());

  applyPasswordFormula_(sh, row, vaultRow, 5);
  applyLeverantorCalcFormulas_(sh, row);

  syncListorSuppliers_(ss);
  expandFreightLookupRanges_(ss);
  ensureSearchIndexForLeverantorRow_(ss, row);
  return 'Sparat på Leverantörer rad ' + row + ' (' + p.name + ').';
}

function saveFrakt_(ss, vaultRow, p) {
  var sh = ss.getSheetByName('Frakt & Logistik');
  if (!sh) throw new Error('Saknar fliken Frakt & Logistik.');
  var row = firstEmptyRow_(sh, 1, 5, 25);
  sh.getRange(row, 1).setValue(String(p.name).trim());
  sh.getRange(row, 2).setValue(p.category || 'Fraktportal');
  sh.getRange(row, 3).setValue(p.portal || '');
  sh.getRange(row, 4).setValue(String(p.login || '').trim());
  sh.getRange(row, 6).setValue(p.phone || '-');
  sh.getRange(row, 7).setValue(p.email || '-');
  sh.getRange(row, 8).setValue(String(p.note || '').trim());
  applyPasswordFormula_(sh, row, vaultRow, 5);
  return 'Sparat på Frakt & Logistik rad ' + row + '.';
}

function saveMail_(ss, vaultRow, p, isKoll) {
  var sh = ss.getSheetByName('E-post & System');
  if (!sh) throw new Error('Saknar fliken E-post & System.');
  var row = firstEmptyRow_(sh, 1, 5, 25);
  var typ = isKoll ? 'E-postkoll' : (p.category || 'E-post (Gmail)');
  sh.getRange(row, 1).setValue(String(p.name).trim());
  sh.getRange(row, 2).setValue(typ);
  sh.getRange(row, 3).setValue(p.portal || 'https://mail.google.com');
  sh.getRange(row, 4).setValue(String(p.login || p.name || '').trim());
  sh.getRange(row, 6).setValue(String(p.note || '').trim());
  applyPasswordFormula_(sh, row, vaultRow, 5);
  return 'Sparat på E-post & System rad ' + row + '.';
}

function savePersonal_(ss, vaultRow, p) {
  var sh = ss.getSheetByName('Personal & Säkerhet');
  if (!sh) throw new Error('Saknar fliken Personal & Säkerhet.');
  var row = firstEmptyRow_(sh, 1, 6, 30);
  sh.getRange(row, 1).setValue(String(p.name).trim());
  sh.getRange(row, 5).setValue(p.role || 'Medarbetare');
  sh.getRange(row, 6).setValue(String(p.note || '').trim());
  applyPasswordFormula_(sh, row, vaultRow, 2);
  var lenF = "=LEN('_Lösenordsvalv'!D" + vaultRow + ')';
  var strF = "=IF(LEN('_Lösenordsvalv'!D" + vaultRow + ')>=10,"Bra (>=10 tecken)","Kort")';
  sh.getRange(row, 3).setFormula(lenF);
  sh.getRange(row, 4).setFormula(strF);
  return 'Sparat på Personal & Säkerhet rad ' + row + '.';
}

function applyPasswordFormula_(sh, row, vaultRow, col) {
  // Copy a known-good formula from an existing row, then point it at the right vault cell.
  // Writing IF(...)/REPT from scratch breaks on Swedish locale ("Fel: I formeltolkning").
  var templateRow = findTemplateRowWithFormula_(sh, col, row);
  if (templateRow) {
    sh.getRange(templateRow, col).copyTo(sh.getRange(row, col));
    var f = sh.getRange(row, col).getFormula();
    if (f) {
      sh.getRange(row, col).setFormula(f.replace(/('[^']*'!)D\d+/i, "$1D" + vaultRow));
      return;
    }
  }
  // Fallback: plain asterisks (same as locked display on other rows)
  sh.getRange(row, col).setValue('************');
}

function findTemplateRowWithFormula_(sh, col, avoidRow) {
  for (var r = 5; r <= 29; r++) {
    if (r === avoidRow) continue;
    if (sh.getRange(r, col).getFormula()) return r;
  }
  return null;
}

function applyLeverantorCalcFormulas_(sh, row) {
  // Copy working formulas so locale/format matches the rest of the sheet.
  [11, 13].forEach(function (col) {
    var templateRow = findTemplateRowWithFormula_(sh, col, row);
    if (!templateRow) return;
    sh.getRange(templateRow, col).copyTo(sh.getRange(row, col));
  });
}

function setOrderStopCell_(cell, stopType, stopTime) {
  if (stopType === 'ASAP (Morgon)') {
    cell.setValue('ASAP (Morgon)');
    return;
  }
  if (stopType === '-') {
    cell.setValue('-');
    return;
  }
  var norm = normalizeStopTime_(stopTime);
  if (norm) {
    cell.setValue((norm.hours * 60 + norm.mins) / (24 * 60));
    cell.setNumberFormat('HH:mm');
    return;
  }
  cell.setValue(String(stopTime || '').trim() || '-');
}

/**
 * Accepts: "15:00", "15", "15.30", "1530", "9:5" → {hours, mins} or null.
 */
function normalizeStopTime_(stopTime) {
  var t = String(stopTime || '').trim().replace(/\./g, ':');
  if (!t) t = '15:00';
  var m = t.match(/^(\d{1,2}):(\d{1,2})$/);
  if (m) {
    return clampTime_(parseInt(m[1], 10), parseInt(m[2], 10));
  }
  // bare hour: "15" or "9"
  m = t.match(/^(\d{1,2})$/);
  if (m) {
    return clampTime_(parseInt(m[1], 10), 0);
  }
  // compact HHMM: "1530"
  m = t.match(/^(\d{2})(\d{2})$/);
  if (m) {
    return clampTime_(parseInt(m[1], 10), parseInt(m[2], 10));
  }
  return null;
}

function clampTime_(hours, mins) {
  if (isNaN(hours) || isNaN(mins) || hours < 0 || hours > 23 || mins < 0 || mins > 59) {
    return null;
  }
  return { hours: hours, mins: mins };
}

/**
 * Fix a broken Leverantörer row (e.g. after early save bugs).
 * Select any cell on the row, then run from menu.
 */
function repairSelectedLeverantorRow() {
  var ss = SpreadsheetApp.getActive();
  var sh = ss.getActiveSheet();
  if (sh.getName() !== 'Leverantörer') {
    SpreadsheetApp.getUi().alert('Gå till fliken Leverantörer och markera raden först.');
    return;
  }
  var row = sh.getActiveCell().getRow();
  if (row < 5) {
    SpreadsheetApp.getUi().alert('Markera en datarad (rad 5 eller nedåt).');
    return;
  }
  var name = String(sh.getRange(row, 1).getValue()).trim();
  if (!name) {
    SpreadsheetApp.getUi().alert('Raden har inget leverantörsnamn.');
    return;
  }
  var vault = ss.getSheetByName('_Lösenordsvalv');
  var vaultRow = findVaultRowByActor_(vault, name);
  if (!vaultRow) {
    SpreadsheetApp.getUi().alert(
      'Hittade ingen valvpost för "' + name + '". Lägg till lösen via NY POST eller skriv i valvet.'
    );
    return;
  }
  // Fix time display if it looks like epoch date
  var stop = sh.getRange(row, 10);
  var stopVal = stop.getValue();
  if (Object.prototype.toString.call(stopVal) === '[object Date]') {
    stop.setNumberFormat('HH:mm');
  }
  applyPasswordFormula_(sh, row, vaultRow, 5);
  if (String(sh.getRange(row, 12).getValue()).trim() === '') {
    sh.getRange(row, 12).setValue(0);
  }
  applyLeverantorCalcFormulas_(sh, row);
  SpreadsheetApp.getUi().alert('Repararat rad ' + row + ' (' + name + ').');
}

/**
 * Delete selected data row + matching password vault entry (PIN required).
 */
function deleteSelectedEntry() {
  var ui = SpreadsheetApp.getUi();
  var ss = SpreadsheetApp.getActive();
  var sh = ss.getActiveSheet();
  var sheetName = sh.getName();
  var meta = deleteSheetMeta_(sheetName);
  if (!meta) {
    ui.alert(
      'Radering funkar på: Leverantörer, Frakt & Logistik, E-post & System, Personal & Säkerhet.\n' +
        'Markera en datarad på rätt flik först.'
    );
    return;
  }

  var row = sh.getActiveCell().getRow();
  if (row < meta.firstRow) {
    ui.alert('Markera en datarad (inte rubriken).');
    return;
  }

  var actor = String(sh.getRange(row, meta.nameCol).getValue()).trim();
  if (!actor) {
    ui.alert('Tom rad — inget att radera.');
    return;
  }

  var pinRes = ui.prompt(
    'Radera: ' + actor,
    'Detta tar bort raden och lösenordet i valvet.\nAnge PIN för att bekräfta:',
    ui.ButtonSet.OK_CANCEL
  );
  if (pinRes.getSelectedButton() !== ui.Button.OK) return;
  if (pinRes.getResponseText().trim() !== getMasterPin_()) {
    ui.alert('Fel PIN-kod.');
    return;
  }

  var vault = ss.getSheetByName('_Lösenordsvalv');
  var vaultRow = findVaultRowByActor_(vault, actor);
  if (vaultRow) {
    // Clear vault row (do not shift — other formulas point at fixed D-rows).
    vault.getRange(vaultRow, 1, vaultRow, 4).clearContent();
  }

  // Clear data row (keep sheet structure / row numbers stable).
  sh.getRange(row, 1, row, meta.clearCols).clearContent();

  if (sheetName === 'Leverantörer') {
    try {
      syncListorSuppliers_(ss);
    } catch (e) {
      // Row/vault already cleared — don't fail the whole delete on list sync.
      console.error(e);
    }
  }

  ui.alert(
    'Raderat: ' +
      actor +
      (vaultRow ? ' (valv rad ' + vaultRow + ' rensad)' : ' (ingen valvpost hittades)') +
      '.'
  );
}

function deleteSheetMeta_(sheetName) {
  var map = {
    Leverantörer: { firstRow: 5, nameCol: 1, clearCols: 14 },
    'Frakt & Logistik': { firstRow: 5, nameCol: 1, clearCols: 8 },
    'E-post & System': { firstRow: 5, nameCol: 1, clearCols: 6 },
    'Personal & Säkerhet': { firstRow: 6, nameCol: 1, clearCols: 6 },
  };
  return map[sheetName] || null;
}

function findVaultRowByActor_(vault, actorName) {
  if (!vault) return null;
  var last = Math.max(vault.getLastRow(), 8);
  var data = vault.getRange(8, 3, last, 3).getValues();
  var needle = String(actorName).trim().toLowerCase();
  for (var i = 0; i < data.length; i++) {
    if (String(data[i][0] || '').trim().toLowerCase() === needle) {
      return 8 + i;
    }
  }
  return null;
}

function parseNumOrDash_(v) {
  var s = String(v || '').trim();
  if (!s || s === '-') return '-';
  var n = parseFloat(s.replace(',', '.'));
  return isNaN(n) ? s : n;
}

function firstEmptyRow_(sh, col, from, to) {
  for (var r = from; r <= to; r++) {
    if (String(sh.getRange(r, col).getValue()).trim() === '') return r;
  }
  throw new Error('Ingen tom rad (' + from + '–' + to + ').');
}

function nextVaultRow_(vault) {
  // Prefer first empty actor slot from row 8 (reuse cleared rows after delete).
  var scanTo = Math.max(vault.getLastRow() + 5, 60);
  for (var r = 8; r <= scanTo; r++) {
    if (String(vault.getRange(r, 3).getValue()).trim() === '') return r;
  }
  return scanTo;
}

function nextSecId_(vault) {
  var max = 0;
  var last = Math.max(vault.getLastRow(), 8);
  for (var r = 8; r <= last; r++) {
    var a = String(vault.getRange(r, 1).getValue() || '');
    var m = a.match(/^SEC-(\d+)$/i);
    if (m) max = Math.max(max, parseInt(m[1], 10));
  }
  var n = max + 1;
  return 'SEC-' + ('000' + n).slice(-3);
}

function syncListorSuppliers_(ss) {
  var listor = ss.getSheetByName('_Listor');
  var lev = ss.getSheetByName('Leverantörer');
  if (!listor || !lev) return;
  var vals = lev.getRange('A5:A39').getValues();
  listor.getRange('D2:D50').clearContent();
  var out = [];
  for (var i = 0; i < vals.length; i++) {
    var v = String(vals[i][0] || '').trim();
    if (v) out.push([v]);
  }
  // getRange(row, column, numRows, numColumns) — NOT lastRow/lastColumn
  if (out.length) {
    listor.getRange(2, 4, out.length, 1).setValues(out);
  }
  setupSheetsDropdownsSilent_();
}

function setupSheetsDropdowns() {
  setupSheetsDropdownsSilent_();
  SpreadsheetApp.getUi().alert('Klart — rullgardiner (B20 m.fl.) är återställda.');
}

/**
 * One-shot: expand freight MATCH ranges past row 29 + add missing search-index rows.
 * Run from menu after adding suppliers beyond the original 25.
 */
function fixSearchAndFreightNow() {
  var ss = SpreadsheetApp.getActive();
  expandFreightLookupRanges_(ss);
  var lev = ss.getSheetByName('Leverantörer');
  var added = 0;
  if (lev) {
    for (var r = 5; r <= 39; r++) {
      if (String(lev.getRange(r, 1).getValue()).trim()) {
        var before = ss.getSheetByName('_Sökindex')
          ? ss.getSheetByName('_Sökindex').getLastRow()
          : 0;
        ensureSearchIndexForLeverantorRow_(ss, r);
        var after = ss.getSheetByName('_Sökindex')
          ? ss.getSheetByName('_Sökindex').getLastRow()
          : 0;
        if (after > before) added++;
      }
    }
  }
  expandOverviewSearchRanges_(ss);
  syncListorSuppliers_(ss);
  var ix = ss.getSheetByName('_Sökindex');
  var ixLast = ix ? ix.getLastRow() : 0;
  SpreadsheetApp.getUi().alert(
    'Klart.\n' +
      'Nya sökrader tillagda nu: ' +
      added +
      '\n_Sökindex sista rad: ' +
      ixLast +
      '\n\nProva sök "kalleanka" på Översikt igen.'
  );
}

/** Fraktkalkylatorn + översiktssök slutade vid rad 29 / index 47 — expandera. */
function expandFreightLookupRanges_(ss) {
  var ov = ss.getSheetByName('Översikt & Sök');
  if (!ov) return;

  // 1) Rewrite any existing formulas that still stop at row 29 / index 47
  var lastRow = Math.max(ov.getLastRow(), 30);
  var lastCol = Math.max(ov.getLastColumn(), 6);
  var range = ov.getRange(1, 1, lastRow, lastCol);
  var formulas = range.getFormulas();
  for (var r = 0; r < formulas.length; r++) {
    for (var c = 0; c < formulas[r].length; c++) {
      var f = formulas[r][c];
      if (!f) continue;
      var n = f;
      n = n.replace(/(\$[A-Z]\$5:\$[A-Z]\$)29/gi, '$139');
      n = n.replace(/(\$[A-Z]\$5:\$[A-Z]\$)29/gi, '$139');
      n = n.replace(/\$29/g, function (m, offset, s) {
        // Only bump Leverantörer windows (avoid unrelated $29)
        var slice = s.substring(Math.max(0, offset - 40), offset);
        return slice.indexOf('Leverant') !== -1 ? '$39' : m;
      });
      if (n.indexOf('_Sökindex') !== -1 || n.indexOf('_Sokindex') !== -1) {
        n = n.replace(/\$47/g, '$60');
      }
      if (n !== f) {
        ov.getRange(r + 1, c + 1).setFormula(n);
      }
    }
  }

  // 2) Force-write freight calculator lookups (B21–B27) to A5:A39 — copy style from working sheet
  writeFreightCalculatorFormulas_(ov);
}

function writeFreightCalculatorFormulas_(ov) {
  // Prefer patching existing locale-correct formulas ($29 → $39) instead of rewriting.
  ['C21', 'B22', 'B23', 'B24', 'B25', 'B26', 'B27'].forEach(function (a1) {
    var cell = ov.getRange(a1);
    var f = cell.getFormula();
    if (!f) return;
    var n = f.replace(/\$29/g, '$39');
    if (n !== f) cell.setFormula(n);
  });
}

/**
 * Search index only covered Leverantörer A5:A29. Insert a row for A{levRow} if missing.
 * Copies a working index row (keeps Swedish formula syntax) and retargets Leverantörer refs.
 */
function ensureSearchIndexForLeverantorRow_(ss, levRow) {
  var ix = ss.getSheetByName('_Sökindex');
  if (!ix) return;

  // Unhide so inserts/formulas are reliable
  try {
    ix.showSheet();
  } catch (e) {}

  var last = Math.max(ix.getLastRow(), 3);
  var lastLevIndexRow = 0;
  var already = false;
  var templateSrcRow = 0; // a row that points at some Leverantörer!A#
  for (var r = 3; r <= last; r++) {
    var f = String(ix.getRange(r, 2).getFormula() || '');
    if (!f) continue;
    if (f.indexOf('Leverantörer') === -1) continue;
    lastLevIndexRow = r;
    if (!templateSrcRow) templateSrcRow = r;
    if (f.indexOf('!A' + levRow) !== -1 || f.indexOf('!A$' + levRow) !== -1) {
      already = true;
    }
  }
  if (already) {
    expandOverviewSearchRanges_(ss);
    return;
  }
  if (!lastLevIndexRow) lastLevIndexRow = 27;
  if (!templateSrcRow) templateSrcRow = lastLevIndexRow;

  // Which Leverantörer row does the template currently point at?
  var tmplF = String(ix.getRange(templateSrcRow, 2).getFormula() || '');
  var mOld = tmplF.match(/!A\$?(\d+)/i);
  var oldLevRow = mOld ? parseInt(mOld[1], 10) : 5;

  ix.insertRowAfter(lastLevIndexRow);
  var newRow = lastLevIndexRow + 1;
  // copyTo: (row, col, numRows, numCols)
  ix.getRange(templateSrcRow, 1, 1, 8).copyTo(ix.getRange(newRow, 1));

  // Retarget all Leverantörer column refs → levRow; keep sheet locale formulas intact.
  for (var c = 1; c <= 8; c++) {
    var ff = ix.getRange(newRow, c).getFormula();
    if (!ff) continue;
    var nn = ff;
    // 'Leverantörer'!A29 / 'Leverantörer'!$A$29 → target row
    nn = nn.replace(/'Leverantörer'!(\$?[A-Z])\$?\d+/gi, "'Leverantörer'!$1" + levRow);
    // After insert, col A hit formula should reference H{newRow} and MAX up to A{newRow-1}
    if (c === 1) {
      nn = nn.replace(/([,;]\s*)H\d+/gi, '$1H' + newRow);
      nn = nn.replace(/MAX\(\$A\$2:A\d+\)/gi, 'MAX($A$2:A' + (newRow - 1) + ')');
    }
    if (c === 8) {
      nn =
        '=B' +
        newRow +
        '&" | "&C' +
        newRow +
        '&" | "&D' +
        newRow +
        '&" | "&F' +
        newRow +
        '&" | "&G' +
        newRow;
    }
    if (nn !== ff) ix.getRange(newRow, c).setFormula(nn);
  }

  expandOverviewSearchRanges_(ss);
}

/** Overview search results / counters must include new index rows past 47. */
function expandOverviewSearchRanges_(ss) {
  var ov = ss.getSheetByName('Översikt & Sök');
  var ix = ss.getSheetByName('_Sökindex');
  if (!ov) return;
  // Pad ahead so the next few inserts still fall inside the window
  var ixLast = ix ? Math.max(ix.getLastRow() + 10, 80) : 80;

  var lastOvRow = Math.max(ov.getLastRow(), 20);
  var lastOvCol = Math.max(ov.getLastColumn(), 6);
  var formulas = ov.getRange(1, 1, lastOvRow, lastOvCol).getFormulas();
  for (var r = 0; r < formulas.length; r++) {
    for (var c = 0; c < formulas[r].length; c++) {
      var f = formulas[r][c];
      if (!f) continue;
      if (f.indexOf('Sökindex') === -1 && f.indexOf('Sokindex') === -1) continue;
      var n = f
        .replace(/\$([A-Z])\$3:\$\1\$\d+/gi, function (_, col) {
          return '$' + col + '$3:$' + col + '$' + ixLast;
        })
        .replace(/([!'A-Za-zåäöÅÄÖ_ ]+)!\$([A-Z])\$3:\$\2\$\d+/gi, function (all, sheet, col) {
          if (String(sheet).indexOf('Sök') === -1 && String(sheet).indexOf('Sok') === -1) return all;
          return sheet + '!$' + col + '$3:$' + col + '$' + ixLast;
        })
        .replace(/!([A-Z])\$3:\1\$\d+/gi, '!$1$3:$1$' + ixLast)
        .replace(/\$A\$3:\$A\$\d+/gi, '$A$3:$A$' + ixLast)
        .replace(/B\$3:B\$\d+/gi, 'B$3:B$' + ixLast)
        .replace(/C\$3:C\$\d+/gi, 'C$3:C$' + ixLast)
        .replace(/D\$3:D\$\d+/gi, 'D$3:D$' + ixLast)
        .replace(/E\$3:E\$\d+/gi, 'E$3:E$' + ixLast)
        .replace(/F\$3:F\$\d+/gi, 'F$3:F$' + ixLast)
        .replace(/G\$3:G\$\d+/gi, 'G$3:G$' + ixLast);
      if (n !== f) ov.getRange(r + 1, c + 1).setFormula(n);
    }
  }

  // D7 total searchable count — use same tall window
  var d7 = ov.getRange('D7').getFormula();
  if (d7 && d7.indexOf('Sökindex') !== -1) {
    ov.getRange('D7').setFormula(
      d7.replace(/\$B\$3:\$B\$\d+/gi, '$B$3:$B$' + ixLast).replace(/B\$3:B\$\d+/gi, 'B$3:B$' + ixLast)
    );
  }
}

function setupSheetsDropdownsSilent_() {
  var ss = SpreadsheetApp.getActive();
  var listor = ss.getSheetByName('_Listor');
  if (!listor) return;
  var lastLev = Math.max(listor.getLastRow(), 2);

  function listRule(a1) {
    return SpreadsheetApp.newDataValidation()
      .requireValueInRange(ss.getRange(a1), true)
      .setAllowInvalid(false)
      .build();
  }

  var ov = ss.getSheetByName('Översikt & Sök');
  if (ov) ov.getRange('B20').setDataValidation(listRule("'_Listor'!D2:D" + lastLev));

  var lev = ss.getSheetByName('Leverantörer');
  if (lev) {
    lev.getRange('B5:B39').setDataValidation(listRule("'_Listor'!A2:A5"));
    lev.getRange('H5:H39').setDataValidation(listRule("'_Listor'!B2:B4"));
    lev.getRange('I5:I39').setDataValidation(listRule("'_Listor'!C2:C8"));
  }
}

function getMasterPin_() {
  var vault = SpreadsheetApp.getActive().getSheetByName('_Lösenordsvalv');
  return vault ? String(vault.getRange('B4').getValue()).trim() : '7735';
}

function lockPasswordsSilent_() {
  var vault = SpreadsheetApp.getActive().getSheetByName('_Lösenordsvalv');
  if (vault) {
    // Clear formula/timestamp so isVaultUnlocked_ cannot stay true forever.
    var b5 = vault.getRange('B5');
    b5.clearContent();
    b5.setValue(0);
  }
  try {
    CacheService.getScriptCache().remove(VAULT_UNLOCK_CACHE_KEY_);
  } catch (e) {}
}

function lockNow() {
  lockPasswordsSilent_();
  SpreadsheetApp.flush();
  refreshDashboardSearchIfNeeded_(false);
  updatePasswordStatusCell_();
  SpreadsheetApp.getActive().toast('Alla lösenord är nu låsta och dolda.', '🔒 Låst', 4);
}

function searchPasswordPopup() {
  var ui = SpreadsheetApp.getUi();
  var qRes = ui.prompt('🔎 Hitta lösenord', 'Skriv del av leverantör eller konto:', ui.ButtonSet.OK_CANCEL);
  if (qRes.getSelectedButton() !== ui.Button.OK) return;
  var query = qRes.getResponseText().trim().toLowerCase();
  if (!query) return;

  var pinRes = ui.prompt('🔐 Verifiera PIN', 'Ange PIN-kod:', ui.ButtonSet.OK_CANCEL);
  if (pinRes.getSelectedButton() !== ui.Button.OK) return;
  if (pinRes.getResponseText().trim() !== getMasterPin_()) {
    ui.alert('❌ Fel PIN-kod!');
    return;
  }

  var vault = SpreadsheetApp.getActive().getSheetByName('_Lösenordsvalv');
  var data = vault.getRange(8, 1, vault.getLastRow() - 7, 4).getValues();
  var matches = [];
  for (var i = 0; i < data.length; i++) {
    var group = String(data[i][1]);
    var actor = String(data[i][2]);
    var secret = String(data[i][3]);
    if (actor.toLowerCase().indexOf(query) !== -1 || group.toLowerCase().indexOf(query) !== -1) {
      matches.push('• ' + actor + ' (' + group + '):   ' + secret);
    }
  }
  if (matches.length === 0) {
    ui.alert('Inga konton matchade: ' + query);
  } else {
    ui.alert(
      '🔑 Träffar (' + matches.length + ' st)',
      matches.join('\n\n'),
      ui.ButtonSet.OK
    );
  }
}

function peekSelectedRowPassword() {
  var ui = SpreadsheetApp.getUi();
  var ss = SpreadsheetApp.getActive();
  var sheet = ss.getActiveSheet();
  var row = sheet.getActiveCell().getRow();
  var actorName = String(sheet.getRange(row, 1).getValue()).trim();
  if (!actorName || actorName.indexOf('Träff') === 0 || actorName.indexOf('Leverantör') === 0) {
    ui.alert('Klicka på en rad med leverantör eller konto först.');
    return;
  }

  var res = ui.prompt('🔍 Visa lösenord för: ' + actorName, 'Ange PIN-kod:', ui.ButtonSet.OK_CANCEL);
  if (res.getSelectedButton() !== ui.Button.OK) return;
  if (res.getResponseText().trim() !== getMasterPin_()) {
    ui.alert('❌ Fel PIN-kod!');
    return;
  }

  var vault = ss.getSheetByName('_Lösenordsvalv');
  var data = vault.getRange(8, 1, vault.getLastRow() - 7, 4).getValues();
  for (var i = 0; i < data.length; i++) {
    if (String(data[i][2]).trim() === actorName) {
      ui.alert('🔑 ' + actorName, 'Lösenord:   ' + data[i][3], ui.ButtonSet.OK);
      return;
    }
  }
  ui.alert('Hittade inget sparat lösenord för: ' + actorName);
}

function unlockFor60Seconds() {
  var ui = SpreadsheetApp.getUi();
  var res = ui.prompt('🔓 Lås upp tabeller i 60 sek', 'Ange PIN-kod:', ui.ButtonSet.OK_CANCEL);
  if (res.getSelectedButton() !== ui.Button.OK) return;
  if (res.getResponseText().trim() !== getMasterPin_()) {
    ui.alert('❌ Fel PIN-kod!');
    return;
  }

  var ss = SpreadsheetApp.getActive();
  var vault = ss.getSheetByName('_Lösenordsvalv');
  if (!vault) {
    ui.alert('Saknar fliken _Lösenordsvalv');
    return;
  }

  // Absolute expiry (NOT =NOW()+… — that formula stays forever ~1 min ahead).
  var untilMs = Date.now() + 60 * 1000;
  var untilDate = new Date(untilMs);
  vault.getRange('B5').setValue(untilDate);
  vault.getRange('B5').setNumberFormat('yyyy-mm-dd hh:mm:ss');

  try {
    CacheService.getScriptCache().put(VAULT_UNLOCK_CACHE_KEY_, String(untilMs), 70);
  } catch (e) {}

  SpreadsheetApp.flush();
  var revealed = revealOrMaskSearchPasswords_(true);
  SpreadsheetApp.flush();
  updatePasswordStatusCell_();

  // CRITICAL: do NOT Utilities.sleep(60000) here — Sheets UI often does not
  // paint cell updates until the script finishes, so passwords stayed ****.
  scheduleAutoLockIn60s_();

  ss.toast('Upplåst 60 sek — lösenord syns nu i sök + formler.', '🔓', 8);
  if (revealed && revealed.length) {
    ui.alert(
      'Upplåst i 60 sekunder',
      'Sökträffar:\n\n' + revealed.join('\n\n') + '\n\n(Låses automatiskt igen.)',
      ui.ButtonSet.OK
    );
  } else {
    ui.alert(
      'Upplåst i 60 sekunder',
      'Inga sökträffar att visa — sök först i B9, sedan lås upp igen.\n\nFormler i flikarna är upplåsta i 60 sek.',
      ui.ButtonSet.OK
    );
  }
}

/** Install a one-shot trigger to lock again (avoids blocking sleep). */
function scheduleAutoLockIn60s_() {
  // Remove previous auto-lock triggers to avoid stacking
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (t.getHandlerFunction() === 'autoLockAfterUnlock_') {
      ScriptApp.deleteTrigger(t);
    }
  });
  ScriptApp.newTrigger('autoLockAfterUnlock_').timeBased().after(60 * 1000).create();
}

/** Trigger handler — runs ~60s after unlock. */
function autoLockAfterUnlock_() {
  lockPasswordsSilent_();
  SpreadsheetApp.flush();
  revealOrMaskSearchPasswords_(false);
  updatePasswordStatusCell_();
  SpreadsheetApp.getActive().toast('Auto-låst igen.', '🔒', 5);
  // Clean up this trigger family
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (t.getHandlerFunction() === 'autoLockAfterUnlock_') {
      ScriptApp.deleteTrigger(t);
    }
  });
}