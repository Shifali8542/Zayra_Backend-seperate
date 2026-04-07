"""
Management command to import PTB dataset metadata into the database.
Usage: python manage.py import_ptb /path/to/ptb-diagnostic-ecg-database-1.0.0
"""
import os
import wfdb
from django.core.management.base import BaseCommand
from apps.patients.models import Patient, ECGRecord
class Command(BaseCommand):
    help = "Import PTB Diagnostic ECG Database metadata into Django database"

    def add_arguments(self, parser):
        parser.add_argument("dataset_path", type=str, help="Path to PTB dataset folder")

    def handle(self, *args, **options):
        dataset_path = options["dataset_path"]

        if not os.path.exists(dataset_path):
            self.stderr.write(self.style.ERROR(f"Path not found: {dataset_path}"))
            return

        patient_dirs = sorted([
            d for d in os.listdir(dataset_path)
            if os.path.isdir(os.path.join(dataset_path, d)) and d.startswith("patient")
        ])

        self.stdout.write(f"Found {len(patient_dirs)} patients\n")

        for i, patient_id in enumerate(patient_dirs, 1):
            patient_path = os.path.join(dataset_path, patient_id)
            dat_files = sorted([f for f in os.listdir(patient_path) if f.endswith(".dat")])

            if not dat_files:
                continue

            first_record = dat_files[0].replace(".dat", "")
            first_record_path = os.path.join(patient_path, first_record)
            hea_path = first_record_path + ".hea"

            age, sex, diagnosis, extra = self._parse_header(hea_path)

            patient, created = Patient.objects.update_or_create(
                patient_code=patient_id,
                defaults={
                    "age": age,
                    "sex": sex,
                    "diagnosis": diagnosis,
                    "extra_info": extra,
                },
            )

            action = "Created" if created else "Updated"

            for dat_file in dat_files:
                record_name = dat_file.replace(".dat", "")
                record_path = os.path.join(patient_path, record_name)

                try:
                    _, fields = wfdb.rdsamp(record_path)
                    fs = fields.get("fs", None)
                    sig_names = fields.get("sig_name", [])
                    n_sig = fields.get("n_sig", 0)
                    sig_len = fields.get("sig_len", 0)

                    ECGRecord.objects.update_or_create(
                        patient=patient,
                        record_name=record_name,
                        defaults={
                            "file_path": record_path,
                            "sampling_rate": fs,
                            "num_channels": n_sig,
                            "channel_names": sig_names,
                            "num_samples": sig_len,
                            "duration_seconds": round(sig_len / fs, 2) if fs else None,
                        },
                    )
                except Exception as e:
                    self.stderr.write(f"  Error reading {record_name}: {e}")

            self.stdout.write(
                f"[{i}/{len(patient_dirs)}] {action} {patient_id} - "
                f"{len(dat_files)} records - {diagnosis or 'No diagnosis'}"
            )

        total_patients = Patient.objects.count()
        total_records = ECGRecord.objects.count()
        self.stdout.write(self.style.SUCCESS(
            f"\nDone! {total_patients} patients, {total_records} ECG records imported."
        ))

    def _parse_header(self, hea_path):
        age = None
        sex = None
        diagnosis = None
        extra = {}

        if not os.path.exists(hea_path):
            return age, sex, diagnosis, extra

        try:
            with open(hea_path, "r") as f:
                for line in f:
                    line = line.strip()
                    if not line.startswith("#"):
                        continue
                    comment = line.lstrip("#").strip()
                    cl = comment.lower()

                    if cl.startswith("age"):
                        parts = comment.split(":", 1) if ":" in comment else comment.split(" ", 1)
                        if len(parts) > 1:
                            try:
                                age = int(parts[1].strip())
                            except ValueError:
                                extra["age_raw"] = parts[1].strip()

                    elif cl.startswith("sex"):
                        parts = comment.split(":", 1) if ":" in comment else comment.split(" ", 1)
                        if len(parts) > 1:
                            sex = parts[1].strip()

                    elif "reason for admission" in cl:
                        parts = comment.split(":", 1)
                        if len(parts) > 1:
                            diagnosis = parts[1].strip()

                    elif cl.startswith("medication") or cl.startswith("history"):
                        parts = comment.split(":", 1)
                        if len(parts) > 1:
                            key = parts[0].strip().lower().replace(" ", "_")
                            extra[key] = parts[1].strip()
        except Exception:
            pass

        return age, sex, diagnosis, extra
