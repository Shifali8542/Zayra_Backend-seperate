"""
ST Elevation Analyzer — ZAYRA Cardio Health AI.

Clinical thresholds (ESC/AHA guidelines):
  Limb leads  (I, II, III, aVR, aVL, aVF) : > 1.0 mm → Abnormal
  Chest leads (V1–V6)                       : > 2.0 mm → Abnormal
  1 mm = 0.1 mV  (standard ECG gain: 10 mm/mV)
"""

import numpy as np

LIMB_LEADS  = {"i", "ii", "iii", "avr", "avl", "avf"}
CHEST_LEADS = {"v1", "v2", "v3", "v4", "v5", "v6"}

LIMB_ABNORMAL_MV  = 0.10   # 1.0 mm
CHEST_ABNORMAL_MV = 0.20   # 2.0 mm
LIMB_AT_RISK_MV   = 0.05   # 0.5 mm
CHEST_AT_RISK_MV  = 0.10   # 1.0 mm
RECIPROCAL_MV     = -0.05  # depression threshold

STEMI_REGIONS = {
    "anterior":  {"v1", "v2", "v3", "v4"},
    "inferior":  {"ii", "iii", "avf"},
    "lateral":   {"i", "avl", "v5", "v6"},
    "posterior": {"v1", "v2"},
    "septal":    {"v1", "v2"},
}


def measure_st_elevation(signal: np.ndarray, sampling_rate: int) -> dict:
    """
    Measure mean ST segment elevation for one lead.
    Uses NeuroKit2 to detect R-peaks, then measures ST segment
    60ms after J-point, referenced to PR baseline.
    """
    try:
        import neurokit2 as nk

        if signal is None or len(signal) < sampling_rate:
            return _failed("Signal too short")

        cleaned = nk.ecg_clean(signal, sampling_rate=sampling_rate)
        _, info  = nk.ecg_peaks(cleaned, sampling_rate=sampling_rate)
        r_peaks  = info.get("ECG_R_Peaks", [])

        if len(r_peaks) < 2:
            return _failed("Not enough R peaks detected")

        j_offset = int(0.040 * sampling_rate)   # 40ms after R
        st_start = int(0.040 * sampling_rate)
        st_end   = int(0.100 * sampling_rate)   # 60ms ST window
        pr_start = int(0.200 * sampling_rate)   # baseline start
        pr_end   = int(0.100 * sampling_rate)   # baseline end

        elevations = []
        for r in r_peaks:
            st_s = r + st_start
            st_e = r + st_end
            pr_s = r - pr_start
            pr_e = r - pr_end

            if st_e >= len(cleaned) or pr_s < 0 or pr_e <= pr_s:
                continue

            st_voltage = np.mean(cleaned[st_s:st_e])
            baseline   = np.mean(cleaned[pr_s:pr_e])
            elevations.append(float(st_voltage - baseline))

        if not elevations:
            return _failed("Could not measure ST segments")

        mean_mv = float(np.mean(elevations))
        return {
            "elevation_mv":   round(mean_mv, 4),
            "elevation_mm":   round(mean_mv * 10, 2),
            "beats_measured": len(elevations),
            "success":        True,
            "error":          None,
        }

    except Exception as e:
        return _failed(str(e))


def _failed(msg: str) -> dict:
    return {
        "elevation_mv":   0.0,
        "elevation_mm":   0.0,
        "beats_measured": 0,
        "success":        False,
        "error":          msg,
    }


def classify_lead(lead_name: str, elevation_mm: float) -> dict:
    name = lead_name.lower().strip()

    if name in CHEST_LEADS:
        abnormal_mm = CHEST_ABNORMAL_MV * 10   # 2.0 mm
        at_risk_mm  = CHEST_AT_RISK_MV  * 10   # 1.0 mm
        lead_type   = "chest lead"
    else:
        abnormal_mm = LIMB_ABNORMAL_MV * 10    # 1.0 mm
        at_risk_mm  = LIMB_AT_RISK_MV  * 10    # 0.5 mm
        lead_type   = "limb lead"

    if elevation_mm >= abnormal_mm:
        return {
            "status": "Abnormal",
            "note": (
                f"ST segment is elevated by {elevation_mm:.1f} mm in {lead_name.upper()} "
                f"({lead_type} threshold: {abnormal_mm:.0f} mm). "
                f"This may indicate myocardial injury or ischemia."
            ),
        }
    elif elevation_mm >= at_risk_mm:
        return {
            "status": "At Risk",
            "note": (
                f"Borderline ST elevation of {elevation_mm:.1f} mm in {lead_name.upper()}. "
                f"Monitoring recommended. Concern threshold: {abnormal_mm:.0f} mm."
            ),
        }
    else:
        return {
            "status": "Normal",
            "note": f"ST segment in {lead_name.upper()} is normal ({elevation_mm:.1f} mm).",
        }


