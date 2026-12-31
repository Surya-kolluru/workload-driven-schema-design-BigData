"""Native python-docx builder for the monochrome A4 25-page Review 1 report.

Constructs D:\\PROJECTS\\BigData\\Review 1 Submission\\Big_Data_Case_Study_Review_1_FINAL.docx
using verified facts from loader.py and natural academic content from
review1_final_content.py, then invokes Microsoft Word COM to update fields
(including Table of Contents and PAGE fields) and export the final PDF.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Mm, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.delivery.loader import load_all_verified_facts
from scripts.delivery.review1_final_content import (
    build_final_review1_content,
)

REVIEW1_DIR = ROOT / "Review 1 Submission"
FIGURES_DIR = REVIEW1_DIR / "figures"
PROJECT_FIGURES_DIR = ROOT / "final_delivery" / "figures"
FINAL_DOCX = REVIEW1_DIR / "Big_Data_Case_Study_Review_1_FINAL.docx"
FINAL_PDF = REVIEW1_DIR / "Big_Data_Case_Study_Review_1_FINAL.pdf"
WORD_EXE = Path(r"C:\Program Files\Microsoft Office\root\Office16\WINWORD.EXE")

BLACK = RGBColor(0x00, 0x00, 0x00)
MAX_CONTENT_WIDTH_IN = 6.20


def _set_run_font(
    run: Any,
    *,
    size_pt: float = 12.0,
    bold: bool = False,
    italic: bool = False,
    underline: bool = False,
) -> None:
    """Apply monochrome Times New Roman styling to a run."""
    run.font.name = "Times New Roman"
    run.font.size = Pt(size_pt)
    run.bold = bold
    run.italic = italic
    run.underline = underline
    run.font.color.rgb = BLACK
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rfonts.set(qn(attr), "Times New Roman")


def _configure_style_rfonts(style_el: Any, size_half_pt: int, *, bold: bool = False, underline: bool = False) -> None:
    """Configure XML rPr on a built-in Word style element strictly in black."""
    rpr = style_el.find(qn("w:rPr"))
    if rpr is None:
        rpr = OxmlElement("w:rPr")
        style_el.append(rpr)
    for tag in ("w:rFonts", "w:color", "w:sz", "w:szCs", "w:b", "w:bCs", "w:u", "w:i"):
        existing = rpr.find(qn(tag))
        if existing is not None:
            rpr.remove(existing)
    rfonts = OxmlElement("w:rFonts")
    for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rfonts.set(qn(attr), "Times New Roman")
    rpr.append(rfonts)
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "000000")
    rpr.append(color)
    sz = OxmlElement("w:sz")
    sz.set(qn("w:val"), str(size_half_pt))
    rpr.append(sz)
    szcs = OxmlElement("w:szCs")
    szcs.set(qn(attr := "w:val"), str(size_half_pt))
    rpr.append(szcs)
    if bold:
        rpr.append(OxmlElement("w:b"))
        rpr.append(OxmlElement("w:bCs"))
    if underline:
        u = OxmlElement("w:u")
        u.set(qn("w:val"), "single")
        rpr.append(u)


def _ensure_character_style(doc: Document, style_id: str, name: str) -> None:
    """Ensure Hyperlink / FollowedHyperlink styles are strictly black & underlined."""
    styles_el = doc.styles.element
    target = None
    for st in styles_el.findall(qn("w:style")):
        if st.get(qn("w:styleId")) == style_id:
            target = st
            break
    if target is None:
        target = parse_xml(
            f'<w:style {nsdecls("w")} w:type="character" w:styleId="{style_id}">'
            f'<w:name w:val="{name}"/>'
            f"<w:basedOn w:val=\"DefaultParagraphFont\"/>"
            f"<w:unhideWhenUsed/>"
            f"</w:style>"
        )
        styles_el.append(target)
    _configure_style_rfonts(target, size_half_pt=24, bold=False, underline=True)


def _ensure_toc_style(doc: Document, level: int) -> None:
    """Ensure TOC 1..3 styles use black Times New Roman without blue tints."""
    style_id = f"TOC{level}"
    name = f"toc {level}"
    styles_el = doc.styles.element
    target = None
    for st in styles_el.findall(qn("w:style")):
        if st.get(qn("w:styleId")) == style_id:
            target = st
            break
    if target is None:
        target = parse_xml(
            f'<w:style {nsdecls("w")} w:type="paragraph" w:styleId="{style_id}">'
            f'<w:name w:val="{name}"/>'
            f'<w:basedOn w:val="Normal"/>'
            f"</w:style>"
        )
        styles_el.append(target)
    ppr = target.find(qn("w:pPr"))
    if ppr is None:
        ppr = OxmlElement("w:pPr")
        target.append(ppr)
    for tag in ("w:spacing", "w:ind"):
        old = ppr.find(qn(tag))
        if old is not None:
            ppr.remove(old)
    spacing = OxmlElement("w:spacing")
    spacing.set(qn("w:before"), "40" if level == 1 else "10")
    spacing.set(qn("w:after"), "40" if level == 1 else "20")
    spacing.set(qn("w:line"), "260")
    spacing.set(qn("w:lineRule"), "auto")
    ppr.append(spacing)
    if level > 1:
        ind = OxmlElement("w:ind")
        ind.set(qn("w:left"), str((level - 1) * 320))
        ppr.append(ind)
    half_pt = {1: 23, 2: 22, 3: 21}[level]
    _configure_style_rfonts(target, size_half_pt=half_pt, bold=(level == 1), underline=False)


def _scrub_template_colors(doc: Document) -> None:
    """Force every built-in style color/fill in styles.xml to monochrome values."""
    styles_el = doc.styles.element
    for node in styles_el.iter():
        for attr in ("color", "themeColor", "themeTint", "themeShade", "fill", "themeFill", "themeFillTint", "themeFillShade"):
            q_attr = qn(f"w:{attr}")
            if q_attr not in node.attrib:
                continue
            tag_local = node.tag.split("}")[-1]
            if attr in ("themeColor", "themeTint", "themeShade", "themeFill", "themeFillTint", "themeFillShade"):
                del node.attrib[q_attr]
            elif attr == "fill":
                val = node.attrib[q_attr].upper()
                if val not in ("000000", "EFEFEF", "FFFFFF", "AUTO"):
                    node.attrib[q_attr] = "EFEFEF"
            elif attr == "color":
                val = node.attrib[q_attr].upper()
                if tag_local == "shd":
                    node.attrib[q_attr] = "auto"
                elif val not in ("000000", "FFFFFF", "AUTO"):
                    node.attrib[q_attr] = "000000"


def _configure_styles(doc: Document) -> None:
    """Configure document-wide monochrome A4 Times New Roman styles."""
    _scrub_template_colors(doc)
    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(12)
    normal.font.color.rgb = BLACK
    normal.paragraph_format.line_spacing = 1.15
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(5.5)
    normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    _configure_style_rfonts(normal.element, size_half_pt=24, bold=False)

    heading_specs = {
        "Heading 1": (15.0, 14, 6),
        "Heading 2": (13.0, 10, 4),
        "Heading 3": (12.0, 8, 3),
    }
    for sname, (pt_size, sb, sa) in heading_specs.items():
        st = doc.styles[sname]
        st.font.name = "Times New Roman"
        st.font.size = Pt(pt_size)
        st.font.bold = True
        st.font.color.rgb = BLACK
        st.paragraph_format.space_before = Pt(sb)
        st.paragraph_format.space_after = Pt(sa)
        st.paragraph_format.line_spacing = 1.12
        st.paragraph_format.keep_with_next = True
        st.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
        _configure_style_rfonts(st.element, size_half_pt=int(pt_size * 2), bold=True)

    _ensure_character_style(doc, "Hyperlink", "Hyperlink")
    _ensure_character_style(doc, "FollowedHyperlink", "FollowedHyperlink")
    for lvl in (1, 2, 3):
        _ensure_toc_style(doc, lvl)


def _set_paragraph_bottom_border(paragraph: Any, *, sz: str = "6") -> None:
    """Add a clean monochrome horizontal border beneath a paragraph."""
    ppr = paragraph._p.get_or_add_pPr()
    pbdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), sz)
    bottom.set(qn("w:space"), "4")
    bottom.set(qn("w:color"), "000000")
    pbdr.append(bottom)
    ppr.append(pbdr)


def _set_paragraph_top_border(paragraph: Any, *, sz: str = "4") -> None:
    """Add a clean monochrome horizontal border above a paragraph (e.g. footer)."""
    ppr = paragraph._p.get_or_add_pPr()
    pbdr = OxmlElement("w:pBdr")
    top = OxmlElement("w:top")
    top.set(qn("w:val"), "single")
    top.set(qn("w:sz"), sz)
    top.set(qn("w:space"), "4")
    top.set(qn("w:color"), "000000")
    pbdr.append(top)
    ppr.append(pbdr)


def _add_field_run(paragraph: Any, instruction: str, placeholder: str, *, size_pt: float = 10.0, bold: bool = False) -> None:
    """Insert a native Word complex field (e.g. PAGE or TOC)."""
    r_begin = paragraph.add_run()
    _set_run_font(r_begin, size_pt=size_pt, bold=bold)
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    fld_begin.set(qn("w:dirty"), "true")
    r_begin._r.append(fld_begin)

    r_instr = paragraph.add_run()
    _set_run_font(r_instr, size_pt=size_pt, bold=bold)
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = f" {instruction} "
    r_instr._r.append(instr)

    r_sep = paragraph.add_run()
    _set_run_font(r_sep, size_pt=size_pt, bold=bold)
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    r_sep._r.append(fld_sep)

    r_text = paragraph.add_run(placeholder)
    _set_run_font(r_text, size_pt=size_pt, bold=bold)

    r_end = paragraph.add_run()
    _set_run_font(r_end, size_pt=size_pt, bold=bold)
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    r_end._r.append(fld_end)


def _add_hyperlink(paragraph: Any, url: str, label: str, *, size_pt: float = 10.5) -> None:
    """Append an external hyperlink strictly styled in monochrome black underlined text."""
    part = paragraph.part
    r_id = part.relate_to(
        url,
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
        is_external=True,
    )
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), r_id)

    new_run = OxmlElement("w:r")
    rpr = OxmlElement("w:rPr")
    rstyle = OxmlElement("w:rStyle")
    rstyle.set(qn("w:val"), "Hyperlink")
    rpr.append(rstyle)
    rfonts = OxmlElement("w:rFonts")
    for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rfonts.set(qn(attr), "Times New Roman")
    rpr.append(rfonts)
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "000000")
    rpr.append(color)
    u = OxmlElement("w:u")
    u.set(qn("w:val"), "single")
    rpr.append(u)
    sz = OxmlElement("w:sz")
    sz.set(qn("w:val"), str(int(size_pt * 2)))
    rpr.append(sz)
    szcs = OxmlElement("w:szCs")
    szcs.set(qn("w:val"), str(int(size_pt * 2)))
    rpr.append(szcs)
    new_run.append(rpr)

    t = OxmlElement("w:t")
    t.text = label
    new_run.append(t)
    hyperlink.append(new_run)
    paragraph._p.append(hyperlink)


def _setup_a4_and_footer(doc: Document) -> None:
    """Set A4 portrait dimensions, margins, and bare bottom-right page numbers."""
    section = doc.sections[0]
    section.page_width = Mm(210)
    section.page_height = Mm(297)
    section.left_margin = Mm(25.4)
    section.right_margin = Mm(25.4)
    section.top_margin = Mm(24.0)
    section.bottom_margin = Mm(24.0)
    section.header_distance = Mm(12.0)
    section.footer_distance = Mm(12.0)
    section.different_first_page_header_footer = True

    footer = section.footer
    fp = footer.paragraphs[0]
    fp.style = doc.styles["Normal"]
    fp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    fp.paragraph_format.space_before = Pt(0)
    fp.paragraph_format.space_after = Pt(0)
    _add_field_run(fp, "PAGE", "1", size_pt=10.5)


def _add_cover_page(doc: Document, cover: dict[str, Any]) -> None:
    """Build Page 1: formal monochrome academic cover page."""
    def centered_line(
        text: str,
        *,
        size_pt: float,
        bold: bool = False,
        italic: bool = False,
        before_pt: float = 0.0,
        after_pt: float = 4.0,
        bottom_border_sz: str | None = None,
    ) -> Any:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(before_pt)
        p.paragraph_format.space_after = Pt(after_pt)
        p.paragraph_format.line_spacing = 1.15
        r = p.add_run(text)
        _set_run_font(r, size_pt=size_pt, bold=bold, italic=italic)
        if bottom_border_sz:
            _set_paragraph_bottom_border(p, sz=bottom_border_sz)
        return p

    centered_line(cover["institution"], size_pt=15.0, bold=True, before_pt=6.0, after_pt=3.0)
    centered_line(cover["school"], size_pt=12.5, bold=True, after_pt=2.0)
    centered_line(cover["campus"], size_pt=11.5, after_pt=14.0, bottom_border_sz="8")

    centered_line(cover["course"], size_pt=13.5, bold=True, before_pt=24.0, after_pt=6.0)
    centered_line(cover["submission"], size_pt=13.0, bold=True, after_pt=28.0)

    centered_line("PROJECT TITLE", size_pt=11.0, bold=True, after_pt=8.0)
    centered_line(cover["title"], size_pt=17.0, bold=True, after_pt=24.0, bottom_border_sz="8")

    centered_line("Submitted by", size_pt=12.0, italic=True, before_pt=28.0, after_pt=10.0)
    for student in cover["students"]:
        centered_line(student, size_pt=12.5, bold=True, after_pt=5.0)

    centered_line("Under the Guidance of", size_pt=12.0, italic=True, before_pt=34.0, after_pt=10.0)
    centered_line(cover["faculty_name"], size_pt=13.0, bold=True, after_pt=4.0)
    centered_line(cover["faculty_role"], size_pt=11.5, after_pt=3.0)
    centered_line(cover["department"], size_pt=11.5, after_pt=3.0)
    centered_line(cover["college_line1"], size_pt=11.5, after_pt=2.0)
    centered_line(cover["college_line2"], size_pt=11.5, after_pt=36.0)

    centered_line(cover["month"], size_pt=12.5, bold=True, before_pt=30.0, after_pt=0.0, bottom_border_sz="6")


def _add_toc_page(doc: Document) -> None:
    """Build Page 2: monochrome native Word Table of Contents."""
    h = doc.add_paragraph()
    h.paragraph_format.page_break_before = True
    h.alignment = WD_ALIGN_PARAGRAPH.CENTER
    h.paragraph_format.space_before = Pt(4)
    h.paragraph_format.space_after = Pt(12)
    h.paragraph_format.keep_with_next = True
    r = h.add_run("TABLE OF CONTENTS")
    _set_run_font(r, size_pt=15.0, bold=True)
    _set_paragraph_bottom_border(h, sz="6")

    p_toc = doc.add_paragraph()
    p_toc.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p_toc.paragraph_format.space_before = Pt(0)
    p_toc.paragraph_format.space_after = Pt(6)
    _add_field_run(
        p_toc,
        'TOC \\o "1-3" \\h \\z \\u',
        "Table of Contents will be populated automatically by Microsoft Word.",
        size_pt=11.5,
    )


def _add_abstract_page(doc: Document, abstract_paras: list[str]) -> None:
    """Build Page 3: Abstract included in TOC as Heading 1."""
    h = doc.add_heading("ABSTRACT", level=1)
    h.paragraph_format.page_break_before = True
    h.alignment = WD_ALIGN_PARAGRAPH.LEFT
    for idx, text in enumerate(abstract_paras):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p.paragraph_format.space_after = Pt(8 if idx < len(abstract_paras) - 1 else 6)
        p.paragraph_format.line_spacing = 1.2
        r = p.add_run(text)
        _set_run_font(r, size_pt=12.0)


def _set_cell_borders(cell: Any, *, bottom_sz: str = "4", top_sz: str = "4") -> None:
    """Set crisp black monochrome borders on a table cell."""
    tc_pr = cell._tc.get_or_add_tcPr()
    borders = OxmlElement("w:tcBorders")
    for side, sz in (("top", top_sz), ("left", "4"), ("bottom", bottom_sz), ("right", "4")):
        edge = OxmlElement(f"w:{side}")
        edge.set(qn("w:val"), "single")
        edge.set(qn("w:sz"), sz)
        edge.set(qn("w:space"), "0")
        edge.set(qn("w:color"), "000000")
        borders.append(edge)
    tc_pr.append(borders)


def _set_cell_shading(cell: Any, fill_hex: str) -> None:
    """Apply neutral grayscale or white background fill to a table cell."""
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill_hex)
    tc_pr.append(shd)


def _set_cell_margins(cell: Any, *, top: int = 65, bottom: int = 65, left: int = 95, right: int = 95) -> None:
    """Set comfortable cell padding in dxa (twips)."""
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tc_mar.append(node)
    tc_pr.append(tc_mar)


def _render_table(doc: Document, tbl_spec: dict[str, Any]) -> None:
    """Render a monochrome table with repeating header, black borders, and cantSplit."""
    cap = doc.add_paragraph()
    cap.alignment = WD_ALIGN_PARAGRAPH.LEFT
    cap.paragraph_format.space_before = Pt(8)
    cap.paragraph_format.space_after = Pt(3)
    cap.paragraph_format.keep_with_next = True
    r_cap = cap.add_run(tbl_spec["caption"])
    _set_run_font(r_cap, size_pt=10.5, bold=True)

    headers: list[str] = tbl_spec["headers"]
    rows: list[list[Any]] = tbl_spec["rows"]
    raw_widths: list[float] = tbl_spec["widths"]
    total_w = sum(raw_widths)
    scale = (MAX_CONTENT_WIDTH_IN / total_w) if total_w > MAX_CONTENT_WIDTH_IN else 1.0
    widths_in = [w * scale for w in raw_widths]
    aligns: list[str] = tbl_spec["aligns"]

    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False

    # Fixed table layout and explicit tblGrid column widths so Word aligns borders cleanly
    tbl_pr = table._tbl.tblPr
    tbl_layout = OxmlElement("w:tblLayout")
    tbl_layout.set(qn("w:type"), "fixed")
    tbl_pr.append(tbl_layout)
    tbl_grid = table._tbl.tblGrid
    for gc in list(tbl_grid):
        tbl_grid.remove(gc)
    for w_in in widths_in:
        gc = OxmlElement("w:gridCol")
        gc.set(qn("w:w"), str(round(w_in * 1440)))
        tbl_grid.append(gc)

    # Header row
    hdr_row = table.rows[0]
    tr_pr = hdr_row._tr.get_or_add_trPr()
    tr_pr.append(OxmlElement("w:tblHeader"))
    tr_pr.append(OxmlElement("w:cantSplit"))
    for c_idx, h_text in enumerate(headers):
        cell = hdr_row.cells[c_idx]
        cell.width = Inches(widths_in[c_idx])
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        _set_cell_borders(cell, bottom_sz="8", top_sz="6")
        _set_cell_shading(cell, "EFEFEF")
        _set_cell_margins(cell, top=75, bottom=75, left=95, right=95)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT if aligns[c_idx] == "R" else WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1.08
        r = p.add_run(h_text)
        _set_run_font(r, size_pt=10.0, bold=True)

    # Body rows
    for r_idx, row_vals in enumerate(rows):
        row = table.rows[r_idx + 1]
        r_pr = row._tr.get_or_add_trPr()
        r_pr.append(OxmlElement("w:cantSplit"))
        bottom_sz = "6" if r_idx == len(rows) - 1 else "4"
        for c_idx, val in enumerate(row_vals):
            cell = row.cells[c_idx]
            cell.width = Inches(widths_in[c_idx])
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            _set_cell_borders(cell, bottom_sz=bottom_sz, top_sz="4")
            _set_cell_shading(cell, "FFFFFF")
            _set_cell_margins(cell, top=60, bottom=60, left=95, right=95)
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT if aligns[c_idx] == "R" else WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.08
            if isinstance(val, tuple):
                label, url = val
                _add_hyperlink(p, url, label, size_pt=9.5)
            else:
                r = p.add_run(str(val))
                _set_run_font(r, size_pt=9.5, bold=(c_idx == 0 and len(headers) <= 4 and "Row" in str(val)))

    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_before = Pt(0)
    spacer.paragraph_format.space_after = Pt(4)
    spacer.paragraph_format.line_spacing = 1.0


def _render_figure(doc: Document, fig_spec: dict[str, Any]) -> None:
    """Render centered PNG figure kept attached to its caption below."""
    img_path = FIGURES_DIR / fig_spec["file"]
    if not img_path.exists():
        img_path = PROJECT_FIGURES_DIR / fig_spec["file"]
    if not img_path.exists():
        raise FileNotFoundError(f"Missing figure image: {fig_spec['file']}")

    p_img = doc.add_paragraph()
    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img.paragraph_format.space_before = Pt(8)
    p_img.paragraph_format.space_after = Pt(3)
    p_img.paragraph_format.keep_with_next = True
    run_img = p_img.add_run()
    width_in = min(float(fig_spec["width_in"]), MAX_CONTENT_WIDTH_IN)
    run_img.add_picture(str(img_path), width=Inches(width_in))

    p_cap = doc.add_paragraph()
    p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_cap.paragraph_format.space_before = Pt(0)
    p_cap.paragraph_format.space_after = Pt(8)
    p_cap.paragraph_format.line_spacing = 1.12
    caption_text = str(fig_spec["caption"])
    if ":" in caption_text:
        head, tail = caption_text.split(":", 1)
        r1 = p_cap.add_run(f"{head}:")
        _set_run_font(r1, size_pt=10.0, bold=True)
        r2 = p_cap.add_run(tail)
        _set_run_font(r2, size_pt=10.0, italic=True)
    else:
        r_cap = p_cap.add_run(caption_text)
        _set_run_font(r_cap, size_pt=10.0, italic=True)


def _render_list(doc: Document, items: list[Any], *, ordered: bool) -> None:
    """Render monochrome bulleted or numbered list with crisp hanging indent."""
    has_urls = any(isinstance(it, tuple) and isinstance(it[1], tuple) for it in items)
    left_in = 0.42 if ordered else 0.34
    first_in = -0.30 if ordered else -0.18
    for idx, item in enumerate(items, start=1):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT if has_urls else WD_ALIGN_PARAGRAPH.JUSTIFY
        p.paragraph_format.left_indent = Inches(left_in)
        p.paragraph_format.first_line_indent = Inches(first_in)
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(3.0 if has_urls else 4.0)
        p.paragraph_format.line_spacing = 1.12 if has_urls else 1.15
        p.paragraph_format.tab_stops.clear_all()
        p.paragraph_format.tab_stops.add_tab_stop(Inches(left_in), WD_TAB_ALIGNMENT.LEFT)

        prefix = f"{idx}.\t" if ordered else "\u2022\t"
        r_pfx = p.add_run(prefix)
        _set_run_font(r_pfx, size_pt=12.0, bold=ordered)

        if isinstance(item, tuple):
            lead, body = item
            if lead:
                r_lead = p.add_run(f"{lead} ")
                _set_run_font(r_lead, size_pt=12.0, bold=True)
            if isinstance(body, tuple):
                text_part, url = body
                if text_part:
                    r_txt = p.add_run(f"{text_part} ")
                    _set_run_font(r_txt, size_pt=11.5)
                _add_hyperlink(p, url, url, size_pt=11.0)
            else:
                r_body = p.add_run(str(body))
                _set_run_font(r_body, size_pt=12.0)
        else:
            r_body = p.add_run(str(item))
            _set_run_font(r_body, size_pt=12.0)


def build_docx(content: dict[str, Any], out_docx: Path) -> None:
    """Assemble and save the complete A4 monochrome Review 1 Word document."""
    doc = Document()
    _configure_styles(doc)
    _setup_a4_and_footer(doc)

    _add_cover_page(doc, content["cover"])
    _add_toc_page(doc)
    _add_abstract_page(doc, content["abstract"])

    for sec in content["sections"]:
        h = doc.add_heading(sec["title"], level=int(sec.get("level", 1)))
        if sec.get("page_break_before", False):
            h.paragraph_format.page_break_before = True

        for block_type, payload in sec["blocks"]:
            if block_type == "h2":
                doc.add_heading(str(payload), level=2)
            elif block_type == "h3":
                doc.add_heading(str(payload), level=3)
            elif block_type == "p":
                p = doc.add_paragraph()
                p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                r = p.add_run(str(payload))
                _set_run_font(r, size_pt=12.0)
            elif block_type == "bullets":
                _render_list(doc, payload, ordered=False)
            elif block_type == "numbered":
                _render_list(doc, payload, ordered=True)
            elif block_type == "table":
                _render_table(doc, payload)
            elif block_type == "figure":
                _render_figure(doc, payload)
            else:
                raise ValueError(f"Unsupported block type: {block_type}")

    out_docx.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_docx))


def update_toc_and_export_pdf(docx_path: Path, pdf_path: Path) -> int:
    """Open DOCX in Word COM, update all fields and TOC, save DOCX, export PDF."""
    if not WORD_EXE.exists():
        raise FileNotFoundError(f"Microsoft Word not found at {WORD_EXE}")
    if pdf_path.exists():
        pdf_path.unlink()

    ps_script = f"""
