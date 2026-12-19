"""Genuine CSV, Excel (.xlsx), and PDF (.pdf) report exporters (Step 5).

Uses only real aggregated database data returned by analytics_service.
Includes report title, UTC generation timestamp, active filters, KPI summary,
and tabular rows. Handles empty reports cleanly without fabricating rows.
"""
from __future__ import annotations

import csv
import html
import io
import re
from datetime import datetime, timezone
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

TEAL_HEX = "209F9A"
NAVY_HEX = "202B46"
CYAN_HEX = "DDF6F8"


def _fmt_val(v: Any) -> str:
    if v is None:
        return "N/A"
    if isinstance(v, bool):
        return "Yes" if v else "No"
    if isinstance(v, float):
        return f"{v:.1f}"
    return str(v)


def _build_report_bundle(
    overview: dict[str, Any],
    departments: dict[str, Any],
    zones: dict[str, Any],
    activities: dict[str, Any],
    ppe: dict[str, Any],
    incidents: dict[str, Any],
    *,
    section: str = "overview",
    filter_summary: str = "",
) -> dict[str, Any]:
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    dr = overview["date_range"]
    title = f"Worker Safety AI — Analytics Report ({section.replace('-', ' ').title()})"
    subtitle = f"Date Range: {dr['start_date']} to {dr['end_date']} ({dr['preset']}) | Generated: {generated_at}"
    if filter_summary:
        subtitle = f"{subtitle} | {filter_summary}"

    inc = overview["incidents"]
    det = overview["detections"]
    alt = overview["alerts"]
    sz = overview["safety_zones"]
    act = overview["activities"]
    ppe_ov = overview["ppe"]

    kpis = [
        ("Total Incidents", inc["total"]),
        ("Open Incidents", inc["open"]),
        ("Resolved Incidents (excl. dismissed)", inc["resolved"]),
        ("Dismissed Incidents", inc["dismissed"]),
        ("Active Critical / Emergency", inc["critical_active"]),
        ("Total Safety-Zone Violations (Entries)", sz["total_violations"]),
        ("Restricted / Danger / Warning Entries", f"{sz['restricted_entries']} / {sz['danger_entries']} / {sz['warning_entries']}"),
        ("Total AI Detections (Separate)", det["total_ai_detections"]),
        ("Unsafe Activity Detections (Confirmed / Suspected)", f"{det['confirmed_activity_detections']} / {det['suspected_activity_detections']}"),
        ("Mobile Phone Usage (Total / Confirmed)", f"{act['mobile_phone_usage_total']} / {act['mobile_phone_usage_confirmed']}"),
        ("Running (Total / Confirmed)", f"{act['running_total']} / {act['running_confirmed']}"),
        ("Total Alerts (Unread)", f"{alt['total']} ({alt['unread']})"),
        ("Active Online / Total Cameras", f"{overview['cameras']['active_online']} / {overview['cameras']['total']}"),
        ("PPE Model Status", ppe_ov["model_status"]),
        ("Overall PPE Compliance", f"{ppe_ov['overall_compliance_pct']}%" if ppe_ov["overall_compliance_pct"] is not None else "Unavailable (No Data)"),
        ("Avg Acknowledgement Time (sec)", incidents["timing"]["avg_acknowledgement_seconds"] if incidents["timing"]["avg_acknowledgement_seconds"] is not None else "N/A"),
        ("Avg Resolution Time (sec, resolved only)", incidents["timing"]["avg_resolution_seconds"] if incidents["timing"]["avg_resolution_seconds"] is not None else "N/A"),
    ]

    tables: list[dict[str, Any]] = []

    if section in {"overview", "departments"}:
        tables.append(
            {
                "name": "Departments",
                "headers": [
                    "Department",
                    "Code",
                    "Cameras (Online)",
                    "Total Incidents",
                    "Open",
                    "Resolved",
                    "Critical",
                    "Zone Violations",
                    "Activity Detections",
                    "PPE Compliance",
                ],
                "rows": [
                    [
                        d["department_name"],
                        d["department_code"],
                        f"{d['camera_count']} ({d['online_cameras']})",
                        d["total_incidents"],
                        d["open_incidents"],
                        d["resolved_incidents"],
                        d["critical_incidents"],
                        d["safety_zone_violations"],
                        d["unsafe_activity_detections"],
                        f"{d['ppe_compliance_pct']}%" if d["ppe_compliance_pct"] is not None else "N/A",
                    ]
                    for d in departments["items"]
                ],
            }
        )

    if section in {"overview", "safety-zones"}:
        tables.append(
            {
                "name": "Safety Zones",
                "headers": [
                    "Zone Name",
                    "Type",
                    "Department",
                    "Camera",
                    "Entries",
                    "Exits",
                    "Violations",
                    "Warning / Critical / Emergency",
                ],
                "rows": [
                    [
                        z["zone_name"],
                        z["zone_type"],
                        z["department_name"],
                        z["camera_code"],
                        z["entry_events"],
                        z["exit_events"],
                        z["total_violations"],
                        f"{z['severity_distribution']['warning']} / {z['severity_distribution']['critical']} / {z['severity_distribution']['emergency']}",
                    ]
                    for z in zones["zones"]
                ],
            }
        )

    if section in {"overview", "activities"}:
        tables.append(
            {
                "name": "Unsafe Activities",
                "headers": [
                    "Activity",
                    "Support Status",
                    "Total Detections",
                    "Confirmed",
                    "Suspected",
                    "Warning / Critical / Emergency",
                ],
                "rows": [
                    [
                        a["display_name"],
                        a["support_status"],
                        a["total_detections"],
                        a["confirmed_detections"],
                        a["suspected_detections"],
                        f"{a['severity_distribution']['warning']} / {a['severity_distribution']['critical']} / {a['severity_distribution']['emergency']}",
                    ]
                    for a in activities["supported_activities"]
                ],
            }
        )

    if section in {"overview", "ppe"}:
        ppe_rows = [
            [
                d["department_name"],
                d["total_evaluations"],
                d["compliant"],
                d["non_compliant"],
                f"{d['helmet_compliance_pct']}%" if d["helmet_compliance_pct"] is not None else "N/A",
                f"{d['safety_vest_compliance_pct']}%" if d["safety_vest_compliance_pct"] is not None else "N/A",
                f"{d['overall_compliance_pct']}%" if d["overall_compliance_pct"] is not None else "N/A",
            ]
            for d in ppe["by_department"]
        ]
        tables.append(
            {
                "name": "PPE Compliance",
                "headers": [
                    "Department",
                    "Evaluations",
                    "Compliant",
                    "Non-Compliant",
                    "Helmet %",
                    "Vest %",
                    "Overall %",
                ],
                "rows": ppe_rows,
                "empty_note": ppe.get("message") or "No persisted PPE compliance records for the selected range.",
            }
        )

    if section in {"overview", "incidents"}:
        tables.append(
            {
                "name": "Incidents",
                "headers": [
                    "Code",
                    "Category",
                    "Violation Type",
                    "Severity",
                    "Status",
                    "Department",
                    "Camera",
                    "Track ID",
                    "Created At",
                    "Resolution (s)",
                ],
                "rows": [
                    [
                        r["code"],
                        r["category"],
                        r["violation_type"],
                        r["severity"],
                        r["status"],
                        r["department_name"],
                        r["camera_code"] or "N/A",
                        r["track_id"] if r["track_id"] is not None else "N/A",
                        r["created_at"],
                        r["resolution_time_seconds"] if r["resolution_time_seconds"] is not None else "N/A",
                    ]
                    for r in incidents["records"]["items"]
                ],
            }
        )

    return {"title": title, "subtitle": subtitle, "generated_at": generated_at, "kpis": kpis, "tables": tables}