def detect_stemi_region(abnormal_leads: set) -> str:
    if not abnormal_leads:
        return "none"
    scores = {}
    for region, leads in STEMI_REGIONS.items():
        overlap = len(abnormal_leads & leads)
        if overlap > 0:
            scores[region] = overlap
    if not scores:
        return "none"
    if len(scores) >= 3:
        return "diffuse"
    return max(scores, key=scores.get)


def detect_reciprocal_changes(lead_elevations: dict) -> dict:
    depressed = [
        lead for lead, elev_mm in lead_elevations.items()
        if elev_mm <= (RECIPROCAL_MV * 10)
    ]
    if depressed:
        return {
            "reciprocal_leads": depressed,
            "note": (
                f"ST depression (reciprocal changes) in: "
                f"{', '.join(l.upper() for l in depressed)}. "
                f"This supports the ST elevation finding."
            ),
        }
    return {
        "reciprocal_leads": [],
        "note": "No reciprocal ST depression detected.",
    }


def compute_confidence(lead_results: list, reciprocal_leads: list) -> int:
    abnormal_count = sum(1 for r in lead_results if r["status"] == "Abnormal")
    at_risk_count  = sum(1 for r in lead_results if r["status"] == "At Risk")
    beats_ok       = sum(r.get("beats_measured", 0) for r in lead_results)
    total_leads    = max(len(lead_results), 1)

    score  = min(30, int((beats_ok / (total_leads * 10)) * 30))
    score += min(40, abnormal_count * 10)
    score += min(15, at_risk_count * 5)
    if reciprocal_leads:
        score += 15
    return min(100, score)


def determine_overall_status(lead_results: list, stemi_suspected: bool) -> dict:
    abnormal_count = sum(1 for r in lead_results if r["status"] == "Abnormal")
    at_risk_count  = sum(1 for r in lead_results if r["status"] == "At Risk")
    total          = len(lead_results)

    if stemi_suspected or abnormal_count >= 2:
        return {
            "status": "Critical - Possible STEMI",
            "note": (
                f"ST elevation detected in {abnormal_count} lead(s). "
                f"This is consistent with a possible STEMI (heart attack). "
                f"Immediate medical attention is strongly recommended."
            ),
        }
    elif abnormal_count == 1:
        return {
            "status": "Abnormal",
            "note": (
                "ST segment elevation found in 1 lead. "
                "This is outside the normal range. A doctor should review this result."
            ),
        }
    elif at_risk_count >= 2:
        return {
            "status": "At Risk",
            "note": (
                f"Borderline ST changes in {at_risk_count} lead(s). "
                "Not yet critical but should be monitored. Consider a follow-up ECG."
            ),
        }
    elif at_risk_count == 1:
        return {
            "status": "At Risk",
            "note": "Minor ST changes in 1 lead. Monitoring and clinical correlation recommended.",
        }
    else:
        return {
            "status": "Normal",
            "note": (
                f"ST segments are within normal limits across all {total} analyzed leads. "
                "No significant ST elevation detected."
            ),
        }


def analyze_st_elevation(signals: np.ndarray, channel_names: list, sampling_rate: int) -> dict:
    """
    Main entry point. Analyzes all leads and returns full result dict.
    """
    lead_results    = []
    lead_elevations = {}
    abnormal_leads  = set()

    for i, lead_name in enumerate(channel_names):
        lead_lower = lead_name.lower().strip()

        try:
            signal = signals[:, i]
        except IndexError:
            continue

        measurement = measure_st_elevation(signal, sampling_rate)

        if not measurement["success"]:
            lead_results.append({
                "lead":           lead_name.upper(),
                "elevation_mm":   None,
                "status":         "Unable to measure",
                "note":           f"Could not analyze {lead_name.upper()}: {measurement['error']}",
                "beats_measured": 0,
            })
            continue

        elev_mm = measurement["elevation_mm"]
        lead_elevations[lead_lower] = elev_mm

        classification = classify_lead(lead_lower, elev_mm)
        if classification["status"] == "Abnormal":
            abnormal_leads.add(lead_lower)

        lead_results.append({
            "lead":           lead_name.upper(),
            "elevation_mm":   elev_mm,
            "status":         classification["status"],
            "note":           classification["note"],
            "beats_measured": measurement["beats_measured"],
        })

    affected_region = detect_stemi_region(abnormal_leads)
    stemi_suspected = len(abnormal_leads) >= 2 and affected_region != "none"
    reciprocal      = detect_reciprocal_changes(lead_elevations)

    if reciprocal["reciprocal_leads"] and len(abnormal_leads) >= 1:
        stemi_suspected = True

    overall    = determine_overall_status(lead_results, stemi_suspected)
    confidence = compute_confidence(lead_results, reciprocal["reciprocal_leads"])

    return {
        "overall_status":      overall["status"],
        "overall_status_note": overall["note"],
        "stemi_suspected":     stemi_suspected,
        "affected_region":     affected_region,
        "lead_results":        lead_results,
        "reciprocal_leads":    reciprocal["reciprocal_leads"],
        "reciprocal_note":     reciprocal["note"],
        "confidence_score":    confidence,
    }