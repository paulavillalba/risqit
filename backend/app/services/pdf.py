"""Server-side PDF reports (contract 2.4.0), with reportlab.

Layout: logo and title, a block with the filters, who generated it and when, then the table
(header row repeated on every page, zebra rows, cells that wrap). A4, landscape when the table
has more than 7 columns. Footer on every page: report title and "Página X de Y".
"""

import io
from datetime import datetime
from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.platypus.flowables import KeepTogether

from app.services.export import PDF_MAX_ROWS, Report, safe_cell
from app.timefmt import fmt_datetime

LOGO = Path(__file__).resolve().parents[1] / "assets" / "risqit-logo.png"
NAVY = colors.HexColor("#0B1024")
NAVY_800 = colors.HexColor("#1A2150")
VIOLET = colors.HexColor("#6D28D9")
MUTED = colors.HexColor("#464C6E")
BORDER = colors.HexColor("#CFCBE6")
ZEBRA = colors.HexColor("#F6F5FF")

BASE = ParagraphStyle("base", fontName="Helvetica", fontSize=8.5, leading=10.5, textColor=NAVY)
CELL = ParagraphStyle("cell", parent=BASE, fontSize=7.8, leading=9.4)
CELL_NUM = ParagraphStyle("num", parent=CELL, alignment=2)
HEAD = ParagraphStyle("head", parent=CELL, fontName="Helvetica-Bold", textColor=colors.white)
TITLE = ParagraphStyle(
    "title", parent=BASE, fontName="Helvetica-Bold", fontSize=16, leading=20, textColor=NAVY
)
META = ParagraphStyle("meta", parent=BASE, fontSize=8.5, leading=11, textColor=MUTED)
NOTE = ParagraphStyle("note", parent=META, fontName="Helvetica-Oblique")


def _clean(text: str) -> str:
    """Escape for Paragraph markup and keep to what the standard PDF fonts can draw
    (WinAnsi): the few symbols outside it get a plain equivalent."""
    replacements = {"≥": ">=", "≤": "<=", "π": "pi", "→": "->", " ": " ", " ": " "}
    for a, b in replacements.items():
        text = text.replace(a, b)
    text = text.encode("cp1252", errors="replace").decode("cp1252")
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _is_num(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _cell_text(value: Any, places: int | None) -> str:
    text = safe_cell(value, places)
    # The CSV-injection apostrophe is not needed in a PDF.
    if text.startswith("'") and isinstance(value, str) and not value.startswith("'"):
        text = text[1:]
    return text


class _NumberedCanvas(canvas.Canvas):
    """Two passes so the footer can say "Página X de Y"."""

    def __init__(self, *args, footer: str = "", **kwargs):
        super().__init__(*args, **kwargs)
        self._saved: list[dict] = []
        self._footer = footer

    def showPage(self):  # noqa: N802 (reportlab API)
        self._saved.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._saved)
        for state in self._saved:
            self.__dict__.update(state)
            self._draw_footer(total)
            super().showPage()
        super().save()

    def _draw_footer(self, total: int) -> None:
        width, _ = self._pagesize
        self.setFont("Helvetica", 7.5)
        self.setFillColor(MUTED)
        self.setStrokeColor(BORDER)
        self.line(15 * mm, 12 * mm, width - 15 * mm, 12 * mm)
        self.drawString(15 * mm, 8 * mm, _clean(self._footer).replace("&amp;", "&"))
        self.drawRightString(width - 15 * mm, 8 * mm, f"Página {self._pageNumber} de {total}")


