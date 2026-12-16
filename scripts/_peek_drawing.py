import re
import zipfile
from pathlib import Path

p = Path(r"C:\Users\agrac\Downloads\Motoaction_Checklista_Leverantorer_Konton_v5.xlsx")
with zipfile.ZipFile(p) as z:
    xml = z.read("xl/drawings/drawing1.xml").decode("utf-8")
for m in re.finditer(r'name="([^"]+)"', xml):
    print("name", m.group(1))
print("hlink", "hlinkClick" in xml)
print(xml[:3000])