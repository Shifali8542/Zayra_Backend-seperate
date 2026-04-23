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


# ─────────────────────────────────────────────────────────────
# PTB Diagnostic — free English text in .hea "Reason for admission" field
# Values seen in the dataset: "Myocardial infarction", "Healthy control",
# "Heart failure (NYHA 2)", "Dysrhythmia", "Bundle branch block", etc.
# ─────────────────────────────────────────────────────────────
PTB_CLASS_MAP: dict[str, str] = {
    # ── NORMAL ──────────────────────────────────────────────
    "healthy control":          "normal",
    "healthy":                  "normal",
    "normal":                   "normal",

    # ── MI / ISCHEMIA ────────────────────────────────────────
    "myocardial infarction":    "mi",
    "ischemia":                 "mi",
    "coronary artery disease":  "mi",
    "unstable angina":          "mi",
    "stable angina":            "mi",

    # ── MIMIC ────────────────────────────────────────────────
    "bundle branch block":      "mimic",
    "left bundle branch block": "mimic",
    "right bundle branch block":"mimic",
    "hypertrophy":              "mimic",
    "cardiomyopathy":           "mimic",
    "pericarditis":             "mimic",
    "valvular heart disease":   "mimic",
    "heart failure":            "mimic",

    # ── OTHER ────────────────────────────────────────────────
    "dysrhythmia":              "other",
    "arrhythmia":               "other",
    "atrial fibrillation":      "other",
    "complete heart block":     "other",
    "supraventricular":         "other",
}

# ─────────────────────────────────────────────────────────────
# PTB-XL — SCP codes from ptbxl_database.csv scp_codes column
# Format: "{'NORM': 100.0, 'SR': 0.0}" — we map the top-likelihood code.
# PTB-XL uses the same SNOMED/SCP system as Georgia so GEORGIA_CLASS_MAP
# covers most codes. This map adds the PTB-XL-specific short codes.
# Reference: https://physionet.org/content/ptb-xl/1.0.3/
# ─────────────────────────────────────────────────────────────
PTBXL_SCP_CLASS_MAP: dict[str, str] = {
    # ── NORMAL ──────────────────────────────────────────────
    "NORM":   "normal",    # Normal ECG
    "SR":     "normal",    # Sinus rhythm (supplementary — not standalone)

    # ── MI / ISCHEMIA ────────────────────────────────────────
    "IMI":    "mi",        # Inferior MI
    "ASMI":   "mi",        # Anteroseptal MI
    "ILMI":   "mi",        # Inferolateral MI
    "AMI":    "mi",        # Anterior MI
    "ALMI":   "mi",        # Anterolateral MI
    "INJAS":  "mi",        # Injury anteroseptal
    "LMI":    "mi",        # Lateral MI
    "INJAL":  "mi",        # Injury anterolateral
    "IPLMI":  "mi",        # Inferoposterolateral MI
    "IPMI":   "mi",        # Inferoposterior MI
    "INJIN":  "mi",        # Injury inferior
    "INJLA":  "mi",        # Injury lateral
    "PMI":    "mi",        # Posterior MI
    "INJIL":  "mi",        # Injury inferolateral
    "ISC_":   "mi",        # Ischemia (nonspecific)
    "ISCAN":  "mi",        # Ischemia anterior
    "ISCAL":  "mi",        # Ischemia anterolateral
    "ISCIN":  "mi",        # Ischemia inferior
    "ISCIL":  "mi",        # Ischemia inferolateral
    "ISCAS":  "mi",        # Ischemia anteroseptal
    "ISCLA":  "mi",        # Ischemia lateral
    "ANEUR":  "mi",        # Ventricular aneurysm (post-MI)
    "EL":     "mi",        # Electrolytic disturbance (often post-MI)
    "SEHYP":  "mi",        # Septal hypertrophy

    # ── MIMIC ────────────────────────────────────────────────
    "CLBBB":  "mimic",     # Complete LBBB
    "CRBBB":  "mimic",     # Complete RBBB
    "ILBBB":  "mimic",     # Incomplete LBBB
    "IRBBB":  "mimic",     # Incomplete RBBB
    "LVH":    "mimic",     # Left ventricular hypertrophy
    "RVH":    "mimic",     # Right ventricular hypertrophy
    "LAFB":   "mimic",     # Left anterior fascicular block
    "LPFB":   "mimic",     # Left posterior fascicular block
    "STTC":   "mimic",     # ST-T change (can mimic ischemia)
    "NST_":   "mimic",     # Non-specific ST change
    "DIG":    "mimic",     # Digitalis effect
    "LNGQT":  "mimic",     # Long QT (Brugada-like)
    "PERI":   "mimic",     # Pericarditis
    "PSVT":   "mimic",     # Paroxysmal SVT
    "STD_":   "mimic",     # ST depression
    "STE_":   "mimic",     # ST elevation (non-MI cause)
    "TAB_":   "mimic",     # T-wave abnormality
    "INVT":   "mimic",     # T inversion

    # ── OTHER ────────────────────────────────────────────────
    "AFIB":   "other",     # Atrial fibrillation
    "AFLT":   "other",     # Atrial flutter
    "SVTAC":  "other",     # Supraventricular tachycardia
    "BIGU":   "other",     # Bigeminy
    "TRIGU":  "other",     # Trigeminy
    "SDANN":  "other",     # HRV abnormality
    "SBRAD":  "other",     # Sinus bradycardia
    "STACH":  "other",     # Sinus tachycardia
    "SARRH":  "other",     # Sinus arrhythmia
    "PACE":   "other",     # Pacemaker
    "PAC":    "other",     # Premature atrial contraction
    "PVC":    "other",     # Premature ventricular contraction
    "1AVB":   "other",     # First degree AV block
    "2AVB":   "other",     # Second degree AV block
    "3AVB":   "other",     # Third degree AV block
    "WPWAS":  "other",     # WPW syndrome
    "WPW":    "other",     # WPW syndrome
    "LOWT":   "other",     # Low T-wave amplitude
    "LVOLT":  "other",     # Low QRS voltage
    "HVOLT":  "other",     # High QRS voltage
    "ABQRS":  "other",     # Abnormal QRS
    "RAD":    "other",     # Right axis deviation
    "LAD":    "other",     # Left axis deviation
    "PRC(S)": "other",     # Premature complex
    "NDT":    "other",     # Non-diagnostic T change
    "QWAVE":  "other",     # Q wave abnormal
}


