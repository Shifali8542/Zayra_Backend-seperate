"""
Management command to import PTB-XL dataset into ZAYRA database.

PTB-XL structure is different from original PTB:
- Metadata lives in ptbxl_database.csv (21799 rows)
- ECG files live in records500/ subfolders
- Patient identified by patient_id column in CSV

Usage:
    python manage.py import_ptbxl /path/to/ptb-xl-dataset/
    python manage.py import_ptbxl /path/to/ptb-xl-dataset/ --limit 100
    python manage.py import_ptbxl /path/to/ptb-xl-dataset/ --reset
"""

import os
import ast
import wfdb
import pandas as pd
from django.core.management.base import BaseCommand
from apps.patients.models import Patient, ECGRecord
from apps.patients.utils.dataset_label_mapper import map_ptbxl_label


def _parse_scp_codes(scp_codes_str: str) -> str:
    """
    Convert scp_codes string like "{'NORM': 100.0}" to a readable diagnosis.
    Uses scp_statements.csv to map codes to readable names.
    Falls back to the raw code if mapping not available.
    """
    try:
        codes = ast.literal_eval(scp_codes_str)
        if not codes:
            return "Unknown"
        # Return the code with highest likelihood
        top_code = max(codes, key=codes.get)
        return top_code
    except Exception:
        return "Unknown"


def _get_diagnosis_label(scp_codes_str: str, scp_df: pd.DataFrame) -> str:
    """
    Map raw SCP code to human-readable diagnosis using scp_statements.csv.
    """
    try:
        codes = ast.literal_eval(scp_codes_str)
        if not codes:
            return "Unknown"
        top_code = max(codes, key=codes.get)
        if scp_df is not None and top_code in scp_df.index:
            description = scp_df.loc[top_code, "description"]
            if pd.notna(description):
                return str(description)
        return top_code
    except Exception:
        return "Unknown"


