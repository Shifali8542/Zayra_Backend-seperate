"""
Management command: import_georgia
-----------------------------------
Imports Georgia 12-Lead ECG dataset into the ZAYRA database.

YOUR Georgia folder structure:
    E00001.hea   — header with Age, Sex, Dx in comment lines
    E00001.mat   — ECG signal
    E00002.hea / .mat
    ...

The .hea first line format is:
    E00001.mat 12 500 5000 05-May-2020 14:50:55

WHY WE READ .hea MANUALLY:
    wfdb.rdheader() fails on this dataset because the first line
    references "E00001.mat" (with extension) which confuses the
    wfdb parser. We parse the .hea file ourselves — simple and reliable.

Usage:
    python manage.py import_georgia "/Users/shifaligupta/Desktop/ZAYRA DOC/Georgia"
    python manage.py import_georgia "/path/to/Georgia" --limit 100
    python manage.py import_georgia "/path/to/Georgia" --reset
"""

import os
from django.core.management.base import BaseCommand
from apps.patients.models import Patient, ECGRecord
from apps.patients.utils.dataset_label_mapper import map_georgia_label


def _parse_hea_file(hea_path: str) -> dict:
    """
    Manually parse a .hea file to extract signal info and clinical metadata.

    .hea file structure:
        Line 1:  E00001.mat 12 500 5000 05-May-2020 14:50:55
                 ^record    ^leads ^fs  ^samples
        Lines 2-13: signal info (one per lead) — we skip these
        Comment lines starting with #:
                 #Age: 52
                 #Sex: Female
                 #Dx: 426783006,164909002
                 #Rx: Unknown
                 #Hx: Unknown
                 #Sx: Unknown

    Returns dict:
        {
            "n_sig": 12,
            "fs": 500,
            "sig_len": 5000,
            "age": 52,
            "sex": "F",
            "dx": "426783006,164909002",
        }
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

    # ── Parse line 1: record_name n_sig fs sig_len [date time] ──────────────
    # Example: "E00001.mat 12 500 5000 05-May-2020 14:50:55"
    first_line = lines[0].strip()
    parts = first_line.split()
    try:
        result["n_sig"]   = int(parts[1])   # 12 leads
        result["fs"]      = int(parts[2])   # 500 Hz
        result["sig_len"] = int(parts[3])   # 5000 samples
    except (IndexError, ValueError):
        pass

    # ── Parse comment lines starting with # ──────────────────────────────────
    for line in lines:
        line = line.strip()
        if not line.startswith("#"):
            continue

        content = line[1:].strip()   # remove the # character

        low = content.lower()

        if low.startswith("age:"):
            raw = content.split(":", 1)[1].strip()
            try:
                result["age"] = int(float(raw))   # handles "52", "52.0", ignores "NaN"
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
    help = "Import Georgia 12-Lead ECG dataset into ZAYRA database"

    def add_arguments(self, parser):
        parser.add_argument(
            "dataset_path",
            type=str,
            help="Path to Georgia folder (contains E00001.hea, E00001.mat, ...)",
        )
        parser.add_argument(
            "--limit",
            type=int,
            default=None,
            help="Only import first N records (for testing)",
        )
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Delete all existing georgia_* patients first",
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
                patient_code__startswith="georgia_"
            ).delete()
            self.stdout.write(self.style.WARNING(
                f"Reset: deleted {deleted} existing Georgia patients."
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
        self.stdout.write(f"Found {total} Georgia records to import.\n")

        created_patients = 0
        created_records  = 0
        skipped          = 0
        errors           = 0

        # ── Main loop ─────────────────────────────────────────────────────────
        for idx, record_name in enumerate(record_names, 1):

            if idx % 500 == 0 or idx == total:
                self.stdout.write(f"  [{idx}/{total}]  {record_name}")

            hea_path = os.path.join(dataset_path, record_name + ".hea")

            if not os.path.exists(hea_path):
                self.stderr.write(f"  SKIP {record_name}: .hea file not found")
                errors += 1
                continue

            # ── Parse .hea manually ───────────────────────────────────────────
            meta = _parse_hea_file(hea_path)

            if meta["fs"] is None:
                self.stderr.write(f"  SKIP {record_name}: could not parse header line 1")
                errors += 1
                continue

            diagnosis_class = map_georgia_label(meta["dx"])
            diagnosis_text  = meta["dx"] or "Unknown"

            # ── Patient: georgia_E00001 ───────────────────────────────────────
            patient_code = f"georgia_{record_name}"

            patient, p_created = Patient.objects.get_or_create(
                patient_code=patient_code,
                defaults={
                    "age":             meta["age"],
                    "sex":             meta["sex"],
                    "diagnosis":       diagnosis_text,
                    "diagnosis_class": diagnosis_class,
                    "dataset_source":  "georgia_12lead",
                    "extra_info": {
                        "dataset":      "georgia_12lead",
                        "snomed_codes": meta["dx"],
                    },
                },
            )
            if p_created:
                created_patients += 1

            # ── ECGRecord ─────────────────────────────────────────────────────
            file_path = os.path.join(dataset_path, record_name)   # no extension

            _, r_created = ECGRecord.objects.get_or_create(
                patient=patient,
                record_name=record_name,
                defaults={
                    "file_path":        file_path,
                    "sampling_rate":    float(meta["fs"]),
                    "num_channels":     meta["n_sig"],
                    "channel_names":    [],   # not parsed from manual read
                    "num_samples":      meta["sig_len"],
                    "duration_seconds": round(meta["sig_len"] / meta["fs"], 2)
                                        if meta["sig_len"] and meta["fs"] else None,
                    # split assigned later by assign_splits
                },
            )
            if r_created:
                created_records += 1
            else:
                skipped += 1

        # ── Summary ───────────────────────────────────────────────────────────
        self.stdout.write("\n" + "─" * 50)
        self.stdout.write(self.style.SUCCESS(
            f"Georgia 12-Lead import complete!\n"
            f"  Patients created : {created_patients}\n"
            f"  ECG records      : {created_records}\n"
            f"  Skipped (exist)  : {skipped}\n"
            f"  Errors           : {errors}"
        ))
        self.stdout.write(
            "\nNext → python manage.py assign_splits --reset"
        )