_FORMULA_TRIGGERS = ("=", "+", "-", "@", "\t", "\r")
_PLAIN_NUMERIC_STR_RE = re.compile(r"^-?\d+(\.\d+)?$")
_XML_ILLEGAL_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def sanitize_spreadsheet_cell(value: Any) -> Any:
    """Neutralize spreadsheet formula injection while preserving genuine numeric values."""
    if value is None:
        return "N/A"
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, (int, float)):
        return value
    text = str(value)
    if not text:
        return ""
    stripped = text.lstrip(" \t\r\n\x00\x0b\x0c")
    if text[0] in _FORMULA_TRIGGERS or (stripped and stripped[0] in _FORMULA_TRIGGERS):
        # Preserve plain negative/positive numeric strings (e.g. "-5", "-12.5") without breaking readability
        if _PLAIN_NUMERIC_STR_RE.fullmatch(text):
            return text
        return "'" + text
    return text


def escape_pdf_text(value: Any) -> str:
    """Strip illegal XML control chars and escape XML/HTML markup for ReportLab Paragraph."""
    text = _fmt_val(value)
    cleaned = _XML_ILLEGAL_CTRL_RE.sub("", text)
    return html.escape(cleaned, quote=True)


def generate_csv_bytes(bundle: dict[str, Any]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([sanitize_spreadsheet_cell(bundle["title"])])
    writer.writerow([sanitize_spreadsheet_cell(bundle["subtitle"])])
    writer.writerow([])
    writer.writerow(["KPI Summary", "Value"])
    for label, val in bundle["kpis"]:
        writer.writerow([sanitize_spreadsheet_cell(label), sanitize_spreadsheet_cell(val)])
    for tbl in bundle["tables"]:
        writer.writerow([])
        writer.writerow([sanitize_spreadsheet_cell(f"--- {tbl['name']} ---")])
        writer.writerow([sanitize_spreadsheet_cell(h) for h in tbl["headers"]])
        if tbl["rows"]:
            for row in tbl["rows"]:
                writer.writerow([sanitize_spreadsheet_cell(cell) for cell in row])
        else:
            writer.writerow([sanitize_spreadsheet_cell(tbl.get("empty_note") or "No records found for selected filters.")])
    # UTF-8 BOM for clean Excel opening
    return buf.getvalue().encode("utf-8-sig")


def generate_xlsx_bytes(bundle: dict[str, Any]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"

    title_font = Font(bold=True, size=14, color="FFFFFF")
    title_fill = PatternFill(start_color=NAVY_HEX, end_color=NAVY_HEX, fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color=TEAL_HEX, end_color=TEAL_HEX, fill_type="solid")
    sub_fill = PatternFill(start_color=CYAN_HEX, end_color=CYAN_HEX, fill_type="solid")

    ws.merge_cells("A1:B1")
    ws["A1"] = sanitize_spreadsheet_cell(bundle["title"])
    ws["A1"].font = title_font
    ws["A1"].fill = title_fill
    ws["A1"].alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 24

    ws.merge_cells("A2:B2")
    ws["A2"] = sanitize_spreadsheet_cell(bundle["subtitle"])
    ws["A2"].fill = sub_fill
    ws["A2"].font = Font(size=9, color=NAVY_HEX)

    ws.append([])
    ws.append(["Metric", "Value"])
    for col_idx in (1, 2):
        cell = ws.cell(row=4, column=col_idx)
        cell.font = header_font
        cell.fill = header_fill

    for label, val in bundle["kpis"]:
        ws.append([sanitize_spreadsheet_cell(label), sanitize_spreadsheet_cell(val)])

    ws.column_dimensions["A"].width = 48
    ws.column_dimensions["B"].width = 28

    for tbl in bundle["tables"]:
        sheet_title = _XML_ILLEGAL_CTRL_RE.sub("", str(tbl["name"]))[:31]
        tws = wb.create_sheet(title=sheet_title)
        tws.append([sanitize_spreadsheet_cell(h) for h in tbl["headers"]])
        for col_idx in range(1, len(tbl["headers"]) + 1):
            cell = tws.cell(row=1, column=col_idx)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="left", vertical="center")

        if tbl["rows"]:
            for row in tbl["rows"]:
                tws.append([sanitize_spreadsheet_cell(c) for c in row])
        else:
            tws.append([sanitize_spreadsheet_cell(tbl.get("empty_note") or "No records found for selected filters.")])

        for col_idx, header in enumerate(tbl["headers"], start=1):
            col_letter = get_column_letter(col_idx)
            max_len = len(str(header))
            for r in tbl["rows"][:100]:
                if col_idx - 1 < len(r):
                    max_len = max(max_len, len(_fmt_val(r[col_idx - 1])))
            tws.column_dimensions[col_letter].width = min(max(max_len + 3, 12), 42)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def generate_pdf_bytes(bundle: dict[str, Any]) -> bytes:
    out = io.BytesIO()
    doc = SimpleDocTemplate(
        out,
        pagesize=landscape(letter),
        leftMargin=0.45 * inch,
        rightMargin=0.45 * inch,
        topMargin=0.45 * inch,
        bottomMargin=0.45 * inch,
        title=_XML_ILLEGAL_CTRL_RE.sub("", str(bundle["title"])),
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Heading1"],
        fontSize=15,
        textColor=colors.HexColor(f"#{NAVY_HEX}"),
        spaceAfter=4,
    )
    sub_style = ParagraphStyle(
        "ReportSubtitle",
        parent=styles["Normal"],
        fontSize=8.5,
        textColor=colors.HexColor("#4B5563"),
        spaceAfter=10,
    )
    sec_style = ParagraphStyle(
        "SectionTitle",
        parent=styles["Heading2"],
        fontSize=11,
        textColor=colors.HexColor(f"#{TEAL_HEX}"),
        spaceBefore=10,
        spaceAfter=4,
    )
    note_style = ParagraphStyle(
        "NoteStyle",
        parent=styles["Normal"],
        fontSize=8.5,
        textColor=colors.HexColor("#6B7280"),
        spaceAfter=6,
    )

    story: list[Any] = [
        Paragraph(escape_pdf_text(bundle["title"]), title_style),
        Paragraph(escape_pdf_text(bundle["subtitle"]), sub_style),
        Paragraph("KPI Summary", sec_style),
    ]

    kpi_data = [["Metric", "Value"]] + [[str(k), _fmt_val(v)] for k, v in bundle["kpis"]]
    kpi_tbl = Table(kpi_data, colWidths=[4.2 * inch, 2.8 * inch], repeatRows=1)
    kpi_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(f"#{TEAL_HEX}")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D1D5DB")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F4F8F9")]),
                ("PADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(kpi_tbl)
    story.append(Spacer(1, 8))

    usable_width = landscape(letter)[0] - 0.9 * inch
    for tbl in bundle["tables"]:
        story.append(Paragraph(escape_pdf_text(tbl["name"]), sec_style))
        if not tbl["rows"]:
            story.append(
                Paragraph(
                    escape_pdf_text(tbl.get("empty_note") or "No records found for selected filters."),
                    note_style,
                )
            )
            continue
        col_count = len(tbl["headers"])
        col_w = usable_width / max(col_count, 1)
        data = [tbl["headers"]] + [[_fmt_val(c)[:40] for c in r] for r in tbl["rows"][:200]]
        rtbl = Table(data, colWidths=[col_w] * col_count, repeatRows=1)
        rtbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(f"#{NAVY_HEX}")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 7),
                    ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#D1D5DB")),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F4F8F9")]),
                    ("PADDING", (0, 0), (-1, -1), 3),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        story.append(rtbl)
        if len(tbl["rows"]) > 200:
            story.append(
                Paragraph(
                    escape_pdf_text(f"Note: Showing first 200 of {len(tbl['rows'])} rows in PDF. Use CSV/XLSX for full dataset."),
                    note_style,
                )
            )
        story.append(Spacer(1, 6))

    doc.build(story)
    return out.getvalue()
