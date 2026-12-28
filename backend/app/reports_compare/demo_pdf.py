"""Build FICTIONAL lab report PDFs for demos and tests.

Every page carries "FICTIONAL DEMO DATA". No real laboratory, hospital, clinician or logo is used, and the report
contains no diagnosis, interpretation or advice - only test names, values, units and (optionally) a printed range.
Requires fpdf2 (a development dependency); imported lazily so the API never needs it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

BANNER = "FICTIONAL DEMO DATA - not a real person or laboratory"
LAB_NAME = "Example Demo Laboratory (fictional)"


@dataclass(frozen=True)
class Row:
    test: str
    value: str
    unit: str
    reference: str = ""  # printed reference range; empty = none printed


def make_lab_report_pdf(
    patient_label: str,
    collected: str | None,
    rows: list[Row],
    reported: str | None = "28/12/2026 14:30",
    printed: str | None = "28/12/2026 15:05",
    report_id: str = "DEMO-0001",
    extra_lines: list[str] | None = None,
) -> bytes:
    """``collected`` / ``reported`` / ``printed`` are DD/MM/YYYY HH:MM strings printed as given (None = omitted)."""
    from fpdf import FPDF

    class _PDF(FPDF):
        def header(self) -> None:
            self.set_font("Helvetica", style="B", size=10)
            self.set_text_color(180, 0, 0)
            self.cell(0, 6, BANNER, align="C")
            self.ln(8)
            self.set_text_color(0, 0, 0)

        def footer(self) -> None:
            self.set_y(-12)
            self.set_font("Helvetica", size=8)
            self.cell(0, 6, f"{BANNER} - page {self.page_no()}", align="C")

    pdf = _PDF()
    pdf.set_creation_date(datetime(2026, 1, 1, tzinfo=UTC))  # identical inputs -> identical bytes
    pdf.set_title(f"Fictional lab report {report_id}")
    pdf.add_page()
    pdf.set_font("Helvetica", style="B", size=14)
    pdf.cell(0, 8, LAB_NAME)
    pdf.ln(10)
    pdf.set_font("Helvetica", size=10)
    lines = [f"Patient: {patient_label}", f"Report ID: {report_id}"]
    if collected:
        lines.append(f"Sample collected: {collected}")
    if reported:
        lines.append(f"Reported: {reported}")
    if printed:
        lines.append(f"Printed: {printed}")
    for line in lines + (extra_lines or []):
        pdf.cell(0, 6, line)
        pdf.ln(6)
    pdf.ln(4)
    pdf.set_font("Helvetica", style="B", size=10)
    widths = (70, 30, 30, 50)
    for w, h in zip(widths, ("Test", "Result", "Unit", "Reference range"), strict=True):
        pdf.cell(w, 7, h, border="B")
    pdf.ln(8)
    pdf.set_font("Helvetica", size=10)
    for r in rows:
        for w, cell in zip(widths, (r.test, r.value, r.unit, r.reference), strict=True):
            pdf.cell(w, 7, cell)
        pdf.ln(7)
    pdf.ln(6)
    pdf.set_font("Helvetica", style="I", size=9)
    pdf.multi_cell(0, 5, "This fictional report was generated for software testing. It contains no interpretation.")
    return bytes(pdf.output())
