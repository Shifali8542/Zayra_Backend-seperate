"""
Django management command to export PTB wave analysis for ALL patients to Excel.
Usage: python manage.py export_wave_analysis
Usage: python manage.py export_wave_analysis --output /path/to/output.xlsx
"""
import numpy as np
import wfdb
import neurokit2 as nk
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment
from django.core.management.base import BaseCommand
from apps.patients.models import Patient


class Command(BaseCommand):
    help = "Export wave analysis of all PTB patients to Excel"

    def add_arguments(self, parser):
        parser.add_argument(
            "--output",
            type=str,
            default="ptb_wave_analysis.xlsx",
            help="Output file path (default: ptb_wave_analysis.xlsx)",
        )

    def handle(self, *args, **options):
        output_path = options["output"]
        patients = Patient.objects.prefetch_related("ecg_records").all()
        total_patients = patients.count()

        self.stdout.write(f"Starting export for {total_patients} patients...")

        # ── Excel setup ──────────────────────────────────────
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "PTB Wave Analysis"

        # Header row
        headers = [
            "Patient Code", "Record Name", "Age", "Sex", "Diagnosis",
            "Sampling Rate (Hz)", "Lead Analyzed",
            "P Waves", "Q Waves", "R Waves", "S Waves", "T Waves",
            "PR Interval (ms)", "QRS Duration (ms)", "QT Interval (ms)",
            "Heart Rate (bpm)", "Rhythm", "HRV (ms)",
            "Num Beats", "Quality Score", "Error",
        ]

        header_fill = PatternFill(start_color="1D9E75", end_color="1D9E75", fill_type="solid")
        header_font = Font(color="FFFFFF", bold=True)

        for col_idx, header in enumerate(headers, start=1):
            cell = ws.cell(row=1, column=col_idx, value=header)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center")

        # ── Process each patient ──────────────────────────────
        row_num = 2
        processed = 0
        errors = 0

        for patient in patients:
            for record in patient.ecg_records.all():
                row_data = self._analyze_record(patient, record)
                for col_idx, value in enumerate(row_data, start=1):
                    ws.cell(row=row_num, column=col_idx, value=value)
                row_num += 1

                if row_data[-1]:  # last column is error
                    errors += 1
                else:
                    processed += 1

            self.stdout.write(
                f"  Done: {patient.patient_code} "
                f"({patient.ecg_records.count()} records)"
            )

        # ── Column widths ──────────────────────────────────────
        col_widths = [14, 16, 6, 6, 35, 16, 14, 9, 9, 9, 9, 9, 16, 18, 16, 16, 22, 10, 12, 14, 40]
        for col_idx, width in enumerate(col_widths, start=1):
            ws.column_dimensions[
                openpyxl.utils.get_column_letter(col_idx)
            ].width = width

        # ── Save ──────────────────────────────────────────────
        wb.save(output_path)
        self.stdout.write(self.style.SUCCESS(
            f"\nExport complete: {output_path}"
            f"\n  Total rows: {row_num - 2}"
            f"\n  Successful: {processed}"
            f"\n  Errors: {errors}"
        ))

    def _analyze_record(self, patient, record):
        """Analyze one ECG record and return a row list."""
        base = [
            patient.patient_code,
            record.record_name,
            patient.age,
            patient.sex,
            patient.diagnosis,
            record.sampling_rate,
            "ii",
        ]

        try:
            signals, fields = wfdb.rdsamp(record.file_path)
            channel_names = fields.get("sig_name", [])
            sampling_rate = int(fields.get("fs", 1000))
            lead_index = channel_names.index("ii") if "ii" in channel_names else 1
            lead_signal = signals[:, lead_index]

            # Clean + detect peaks
            cleaned = nk.ecg_clean(lead_signal, sampling_rate=sampling_rate)
            _, info = nk.ecg_peaks(cleaned, sampling_rate=sampling_rate)
            r_peaks = info.get("ECG_R_Peaks", [])

            if len(r_peaks) == 0:
                return base + [None]*12 + ["No R peaks detected"]

            # Wave delineation
            _, waves_dict = nk.ecg_delineate(
                cleaned, r_peaks,
                sampling_rate=sampling_rate,
                method="dwt",
                show=False,
            )

            def _clean_col(key):
                arr = waves_dict.get(key, [])
                return sorted([
                    int(v) for v in arr
                    if v is not None and not np.isnan(float(v)) and v > 0
                ])

            p_peaks = _clean_col("ECG_P_Peaks")
            q_peaks = _clean_col("ECG_Q_Peaks")
            s_peaks = _clean_col("ECG_S_Peaks")
            t_peaks = _clean_col("ECG_T_Peaks")

            # Intervals
            def _avg(lst):
                return round(float(np.mean(lst)), 1) if lst else None

            pr_values = []
            for r in r_peaks:
                candidates = [p for p in p_peaks if p < r and (r - p) < sampling_rate]
                if candidates:
                    pr_values.append(round((r - max(candidates)) / sampling_rate * 1000, 1))

            qrs_values = []
            for r in r_peaks:
                q_c = [q for q in q_peaks if q < r and (r - q) < sampling_rate * 0.1]
                s_c = [s for s in s_peaks if s > r and (s - r) < sampling_rate * 0.1]
                if q_c and s_c:
                    qrs_values.append(round((min(s_c) - max(q_c)) / sampling_rate * 1000, 1))

            qt_values = []
            for r in r_peaks:
                q_c = [q for q in q_peaks if q < r and (r - q) < sampling_rate * 0.1]
                t_c = [t for t in t_peaks if t > r and (t - r) < sampling_rate * 0.5]
                if q_c and t_c:
                    qt_values.append(round((min(t_c) - max(q_c)) / sampling_rate * 1000, 1))

            # Basic metrics
            from apps.patients.utils.ecg_analyzer import analyze_ecg_signal
            basic = analyze_ecg_signal(lead_signal, sampling_rate=sampling_rate)
            basic.pop("r_peaks", None)

            return base + [
                len(p_peaks),
                len(q_peaks),
                len(r_peaks),
                len(s_peaks),
                len(t_peaks),
                _avg(pr_values),
                _avg(qrs_values),
                _avg(qt_values),
                basic.get("heart_rate_bpm"),
                basic.get("rhythm"),
                basic.get("hrv_ms"),
                basic.get("num_beats"),
                basic.get("quality_score"),
                None,  # no error
            ]

        except Exception as e:
            return base + [None] * 12 + [str(e)]