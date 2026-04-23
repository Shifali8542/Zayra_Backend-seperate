"""
Georgia ECG Database Converter
================================
Converts Georgia .hea + .mat files into a single Excel (.xlsx) file.
Records: E00001 ... E####  |  12 leads  |  500 Hz  |  gain 4880/mV

Usage:
    python convert_georgia_to_xlsx.py

Requirements:
    pip install pandas numpy scipy openpyxl
"""

import os
import sys
import numpy as np
import pandas as pd
import scipy.io as sio
from openpyxl import load_workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

# ──────────────────────────────────────────────────────────────
# CONFIGURATION — update path if needed
# ──────────────────────────────────────────────────────────────
GEORGIA_DIR = "/Users/shifaligupta/Desktop/ZAYRA DOC/Georgia"
OUTPUT_PATH = "/Users/shifaligupta/Desktop/ZAYRA DOC/Georgia_converted.xlsx"
# ──────────────────────────────────────────────────────────────

# Georgia gain confirmed from E00001.hea: 4880 ADC units = 1 mV
GEORGIA_GAIN = 4880.0

# Standard 12-lead names (order matches .mat val rows)
LEAD_NAMES = ["I", "II", "III", "aVR", "aVL", "aVF", "V1", "V2", "V3", "V4", "V5", "V6"]

# SNOMED-CT code → readable label (Georgia dataset codes)
SNOMED_MAP = {
    "270492004":  "First-degree AV Block",
    "164889003":  "Atrial Fibrillation",
    "164890007":  "Atrial Flutter",
    "426627000":  "Bradycardia",
    "713427006":  "Complete Right Bundle Branch Block",
    "713426002":  "Incomplete Right Bundle Branch Block",
    "445118002":  "Left Anterior Fascicular Block",
    "39732003":   "Left Axis Deviation",
    "164909002":  "Left Bundle Branch Block",
    "251146004":  "Low QRS Voltages",
    "698252002":  "Nonspecific Intraventricular Conduction Disorder",
    "426783006":  "Normal Sinus Rhythm",
    "284470004":  "Premature Atrial Contraction",
    "10370003":   "Premature Ventricular Contraction",
    "365413008":  "Poor R Wave Progression",
    "164947007":  "Prolonged PR Interval",
    "111975006":  "Prolonged QT Interval",
    "164917005":  "Q Wave Abnormal",
    "47665007":   "Right Axis Deviation",
    "59118001":   "Right Bundle Branch Block",
    "427393009":  "Sinus Arrhythmia",
    "426177001":  "Sinus Bradycardia",
    "427084000":  "Sinus Tachycardia",
    "164934002":  "ST-depression",
    "59931005":   "ST-elevation",
    "429622005":  "ST-segment Depression",
    "164931005":  "ST-elevation (Specific)",
    "251180001":  "Supraventricular Tachycardia",
    "164873001":  "Left Ventricular Hypertrophy",
    "251259000":  "Peaked P-wave",
    "164865005":  "Myocardial Infarction",
    "698247007":  "Cardiac Conduction Defect",
    "426648003":  "Accelerated Junctional Rhythm",
    "233896004":  "Wolff-Parkinson-White Pattern",
}


