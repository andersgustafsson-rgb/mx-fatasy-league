"""Fix dropdowns and search formulas in Motoaction checklist workbook."""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.formula import ArrayFormula

DOWNLOADS = Path(r"C:\Users\agrac\Downloads")
SRC_V5 = DOWNLOADS / "Motoaction_Checklista_Leverantorer_Konton_v5.xlsx"
SRC_V6 = DOWNLOADS / "Motoaction_Checklista_Leverantorer_Konton_v6.xlsx"
DST = DOWNLOADS / "Motoaction_Checklista_Leverantorer_Konton_v7.xlsx"

SUPPLIER_FIRST_ROW = 5
SUPPLIER_LAST_ROW = 39
SEARCH_INDEX_LAST_ROW = 47

NAV_LINKS = (
    ("Leverantörer", "Leverantörer", "A5"),
    ("Frakt", "Frakt & Logistik", "A5"),
    ("E-post & IT", "E-post & System", "A5"),
    ("Personal", "Personal & Säkerhet", "A5"),
    ("Installation", "Installation Lås (1 min)", "A1"),
)

CATEGORIES = [
    "MC & Tillbehör",
    "Verktyg & Skydd",
    "El & Belysning",
    "Dropship & Övrigt",
]
VALUTA = ["SEK", "EUR", "-"]
TRANSPORT = ["PostNord", "DHL", "UPS", "Schenker", "DSV", "PostNord / UPS", "-"]


def _clear_validations(ws) -> None:
    ws.data_validations.dataValidation = []


def _add_list_dv(ws, sqref: str, formula: str, prompt: str = "") -> None:
    dv = DataValidation(
        type="list",
        formula1=formula,
        allow_blank=True,
        showDropDown=False,
        showInputMessage=bool(prompt),
        promptTitle="Välj i listan",
        prompt=prompt,
    )
    dv.add(sqref)
    ws.add_data_validation(dv)


def ensure_listor_sheet(wb) -> openpyxl.worksheet.worksheet.Worksheet:
    name = "_Listor"
    if name in wb.sheetnames:
        ws = wb[name]
        ws.delete_rows(1, ws.max_row)
    else:
        ws = wb.create_sheet(name)
    ws["A1"] = "Kategori"
    ws["B1"] = "Valuta"
    ws["C1"] = "Transportör"
    ws["D1"] = "Leverantör"
    for i, cat in enumerate(CATEGORIES, start=2):
        ws.cell(i, 1, cat)
    for i, v in enumerate(VALUTA, start=2):
        ws.cell(i, 2, v)
    for i, t in enumerate(TRANSPORT, start=2):
        ws.cell(i, 3, t)
    lev = wb["Leverantörer"]
    row = 2
    for r in range(SUPPLIER_FIRST_ROW, SUPPLIER_LAST_ROW + 1):
        val = lev.cell(r, 1).value
        if val:
            ws.cell(row, 4, val)
            row += 1
    last_lev = row - 1
    ws.sheet_state = "hidden"
    return ws, last_lev


def define_names(wb, last_lev_row: int) -> None:
    wb.defined_names = openpyxl.workbook.defined_name.DefinedNameDict()
    wb.defined_names["ListaKategorier"] = DefinedName(
        "ListaKategorier", attr_text="'_Listor'!$A$2:$A$5"
    )
    wb.defined_names["ListaValuta"] = DefinedName(
        "ListaValuta", attr_text="'_Listor'!$B$2:$B$4"
    )
    wb.defined_names["ListaTransportorer"] = DefinedName(
        "ListaTransportorer", attr_text="'_Listor'!$C$2:$C$8"
    )
    wb.defined_names["ListaLeverantorer"] = DefinedName(
        "ListaLeverantorer", attr_text=f"'_Listor'!$D$2:$D${last_lev_row}"
    )


def unwrap_array_formulas(ws) -> int:
    n = 0
    for row in ws.iter_rows():
        for cell in row:
            if isinstance(cell.value, ArrayFormula):
                cell.value = cell.value.text
                n += 1
    return n


def normalize_b20(ov, lev) -> None:
    cur = ov["B20"].value
    if not cur or not isinstance(cur, str):
        return
    needle = cur.strip().lower()
    if not needle:
        return
    for r in range(SUPPLIER_FIRST_ROW, SUPPLIER_LAST_ROW + 1):
        name = lev.cell(r, 1).value
        if name and needle in str(name).lower():
            ov["B20"] = name
            return


def remove_embedded_quick_buttons(ws) -> None:
    """Google Sheets export images — not real Excel buttons."""
    ws._images.clear()


