/**
 * Quick parse+aggregate check for tidrapport (no browser).
 * node scripts/_tidrapport_agg_test.mjs [path-to-paste.txt]
 */
import fs from "fs";
import path from "path";
import { fileURLToPath, pathToFileURL } from "url";
import { createRequire } from "module";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(__dirname, "..");

function mockEl(id, value = "") {
  const el = {
    id,
    value,
    textContent: "",
    innerHTML: "",
    classList: { add() {}, remove() {}, toggle() {} },
    addEventListener() {},
    setAttribute() {},
    click() {},
    focus() {},
    style: {},
    children: [],
  };
  return el;
}

function mockDom() {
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
    orientationSelect: "horizontal",
    verticalNamesSelect: "20",
    namesPerSlideSelect: "18",
    pasteInput: "",
  };
  global.document = {
    getElementById: (id) => mockEl(id, store[id] ?? ""),
    querySelector: () => null,
    querySelectorAll: () => [],
  };
}

global.window = global;
global.localStorage = { getItem() { return null; }, setItem() {}, removeItem() {} };
mockDom();
const rawJs = fs.readFileSync(path.join(root, "static/tidrapport.js"), "utf8");
const cut = rawJs.indexOf("\nfunction remapRowToBaseHeaders");
const js = cut > 0 ? rawJs.slice(0, cut) : rawJs;
// eslint-disable-next-line no-eval
const fn = new Function("document", "window", `${js}\nreturn { parseTable, aggregate, validateHeadersForAggregate };`);
const api = fn(global.document, global.window);
const { parseTable, aggregate } = api;

const SAMPLE = `Namn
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
Med
Ekelöf, Jadwiga
2026-11-23
13:00
21:30
17:00
30
A
Arbtid kontering




161 53855




.....
Ahlberg, Carina
2026-11-17
20:40
07:27


A
Poäng inst kort ledig




.....
`;

const pastePath = process.argv[2] || path.join(root, "scripts/_sample_tidrapport_paste.txt");
let text;
if (fs.existsSync(pastePath)) {
  text = fs.readFileSync(pastePath, "utf8");
} else {
  text = SAMPLE;
}

const parsed = parseTable(text);
const agg = aggregate(text);

console.log("Headers:", parsed.headers?.length, parsed.headers?.slice(0, 20));
console.log("Rows parsed:", parsed.rows?.length);
if (parsed.rows?.[0]) console.log("First row:", JSON.stringify(parsed.rows[0], null, 0).slice(0, 400));
console.log("Aggregate errors:", agg.errors);
console.log("usedRows:", agg.stats?.usedRows, "skippedNoTime:", agg.stats?.skippedNoTime);
console.log("Statuses:", agg.statuses);

let grand = 0;
const top = [];
for (const [name, bySt] of agg.totals || []) {
  let h = 0;
  for (const v of bySt.values()) h += v;
  grand += h;
  top.push([name, h]);
}
top.sort((a, b) => b[1] - a[1]);
console.log("Total hours (all names):", Math.round(grand * 100) / 100);
console.log("Top 10 by hours:", top.slice(0, 10));

const noHdr = `Jarl, Anita
2026-11-20
06:30
15:45


A
Arbtid kontering


161A53855-LU


.....`;
const p2 = parseTable(noHdr);
console.log("\nNo header: rows", p2.rows?.length, "Orsak", p2.rows?.[0]?.Orsak);