"""
ECG PDF Report Generator
Generates a standard 12-lead ECG report PDF using reportlab.
Medical standard: 25mm/sec, 10mm/mV, pink grid, 10-second snapshot.
"""
import io
import numpy as np
from datetime import datetime
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.pdfgen import canvas as pdf_canvas
from typing import Dict, List, Optional


# Medical ECG constants
PAPER_SPEED_MM_PER_SEC = 25       # 25mm per second
AMPLITUDE_MM_PER_MV = 10          # 10mm per mV
SMALL_BOX_MM = 1                  # 1mm small box
LARGE_BOX_MM = 5                  # 5mm large box = 5 small boxes
SNAPSHOT_SECONDS = 10             # standard 10-second report

# Grid colors (standard ECG pink/red)
GRID_SMALL_COLOR = colors.Color(0.92, 0.75, 0.75)   # light pink
GRID_LARGE_COLOR = colors.Color(0.85, 0.55, 0.55)   # darker pink

# Standard 12-lead layout: 3 columns × 4 rows
# Each row is one row of leads shown simultaneously
LEAD_LAYOUT = [
    ["i",   "avr", "v1", "v4"],
    ["ii",  "avl", "v2", "v5"],
    ["iii", "avf", "v3", "v6"],
]


def generate_ecg_pdf(
    signals: np.ndarray,          # shape: (num_samples, num_channels)
    channel_names: List[str],
    sampling_rate: int,
    patient_code: str,
    record_name: str,
    diagnosis: Optional[str],
    age: Optional[int],
    sex: Optional[str],
    bpm: Optional[float] = None,
    rhythm: Optional[str] = None,
    hrv_ms: Optional[float] = None,
) -> bytes:
    """
    Generate a standard 12-lead ECG PDF report.

    Returns raw PDF bytes ready to send as HTTP response.
    """
    buffer = io.BytesIO()
    page_width, page_height = A4   # 210mm × 297mm in points (1mm = 2.835 pts)

    c = pdf_canvas.Canvas(buffer, pagesize=A4)
    c.setTitle(f"ECG Report — {patient_code}")

    # Margins (in points, converted from mm)
    margin_left   = 15 * mm
    margin_right  = 15 * mm
    margin_top    = 20 * mm
    margin_bottom = 20 * mm

    # Header height
    header_h = 30 * mm

    # Available draw area for ECG
    draw_width  = page_width - margin_left - margin_right
    draw_height = page_height - margin_top - margin_bottom - header_h - 20 * mm

    # ─── Header ─────────────────────────────────────────
    _draw_header(
        c, margin_left, page_height - margin_top,
        patient_code, record_name, diagnosis,
        age, sex, bpm, rhythm, hrv_ms,
        draw_width,
    )

    # ─── ECG Grid + Waveforms ────────────────────────────
    # Each row of leads occupies equal vertical space
    num_rows = len(LEAD_LAYOUT)
    row_height = draw_height / num_rows

    ecg_start_y = page_height - margin_top - header_h - 10 * mm

    # Extract 10-second snapshot centered in the signal
    snapshot_samples = min(int(SNAPSHOT_SECONDS * sampling_rate), signals.shape[0])
    start_sample = max(0, (signals.shape[0] - snapshot_samples) // 2)
    snapshot = signals[start_sample : start_sample + snapshot_samples]

    # Build channel index map
    ch_lower = [c.lower() for c in channel_names]

    for row_idx, row_leads in enumerate(LEAD_LAYOUT):
        y_top = ecg_start_y - row_idx * row_height
        num_cols = len(row_leads)
        col_width = draw_width / num_cols

        for col_idx, lead_name in enumerate(row_leads):
            x_left = margin_left + col_idx * col_width

            # Find this lead's data
            if lead_name in ch_lower:
                ch_idx = ch_lower.index(lead_name)
                lead_signal = snapshot[:, ch_idx]
            else:
                lead_signal = np.zeros(snapshot_samples)

            # Samples for this column (proportional to column width)
            col_samples = len(lead_signal) // num_cols
            col_signal = lead_signal[col_idx * col_samples : (col_idx + 1) * col_samples]

            _draw_lead_strip(
                c,
                x_left, y_top,
                col_width, row_height,
                col_signal, sampling_rate,
                lead_name.upper(),
            )

    # ─── Footer ─────────────────────────────────────────
    _draw_footer(c, margin_left, margin_bottom, page_width, record_name)

    c.save()
    return buffer.getvalue()


def _draw_header(c, x, y, patient_code, record_name, diagnosis,
                 age, sex, bpm, rhythm, hrv_ms, width):
    """Draw the report header with patient info."""
    c.setFont("Helvetica-Bold", 14)
    c.setFillColor(colors.HexColor("#1a1a2e"))
    c.drawString(x, y - 12, f"ECG Report — {patient_code}")

    c.setFont("Helvetica", 9)
    c.setFillColor(colors.HexColor("#444444"))

    info_parts = []
    if age:       info_parts.append(f"Age: {age}")
    if sex:       info_parts.append(f"Sex: {sex.capitalize()}")
    if diagnosis: info_parts.append(f"Dx: {diagnosis}")
    info_parts.append(f"Record: {record_name}")
    info_parts.append(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M')}")

    c.drawString(x, y - 24, "   |   ".join(info_parts))

    # ECG metrics row
    metrics = []
    if bpm:    metrics.append(f"HR: {int(bpm)} bpm")
    if rhythm: metrics.append(f"Rhythm: {rhythm}")
    if hrv_ms: metrics.append(f"HRV: {hrv_ms:.0f} ms")
    metrics.append("Speed: 25mm/s   Gain: 10mm/mV")

    c.setFont("Helvetica-Bold", 8)
    c.setFillColor(colors.HexColor("#333333"))
    c.drawString(x, y - 36, "   |   ".join(metrics))

    # Separator line
    c.setStrokeColor(colors.HexColor("#cccccc"))
    c.setLineWidth(0.5)
    c.line(x, y - 42, x + width, y - 42)


def _draw_lead_strip(c, x, y_top, width, height, signal, fs, lead_label):
    """
    Draw a single lead strip with medical ECG grid + waveform.

    x, y_top: bottom-left origin in reportlab points (y goes up)
    width, height: in points
    signal: numpy array of mV values
    """
    # Convert mm to points (1mm = 2.835 pt)
    small_box_pt = SMALL_BOX_MM * mm
    large_box_pt = LARGE_BOX_MM * mm

    # Mid-line (0mV baseline)
    mid_y = y_top - height / 2

    # ── Draw small grid lines ──
    c.setLineWidth(0.15)

    # Vertical small lines
    num_v = int(width / small_box_pt) + 1
    for i in range(num_v):
        gx = x + i * small_box_pt
        if i % 5 == 0:
            c.setStrokeColor(GRID_LARGE_COLOR)
            c.setLineWidth(0.4)
        else:
            c.setStrokeColor(GRID_SMALL_COLOR)
            c.setLineWidth(0.15)
        c.line(gx, y_top, gx, y_top - height)

    # Horizontal small lines
    num_h = int(height / small_box_pt) + 1
    offset_y = (y_top - height / 2) % small_box_pt  # align to baseline
    for i in range(-num_h // 2, num_h // 2 + 1):
        gy = mid_y + i * small_box_pt
        if gy < y_top - height or gy > y_top:
            continue
        if i % 5 == 0:
            c.setStrokeColor(GRID_LARGE_COLOR)
            c.setLineWidth(0.4)
        else:
            c.setStrokeColor(GRID_SMALL_COLOR)
            c.setLineWidth(0.15)
        c.line(x, gy, x + width, gy)

    # ── Draw waveform ──
    if len(signal) < 2:
        return

    # Scale: points per sample horizontally
    px_per_sample = width / len(signal)
    # Scale: points per mV vertically (10mm/mV = 10 * mm points per mV)
    pt_per_mv = AMPLITUDE_MM_PER_MV * mm

    c.setStrokeColor(colors.HexColor("#000000"))
    c.setLineWidth(0.5)
    c.setLineCap(1)   # round cap

    path = c.beginPath()
    first = True
    for i, mv in enumerate(signal):
        px = x + i * px_per_sample
        # Clamp to ±1.5mV so it stays in box
        clamped = max(-1.5, min(1.5, float(mv)))
        py = mid_y + clamped * pt_per_mv
        if first:
            path.moveTo(px, py)
            first = False
        else:
            path.lineTo(px, py)

    c.drawPath(path, stroke=1, fill=0)

    # ── Lead label ──
    c.setFont("Helvetica-Bold", 7)
    c.setFillColor(colors.HexColor("#222222"))
    c.drawString(x + 2, y_top - 9, lead_label)


def _draw_footer(c, x, y, page_width, record_name):
    """Draw footer with generation info."""
    c.setFont("Helvetica", 7)
    c.setFillColor(colors.HexColor("#888888"))
    c.drawString(x, y, f"Generated by ZAYRA Cardio Health AI  |  Record: {record_name}  |  For clinical use by qualified medical professionals only")