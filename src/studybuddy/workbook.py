"""Fill an instructor's spreadsheet without destroying the rest of it.

Excel homework almost always arrives as a TEMPLATE: a workbook the instructor
built, with the layout, the rubric, sometimes a pivot table or a chart already
in place, and blank cells for the student. The job is to fill those cells and
change nothing else.

The obvious approach -- openpyxl load, set a cell, save -- does not do that. It
rebuilds the whole package from the object model it understands, and anything
it does not understand is dropped SILENTLY. Measured on a workbook carrying an
injected pivot table and a customXml part: both were gone after a load/save
round trip that touched one unrelated cell, 18 parts in and 16 out, and the
result opened without complaint. A student would submit a gutted file and find
out at the grade.

So this does zip surgery instead. Every part of the original archive is copied
through byte-for-byte, except the one worksheet XML being edited, and inside
that only the specific cells change. What is not touched cannot be lost.

openpyxl is still the right tool for BUILDING a workbook from nothing -- there
is no original to preserve. This module is for the other case.
"""
from __future__ import annotations

import re
import shutil
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

# PARSING goes through defusedxml; SERIALISING stays on the stdlib, which
# is not a parser and has no entity behaviour to abuse. The template is
# whatever an instructor at whatever school uploaded, so a workbook
# carrying an external entity or a nested entity bomb is a file this tool
# will be handed sooner or later. defusedxml refuses both instead of
# reading /etc/passwd into a cell or hanging the nightly run.
from defusedxml.ElementTree import fromstring as safe_fromstring

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_CELL = re.compile(r"^([A-Z]+)([0-9]+)$")


class WorkbookError(RuntimeError):
    """The file is not a workbook this can safely edit."""


def _col_index(letters: str) -> int:
    """`A` -> 1, `AA` -> 27. Cells must be written in column order or Excel
    reports the file as corrupt and offers to repair it."""
    n = 0
    for ch in letters:
        n = n * 26 + (ord(ch) - 64)
    return n


def parse_ref(ref: str) -> tuple[str, int]:
    ref = ref.strip().upper().replace("$", "")
    found = _CELL.match(ref)
    if not found:
        raise WorkbookError(f"{ref!r} is not a cell reference like B8")
    return found.group(1), int(found.group(2))


def sheet_parts(path: Path) -> dict[str, str]:
    """Sheet NAME -> the archive part holding it.

    Resolved through workbook.xml.rels rather than assuming sheet1.xml is the
    first tab. Excel does not renumber the files when tabs are reordered or
    deleted, so a workbook whose first tab is sheet3.xml is ordinary, and
    guessing writes the answers into the wrong sheet.
    """
    with zipfile.ZipFile(path) as z:
        book = safe_fromstring(z.read("xl/workbook.xml"))
        rels = safe_fromstring(z.read("xl/_rels/workbook.xml.rels"))
    target = {r.get("Id"): r.get("Target") for r in rels}
    out: dict[str, str] = {}
    for sheet in book.iter(f"{{{NS}}}sheet"):
        rid = sheet.get(f"{{{REL_NS}}}id")
        part = target.get(rid or "")
        if not part:
            continue
        part = part.lstrip("/")
        out[sheet.get("name") or ""] = part if part.startswith("xl/") else f"xl/{part}"
    return out


