from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
NS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
NS = {"m": NS_MAIN, "r": NS_REL}
_CELL_RE = re.compile(r"^([A-Z]+)(\d+)$")


@dataclass(frozen=True)
class SheetData:
    name: str
    cells: dict[tuple[int, int], str]
    max_row: int
    max_col: int


def col_to_num(col: str) -> int:
    value = 0
    for char in col:
        value = value * 26 + (ord(char) - ord("A") + 1)
    return value


def split_ref(ref: str) -> tuple[int, int]:
    m = _CELL_RE.match(ref)
    if not m:
        raise ValueError(f"Referencia de celda no válida: {ref}")
    return int(m.group(2)), col_to_num(m.group(1))


def _shared_strings(z: ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in z.namelist():
        return []
    root = ET.fromstring(z.read("xl/sharedStrings.xml"))
    result: list[str] = []
    for si in root.findall(f"{{{NS_MAIN}}}si"):
        result.append("".join(t.text or "" for t in si.iter(f"{{{NS_MAIN}}}t")))
    return result


def _cell_value(cell: ET.Element, shared: list[str]) -> str:
    typ = cell.attrib.get("t")
    if typ == "inlineStr":
        return "".join(t.text or "" for t in cell.iter(f"{{{NS_MAIN}}}t"))
    v = cell.find(f"{{{NS_MAIN}}}v")
    if v is None or v.text is None:
        return ""
    if typ == "s":
        try:
            return shared[int(v.text)]
        except (ValueError, IndexError):
            return ""
    if typ == "b":
        return "TRUE" if v.text == "1" else "FALSE"
    return v.text


def read_xlsx(path: str | Path) -> list[SheetData]:
    path = Path(path)
    if path.suffix.lower() != ".xlsx":
        raise ValueError("El archivo seleccionado debe ser .xlsx")
    try:
        with ZipFile(path) as z:
            required = {"xl/workbook.xml", "xl/_rels/workbook.xml.rels"}
            if not required.issubset(z.namelist()):
                raise ValueError("El archivo no contiene una estructura XLSX válida")
            shared = _shared_strings(z)
            workbook = ET.fromstring(z.read("xl/workbook.xml"))
            rel_root = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
            relmap = {rel.attrib["Id"]: rel.attrib["Target"] for rel in rel_root.findall(f"{{{NS_PKG_REL}}}Relationship")}
            sheets: list[SheetData] = []
            sheets_node = workbook.find("m:sheets", NS)
            for sh in ([] if sheets_node is None else list(sheets_node)):
                name = sh.attrib.get("name", "Hoja")
                rid = sh.attrib.get(f"{{{NS_REL}}}id")
                if not rid or rid not in relmap:
                    continue
                target = relmap[rid].replace("\\", "/")
                if target.startswith("/"):
                    target = target.lstrip("/")
                elif not target.startswith("xl/"):
                    target = posixpath.normpath(posixpath.join("xl", target))
                if target not in z.namelist():
                    continue
                root = ET.fromstring(z.read(target))
                cells: dict[tuple[int, int], str] = {}
                max_row = 0
                max_col = 0
                for cell in root.findall(".//m:c", NS):
                    ref = cell.attrib.get("r")
                    if not ref:
                        continue
                    row, col = split_ref(ref)
                    cells[(row, col)] = _cell_value(cell, shared)
                    max_row = max(max_row, row)
                    max_col = max(max_col, col)
                sheets.append(SheetData(name, cells, max_row, max_col))
            if not sheets:
                raise ValueError("No se encontraron hojas legibles en el XLSX")
            return sheets
    except BadZipFile as exc:
        raise ValueError("El archivo seleccionado no es un XLSX válido") from exc
