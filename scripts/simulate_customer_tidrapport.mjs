/**
 * Simulera kundens tidrapport-inklistring (November 2026).
 * node scripts/simulate_customer_tidrapport.mjs [fil.txt]
 */
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");

function mockEl(id, value = "") {
  return {
    id, value, textContent: "", innerHTML: "",
    classList: { add() {}, remove() {}, toggle() {} },
    addEventListener() {}, setAttribute() {}, style: {}, children: [],
  };
}
const store = {
  monthSelect: "November",
  yearInput: "2026",
  omfModeSelect: "days",
  chartMeasureSelect: "hours",
  chartGroupSelect: "person",
  fullTimeWeekHoursInput: "36.33",
  workdaysPerWeekInput: "5",
  omfFullDayHoursInput: "",
  analysisModeSelect: "normal",
};
global.document = { getElementById: (id) => mockEl(id, store[id] ?? ""), querySelector: () => null, querySelectorAll: () => [] };
global.window = global;

const rawJs = fs.readFileSync(path.join(root, "static/tidrapport.js"), "utf8");
const cut = rawJs.indexOf("\nfunction remapRowToBaseHeaders");
const api = new Function(
  "document",
  "window",
  `${rawJs.slice(0, cut)}\nreturn { parseTable, aggregate, rowContributionBreakdown, resolveDatumCols, pickCol };`,
)(global.document, global.window);

const STAMP_HEADER = `Namn
Datum
Kl Fom
Kl Tom
Kl rast
Rast
Typ
Orsak
Bemanningstyp
Proc
Organisation
Kto
Tst
Bev
Bvä
Med`;

function verticalFromRecords(records) {
  const blocks = [STAMP_HEADER];
  for (const r of records) {
    blocks.push(
      r.name,
      r.date,
      r.fom || "",
      r.tom || "",
      r.klRast || "",
      r.rast || "",
      "A",
      r.orsak || "",
      "",
      "",
      "",
      r.kto || "",
      "",
      "",
      "",
      "",
      ".....",
    );
  }
  return blocks.join("\n");
}

const defaultTxt = path.join(root, "scripts/data/customer_tidrapport_nov2026.txt");
const defaultJson = path.join(root, "scripts/data/nov2026_records.json");
const argPath = process.argv[2];
let text;
let sourceLabel = "";

if (argPath && fs.existsSync(argPath) && argPath.toLowerCase().endsWith(".json")) {
  const records = JSON.parse(fs.readFileSync(argPath, "utf8"));
  text = verticalFromRecords(records);
  sourceLabel = `${argPath} (${records.length} poster → vertikal)`;
} else if (argPath && fs.existsSync(argPath)) {
  text = fs.readFileSync(argPath, "utf8");
  sourceLabel = argPath;
} else if (fs.existsSync(defaultTxt)) {
  text = fs.readFileSync(defaultTxt, "utf8");
  sourceLabel = defaultTxt;
} else if (fs.existsSync(defaultJson)) {
  const records = JSON.parse(fs.readFileSync(defaultJson, "utf8"));
  text = verticalFromRecords(records);
  sourceLabel = `${defaultJson} (${records.length} poster → vertikal)`;
} else {
  console.error("Saknar", defaultTxt, "eller", defaultJson, "(eller ange .txt/.json)");
  process.exit(1);
}

const parsed = api.parseTable(text);
const agg = api.aggregate(text);

console.log("Källa:", sourceLabel, "· tecken:", text.length);
console.log("Rader parsade:", parsed.rows?.length);
console.log("Aggregate-fel:", agg.errors?.length ? agg.errors.join(" | ") : "inga");
console.log("Rader använda:", agg.stats?.usedRows, "skip tid:", agg.stats?.skippedNoTime, "skip namn:", agg.stats?.skippedNoName);

const byPerson = [];
let total = 0;
for (const [name, bySt] of agg.totals || []) {
  let h = 0;
  const breakdown = {};
  for (const [st, hrs] of bySt) {
    h += hrs;
    breakdown[st] = Math.round(hrs * 100) / 100;
  }
  total += h;
  byPerson.push({ name, h: Math.round(h * 100) / 100, breakdown });
}
byPerson.sort((a, b) => b.h - a.h);
console.log("\nSumma timmar (alla):", Math.round(total * 100) / 100);
console.log("\nTopp 15 personer (timmar totalt i nov):");
for (const p of byPerson.slice(0, 15)) {
  console.log(`  ${p.h.toString().padStart(8)}  ${p.name}`);
}

const n = byPerson.length;
const median = n ? byPerson[Math.floor(n / 2)].h : 0;
const suspicious = byPerson.filter((p) => p.h > 250);
if (suspicious.length) {
  console.log("\n⚠ Misstänkt högt (>250 h/person i en månad):");
  for (const p of suspicious) console.log(`  ${p.h}  ${p.name}`, p.breakdown);
} else {
  console.log("\nIngen person över 250 h — nivån ser rimlig ut för ett månadsutdrag.");
}

// Excel-variant med tom Datum Tom (klassiska felet ~8h × ~20 arbetsdagar)
const excelBug = "Namn\tDatum\tDatum Tom\tKl Fom\tKl Tom\tRast\tOrsak\nTest\t2026-11-03\t\t20:40\t07:00\t\tPoäng inst kort ledig";
const bugAgg = api.aggregate(excelBug);
let testH = 0;
for (const [, bySt] of bugAgg.totals || []) {
  for (const v of bySt.values()) testH += v;
}
console.log("\nKontrollrad (tom Datum Tom, nattpass):", Math.round(testH * 100) / 100, "h (förväntat ~10,5, inte ~150+)");