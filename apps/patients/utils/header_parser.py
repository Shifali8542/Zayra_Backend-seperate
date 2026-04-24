"""
PTB .hea Header File Parser
Extracts all clinical metadata from WFDB header files.
"""
import os
import re
from typing import Dict, Optional, Any


# Mapping of header field labels to clean snake_case keys
FIELD_MAPPING = {
    "age": "age",
    "sex": "sex",
    "ecg date": "ecg_date",
    "diagnose": "diagnose",
    "reason for admission": "reason_for_admission",
    "acute infarction (localization)": "acute_infarction_localization",
    "former infarction (localization)": "former_infarction_localization",
    "additional diagnoses": "additional_diagnoses",
    "smoker": "smoker",
    "number of coronary vessels involved": "coronary_vessels_involved",
    "infarction date (acute)": "acute_infarction_date",
    "previous infarction (1) date": "previous_infarction_date",
    "hemodynamics": "hemodynamics",
    "catheterization date": "catheterization_date",
    "ventriculography": "ventriculography",
    "chest x-ray": "chest_xray",
    "peripheral blood pressure (syst/diast)": "blood_pressure",
    "pulmonary artery pressure (at rest)": "pulmonary_artery_pressure",
    "cardiac index (at rest)": "cardiac_index",
    "hemodynamic exercise": "hemodynamic_exercise",
    "echocardiography": "echocardiography",
    "therapy": "therapy",
    "medication pre admission": "medication_pre_admission",
    "hemodynamics at rest": "hemodynamics_at_rest",
}


def parse_header_file(hea_path: str) -> Dict[str, Any]:
    """
    Parse a PTB .hea file and extract all clinical metadata.

    Args:
        hea_path: Full path to the .hea file

    Returns:
        Dictionary with structured patient clinical data
    """
    result = {
        "age": None,
        "sex": None,
        "diagnosis": None,
        "extra_info": {},
    }

    if not os.path.exists(hea_path):
        return result

    try:
        with open(hea_path, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                # Only process comment lines (start with #)
                if not line.startswith("#"):
                    continue

                # Remove # and whitespace
                comment = line.lstrip("#").strip()
                if not comment or ":" not in comment:
                    continue

                # Split on first colon only
                parts = comment.split(":", 1)
                if len(parts) != 2:
                    continue

                label = parts[0].strip().lower()
                value = parts[1].strip()

                # Skip empty values or section headers
                if not value or value.lower() in ("n/a", "na", "-"):
                    if label not in FIELD_MAPPING:
                        continue

                # Process known fields
                if label in FIELD_MAPPING:
                    key = FIELD_MAPPING[label]
                    cleaned_value = _clean_value(value)

                    # Special handling for age, sex, diagnosis
                    if key == "age":
                        result["age"] = _parse_age(cleaned_value)
                    elif key == "sex":
                        result["sex"] = cleaned_value.lower()
                    elif key == "reason_for_admission":
                        if cleaned_value.lower() not in ("n/a", "na", "-", "none", ""):
                            result["diagnosis"] = cleaned_value
                            result["extra_info"][key] = cleaned_value
                        # if n/a — leave diagnosis as None, don't store in extra_info
                    else:
                        if cleaned_value and cleaned_value.lower() not in ("n/a", "na", "-"):
                            result["extra_info"][key] = cleaned_value

    except Exception as e:
        print(f"Error parsing header {hea_path}: {e}")

    return result


def _clean_value(value: str) -> str:
    """Clean up a value string — remove extra whitespace, normalize."""
    return re.sub(r"\s+", " ", value).strip()


def _parse_age(value: str) -> Optional[int]:
    """Try to parse age as an integer."""
    try:
        # Extract first number from the string
        match = re.search(r"\d+", value)
        if match:
            return int(match.group())
    except (ValueError, AttributeError):
        pass
    return None