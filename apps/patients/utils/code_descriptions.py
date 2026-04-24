"""
apps/patients/utils/code_descriptions.py
=========================================
Maps SNOMED-CT numeric codes (used by CPSC 2018 and Georgia 12-Lead datasets)
and SCP codes (used by PTB-XL) to human-readable diagnosis names.

WHY THIS FILE EXISTS:
  The raw SNOMED/SCP codes stored in Patient.extra_info are meaningless
  numbers to most doctors. This module converts them into readable
  clinical terms for display in the app's Clinical Info card.

WHERE IT'S USED:
  - apps/patients/serializers.py → enriches PatientDetailSerializer.diagnoses
  - apps/patients/views.py       → optional use in clinical_info endpoints

ADDING NEW CODES:
  If a code shows up as "Unknown diagnosis" in the app, just add a line
  to the relevant dict below. No migration required.
"""


# ─── SNOMED-CT codes (CPSC 2018 + Georgia 12-Lead) ─────────────────────────
# Source: PhysioNet/CinC Challenge 2020 & 2021 official scoring table
SNOMED_DESCRIPTIONS: dict[str, str] = {
    # Rhythm
    "426783006": "Sinus rhythm",
    "426177001": "Sinus bradycardia",
    "427084000": "Sinus tachycardia",
    "425623009": "Sinus tachycardia",
    "427393009": "Sinus arrhythmia",
    "164889003": "Atrial fibrillation",
    "164890007": "Atrial flutter",
    "17338001":  "Ventricular premature beat",
    "284470004": "Premature atrial contraction",
    "164884008": "Premature ventricular contraction",
    "427172004": "Premature ventricular contraction",
    "63593006":  "Supraventricular premature beat",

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

    # Infarction
    "164865005": "Myocardial infarction",
    "57054005":  "Acute myocardial infarction",
    "413844008": "Chronic myocardial ischemia",

    # Hypertrophy
    "164873001": "Left ventricular hypertrophy",
    "89792004":  "Right ventricular hypertrophy",
    "446358003": "Left atrial enlargement",
    "446813000": "Right atrial enlargement",
    "39732003":  "Left axis deviation",
    "47665007":  "Right axis deviation",

    # QT / QRS
    "111975006": "Prolonged QT interval",
    "164947007": "Prolonged PR interval",
    "164951009": "Abnormal QRS",
    "6374002":   "Bundle branch block",
    "251146004": "Low QRS voltages",

    # Pacemaker / Wolff-Parkinson-White
    "10370003":  "Pacing rhythm",
    "74390002":  "Wolff-Parkinson-White syndrome",

    # Generic
    "55930002":  "ST-T changes",
    "164937009": "Early repolarization",
}


