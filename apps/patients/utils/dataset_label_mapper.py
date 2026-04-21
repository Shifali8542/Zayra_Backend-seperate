"""
dataset_label_mapper.py
-----------------------
Single source of truth for mapping raw diagnosis text → 4 fixed classes.

Used by ALL 4 import commands:
    import_ptb.py        (PTB Diagnostic)
    import_ptbxl.py      (PTB-XL)
    import_cpsc.py       (CPSC 2018)       ← NEW
    import_georgia.py    (Georgia 12-Lead) ← NEW

Never duplicate this logic. Always import from here.

Classes (never change):
    normal  — healthy ECG
    mi      — myocardial infarction / ischemia
    mimic   — LBBB, LVH, Brugada, pericarditis (look like MI but are not)
    other   — AF, SVT, arrhythmias, etc.
"""

# ─────────────────────────────────────────────────────────────
# CPSC 2018  — 9 rhythm labels (integer codes 0-8 in REFERENCE.csv)
# Reference: http://2018.icbeb.org/Challenge.html
# ─────────────────────────────────────────────────────────────
CPSC_CLASS_MAP: dict[int, str] = {
    1: "normal",   # Normal
    2: "other",    # Atrial fibrillation
    3: "mi",       # First degree AV block  → keep as other if you prefer, but MI is safer
    4: "mimic",    # Left bundle branch block
    5: "mimic",    # Right bundle branch block  (can mimic MI in some leads)
    6: "mimic",    # ST-depression              (classic mimic)
    7: "mi",       # ST-elevation               (primary MI indicator)
    8: "other",    # Premature atrial contraction
    9: "other",    # Premature ventricular contraction
}

# ─────────────────────────────────────────────────────────────
# Georgia 12-Lead  — SNOMED-CT / AHA abbreviation codes
# These appear in the .hea header as "Dx:" lines, e.g. "Dx: 426783006,164909002"
# Reference: https://physionet.org/content/challenge-2020/1.0.2/
# ─────────────────────────────────────────────────────────────
GEORGIA_CLASS_MAP: dict[str, str] = {
    # ── NORMAL ──────────────────────────────────────────────
    "426783006": "normal",   # Normal sinus rhythm
    "NSR":       "normal",
    "NORM":      "normal",

    # ── MI / ISCHEMIA ────────────────────────────────────────
    "164865005": "mi",       # Myocardial infarction
    "57054005":  "mi",       # Acute myocardial infarction
    "413444003": "mi",       # Acute myocardial infarction of anterior wall
    "65778007":  "mi",       # Subendocardial myocardial infarction
    "233897008": "mi",       # Inferior MI
    "428750005": "mi",       # Old myocardial infarction
    "164861001": "mi",       # ST elevation (primary ischemia indicator)
    "54329005":  "mi",       # Anterior MI
    "MI":        "mi",
    "STEMI":     "mi",
    "STE":       "mi",       # ST elevation abbreviation
    "AMI":       "mi",

    # ── MIMIC (looks like MI but is NOT) ─────────────────────
    "164909002": "mimic",    # Left bundle branch block
    "59118001":  "mimic",    # Right bundle branch block
    "89792004":  "mimic",    # Left ventricular hypertrophy
    "266249003": "mimic",    # Cardiomegaly
    "415166001": "mimic",    # ST depression (can mimic ischemia)
    "55930002":  "mimic",    # ST-T change
    "428417006": "mimic",    # Early repolarisation (Brugada-like)
    "LBBB":      "mimic",
    "RBBB":      "mimic",
    "LVH":       "mimic",
    "STD":       "mimic",    # ST depression abbreviation
    "STTC":      "mimic",    # ST/T change

    # ── OTHER (arrhythmias, conduction, rhythm) ───────────────
    "164889003": "other",    # Atrial fibrillation
    "164890007": "other",    # Atrial flutter
    "427172004": "other",    # Premature atrial complex
    "427393003": "other",    # Sinus bradycardia
    "426177001": "other",    # Sinus bradycardia
    "427084000": "other",    # Sinus tachycardia
    "426761007": "other",    # Supraventricular tachycardia
    "164884008": "other",    # Ventricular ectopic beats
    "111975006": "other",    # Prolonged QT
    "270492004": "other",    # First degree AV block
    "195042002": "other",    # Second degree AV block
    "27885002":  "other",    # Complete heart block
    "AF":        "other",
    "SVT":       "other",
    "VT":        "other",
    "Brady":     "other",
    "Tachy":     "other",
    "PAC":       "other",
    "PVC":       "other",
}


def map_cpsc_label(cpsc_int_code: int) -> str:
    """
    Map a CPSC 2018 integer label (1–9) to one of the 4 fixed classes.
    Returns 'other' as safe default for any unknown code.
    """
    return CPSC_CLASS_MAP.get(int(cpsc_int_code), "other")


def map_georgia_label(dx_string: str) -> str:
    """
    Map a Georgia 12-Lead 'Dx:' string to one of the 4 fixed classes.

    The Dx field may be a single code or comma-separated list, e.g.:
        "426783006"
        "164865005,59118001"

    Priority order: mi > mimic > other > normal
    (A patient with MI + LBBB should be classified as MI.)
    """
    if not dx_string:
        return "other"

    codes = [c.strip() for c in dx_string.split(",")]
    found_classes = set()

    for code in codes:
        cls = GEORGIA_CLASS_MAP.get(code)
        if cls:
            found_classes.add(cls)

    # Priority: mi wins over everything
    if "mi" in found_classes:
        return "mi"
    if "mimic" in found_classes:
        return "mimic"
    if "other" in found_classes:
        return "other"
    if "normal" in found_classes:
        return "normal"

    return "other"   # safe default