class Command(BaseCommand):
    help = "Import PTB-XL ECG dataset into ZAYRA database"

    def add_arguments(self, parser):
        parser.add_argument(
            "dataset_path",
            type=str,
            help="Path to PTB-XL dataset root folder",
        )
        parser.add_argument(
            "--limit",
            type=int,
            default=None,
            help="Import only first N unique patients (for testing)",
        )
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Delete all existing PTB-XL patients before importing",
        )
        parser.add_argument(
            "--hz",
            type=str,
            default="500",
            choices=["100", "500"],
            help="Use records100 (100Hz) or records500 (500Hz). Default: 500",
        )

    def handle(self, *args, **options):
        dataset_path = options["dataset_path"]
        limit = options["limit"]
        reset = options["reset"]
        hz = options["hz"]
        records_folder = f"records{hz}"

        # ── Validate dataset path ────────────────────────────────
        if not os.path.exists(dataset_path):
            self.stderr.write(self.style.ERROR(f"Path not found: {dataset_path}"))
            return

        csv_path = os.path.join(dataset_path, "ptbxl_database.csv")
        if not os.path.exists(csv_path):
            self.stderr.write(self.style.ERROR(
                f"ptbxl_database.csv not found in {dataset_path}\n"
                f"Make sure you are pointing to the root PTB-XL folder."
            ))
            return

        scp_path = os.path.join(dataset_path, "scp_statements.csv")
        records_path = os.path.join(dataset_path, records_folder)
        if not os.path.exists(records_path):
            self.stderr.write(self.style.ERROR(
                f"{records_folder}/ folder not found in {dataset_path}"
            ))
            return

        # ── Optional reset ───────────────────────────────────────
        if reset:
            deleted, _ = Patient.objects.filter(
                patient_code__startswith="ptbxl_"
            ).delete()
            self.stdout.write(self.style.WARNING(
                f"Deleted {deleted} existing PTB-XL patients."
            ))

        # ── Load metadata CSV ────────────────────────────────────
        self.stdout.write("Reading ptbxl_database.csv...")
        df = pd.read_csv(csv_path, index_col="ecg_id")

        # Load SCP statements for readable diagnosis names
        scp_df = None
        if os.path.exists(scp_path):
            scp_df = pd.read_csv(scp_path, index_col=0)
            self.stdout.write("Loaded scp_statements.csv for diagnosis labels.")

        # ── Group records by patient_id ──────────────────────────
        # Each patient_id can have multiple ECG records
        patient_groups = df.groupby("patient_id")
        unique_patients = list(patient_groups.groups.keys())

        if limit:
            unique_patients = unique_patients[:limit]
            self.stdout.write(self.style.WARNING(
                f"Limit set — importing first {limit} patients only."
            ))

        total_patients = len(unique_patients)
        self.stdout.write(f"Found {total_patients} unique patients to import.\n")

        created_patients = 0
        skipped_patients = 0
        created_records = 0
        failed_records = 0

        # ── Import each patient ──────────────────────────────────
        for i, patient_id in enumerate(unique_patients, 1):
            patient_code = f"ptbxl_{int(patient_id):05d}"
            records_for_patient = patient_groups.get_group(patient_id)

            # Use first record row for patient-level demographics
            first_row = records_for_patient.iloc[0]

            # Parse demographics
            age = None
            try:
                age_val = first_row.get("age")
                if pd.notna(age_val):
                    age = int(float(age_val))
            except Exception:
                pass

            sex_raw = first_row.get("sex", None)
            sex = None
            if pd.notna(sex_raw):
                sex = "male" if int(sex_raw) == 0 else "female"

            diagnosis = _get_diagnosis_label(
                str(first_row.get("scp_codes", "{}")), scp_df
            )

            # Extra clinical info
            extra_info = {}
            for field in ["nurse", "site", "device", "report", "validated_by_human"]:
                val = first_row.get(field)
                if pd.notna(val) if not isinstance(val, str) else val:
                    extra_info[field] = str(val)

            # Create or update Patient
            patient, pat_created = Patient.objects.update_or_create(
                patient_code=patient_code,
                defaults={
                    "age": age,
                    "sex": sex,
                    "diagnosis": diagnosis,
                    "diagnosis_class": map_ptbxl_label(
                        str(first_row.get("scp_codes", "{}"))
                    ),
                    "dataset_source":  "ptb_xl",
                    "extra_info": extra_info,
                },
            )

            if pat_created:
                created_patients += 1
            else:
                skipped_patients += 1

            # ── Import each ECG record for this patient ──────────
            for ecg_id, row in records_for_patient.iterrows():
                # filename_hr is the path to 500Hz record
                # filename_lr is the path to 100Hz record
                file_col = "filename_hr" if hz == "500" else "filename_lr"
                relative_path = str(row.get(file_col, ""))

                if not relative_path:
                    failed_records += 1
                    continue

                # Full absolute path (without extension — wfdb adds it)
                full_path = os.path.join(dataset_path, relative_path)

                # Verify file exists
                if not os.path.exists(full_path + ".dat"):
                    self.stderr.write(
                        f"  Missing file: {full_path}.dat — skipping"
                    )
                    failed_records += 1
                    continue

                # Read signal metadata via wfdb
                sampling_rate = None
                num_channels = None
                channel_names = []
                num_samples = None
                duration_seconds = None

                try:
                    _, fields = wfdb.rdsamp(full_path)
                    sampling_rate = fields.get("fs")
                    num_channels = fields.get("n_sig")
                    channel_names = fields.get("sig_name", [])
                    num_samples = fields.get("sig_len")
                    if sampling_rate and num_samples:
                        duration_seconds = round(num_samples / sampling_rate, 2)
                except Exception as e:
                    self.stderr.write(
                        f"  wfdb error for ecg_id {ecg_id}: {e}"
                    )
                    failed_records += 1
                    continue

                record_name = os.path.basename(relative_path)

                ECGRecord.objects.update_or_create(
                    patient=patient,
                    record_name=record_name,
                    defaults={
                        "file_path": full_path,
                        "sampling_rate": sampling_rate,
                        "num_channels": num_channels,
                        "channel_names": channel_names,
                        "num_samples": num_samples,
                        "duration_seconds": duration_seconds,
                    },
                )
                created_records += 1

            # Progress log every 100 patients
            if i % 100 == 0 or i == total_patients:
                self.stdout.write(
                    f"[{i}/{total_patients}] {patient_code} — "
                    f"{len(records_for_patient)} records — {diagnosis}"
                )

        # ── Summary ──────────────────────────────────────────────
        self.stdout.write(self.style.SUCCESS(
            f"\nDone!\n"
            f"  Patients created:  {created_patients}\n"
            f"  Patients updated:  {skipped_patients}\n"
            f"  ECG records saved: {created_records}\n"
            f"  Records failed:    {failed_records}\n"
            f"  Total in DB:       {Patient.objects.count()} patients, "
            f"{ECGRecord.objects.count()} records"
        ))