def parse_hea(hea_path):
    """
    Parse Georgia .hea file.
    Header line format: <record>.mat <num_leads> <fs> <num_samples> <date>
    Signal lines:       <file> <fmt+offset> <gain/unit> <bitres> <zero> <init> <chksum> <blocksize> <leadname>
    Comment lines:      #Age: / #Sex: / #Dx: / #Rx: / #Hx: / #Sx:
    """
    meta = {
        "num_channels": None,
        "sampling_rate": None,
        "signal_length": None,
        "date":          None,
        "gain_per_mv":   GEORGIA_GAIN,
        "age":           None,
        "sex":           None,
        "dx_codes":      None,
        "dx_labels":     None,
        "rx":            None,
        "hx":            None,
        "sx":            None,
        "leads_in_file": [],
    }

    try:
        with open(hea_path, "r") as f:
            lines = f.readlines()

        # First line: record num_channels fs num_samples [date]
        first = lines[0].strip().split()
        if len(first) >= 3:
            meta["num_channels"] = int(first[1])
            meta["sampling_rate"] = int(first[2])
        if len(first) >= 4:
            meta["signal_length"] = int(first[3])
        if len(first) >= 5:
            meta["date"] = first[4]

        # Signal lines (one per lead) — lead name is last token
        sig_line_count = 0
        for line in lines[1:]:
            line = line.strip()
            if line.startswith("#"):
                # Comment line
                comment = line.lstrip("#").strip()
                lower   = comment.lower()
                if lower.startswith("age:"):
                    raw_age = comment.split(":", 1)[1].strip()
                    meta["age"] = None if raw_age.upper() == "NAN" else raw_age
                elif lower.startswith("sex:"):
                    meta["sex"] = comment.split(":", 1)[1].strip()
                elif lower.startswith("dx:"):
                    raw_dx = comment.split(":", 1)[1].strip()
                    meta["dx_codes"] = raw_dx
                    # Map each code to a label
                    codes  = [c.strip() for c in raw_dx.split(",")]
                    labels = [SNOMED_MAP.get(c, c) for c in codes]
                    meta["dx_labels"] = " | ".join(labels)
                elif lower.startswith("rx:"):
                    meta["rx"] = comment.split(":", 1)[1].strip()
                elif lower.startswith("hx:"):
                    meta["hx"] = comment.split(":", 1)[1].strip()
                elif lower.startswith("sx:"):
                    meta["sx"] = comment.split(":", 1)[1].strip()
            else:
                # Signal line — last token is lead name
                parts = line.split()
                if len(parts) >= 9 and sig_line_count < meta.get("num_channels", 12):
                    meta["leads_in_file"].append(parts[-1])
                    sig_line_count += 1

    except Exception as e:
        print(f"  ⚠️  Could not parse {hea_path}: {e}")

    return meta


def read_mat(mat_path, gain):
    """
    Read Georgia .mat file.
    Returns signal in mV, shape: (num_leads, num_samples).
    """
    try:
        mat = sio.loadmat(mat_path)
        if "val" in mat:
            raw = mat["val"].astype(np.float32)   # shape: (12, 5000), int16 ADC
            return raw / gain                       # convert to mV
    except Exception as e:
        print(f"  ⚠️  Could not read {mat_path}: {e}")
    return None


def lead_stats(signal_mv, lead_names):
    """
    Compute min/max/mean per lead.
    signal_mv shape: (num_leads, num_samples)
    """
    stats = {}
    for i, lead in enumerate(lead_names):
        if i >= signal_mv.shape[0]:
            break
        s = signal_mv[i]
        stats[f"{lead}_min_mV"]  = round(float(np.min(s)),  4)
        stats[f"{lead}_max_mV"]  = round(float(np.max(s)),  4)
        stats[f"{lead}_mean_mV"] = round(float(np.mean(s)), 4)
    return stats


