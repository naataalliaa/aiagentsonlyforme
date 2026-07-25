"""Additional real file formats beyond the PDF (agents/pdf_rendering.py) — Excel, Word,
and EPUB, plus a ZIP bundle combining everything into one delivery file. All local
libraries (openpyxl, python-docx, EbookLib, Python's built-in zipfile) — no paid API,
no extra per-call cost, so there's no budget/guardrail concern generating these.

Etsy's own digital-download upload accepts (per Etsy's seller help documentation, subject
to Etsy changing it): PDF, JPG, PNG, GIF, DOC/DOCX, XLS/XLSX, PPT/PPTX, EPUB, MP3, MP4,
MOV, WAV, ZIP — up to 5 files per listing. This module covers everything text/document/
spreadsheet-shaped from that list; audio/video formats are still out of scope (no
audio/video generation exists anywhere in this platform).
"""
import io
import zipfile

from docx import Document
from docx.shared import Pt, RGBColor
from ebooklib import epub
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from core.color_utils import pick_readable_accent

_DEFAULT_ACCENT_HEX = "2A5C8A"


def render_excel(title: str, sections: list[str], color_palette: list[str] | None = None) -> bytes:
    """A straightforward text-to-spreadsheet transfer — the same content as the PDF, in
    an editable sheet (one row per section) rather than smart field-mapped cells. Good
    enough for a buyer who wants to type directly into a copy rather than print it;
    it does not attempt to detect blank-fill patterns and turn them into input cells.
    """
    accent = pick_readable_accent(color_palette, _DEFAULT_ACCENT_HEX)

    wb = Workbook()
    ws = wb.active
    ws.title = "Content"

    ws.merge_cells("A1:B1")
    title_cell = ws["A1"]
    title_cell.value = title
    title_cell.font = Font(size=16, bold=True, color="FFFFFF")
    title_cell.fill = PatternFill(start_color=accent, end_color=accent, fill_type="solid")
    title_cell.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 30

    ws.column_dimensions["A"].width = 22
    ws.column_dimensions["B"].width = 90

    row = 3
    for i, section_text in enumerate(sections, start=1):
        lines = section_text.split("\n")
        label_cell = ws.cell(row=row, column=1, value=f"Section {i}")
        label_cell.font = Font(bold=True, color=accent)
        label_cell.alignment = Alignment(vertical="top")

        content_cell = ws.cell(row=row, column=2, value="\n".join(lines))
        content_cell.alignment = Alignment(wrap_text=True, vertical="top")
        ws.row_dimensions[row].height = min(18 * max(len(lines), 1), 200)
        row += 2

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def render_docx(title: str, sections: list[str], color_palette: list[str] | None = None) -> bytes:
    """A real, openable Word document — title + one heading/body block per section."""
    accent = pick_readable_accent(color_palette, _DEFAULT_ACCENT_HEX)
    accent_rgb = RGBColor(int(accent[0:2], 16), int(accent[2:4], 16), int(accent[4:6], 16))

    doc = Document()

    title_para = doc.add_heading(title, level=0)
    for run in title_para.runs:
        run.font.color.rgb = accent_rgb

    for i, section_text in enumerate(sections, start=1):
        lines = section_text.split("\n")
        header, body_lines = lines[0], lines[1:]

        heading = doc.add_heading(header, level=1)
        for run in heading.runs:
            run.font.color.rgb = accent_rgb

        for line in body_lines:
            para = doc.add_paragraph(line)
            for run in para.runs:
                run.font.size = Pt(11)

    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def render_epub(title: str, sections: list[str], author: str = "Digital Product Intelligence Platform") -> bytes:
    """A real, valid EPUB ebook — one chapter per content section."""
    book = epub.EpubBook()
    book.set_identifier(f"dpip-{abs(hash(title))}")
    book.set_title(title)
    book.set_language("en")
    book.add_author(author)

    chapters = []
    for i, section_text in enumerate(sections, start=1):
        lines = section_text.split("\n")
        header, body_lines = lines[0], lines[1:]
        body_html = "".join(f"<p>{line}</p>" for line in body_lines if line.strip())

        chapter = epub.EpubHtml(title=header, file_name=f"chap_{i}.xhtml", lang="en")
        chapter.content = f"<h1>{header}</h1>{body_html}"
        book.add_item(chapter)
        chapters.append(chapter)

    book.toc = tuple(chapters)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav"] + chapters

    buffer = io.BytesIO()
    # ebooklib only writes to a filesystem path, not a stream, so a temp file bridges
    # that — the caller only ever sees bytes, consistent with every other renderer here.
    import os
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".epub", delete=False) as tmp:
        tmp_path = tmp.name
    try:
        epub.write_epub(tmp_path, book)
        with open(tmp_path, "rb") as f:
            buffer.write(f.read())
    finally:
        os.remove(tmp_path)
    return buffer.getvalue()


def bundle_zip(files: dict[str, bytes]) -> bytes:
    """Bundles multiple generated files into one ZIP — the single-file delivery style
    many Etsy sellers use ("Printable Pack.zip") instead of uploading each format
    separately, even though Etsy also supports up to 5 separate files per listing.
    """
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for filename, content in files.items():
            zf.writestr(filename, content)
    return buffer.getvalue()