$ErrorActionPreference = 'Stop'
$word = $null
$doc = $null
try {{
    $word = New-Object -ComObject Word.Application
    $word.Visible = $false
    $word.DisplayAlerts = 0
    $doc = $word.Documents.Open('{docx_path!s}')
    $doc.Fields.Update() | Out-Null
    foreach ($toc in $doc.TablesOfContents) {{
        $toc.Update()
    }}
    foreach ($sec in $doc.Sections) {{
        foreach ($ftr in $sec.Footers) {{
            $ftr.Range.Fields.Update() | Out-Null
        }}
    }}
    $doc.Repaginate()
    $pages = $doc.ComputeStatistics(2)
    $doc.Save()
    $doc.SaveAs2('{pdf_path!s}', 17)
    Write-Output "WORD_PAGES=$pages"
}} finally {{
    if ($doc -ne $null) {{ $doc.Close($false) }}
    if ($word -ne $null) {{ $word.Quit() }}
    [System.Runtime.InteropServices.Marshal]::ReleaseComObject($word) | Out-Null
}}
"""
    res = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
        capture_output=True,
        text=True,
        check=True,
        timeout=180,
    )
    pages = -1
    for line in res.stdout.splitlines():
        if line.startswith("WORD_PAGES="):
            pages = int(line.split("=", 1)[1].strip())
    return pages


def inspect_pdf_pages(pdf_path: Path) -> tuple[int, str]:
    """Read actual PDF page count and page size using pdfinfo."""
    pdfinfo = shutil.which("pdfinfo") or shutil.which("pdfinfo.exe")
    if not pdfinfo:
        return -1, "pdfinfo missing"
    res = subprocess.run(
        [pdfinfo, str(pdf_path)],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    pages = -1
    size = ""
    for line in res.stdout.splitlines():
        if line.startswith("Pages:"):
            pages = int(line.split(":", 1)[1].strip())
        elif line.startswith("Page size:"):
            size = line.split(":", 1)[1].strip()
    return pages, size


def main() -> None:
    facts = load_all_verified_facts()
    content = build_final_review1_content(facts)
    build_docx(content, FINAL_DOCX)
    word_pages = update_toc_and_export_pdf(FINAL_DOCX, FINAL_PDF)
    pdf_pages, pdf_size = inspect_pdf_pages(FINAL_PDF)
    print(f"DOCX_SAVED={FINAL_DOCX} bytes={os.path.getsize(FINAL_DOCX)}")
    print(f"PDF_SAVED={FINAL_PDF} bytes={os.path.getsize(FINAL_PDF)}")
    print(f"WORD_PAGES={word_pages} PDFINFO_PAGES={pdf_pages} PDF_SIZE={pdf_size}")


if __name__ == "__main__":
    main()