def process_records():
    print(f"\n📂 Reading Georgia from: {GEORGIA_DIR}")

    if not os.path.exists(GEORGIA_DIR):
        print(f"\n❌ Directory not found: {GEORGIA_DIR}")
        sys.exit(1)

    hea_files = sorted([f for f in os.listdir(GEORGIA_DIR) if f.endswith(".hea")])
    print(f"   Found {len(hea_files)} records\n")

    rows = []
    for i, hea_file in enumerate(hea_files, 1):
        record_name = hea_file.replace(".hea", "")
        hea_path    = os.path.join(GEORGIA_DIR, hea_file)
        mat_path    = os.path.join(GEORGIA_DIR, record_name + ".mat")

        print(f"  [{i:>5}/{len(hea_files)}] {record_name}", end="  ")

        meta = parse_hea(hea_path)

        leads      = meta["leads_in_file"] if meta["leads_in_file"] else LEAD_NAMES
        duration   = (
            round(meta["signal_length"] / meta["sampling_rate"], 2)
            if meta["signal_length"] and meta["sampling_rate"] else None
        )

        row = {
            "Index":                   i,
            "Record Name":             record_name,
            "Date":                    meta["date"],
            "Sampling Rate (Hz)":      meta["sampling_rate"],
            "Num Channels":            meta["num_channels"],
            "Lead Names":              ", ".join(leads),
            "Signal Length (samples)": meta["signal_length"],
            "Duration (seconds)":      duration,
            "Patient Age":             meta["age"],
            "Patient Sex":             meta["sex"],
            "SNOMED Dx Code(s)":       meta["dx_codes"],
            "Diagnosis Label(s)":      meta["dx_labels"],
            "Rx":                      meta["rx"],
            "Hx":                      meta["hx"],
            "Sx":                      meta["sx"],
        }

        # Per-lead amplitude stats from .mat
        if os.path.exists(mat_path):
            sig = read_mat(mat_path, meta["gain_per_mv"])
            if sig is not None:
                row.update(lead_stats(sig, leads))
                print(f"✅  ({sig.shape[0]} leads, {duration}s)")
            else:
                print("⚠️  .mat read failed")
        else:
            print("⚠️  no .mat file")

        rows.append(row)

    return pd.DataFrame(rows)


def style_sheet(ws, total):
    FILL_H  = PatternFill("solid", start_color="1B5E20", end_color="1B5E20")  # deep green
    FONT_H  = Font(bold=True, color="FFFFFF", size=11, name="Arial")
    FONT_D  = Font(name="Arial", size=10)
    FILL_A  = PatternFill("solid", start_color="F1F8F1", end_color="F1F8F1")  # light green alt
    SIDE    = Side(style="thin", color="CCCCCC")
    BORDER  = Border(left=SIDE, right=SIDE, top=SIDE, bottom=SIDE)

    ws.insert_rows(1)
    ws.insert_rows(1)
    last_col = get_column_letter(ws.max_column)

    # Title
    ws["A1"].value = "ZAYRA — Georgia ECG Dataset"
    ws["A1"].font  = Font(bold=True, size=14, name="Arial", color="1A1A2E")
    ws.merge_cells(f"A1:{last_col}1")
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 30

    # Subtitle
    ws["A2"].value = f"Total Records: {total}"
    ws["A2"].font  = Font(italic=True, size=10, name="Arial", color="555555")
    ws.row_dimensions[2].height = 18

    # Header row (row 3)
    for cell in ws[3]:
        cell.fill      = FILL_H
        cell.font      = FONT_H
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border    = BORDER
    ws.row_dimensions[3].height = 24

    # Data rows
    for idx, row in enumerate(ws.iter_rows(min_row=4), 1):
        for cell in row:
            cell.font      = FONT_D
            cell.border    = BORDER
            cell.alignment = Alignment(horizontal="left", vertical="center")
            if idx % 2 == 0:
                cell.fill = FILL_A

    # Column widths
    for col in ws.columns:
        letter = get_column_letter(col[0].column)
        max_w  = max((len(str(c.value)) for c in col if c.value), default=8)
        ws.column_dimensions[letter].width = min(max_w + 3, 38)

    ws.freeze_panes = "A4"


def main():
    print("=" * 60)
    print("Georgia ECG → Excel Converter  (ZAYRA Project)")
    print("=" * 60)

    df = process_records()

    if df.empty:
        print("\n❌ No records found. Check GEORGIA_DIR path.")
        sys.exit(1)

    print(f"\n💾 Saving to: {OUTPUT_PATH}")
    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)

    with pd.ExcelWriter(OUTPUT_PATH, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="Georgia", index=False)

    wb = load_workbook(OUTPUT_PATH)
    style_sheet(wb["Georgia"], len(df))
    wb.save(OUTPUT_PATH)

    print(f"\n✅ Done!")
    print(f"   Records : {len(df)}")
    print(f"   File    : {OUTPUT_PATH}")
    print("=" * 60)


if __name__ == "__main__":
    main()