def map_ptb_label(diagnosis_text: str) -> str:
    """
    Map PTB Diagnostic free-text diagnosis to one of the 4 fixed classes.

    PTB stores diagnosis as plain English in the .hea file, e.g.:
        "Myocardial infarction"
        "Healthy control"
        "Bundle branch block"

    Matching is case-insensitive and substring-based so partial
    matches work (e.g. "Heart failure (NYHA 2)" matches "heart failure").

    Priority: mi > mimic > other > normal
    """
    if not diagnosis_text:
        return "other"

    text = diagnosis_text.lower().strip()

    # Collect all matching classes (one text may match multiple keywords)
    found_classes = set()
    for keyword, cls in PTB_CLASS_MAP.items():
        if keyword in text:
            found_classes.add(cls)

    if "mi" in found_classes:
        return "mi"
    if "mimic" in found_classes:
        return "mimic"
    if "other" in found_classes:
        return "other"
    if "normal" in found_classes:
        return "normal"

    return "other"   # safe default for unmapped text


def map_ptbxl_label(scp_codes_str: str) -> str:
    """
    Map a PTB-XL scp_codes string to one of the 4 fixed classes.

    scp_codes is stored as a dict string in the CSV, e.g.:
        "{'NORM': 100.0}"
        "{'IMI': 100.0, 'ISCAN': 69.0}"

    Strategy:
      1. Parse the dict and collect ALL codes present (any likelihood > 0).
      2. Look up each code in PTBXL_SCP_CLASS_MAP first (PTB-XL short codes),
         then fall back to GEORGIA_CLASS_MAP (shared SNOMED codes).
      3. Apply priority: mi > mimic > other > normal.

    This reuses GEORGIA_CLASS_MAP — no duplication.
    """
    if not scp_codes_str:
        return "other"

    try:
        import ast
        codes: dict = ast.literal_eval(scp_codes_str)
    except Exception:
        return "other"

    if not codes:
        return "other"

    found_classes = set()
    for code in codes:
        code = str(code).strip()
        # Check PTB-XL short code map first
        cls = PTBXL_SCP_CLASS_MAP.get(code)
        if cls is None:
            # Fall back to Georgia/SNOMED map (shared codes)
            cls = GEORGIA_CLASS_MAP.get(code)
        if cls:
            found_classes.add(cls)

    if "mi" in found_classes:
        return "mi"
    if "mimic" in found_classes:
        return "mimic"
    if "other" in found_classes:
        return "other"
    if "normal" in found_classes:
        return "normal"

    return "other"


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
