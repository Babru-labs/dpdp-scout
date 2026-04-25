"""
PDF report generation for completed scans.

Uses xhtml2pdf (ReportLab-based) to convert a Jinja2-rendered HTML template
to PDF bytes. xhtml2pdf is a pure-Python renderer and has no native library
dependencies, making it reliable on both Windows (dev) and Linux (prod).
"""
import io
import logging
from datetime import datetime, timezone
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

logger = logging.getLogger(__name__)

TEMPLATE_DIR = Path(__file__).parent / "templates"

# Hex equivalents of the dashboard OKLCH grade colors (for PDF rendering).
GRADE_META = {
    "A": {"text": "#166534", "surface": "#dcfce7", "border": "#bbf7d0", "label": "Excellent"},
    "B": {"text": "#1d4ed8", "surface": "#dbeafe", "border": "#bfdbfe", "label": "Partially Compliant"},
    "C": {"text": "#a16207", "surface": "#fef9c3", "border": "#fde68a", "label": "Needs Attention"},
    "D": {"text": "#c2410c", "surface": "#ffedd5", "border": "#fed7aa", "label": "At Risk"},
    "F": {"text": "#b91c1c", "surface": "#fee2e2", "border": "#fecaca", "label": "Non-Compliant"},
}

SEVERITY_META = {
    "critical": {"text": "#b91c1c", "surface": "#fee2e2", "border": "#fecaca", "label": "Critical"},
    "high":     {"text": "#c2410c", "surface": "#ffedd5", "border": "#fed7aa", "label": "High"},
    "medium":   {"text": "#a16207", "surface": "#fef9c3", "border": "#fde68a", "label": "Medium"},
    "low":      {"text": "#1d4ed8", "surface": "#dbeafe", "border": "#bfdbfe", "label": "Low"},
}

SEVERITY_ORDER = ["critical", "high", "medium", "low"]


def _group_findings_by_store(findings: list[dict]) -> list[dict]:
    """Return findings grouped by store, ordered by store name."""
    store_map: dict[str, list[dict]] = {}
    for f in findings:
        store_map.setdefault(f["store"], []).append(f)
    return [{"store": s, "findings": rows} for s, rows in sorted(store_map.items())]


def generate_scan_pdf(scan: dict) -> bytes:
    """
    Render scan data to PDF bytes.

    ``scan`` is the dict produced by ``_serialize_scan()`` in main.py,
    augmented with ``connection_name`` and ``connection_region`` keys.
    """
    grade = scan["compliance_score"]["grade"]
    grade_meta = GRADE_META.get(grade, GRADE_META["B"])

    # Sort gaps: critical → high → medium → low
    sorted_gaps = sorted(
        scan["gaps"],
        key=lambda g: SEVERITY_ORDER.index(g["severity"])
        if g["severity"] in SEVERITY_ORDER
        else len(SEVERITY_ORDER),
    )

    grouped_findings = _group_findings_by_store(scan["findings"])

    generated_at = datetime.now(timezone.utc).strftime("%d %b %Y %H:%M UTC")

    # Format duration
    secs = int(scan.get("duration_seconds") or 0)
    duration_str = f"{secs}s" if secs < 60 else f"{secs // 60}m {secs % 60}s"

    env = Environment(
        loader=FileSystemLoader(str(TEMPLATE_DIR)),
        autoescape=select_autoescape(["html"]),
    )
    template = env.get_template("scan_report.html")
    html = template.render(
        scan=scan,
        grade_meta=grade_meta,
        sorted_gaps=sorted_gaps,
        grouped_findings=grouped_findings,
        severity_meta=SEVERITY_META,
        generated_at=generated_at,
        duration_str=duration_str,
        scan_id_short=scan["scan_id"][:8],
    )

    from xhtml2pdf import pisa  # imported here to keep startup fast when PDF not needed
    pdf_buffer = io.BytesIO()
    result = pisa.CreatePDF(io.StringIO(html), dest=pdf_buffer, encoding="utf-8")
    if result.err:
        raise RuntimeError(f"PDF generation error (xhtml2pdf code {result.err})")
    pdf_buffer.seek(0)
    return pdf_buffer.read()