def _set_cell(sheet_data: ET.Element, ref: str, value: str) -> None:
    """Write one cell, creating its row and cell if absent.

    A leading `=` is stored as a formula; anything else numeric as a number.
    Text is written INLINE rather than through sharedStrings.xml, because
    appending to that table means renumbering indices the untouched parts of
    the file still point at -- the exact class of damage this module exists to
    avoid.
    """
    col, row_n = parse_ref(ref)
    rows = {int(r.get("r") or 0): r for r in sheet_data.findall(f"{{{NS}}}row")}
    row = rows.get(row_n)
    if row is None:
        row = ET.Element(f"{{{NS}}}row", {"r": str(row_n)})
        after = [n for n in sorted(rows) if n < row_n]
        index = (list(sheet_data).index(rows[after[-1]]) + 1) if after else 0
        sheet_data.insert(index, row)

    cell = None
    for c in row.findall(f"{{{NS}}}c"):
        if (c.get("r") or "").upper() == f"{col}{row_n}":
            cell = c
            break
    if cell is None:
        cell = ET.Element(f"{{{NS}}}c", {"r": f"{col}{row_n}"})
        # Column order matters to Excel; out of order it calls the file corrupt.
        before = [c for c in row.findall(f"{{{NS}}}c")
                  if _col_index(parse_ref(c.get("r") or "A1")[0]) < _col_index(col)]
        row.insert(len(before), cell)

    for child in list(cell):
        cell.remove(child)
    cell.attrib.pop("t", None)

    text = str(value)
    if text.startswith("="):
        # No cached <v>. Excel and Sheets both recompute on open; a stale
        # cached value beside a new formula is what shows a wrong number to a
        # grader who never opens the cell.
        ET.SubElement(cell, f"{{{NS}}}f").text = text[1:]
        return
    try:
        float(text)
        ET.SubElement(cell, f"{{{NS}}}v").text = text
    except ValueError:
        cell.set("t", "inlineStr")
        is_el = ET.SubElement(cell, f"{{{NS}}}is")
        ET.SubElement(is_el, f"{{{NS}}}t").text = text


def fill(src: Path, dst: Path, edits: dict[str, dict[str, str]]) -> int:
    """Write `edits` into a copy of `src`, preserving everything else.

    `edits` is {sheet name: {cell ref: value}}. A value beginning with `=` is a
    formula. Returns the number of cells written.

    Every archive part except the edited worksheets is copied byte-for-byte, so
    charts, pivot tables, validations, comments, styles and any part this code
    has never heard of arrive unchanged.
    """
    src, dst = Path(src), Path(dst)
    if not zipfile.is_zipfile(src):
        raise WorkbookError(f"{src.name} is not a .xlsx (an .xls is a different "
                            "format entirely and needs converting first)")
    parts = sheet_parts(src)
    unknown = [s for s in edits if s not in parts]
    if unknown:
        raise WorkbookError(
            f"no sheet named {unknown[0]!r}; this workbook has {sorted(parts)}")

    ET.register_namespace("", NS)
    rewritten: dict[str, bytes] = {}
    written = 0
    with zipfile.ZipFile(src) as z:
        for sheet, cells in edits.items():
            part = parts[sheet]
            tree = safe_fromstring(z.read(part))
            data = tree.find(f"{{{NS}}}sheetData")
            if data is None:
                raise WorkbookError(f"sheet {sheet!r} has no sheetData")
            for ref, value in cells.items():
                _set_cell(data, ref, value)
                written += 1
            rewritten[part] = ET.tostring(tree, xml_declaration=True,
                                          encoding="UTF-8")

    with zipfile.ZipFile(src) as zin, \
            zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            # Copied by NAME from the original list, so a part this code does
            # not model still lands in the output.
            zout.writestr(item, rewritten.get(item.filename, zin.read(item.filename)))
    return written


def blanks(path: Path, sheet: str) -> list[str]:
    """Cells that exist but hold nothing -- where a template wants an answer.

    An instructor marks the answer space by styling an empty cell, so it is
    present in the XML with a style and no value. A cell that was never touched
    is absent entirely and is not offered here.
    """
    parts = sheet_parts(path)
    if sheet not in parts:
        raise WorkbookError(f"no sheet named {sheet!r}")
    out: list[str] = []
    with zipfile.ZipFile(path) as z:
        tree = safe_fromstring(z.read(parts[sheet]))
    data = tree.find(f"{{{NS}}}sheetData")
    for cell in (data.iter(f"{{{NS}}}c") if data is not None else []):
        if len(cell) == 0 and cell.get("r"):
            out.append(cell.get("r"))
    return out


def copy_unchanged(src: Path, dst: Path) -> None:
    """A workbook that needs no edits still has to reach Drive."""
    shutil.copyfile(src, dst)