def _widths(report: Report, cols: list[int], rows: list[list[str]], usable: float) -> list[float]:
    """Column widths from the content: never narrower than the longest word (so words do not
    break in the middle), and the remaining space shared in proportion to the full text."""
    pad = 9.0
    mins, naturals = [], []
    for k, i in enumerate(cols):
        head = report.columns[i]
        cells = [r[k] for r in rows[:400]]
        words = [w for t in cells for w in t.split()] or [""]
        head_words = head.split() or [""]
        min_w = max(
            max(stringWidth(w, "Helvetica-Bold", HEAD.fontSize) for w in head_words),
            max(stringWidth(w, "Helvetica", CELL.fontSize) for w in words),
        )
        natural = max(
            stringWidth(head, "Helvetica-Bold", HEAD.fontSize) * 0.6,
            max((stringWidth(t, "Helvetica", CELL.fontSize) for t in cells), default=0),
        )
        mins.append(min_w + pad)
        naturals.append(min(max(natural + pad, min_w + pad), 200.0))
    if sum(naturals) <= usable:
        return [usable * n / sum(naturals) for n in naturals]
    if sum(mins) >= usable:
        return [usable * m / sum(mins) for m in mins]
    extra = usable - sum(mins)
    slack = [n - m for n, m in zip(naturals, mins, strict=True)]
    total = sum(slack) or 1.0
    return [m + extra * sl / total for m, sl in zip(mins, slack, strict=True)]


def render(report: Report, *, generated_by: str, generated_at: datetime) -> bytes:
    cols = report.pdf_columns
    if cols is None:
        cols = list(range(len(report.columns)))
    wide = len(cols) > 7
    pagesize = landscape(A4) if wide else A4
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=pagesize,
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        topMargin=14 * mm,
        bottomMargin=18 * mm,
        title=f"RisQit · {report.title}",
        author=generated_by,
        creator="RisQit",
    )
    usable = pagesize[0] - 30 * mm
    story: list = []

    logo = Image(str(LOGO), width=46 * mm, height=46 * mm * 240 / 1104)
    logo.hAlign = "LEFT"
    story += [logo, Spacer(1, 4 * mm), Paragraph(_clean(report.title), TITLE), Spacer(1, 2 * mm)]
    meta = [
        f"<b>Generado por:</b> {_clean(generated_by)}",
        f"<b>Fecha:</b> {fmt_datetime(generated_at)} (hora de Argentina)",
    ]
    filters = "; ".join(f"{_clean(k)}: {_clean(v)}" for k, v in report.filters) or "ninguno"
    meta.append(f"<b>Filtros:</b> {filters}")
    total = len(report.rows)
    shown = report.rows[:PDF_MAX_ROWS]
    count = f"<b>Filas:</b> {total:,}".replace(",", ".")
    if total > len(shown):
        count += f" (se muestran las primeras {len(shown):,}; el CSV tiene todas)".replace(",", ".")
    meta.append(count)
    story += [Paragraph(m, META) for m in meta]
    story += [Paragraph(_clean(n), NOTE) for n in report.notes]
    story.append(Spacer(1, 5 * mm))

    texts = [[_cell_text(row[i], report.decimals.get(i)) for i in cols] for row in shown]
    numeric = [
        all(_is_num(row[i]) or row[i] is None for row in shown[:200])
        and any(_is_num(row[i]) for row in shown[:200])
        for i in cols
    ]
    header = [Paragraph(_clean(report.columns[i]), HEAD) for i in cols]
    body = [
        [Paragraph(_clean(t), CELL_NUM if numeric[k] else CELL) for k, t in enumerate(r)]
        for r in texts
    ]
    if not body:
        story.append(Paragraph("No hay filas para los filtros elegidos.", META))
    else:
        table = Table([header, *body], colWidths=_widths(report, cols, texts, usable), repeatRows=1)
        style = [
            ("BACKGROUND", (0, 0), (-1, 0), NAVY_800),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LINEBELOW", (0, 0), (-1, -1), 0.25, BORDER),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ]
        style += [("BACKGROUND", (0, r), (-1, r), ZEBRA) for r in range(2, len(body) + 1, 2)]
        table.setStyle(TableStyle(style))
        story.append(table)
    story.append(KeepTogether([Spacer(1, 4 * mm)]))
    footer = f"RisQit · {report.title}"
    doc.build(story, canvasmaker=lambda *a, **k: _NumberedCanvas(*a, footer=footer, **k))
    return buffer.getvalue()