def add_overview_navigation(ws) -> None:
    ws["A3"] = "Gå till:"
    nav_fill = PatternFill("solid", fgColor="2E5C8A")
    nav_font = Font(color="FFFFFF", bold=True, size=11)
    for col, (label, sheet, anchor) in enumerate(NAV_LINKS, start=2):
        cell = ws.cell(3, col)
        cell.value = label
        cell.hyperlink = f"#'{sheet}'!{anchor}"
        cell.font = nav_font
        cell.fill = nav_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[3].height = 24


def fix_overview_copy_and_metrics(ws) -> None:
    subtitle = ws["A2"].value
    if subtitle and isinstance(subtitle, str) and "45" in subtitle:
        ws["A2"] = subtitle.replace("alla 45 leverantörer", "indexerade poster")
    ws["A7"] = (
        f"=COUNTA('Leverantörer'!A{SUPPLIER_FIRST_ROW}:A{SUPPLIER_LAST_ROW})"
    )
    ws["D7"] = f"=COUNTA('_Sökindex'!$B$3:$B${SEARCH_INDEX_LAST_ROW})"
    ws["E6"] = "LÖSENORD (EXCEL)"
    ws["E7"] = (
        "I Excel: använd dolt valv om du delar filen. "
        "Pop-up-PIN och Ctrl+Z-skydd finns bara i Google Sheets (Installation)."
    )


def hide_sensitive_sheets(wb) -> None:
    for name in ("_Lösenordsvalv", "_Sökindex"):
        if name in wb.sheetnames:
            wb[name].sheet_state = "veryHidden"


def add_excel_note_on_installation(wb) -> None:
    name = "Installation Lås (1 min)"
    if name not in wb.sheetnames:
        return
    ins = wb[name]
    ins.insert_rows(1, amount=3)
    ins["A1"] = "OBS — DEN HÄR FILEN ÄR .XLSX (EXCEL / DESKTOP)"
    ins["A2"] = (
        "Stegen nedan (Pop-up, menyn Lösenordslås, Apps Script) gäller endast om "
        "du flyttar arbetsboken till Google Kalkylark online."
    )
    ins["A3"] = (
        "I Excel: rullgardiner, sök och flikar fungerar. Lösenordskolumnen är "
        "maskerad tills valvet är upplåst (timer fungerar inte utan skript)."
    )


def pick_source_xlsx() -> Path:
    if SRC_V6.exists():
        return SRC_V6
    if SRC_V5.exists():
        return SRC_V5
    raise FileNotFoundError(f"Saknar v5/v6 i {DOWNLOADS}")


def main() -> int:
    try:
        src = pick_source_xlsx()
    except FileNotFoundError as exc:
        print(exc, file=sys.stderr)
        return 1
    shutil.copy2(src, DST)
    wb = openpyxl.load_workbook(DST)

    _, last_lev = ensure_listor_sheet(wb)
    define_names(wb, last_lev)

    lev = wb["Leverantörer"]
    _clear_validations(lev)
    sq = f"B{SUPPLIER_FIRST_ROW}:B{SUPPLIER_LAST_ROW}"
    _add_list_dv(lev, sq, "=ListaKategorier", "Välj kategori")
    _add_list_dv(lev, f"H{SUPPLIER_FIRST_ROW}:H{SUPPLIER_LAST_ROW}", "=ListaValuta", "Välj valuta")
    _add_list_dv(lev, f"I{SUPPLIER_FIRST_ROW}:I{SUPPLIER_LAST_ROW}", "=ListaTransportorer", "Välj transportör")

    ov = wb["Översikt & Sök"]
    _clear_validations(ov)
    _add_list_dv(
        ov,
        "B20",
        "=ListaLeverantorer",
        "Välj leverantör — fraktkalkylatorn använder exakt namn.",
    )
    unwrap_array_formulas(ov)
    normalize_b20(ov, lev)
    if not ov["B20"].value:
        ov["B20"] = wb["_Listor"]["D2"].value

    remove_embedded_quick_buttons(ov)
    add_overview_navigation(ov)
    fix_overview_copy_and_metrics(ov)
    hide_sensitive_sheets(wb)
    add_excel_note_on_installation(wb)

    wb.active = wb.sheetnames.index("Översikt & Sök")
    wb.save(DST)
    print(f"Källa: {src}")
    print(f"Skapad: {DST}")
    print(f"Leverantörer i lista: {last_lev - 1}")
    print("v7: inga PNG-knappar, hyperlänksrad, dynamiskt antal poster, dolt valv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())