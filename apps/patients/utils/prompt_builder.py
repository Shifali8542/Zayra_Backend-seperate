"""
Clinical Prompt Builder for Orinn AI.
Single responsibility: converts patient + ECG data into a clinical text prompt.
"""
from typing import Dict, Any, Optional


def build_cardiac_prompt(
    age: Optional[int],
    sex: Optional[str],
    diagnosis: Optional[str],
    ecg_metrics: Dict[str, Any],
    extra_info: Optional[Dict] = None,
) -> str:
    """
    Build a structured clinical prompt from patient and ECG data.
    Uses Orinn Template 5 (Differential) + Template 6 (Risk Stratification).
    """
    age_str = f"{age}-year-old" if age else "Age unknown"
    sex_str = sex or "sex unknown"
    dx_str = diagnosis or "No known diagnosis"

    bpm = ecg_metrics.get("heart_rate_bpm")
    hrv = ecg_metrics.get("hrv_ms")
    rhythm = ecg_metrics.get("rhythm", "Unknown")
    hr_min = ecg_metrics.get("heart_rate_min")
    hr_max = ecg_metrics.get("heart_rate_max")
    num_beats = ecg_metrics.get("num_beats")
    quality = ecg_metrics.get("quality_score")

    # Build extra clinical history from PTB header data
    extra_lines = ""
    if extra_info:
        relevant_keys = [
            "blood_pressure", "smoker", "coronary_vessels_involved",
            "medication_pre_admission", "reason_for_admission",
        ]
        for key in relevant_keys:
            if key in extra_info:
                label = key.replace("_", " ").title()
                extra_lines += f"\n- {label}: {extra_info[key]}"

    prompt = f"""Clinical Scenario:
{age_str} {sex_str} with known history of {dx_str}.

ECG Findings:
- Heart Rate: {bpm} bpm
- HRV (RMSSD): {hrv} ms
- Rhythm: {rhythm}
- Min HR: {hr_min} bpm, Max HR: {hr_max} bpm
- Total beats detected: {num_beats}
- Signal quality score: {quality}
{extra_lines}

Please provide:
1. Cardiac risk stratification (Low/Moderate/High/Critical) with a numeric risk score (0-100)
2. Key ECG findings and clinical interpretation
3. Prioritized differential diagnosis
4. Evidence-based management recommendation

Output ONLY valid JSON in this exact schema:
{{
  "risk_level": "Low | Moderate | High | Critical",
  "risk_score": 0-100,
  "findings": ["finding 1", "finding 2"],
  "differential": ["diagnosis 1", "diagnosis 2"],
  "narrative": "clinical summary in 2-3 sentences",
  "recommendation": "what the clinician should do next"
}}"""

    return prompt