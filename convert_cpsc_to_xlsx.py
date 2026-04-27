"""
CPSC_WFDB ECG Database Converter
=================================
Converts CPSC .hea + .mat files into a single Excel (.xlsx) file.
Each record becomes one row with metadata + per-lead signal stats.

Usage:
    python convert_cpsc_to_xlsx.py

Requirements:
    pip install wfdb pandas numpy scipy openpyxl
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
# CONFIGURATION — update these paths
# ──────────────────────────────────────────────────────────────
CPSC_DIR    = "/Users/shifaligupta/Desktop/ZAYRA DOC/CPSC_WFDB"
OUTPUT_PATH = "/Users/shifaligupta/Desktop/ZAYRA DOC/CPSC_converted.xlsx"
# ──────────────────────────────────────────────────────────────


# ──────────────────────────────────────────────────────────────
# CPSC SNOMED-CT diagnosis labels
# ──────────────────────────────────────────────────────────────
# CPSC .hea files store SNOMED-CT codes in the #Dx line, e.g. "59118001".
# These are the same codes our backend already maps in
# apps/patients/utils/code_descriptions.py — same names used here for
# consistency between the Excel export and the doctor app.
SNOMED_LABEL_MAP = {
    # Rhythm
    "426783006": "Sinus rhythm",
    "426177001": "Sinus bradycardia",
    "427084000": "Sinus tachycardia",
    "425623009": "Sinus tachycardia",
    "427393009": "Sinus arrhythmia",
    "164889003": "Atrial fibrillation",
    "164890007": "Atrial flutter",
    "284470004": "Premature atrial contraction",
    "164884008": "Premature ventricular contraction",
    "427172004": "Premature ventricular contraction",
    "63593006":  "Supraventricular premature beat",
    "17338001":  "Ventricular premature beat",

    # Conduction
    "270492004": "First-degree AV block",
    "195042002": "Second-degree AV block",
    "54016002":  "Second-degree AV block (Mobitz I)",
    "28189009":  "Second-degree AV block (Mobitz II)",
    "27885002":  "Complete AV block",
    "164909002": "Left bundle branch block",
    "59118001":  "Right bundle branch block",
    "713426002": "Incomplete right bundle branch block",
    "713427006": "Complete right bundle branch block",
    "445118002": "Left anterior fascicular block",
    "445211001": "Left posterior fascicular block",
    "698252002": "Nonspecific intraventricular block",

    # ST / T wave
    "164931005": "ST elevation",
    "429622005": "ST depression",
    "164930006": "ST elevation",
    "164934002": "T wave abnormality",
    "59931005":  "T wave inversion",
    "164917005": "Q wave abnormality",
    "55930002":  "ST-T changes",

    # Infarction / hypertrophy
    "164865005": "Myocardial infarction",
    "57054005":  "Acute myocardial infarction",
    "164873001": "Left ventricular hypertrophy",
    "89792004":  "Right ventricular hypertrophy",
    "446358003": "Left atrial enlargement",
    "446813000": "Right atrial enlargement",

    # QT / QRS / pacing
    "111975006": "Prolonged QT interval",
    "164947007": "Prolonged PR interval",
    "164951009": "Abnormal QRS",
    "251146004": "Low QRS voltages",
    "10370003":  "Pacing rhythm",
    "74390002":  "Wolff-Parkinson-White syndrome",
}


def describe_snomed(raw: str) -> str:
    """
    Convert a comma-separated SNOMED string into readable name(s).

    Examples:
        "59118001"                            → "Right bundle branch block"
        "426177001,425623009,164934002"       → "Sinus bradycardia, Sinus tachycardia, T wave abnormality"
        ""                                    → "Unknown"
        "999999999"                           → "Unknown (999999999)"

    Mirrors the backend's apps/patients/utils/code_descriptions.py logic
    so the Excel export uses the same human-readable names as the doctor app.
    """
    if not raw:
        return "Unknown"

    names = []
    seen = set()
    for code in raw.split(","):
        code = code.strip()
        if not code or code.lower() == "unknown":
            continue
        name = SNOMED_LABEL_MAP.get(code, f"Unknown ({code})")
        if name not in seen:
            names.append(name)
            seen.add(name)

    return ", ".join(names) if names else "Unknown"

# Standard 12 CPSC lead names
CPSC_LEADS = ["I", "II", "III", "aVR", "aVL", "aVF", "V1", "V2", "V3", "V4", "V5", "V6"]


def parse_hea_file(hea_path):
    """
    Parse a CPSC .hea file to extract record metadata.
    Returns a dict with sampling_rate, num_channels, signal_length, gain, comments.
    """
    meta = {
        "sampling_rate": None,
        "num_channels": None,
        "signal_length": None,
        "age": None,
        "sex": None,
        "dx_code": None,
        "dx_label": None,
        "rx": None,
        "hx": None,
        "sx": None,
    }

    try:
        with open(hea_path, "r") as f:
            lines = f.readlines()

        # First line: record_name num_channels sampling_rate signal_length
        if lines:
            parts = lines[0].strip().split()
            if len(parts) >= 3:
                meta["num_channels"] = int(parts[1])
                meta["sampling_rate"] = int(parts[2])
            if len(parts) >= 4:
                meta["signal_length"] = int(parts[3])

        # Comment lines start with #
        for line in lines:
            line = line.strip()
            if not line.startswith("#"):
                continue
            comment = line.lstrip("#").strip()
            lower = comment.lower()

            if lower.startswith("age:"):
                meta["age"] = comment.split(":", 1)[1].strip()
            elif lower.startswith("sex:"):
                meta["sex"] = comment.split(":", 1)[1].strip()
            elif lower.startswith("dx:"):
                dx_raw = comment.split(":", 1)[1].strip()
                meta["dx_code"] = dx_raw
                # Convert SNOMED code(s) → human-readable name(s).
                # Example: "59118001" → "Right bundle branch block"
                meta["dx_label"] = describe_snomed(dx_raw)
            elif lower.startswith("rx:"):
                meta["rx"] = comment.split(":", 1)[1].strip()
            elif lower.startswith("hx:"):
                meta["hx"] = comment.split(":", 1)[1].strip()
            elif lower.startswith("sx:"):
                meta["sx"] = comment.split(":", 1)[1].strip()

    except Exception as e:
        print(f"  Warning: Could not parse {hea_path}: {e}")

    return meta


def read_mat_signal(mat_path):
    """
    Read a CPSC .mat file and return the ECG signal as numpy array.
    CPSC mat files store ECG under key 'val' — shape: (num_leads, num_samples)
    """
    try:
        mat = sio.loadmat(mat_path)
        # CPSC stores signal in 'val' key
        if "val" in mat:
            signal = mat["val"].astype(np.float32)  # shape: (leads, samples)
            return signal
        else:
            # Try other common keys
            for key in mat:
                if not key.startswith("_"):
                    val = mat[key]
                    if isinstance(val, np.ndarray) and val.ndim == 2:
                        return val.astype(np.float32)
    except Exception as e:
        print(f"  Warning: Could not read {mat_path}: {e}")
    return None


def compute_lead_stats(signal, lead_names):
    """
    Compute min/max/mean amplitude per lead.
    signal shape: (num_leads, num_samples)
    Returns flat dict: {"I_min_mv": ..., "I_max_mv": ..., ...}
    """
    stats = {}
    num_leads = signal.shape[0]
    for i in range(min(num_leads, len(lead_names))):
        lead = lead_names[i]
        lead_signal = signal[i]
        # CPSC gain is typically 1000 (ADC units → mV divide by 1000)
        lead_mv = lead_signal / 1000.0
        stats[f"{lead}_min_mV"]  = round(float(np.min(lead_mv)), 4)
        stats[f"{lead}_max_mV"]  = round(float(np.max(lead_mv)), 4)
        stats[f"{lead}_mean_mV"] = round(float(np.mean(lead_mv)), 4)
    return stats


def process_all_records():
    """
    Main processing loop — reads all .hea + .mat pairs and builds a DataFrame.
    """
    print(f"\n📂 Reading CPSC_WFDB from: {CPSC_DIR}")

    if not os.path.exists(CPSC_DIR):
        print(f"\n❌ Directory not found: {CPSC_DIR}")
        print("Please update CPSC_DIR at the top of this script.")
        sys.exit(1)

    # Find all .hea files (one per record)
    hea_files = sorted([f for f in os.listdir(CPSC_DIR) if f.endswith(".hea")])
    print(f"   Found {len(hea_files)} records\n")

    rows = []

    for i, hea_file in enumerate(hea_files, 1):
        record_name = hea_file.replace(".hea", "")
        hea_path    = os.path.join(CPSC_DIR, hea_file)
        mat_path    = os.path.join(CPSC_DIR, record_name + ".mat")

        print(f"  [{i:>4}/{len(hea_files)}] {record_name}", end="")

        # Parse header
        meta = parse_hea_file(hea_path)

        # Compute duration
        duration = None
        if meta["signal_length"] and meta["sampling_rate"]:
            duration = round(meta["signal_length"] / meta["sampling_rate"], 2)

        row = {
            "Index":                  i,
            "Record Name":            record_name,
            "Sampling Rate (Hz)":     meta["sampling_rate"],
            "Num Channels":           meta["num_channels"],
            "Lead Names":             ", ".join(CPSC_LEADS[:meta["num_channels"]] if meta["num_channels"] else CPSC_LEADS),
            "Signal Length (samples)": meta["signal_length"],
            "Duration (seconds)":     duration,
            "Patient Age":            meta["age"],
            "Patient Sex":            meta["sex"],
            "Diagnosis Code (Dx)":    meta["dx_code"],
            "Diagnosis Label":        meta["dx_label"],
            "Rx":                     meta["rx"],
            "Hx":                     meta["hx"],
            "Sx":                     meta["sx"],
        }

        # Read .mat signal and compute per-lead stats
        if os.path.exists(mat_path):
            signal = read_mat_signal(mat_path)
            if signal is not None:
                num_leads = signal.shape[0]
                lead_names = CPSC_LEADS[:num_leads]
                stats = compute_lead_stats(signal, lead_names)
                row.update(stats)
                print(f"  ✅ ({num_leads} leads, {duration}s)")
            else:
                print(f"  ⚠️  Could not read .mat")
        else:
            print(f"  ⚠️  No .mat file found")

        rows.append(row)

    return pd.DataFrame(rows)


def style_worksheet(ws, total_records):
    """Apply professional blue styling — same feel as your PTB converter."""
    HEADER_COLOR = "0D47A1"   # deep blue
    HEADER_FILL  = PatternFill("solid", start_color=HEADER_COLOR, end_color=HEADER_COLOR)
    HEADER_FONT  = Font(bold=True, color="FFFFFF", size=11, name="Arial")
    DATA_FONT    = Font(name="Arial", size=10)
    ALT_FILL     = PatternFill("solid", start_color="EEF4FF", end_color="EEF4FF")
    SIDE         = Side(style="thin", color="CCCCCC")
    BORDER       = Border(left=SIDE, right=SIDE, top=SIDE, bottom=SIDE)

    # Insert 2 title rows at top
    ws.insert_rows(1)
    ws.insert_rows(1)

    last_col = get_column_letter(ws.max_column)

    # Row 1 — Title
    ws["A1"].value = "ZAYRA — CPSC_WFDB Dataset"
    ws["A1"].font  = Font(bold=True, size=14, name="Arial", color="1A1A2E")
    ws.merge_cells(f"A1:{last_col}1")
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 30

    # Row 2 — Record count
    ws["A2"].value = f"Total Records: {total_records}"
    ws["A2"].font  = Font(italic=True, size=10, name="Arial", color="555555")
    ws.row_dimensions[2].height = 18

    # Row 3 — Headers
    for cell in ws[3]:
        cell.fill      = HEADER_FILL
        cell.font      = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border    = BORDER
    ws.row_dimensions[3].height = 24

    # Data rows
    for row_idx, row in enumerate(ws.iter_rows(min_row=4), 1):
        for cell in row:
            cell.font      = DATA_FONT
            cell.border    = BORDER
            cell.alignment = Alignment(horizontal="left", vertical="center")
            if row_idx % 2 == 0:
                cell.fill = ALT_FILL

    # Auto column widths
    for col in ws.columns:
        letter = get_column_letter(col[0].column)
        max_w  = max((len(str(c.value)) for c in col if c.value), default=10)
        ws.column_dimensions[letter].width = min(max_w + 3, 35)

    # Freeze below header
    ws.freeze_panes = "A4"


def main():
    print("=" * 60)
    print("CPSC_WFDB → Excel Converter  (ZAYRA Project)")
    print("=" * 60)

    df = process_all_records()

    if df.empty:
        print("\n❌ No records found. Check your CPSC_DIR path.")
        sys.exit(1)

    print(f"\n💾 Writing Excel file to: {OUTPUT_PATH}")
    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)

    # Write with pandas
    with pd.ExcelWriter(OUTPUT_PATH, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="CPSC_WFDB", index=False)

    # Apply styling
    wb = load_workbook(OUTPUT_PATH)
    style_worksheet(wb["CPSC_WFDB"], len(df))
    wb.save(OUTPUT_PATH)

    print("\n✅ Done!")
    print(f"   Records converted : {len(df)}")
    print(f"   Output file       : {OUTPUT_PATH}")
    print("=" * 60)


if __name__ == "__main__":
    main()
