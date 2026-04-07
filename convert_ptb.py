"""
PTB Diagnostic ECG Database Converter
=====================================
Converts raw WFDB (.dat, .hea, .xyz) files into CSV format.
Each patient's records are saved into a single output folder.

Usage:
    python convert_ptb.py

Requirements:
    pip install wfdb pandas numpy
"""

import os
import sys
import pandas as pd
import numpy as np
import wfdb


# ──────────────────────────────────────────────
# CONFIGURATION - Update these paths as needed
# ──────────────────────────────────────────────
# Path to the PTB dataset folder (containing patient001, patient002, etc.)
DATASET_DIR = "/Users/shifaligupta/Downloads/ptb-diagnostic-ecg-database-1.0.0 3"

# Output folder for converted CSV files
OUTPUT_DIR = "/Users/shifaligupta/Downloads/ptb_converted"


def extract_metadata_from_header(hea_path):
    """
    Extract clinical metadata (age, sex, diagnosis, etc.) from .hea file comments.
    """
    metadata = {
        "age": None,
        "sex": None,
        "diagnosis": None,
        "extra_info": [],
    }

    try:
        with open(hea_path, "r") as f:
            for line in f:
                line = line.strip()
                if not line.startswith("#"):
                    continue
                comment = line.lstrip("#").strip()
                comment_lower = comment.lower()

                if comment_lower.startswith("age"):
                    # e.g., "age: 56" or "Age 56"
                    parts = comment.split(":", 1) if ":" in comment else comment.split(" ", 1)
                    if len(parts) > 1:
                        age_str = parts[1].strip()
                        try:
                            metadata["age"] = int(age_str)
                        except ValueError:
                            metadata["age"] = age_str

                elif comment_lower.startswith("sex"):
                    parts = comment.split(":", 1) if ":" in comment else comment.split(" ", 1)
                    if len(parts) > 1:
                        metadata["sex"] = parts[1].strip()

                elif "reason for admission" in comment_lower or "diagnosis" in comment_lower:
                    parts = comment.split(":", 1)
                    if len(parts) > 1:
                        metadata["diagnosis"] = parts[1].strip()

                elif comment:
                    metadata["extra_info"].append(comment)

    except Exception as e:
        print(f"  Warning: Could not read header {hea_path}: {e}")

    return metadata


def convert_record(record_path, patient_id, output_dir):
    """
    Convert a single WFDB record (.dat + .hea) to CSV.
    Returns metadata dict or None on failure.
    """
    record_name = os.path.basename(record_path)

    try:
        # Read the WFDB record
        signals, fields = wfdb.rdsamp(record_path)
    except Exception as e:
        print(f"  Skipping {record_name}: {e}")
        return None

    # Build a DataFrame with all signal channels
    sig_names = fields.get("sig_name", [f"ch_{i}" for i in range(signals.shape[1])])
    df = pd.DataFrame(signals, columns=sig_names)

    # Add metadata columns
    df.insert(0, "sample_index", range(len(df)))
    df.insert(0, "patient_id", patient_id)
    df.insert(0, "record", record_name)

    # Add sampling frequency info
    fs = fields.get("fs", None)
    df["sampling_rate_hz"] = fs

    # Save to CSV
    csv_filename = f"{record_name}.csv"
    csv_path = os.path.join(output_dir, csv_filename)
    df.to_csv(csv_path + ".gz", index=False, compression="gzip")

    # Extract metadata from .hea file
    hea_path = record_path + ".hea"
    metadata = extract_metadata_from_header(hea_path) if os.path.exists(hea_path) else {}
    metadata["record"] = record_name
    metadata["num_channels"] = len(sig_names)
    metadata["channel_names"] = sig_names
    metadata["sampling_rate"] = fs
    metadata["num_samples"] = len(df)
    metadata["duration_sec"] = round(len(df) / fs, 2) if fs else None

    return metadata


def convert_patient(patient_dir, patient_id, output_base_dir):
    """
    Convert all records for a single patient.
    Creates one output folder per patient with all CSVs + a summary JSON.
    """
    # Create patient output folder
    patient_output_dir = os.path.join(output_base_dir, patient_id)
    os.makedirs(patient_output_dir, exist_ok=True)

    # Find all unique records (based on .dat files)
    dat_files = sorted([f for f in os.listdir(patient_dir) if f.endswith(".dat")])

    if not dat_files:
        print(f"  No .dat files found in {patient_dir}")
        return 0

    records_metadata = []

    for dat_file in dat_files:
        record_name = dat_file.replace(".dat", "")
        record_path = os.path.join(patient_dir, record_name)

        print(f"  Converting: {record_name}")
        meta = convert_record(record_path, patient_id, patient_output_dir)

        if meta:
            records_metadata.append(meta)

    # Save patient summary
    if records_metadata:
        summary = {
            "patient_id": patient_id,
            "num_records": len(records_metadata),
            "diagnosis": records_metadata[0].get("diagnosis"),
            "age": records_metadata[0].get("age"),
            "sex": records_metadata[0].get("sex"),
            "records": [m["record"] for m in records_metadata],
        }

        summary_df = pd.DataFrame([summary])
        summary_df.to_csv(
            os.path.join(patient_output_dir, f"{patient_id}_summary.csv"),
            index=False,
        )

    return len(records_metadata)


def main():
    print("=" * 60)
    print("PTB Diagnostic ECG Database Converter")
    print("=" * 60)

    # Check dataset directory
    if not os.path.exists(DATASET_DIR):
        print(f"\nError: Dataset directory not found: {DATASET_DIR}")
        print("Please update DATASET_DIR in this script to point to your PTB dataset.")
        sys.exit(1)

    # Create output directory
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    print(f"\nInput:  {DATASET_DIR}")
    print(f"Output: {OUTPUT_DIR}\n")

    # Find all patient directories
    patient_dirs = sorted([
        d for d in os.listdir(DATASET_DIR)
        if os.path.isdir(os.path.join(DATASET_DIR, d)) and d.startswith("patient")
    ])

    if not patient_dirs:
        print("Error: No patient directories found!")
        sys.exit(1)

    print(f"Found {len(patient_dirs)} patients\n")

    total_records = 0
    all_summaries = []

    for i, patient_id in enumerate(patient_dirs, 1):
        patient_path = os.path.join(DATASET_DIR, patient_id)
        print(f"[{i}/{len(patient_dirs)}] Processing {patient_id}...")

        count = convert_patient(patient_path, patient_id, OUTPUT_DIR)
        total_records += count

        # Collect summary info for master CSV
        summary_path = os.path.join(OUTPUT_DIR, patient_id, f"{patient_id}_summary.csv")
        if os.path.exists(summary_path):
            all_summaries.append(pd.read_csv(summary_path))

    # Create master summary CSV
    if all_summaries:
        master_df = pd.concat(all_summaries, ignore_index=True)
        master_path = os.path.join(OUTPUT_DIR, "all_patients_summary.csv")
        master_df.to_csv(master_path, index=False)
        print(f"\nMaster summary saved: {master_path}")

    print("\n" + "=" * 60)
    print(f"Conversion complete!")
    print(f"  Patients processed : {len(patient_dirs)}")
    print(f"  Records converted  : {total_records}")
    print(f"  Output directory   : {OUTPUT_DIR}")
    print("=" * 60)


if __name__ == "__main__":
    main()