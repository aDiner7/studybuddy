"""Filling an instructor's template without wrecking the rest of it.

The reason this module exists rather than a call to openpyxl: openpyxl rebuilds
the whole package from the object model it understands and drops what it does
not, SILENTLY. test_a_part_openpyxl_cannot_model_survives is the measurement,
kept as a test so the day someone simplifies this back to load-and-save it
fails instead of quietly shipping gutted workbooks.
"""
from __future__ import annotations

import zipfile

import pytest
from openpyxl import Workbook, load_workbook

from studybuddy.workbook import WorkbookError, blanks, fill, parse_ref, sheet_parts

PIVOT = (b'<?xml version="1.0"?><pivotTableDefinition '
         b'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
         b'name="PT1" cacheId="0"/>')


def template(tmp_path, name="template.xlsx"):
    """A workbook shaped like something an instructor hands out."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Data"
    ws["A1"], ws["B1"] = "Quarter", "Revenue"
    ws.merge_cells("E1:G1")
    for i, (q, r) in enumerate([("Q1", 100), ("Q2", 130)], start=2):
        ws[f"A{i}"], ws[f"B{i}"] = q, r
    ws["B8"] = None                      # the blank the student fills
    ws["B8"].number_format = "0.00"
    wb.create_sheet("Rubric")["A1"] = "Formulas, not values."
    path = tmp_path / name
    wb.save(path)
    return path


def with_unknown_part(tmp_path):
    """The template plus a part openpyxl has no model for, as a real Excel
    file would carry (pivot table, slicer, custom XML)."""
    src = template(tmp_path, "excel_like.xlsx")
    items = []
    with zipfile.ZipFile(src) as z:
        for n in z.namelist():
            d = z.read(n)
            if n == "[Content_Types].xml":
                d = d.replace(b"</Types>",
                              b'<Override PartName="/xl/pivotTables/pivotTable1.xml"'
                              b' ContentType="application/vnd.openxmlformats-'
                              b'officedocument.spreadsheetml.pivotTable+xml"/></Types>')
            items.append((n, d))
    with zipfile.ZipFile(src, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in items:
            z.writestr(n, d)
        z.writestr("xl/pivotTables/pivotTable1.xml", PIVOT)
    return src


# ------------------------------------------------------- the preservation case

def test_a_part_openpyxl_cannot_model_survives(tmp_path):
    """THE reason this module exists. Measured: an openpyxl load/save that
    touches one unrelated cell took an 18-part workbook to 16, dropping the
    pivot table and a customXml part, and the result opened without complaint.
    A student would submit a gutted file and learn about it at the grade."""
    src = with_unknown_part(tmp_path)
    out = tmp_path / "out.xlsx"
    fill(src, out, {"Data": {"B8": "=SUM(B2:B3)"}})
    assert "xl/pivotTables/pivotTable1.xml" in zipfile.ZipFile(out).namelist()


def test_openpyxl_really_does_destroy_it(tmp_path):
    """Pins the claim the docstring above rests on. If a future openpyxl
    preserves unknown parts, this fails and the simpler approach becomes
    available -- which is worth knowing rather than assuming forever."""
    src = with_unknown_part(tmp_path)
    out = tmp_path / "naive.xlsx"
    wb = load_workbook(src)
    wb["Data"]["B8"] = "=SUM(B2:B3)"
    wb.save(out)
    assert "xl/pivotTables/pivotTable1.xml" not in zipfile.ZipFile(out).namelist()


def test_every_untouched_part_is_byte_identical(tmp_path):
    """Not merely present -- unchanged. Styles, theme and drawing rels are
    where a rewrite does damage that still opens."""
    src = template(tmp_path)
    out = tmp_path / "out.xlsx"
    fill(src, out, {"Data": {"B8": "1"}})
    with zipfile.ZipFile(src) as a, zipfile.ZipFile(out) as b:
        changed = [n for n in a.namelist() if a.read(n) != b.read(n)]
    assert changed == ["xl/worksheets/sheet1.xml"]


# ------------------------------------------------------------ writing cells

def test_a_formula_is_written_as_a_formula(tmp_path):
    """What gets marked on a spreadsheet is usually the method. A number where
    a formula was asked for scores nothing however right it is."""
    src = template(tmp_path)
    out = tmp_path / "out.xlsx"
    fill(src, out, {"Data": {"B8": "=SUM(B2:B3)"}})
    assert load_workbook(out)["Data"]["B8"].value == "=SUM(B2:B3)"


def test_no_stale_cached_value_is_left_beside_a_new_formula(tmp_path):
    """Excel caches a formula's last result in <v>. Leaving the old one next to
    a new formula shows a wrong number to anyone who does not click the cell --
    which is how a grader reads a sheet."""
    src = template(tmp_path)
    out = tmp_path / "out.xlsx"
    fill(src, out, {"Data": {"B2": "=1+1"}})
    with zipfile.ZipFile(out) as z:
        sheet = z.read("xl/worksheets/sheet1.xml").decode()
    cell = sheet.split('r="B2"')[1].split("</c>")[0]
    assert "<f>" in cell and "<v>" not in cell


def test_numbers_and_text_are_both_written(tmp_path):
    src = template(tmp_path)
    out = tmp_path / "out.xlsx"
    fill(src, out, {"Data": {"B8": "42.5", "A8": "Yes"}})
    ws = load_workbook(out)["Data"]
    assert ws["B8"].value == 42.5
    assert ws["A8"].value == "Yes"


def test_text_does_not_go_through_sharedstrings(tmp_path):
    """Appending to sharedStrings.xml renumbers indices that untouched parts
    still point at -- the exact damage this module exists to avoid."""
    src = template(tmp_path)
    out = tmp_path / "out.xlsx"
    fill(src, out, {"Data": {"A8": "Yes"}})
    with zipfile.ZipFile(out) as z:
        assert 'inlineStr' in z.read("xl/worksheets/sheet1.xml").decode()


def test_a_cell_in_a_row_that_does_not_exist_yet(tmp_path):
    """Templates leave room below the data. Writing there must create the row,
    not fail and not corrupt the sheet."""
    src = template(tmp_path)
    out = tmp_path / "out.xlsx"
    fill(src, out, {"Data": {"A99": "late"}})
    assert load_workbook(out)["Data"]["A99"].value == "late"


def test_new_cells_land_in_column_order(tmp_path):
    """Excel calls a sheet corrupt and offers to repair it when a row's cells
    are out of order -- a dialog that makes a student distrust the whole file."""
    src = template(tmp_path)
    out = tmp_path / "out.xlsx"
    fill(src, out, {"Data": {"D3": "d", "B3": "b", "C3": "c"}})
    with zipfile.ZipFile(out) as z:
        sheet = z.read("xl/worksheets/sheet1.xml").decode()
    row = sheet.split('<row r="3"')[1].split("</row>")[0]
    # A3 is already there from the template, and the new cells must slot in
    # AROUND it rather than being appended after it.
    assert [r.split('"')[1] for r in row.split('<c r=')[1:]] == \
        ["A3", "B3", "C3", "D3"]


def test_an_existing_value_is_replaced_not_appended(tmp_path):
    src = template(tmp_path)
    out = tmp_path / "out.xlsx"
    fill(src, out, {"Data": {"B2": "999"}})
    assert load_workbook(out)["Data"]["B2"].value == 999


# ------------------------------------------------------------- the structure

def test_sheets_resolve_by_name_not_by_file_number(tmp_path):
    """Excel does not renumber sheetN.xml when tabs are reordered or deleted,
    so a workbook whose first tab is sheet3.xml is ordinary. Guessing writes
    the answers into the wrong sheet, which looks like a wrong answer."""
    assert sheet_parts(template(tmp_path)) == {
        "Data": "xl/worksheets/sheet1.xml",
        "Rubric": "xl/worksheets/sheet2.xml"}


def test_blank_styled_cells_are_reported_as_answer_spaces(tmp_path):
    """An instructor marks the answer space by styling an empty cell, so it is
    in the XML with a style and no value. A never-touched cell is absent."""
    assert blanks(template(tmp_path), "Data") == ["B8"]


# ------------------------------------------------------------- refusing junk

def test_a_wrong_sheet_name_says_which_sheets_exist(tmp_path):
    with pytest.raises(WorkbookError, match="Rubric"):
        fill(template(tmp_path), tmp_path / "o.xlsx", {"Sheet1": {"A1": "x"}})


def test_a_file_that_is_not_a_workbook_is_refused(tmp_path):
    """A .xls is a different format entirely, and students mislabel files."""
    bad = tmp_path / "old.xlsx"
    bad.write_bytes(b"\xd0\xcf\x11\xe0not a zip")
    with pytest.raises(WorkbookError, match="not a .xlsx"):
        fill(bad, tmp_path / "o.xlsx", {"Data": {"A1": "x"}})


def test_a_nonsense_cell_reference_is_refused(tmp_path):
    with pytest.raises(WorkbookError, match="cell reference"):
        fill(template(tmp_path), tmp_path / "o.xlsx", {"Data": {"banana": "x"}})


def test_refs_are_case_and_dollar_insensitive():
    """`$B$8` is what a student copies out of a prompt."""
    assert parse_ref("$b$8") == ("B", 8)


def test_an_entity_bomb_is_refused_not_expanded(tmp_path):
    """The template is whatever an instructor at whatever school uploaded.
    stdlib ElementTree expands nested entities and would hang the nightly run
    on a file that is only a few kilobytes on disk."""
    src = template(tmp_path)
    items = []
    with zipfile.ZipFile(src) as z:
        for n in z.namelist():
            items.append((n, z.read(n)))
    bomb = (b'<?xml version="1.0"?><!DOCTYPE t [<!ENTITY a "AAAAAAAAAA">'
            b'<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">'
            b'<!ENTITY c "&b;&b;&b;&b;&b;&b;&b;&b;&b;&b;">]>'
            b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml'
            b'/2006/main"><sheetData><row r="1"><c r="A1" t="inlineStr">'
            b'<is><t>&c;</t></is></c></row></sheetData></worksheet>')
    with zipfile.ZipFile(src, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in items:
            z.writestr(n, bomb if n == "xl/worksheets/sheet1.xml" else d)
    with pytest.raises(Exception) as caught:
        fill(src, tmp_path / "o.xlsx", {"Data": {"A2": "1"}})
    assert "Entities" in type(caught.value).__name__ or "entit" in str(caught.value).lower()
