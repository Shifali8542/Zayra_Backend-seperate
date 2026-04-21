"""
Management command: import_cpsc
--------------------------------
Imports CPSC 2018 ECG dataset into the ZAYRA database.

YOUR CPSC_WFDB folder structure:
    A0001.hea   — header with Age, Sex, Dx in comment lines
    A0001.mat   — ECG signal
    A0002.hea / .mat
    ...

The .hea first line format is:
    A0001 12 500 7500 12-May-2020 12:33:59

WHY WE READ .hea MANUALLY:
    wfdb.rdheader() fails on some versions when the .hea signal lines
    reference "A0001.mat" with extension. We parse manually — reliable.

Usage:
    python manage.py import_cpsc "/Users/shifaligupta/Desktop/ZAYRA DOC/CPSC_WFDB"
    python manage.py import_cpsc "/path/to/CPSC_WFDB" --limit 100
    python manage.py import_cpsc "/path/to/CPSC_WFDB" --reset
"""

import os
from django.core.management.base import BaseCommand
from apps.patients.models import Patient, ECGRecord
from apps.patients.utils.dataset_label_mapper import map_georgia_label  # same SNOMED logic


def _parse_hea_file(hea_path: str) -> dict:
    """
    Manually parse a CPSC .hea file.

    Line 1 example:
        A0001 12 500 7500 12-May-2020 12:33:59

    Comment lines:
        #Age: 74
        #Sex: Male
        #Dx: 59118001
        #Rx: Unknown

    Returns:
        { "n_sig": 12, "fs": 500, "sig_len": 7500,
          "age": 74, "sex": "M", "dx": "59118001" }
    """
    result = {
        "n_sig": None,
        "fs": None,
        "sig_len": None,
        "age": None,
        "sex": None,
        "dx": "",
    }

    try:
        with open(hea_path, "r", encoding="utf-8", errors="ignore") as f:
            lines = f.readlines()
    except Exception:
        return result

    if not lines:
        return result

    # ── Line 1: record_name n_sig fs sig_len [date time] ────────────────────
    parts = lines[0].strip().split()
    try:
        result["n_sig"]   = int(parts[1])
        result["fs"]      = int(parts[2])
        result["sig_len"] = int(parts[3])
    except (IndexError, ValueError):
        pass

    # ── Comment lines ────────────────────────────────────────────────────────
    for line in lines:
        line = line.strip()
        if not line.startswith("#"):
            continue

        content = line[1:].strip()
        low = content.lower()

        if low.startswith("age:"):
            raw = content.split(":", 1)[1].strip()
            try:
                result["age"] = int(float(raw))
            except ValueError:
                pass

        elif low.startswith("sex:"):
            raw = content.split(":", 1)[1].strip().lower()
            result["sex"] = "M" if raw in ("male", "m") else "F" if raw in ("female", "f") else None

        elif low.startswith("dx:"):
            result["dx"] = content.split(":", 1)[1].strip()

    return result


def _scan_record_names(dataset_path: str) -> list[str]:
    """Return sorted list of record names by scanning for .hea files."""
    return sorted(
        os.path.splitext(f)[0]
        for f in os.listdir(dataset_path)
        if f.endswith(".hea")
    )


class Command(BaseCommand):
    help = "Import CPSC 2018 ECG dataset into ZAYRA database"

    def add_arguments(self, parser):
        parser.add_argument(
            "dataset_path",
            type=str,
            help="Path to CPSC_WFDB folder (contains A0001.hea, A0001.mat, ...)",
        )
        parser.add_argument(
            "--limit", type=int, default=None,
            help="Only import first N records (for testing)",
        )
        parser.add_argument(
            "--reset", action="store_true",
            help="Delete all existing cpsc_* patients first",
        )

    # ─────────────────────────────────────────────────────────────────────────
    def handle(self, *args, **options):
        dataset_path = options["dataset_path"]
        limit        = options["limit"]
        reset        = options["reset"]

        if not os.path.isdir(dataset_path):
            self.stderr.write(self.style.ERROR(f"Folder not found: {dataset_path}"))
            return

        # ── Optional reset ────────────────────────────────────────────────────
        if reset:
            deleted, _ = Patient.objects.filter(
                patient_code__startswith="cpsc_"
            ).delete()
            self.stdout.write(self.style.WARNING(
                f"Reset: deleted {deleted} CPSC patients."
            ))

        # ── Scan for all .hea files ───────────────────────────────────────────
        record_names = _scan_record_names(dataset_path)
        if not record_names:
            self.stderr.write(self.style.ERROR(
                "No .hea files found. Check your dataset_path."
            ))
            return

        if limit:
            record_names = record_names[:limit]

        total = len(record_names)
        self.stdout.write(f"Found {total} CPSC records to import.\n")

        created_patients = 0
        created_records  = 0
        skipped          = 0
        errors           = 0

        # ── Main loop ─────────────────────────────────────────────────────────
        for idx, record_name in enumerate(record_names, 1):

            if idx % 200 == 0 or idx == total:
                self.stdout.write(f"  [{idx}/{total}]  {record_name}")

            hea_path = os.path.join(dataset_path, record_name + ".hea")

            if not os.path.exists(hea_path):
                self.stderr.write(f"  SKIP {record_name}: .hea not found")
                errors += 1
                continue

            # ── Parse manually ────────────────────────────────────────────────
            meta = _parse_hea_file(hea_path)

            if meta["fs"] is None:
                self.stderr.write(f"  SKIP {record_name}: could not parse header")
                errors += 1
                continue

            diagnosis_class = map_georgia_label(meta["dx"])
            diagnosis_text  = meta["dx"] or "Unknown"

            # ── Patient: cpsc_A0001 ───────────────────────────────────────────
            patient_code = f"cpsc_{record_name}"

            patient, p_created = Patient.objects.get_or_create(
                patient_code=patient_code,
                defaults={
                    "age":             meta["age"],
                    "sex":             meta["sex"],
                    "diagnosis":       diagnosis_text,
                    "diagnosis_class": diagnosis_class,
                    "dataset_source":  "cpsc_2018",
                    "extra_info": {
                        "dataset":      "cpsc_2018",
                        "snomed_codes": meta["dx"],
                    },
                },
            )
            if p_created:
                created_patients += 1

            # ── ECGRecord ─────────────────────────────────────────────────────
            file_path = os.path.join(dataset_path, record_name)

            _, r_created = ECGRecord.objects.get_or_create(
                patient=patient,
                record_name=record_name,
                defaults={
                    "file_path":        file_path,
                    "sampling_rate":    float(meta["fs"]),
                    "num_channels":     meta["n_sig"],
                    "channel_names":    [],
                    "num_samples":      meta["sig_len"],
                    "duration_seconds": round(meta["sig_len"] / meta["fs"], 2)
                                        if meta["sig_len"] and meta["fs"] else None,
                },
            )
            if r_created:
                created_records += 1
            else:
                skipped += 1

        # ── Summary ───────────────────────────────────────────────────────────
        self.stdout.write("\n" + "─" * 50)
        self.stdout.write(self.style.SUCCESS(
            f"CPSC 2018 import complete!\n"
            f"  Patients created : {created_patients}\n"
            f"  ECG records      : {created_records}\n"
            f"  Skipped (exist)  : {skipped}\n"
            f"  Errors           : {errors}"
        ))
        self.stdout.write(
            "\nNext → python manage.py assign_splits --reset"
        )