# ─── SCP codes (PTB-XL) ────────────────────────────────────────────────────
# Source: PTB-XL scp_statements.csv — keeping only the codes we see in practice
SCP_DESCRIPTIONS: dict[str, str] = {
    # Normal / rhythm
    "NORM":   "Normal ECG",
    "SR":     "Sinus rhythm",
    "SBRAD":  "Sinus bradycardia",
    "STACH":  "Sinus tachycardia",
    "SARRH":  "Sinus arrhythmia",
    "AFIB":   "Atrial fibrillation",
    "AFLT":   "Atrial flutter",
    "SVARR":  "Supraventricular arrhythmia",
    "SVTAC":  "Supraventricular tachycardia",
    "PACE":   "Pacing rhythm",

    # Infarction
    "MI":     "Myocardial infarction",
    "IMI":    "Inferior myocardial infarction",
    "AMI":    "Anterior myocardial infarction",
    "ASMI":   "Anteroseptal myocardial infarction",
    "ALMI":   "Anterolateral myocardial infarction",
    "ILMI":   "Inferolateral myocardial infarction",
    "IPMI":   "Inferoposterior myocardial infarction",
    "IPLMI":  "Inferoposterolateral myocardial infarction",
    "LMI":    "Lateral myocardial infarction",
    "PMI":    "Posterior myocardial infarction",

    # Conduction
    "LBBB":   "Left bundle branch block",
    "RBBB":   "Right bundle branch block",
    "CLBBB":  "Complete left bundle branch block",
    "CRBBB":  "Complete right bundle branch block",
    "ILBBB":  "Incomplete left bundle branch block",
    "IRBBB":  "Incomplete right bundle branch block",
    "LAFB":   "Left anterior fascicular block",
    "LPFB":   "Left posterior fascicular block",
    "1AVB":   "First-degree AV block",
    "2AVB":   "Second-degree AV block",
    "3AVB":   "Third-degree AV block",
    "WPW":    "Wolff-Parkinson-White syndrome",
    "IVCD":   "Intraventricular conduction delay",

    # ST / T changes
    "STD_":   "ST depression",
    "STE_":   "ST elevation",
    "NDT":    "Non-diagnostic T abnormality",
    "NST_":   "Non-specific ST changes",
    "DIG":    "Digitalis effect",
    "LNGQT":  "Long QT interval",
    "INVT":   "Inverted T waves",
    "LOWT":   "Low T waves",
    "ISC_":   "Ischemia",
    "ISCAL":  "Anterolateral ischemia",
    "ISCAS":  "Anteroseptal ischemia",
    "ISCIL":  "Inferolateral ischemia",
    "ISCIN":  "Inferior ischemia",
    "ISCLA":  "Lateral ischemia",
    "ANEUR":  "Ventricular aneurysm",
    "EL":     "Electrolyte disturbance",

    # Hypertrophy / enlargement
    "LVH":    "Left ventricular hypertrophy",
    "RVH":    "Right ventricular hypertrophy",
    "LAO/LAE":"Left atrial enlargement",
    "RAO/RAE":"Right atrial enlargement",
    "SEHYP":  "Septal hypertrophy",
    "VCLVH":  "Left ventricular hypertrophy by voltage criteria",

    # Axis / voltage
    "LAD":    "Left axis deviation",
    "RAD":    "Right axis deviation",
    "LVOLT":  "Low voltage",
    "HVOLT":  "High voltage",
    "QWAVE":  "Pathological Q waves",
    "LOWT":   "Low T waves",
    "TAB_":   "T wave abnormality",

    # Extrasystoles
    "PAC":    "Premature atrial contraction",
    "PVC":    "Premature ventricular contraction",
    "BIGU":   "Bigeminy",
    "TRIGU":  "Trigeminy",
}


# ─── Public API ────────────────────────────────────────────────────────────
def describe_snomed(raw: str | None) -> list[str]:
    """
    Convert a comma-separated SNOMED code string into a list of readable names.

    Args:
        raw: comma-separated codes, e.g. "426177001,425623009,164934002"
             or a single code like "426783006"
             or None / "" / "Unknown"

    Returns:
        List of readable diagnosis names, e.g.
        ["Sinus bradycardia", "Sinus tachycardia", "T wave abnormality"]

        Unknown codes fall back to "Unknown diagnosis (<code>)" so nothing is hidden.
    """
    if not raw:
        return []

    names: list[str] = []
    for code in raw.split(","):
        code = code.strip()
        if not code or code.lower() == "unknown":
            continue
        name = SNOMED_DESCRIPTIONS.get(code)
        names.append(name if name else f"Unknown diagnosis ({code})")

    # Remove duplicates while preserving order (some datasets list the same code twice)
    seen: set[str] = set()
    unique: list[str] = []
    for n in names:
        if n not in seen:
            seen.add(n)
            unique.append(n)
    return unique


def describe_scp(raw_scp_codes: str | dict | None) -> list[str]:
    """
    Convert PTB-XL scp_codes (dict-as-string or already-parsed dict)
    into a list of readable names.

    Args:
        raw_scp_codes: either "{'NORM': 100.0, 'LVOLT': 0.0}" or {"NORM": 100.0}

    Returns:
        List of readable diagnosis names, keeping only codes with
        likelihood > 0 (zero-confidence codes are "ruled out", not positive).
    """
    import ast

    if not raw_scp_codes:
        return []

    codes: dict
    if isinstance(raw_scp_codes, dict):
        codes = raw_scp_codes
    else:
        try:
            codes = ast.literal_eval(str(raw_scp_codes))
        except (ValueError, SyntaxError):
            return []

    if not isinstance(codes, dict):
        return []

    names: list[str] = []
    # Sort by confidence DESC so the strongest diagnosis comes first
    for code, confidence in sorted(codes.items(), key=lambda kv: -(kv[1] or 0)):
        if (confidence or 0) <= 0:
            continue
        name = SCP_DESCRIPTIONS.get(code)
        names.append(name if name else f"Unknown diagnosis ({code})")

    return names