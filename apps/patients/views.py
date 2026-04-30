"""
apps/patients/views.py

WHAT CHANGED (Doctor-Patient Assignment feature):
  - Added _get_assigned_patients(request) helper — single source of truth
    for the doctor-scoped queryset. All doctor-facing views use this.
  - patient_list: now queries only assigned patients (not all 40k).
  - patient_detail: checks that the requested patient is in doctor's assignment.
  - patient_records: same assignment check.
  - patient_waveform: same assignment check.
  - patient_clinical_info: same assignment check.
  - patient_ecg_report: same assignment check.
  - patient_waveform_analysis: same assignment check.
  - patient_waveform_annotations: same assignment check.
  - preprocess_patient: same assignment check.
  - preprocess_status: same assignment check.
  - diagnosis_summary: counts only assigned patients for logged-in doctor.
  - split_stats: counts only assigned patients.
  - dataset_overview: counts only assigned patients.

  ALL /me/ endpoints: UNCHANGED — they use patient_profile, not assignment.
  ALL response shapes: IDENTICAL — frontend sees the same JSON structure.
  NO existing endpoint is removed or renamed.
"""

import wfdb
from apps.patients.utils.signal_reader import read_ecg_record
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import DoctorPatientAssignment, Patient, ECGRecord
from .serializers import (
    PatientListSerializer,
    PatientDetailSerializer,
    PatientMeSerializer,
    ECGRecordSerializer,
)
from .utils.code_descriptions import describe_snomed, describe_scp

from apps.users.permissions import IsDoctor, IsPatientWithProfile


# ─── Assignment-scoped queryset helper ────────────────────────────────────────

def _get_assigned_patients(request):
    """
    Returns a Patient queryset scoped to the logged-in doctor's assignments.

    WHY THIS EXISTS:
      Single source of truth. Every doctor-facing view calls this instead of
      Patient.objects.all(). This guarantees:
        - Doctor sees only their 50 assigned patients.
        - No patient is ever accidentally visible to the wrong doctor.
        - If the doctor has no assignments, an empty queryset is returned.

    Admin users bypass the filter and see all patients (for management use).
    """
    if request.user.role == "admin":
        # Admins see everything — useful for system management
        return Patient.objects.all()

    assigned_patient_ids = DoctorPatientAssignment.objects.filter(
        doctor=request.user
    ).values_list("patient_id", flat=True)

    return Patient.objects.filter(id__in=assigned_patient_ids)


def _get_assigned_patient_or_404(request, patient_id):
    """
    Returns (patient, None) if patient_id belongs to this doctor's assignment.
    Returns (None, Response 404) if not found or not assigned.

    Using 404 (not 403) intentionally — we don't want to reveal that a patient
    exists in the system but is assigned to a different doctor.
    """
    qs = _get_assigned_patients(request)
    try:
        patient = qs.prefetch_related("ecg_records").get(id=patient_id)
        return patient, None
    except Patient.DoesNotExist:
        return None, Response(
            {"error": "Patient not found"},
            status=status.HTTP_404_NOT_FOUND
        )


# ─── Existing private helpers (UNCHANGED) ─────────────────────────────────────

def _get_ecg_record(patient, record_id=None):
    """Return the ECGRecord for a patient. Uses first record if record_id is None."""
    if record_id:
        return patient.ecg_records.filter(id=record_id).first()
    return patient.ecg_records.first()


def _require_patient_profile(request):
    """
    Returns (patient, None) if user has a valid linked patient_profile.
    Returns (None, Response 403) if not.
    """
    profile = getattr(request.user, "patient_profile", None)
    if not profile:
        return None, Response(
            {"error": "No patient profile is linked to this account."},
            status=status.HTTP_403_FORBIDDEN,
        )
    return profile, None


def _build_diagnoses_list(patient):
    """
    Build human-readable diagnoses list for clinical-info responses.
    UNCHANGED — same logic as before.
    """
    extra = patient.extra_info or {}

    if patient.dataset_source in ("cpsc_2018", "georgia_12lead"):
        return describe_snomed(extra.get("snomed_codes"))

    if patient.dataset_source == "ptb_xl":
        scp = extra.get("scp_codes")
        if scp:
            return describe_scp(scp)
        return [patient.diagnosis] if patient.diagnosis else []

    if patient.dataset_source == "ptb_diagnostic" and patient.diagnosis:
        return [patient.diagnosis]

    return []


# ─── Doctor endpoints ──────────────────────────────────────────────────────────

@api_view(["GET"])
@permission_classes([IsDoctor])
def patient_list(request):
    """
    GET /api/v1/patients/
    GET /api/v1/patients/?search=patient001
    GET /api/v1/patients/?diagnosis=mi
    GET /api/v1/patients/?sex=male
    GET /api/v1/patients/?page=2&page_size=20

    CHANGED: queryset is now scoped to doctor's 50 assigned patients only.
    Response shape: IDENTICAL to before.
    """
    from rest_framework.pagination import PageNumberPagination
    from django.db.models import Q

    # ── Doctor-scoped queryset (KEY CHANGE) ──────────────────────────────────
    queryset = _get_assigned_patients(request).prefetch_related("ecg_records")

    search = request.query_params.get("search")
    if search:
        queryset = queryset.filter(
            Q(patient_code__icontains=search) | Q(diagnosis__icontains=search)
        )

    diagnosis = request.query_params.get("diagnosis")
    if diagnosis:
        if diagnosis.lower() in ("normal", "mi", "mimic", "other"):
            queryset = queryset.filter(diagnosis_class=diagnosis.lower())
        else:
            queryset = queryset.filter(diagnosis__icontains=diagnosis)

    sex = request.query_params.get("sex")
    if sex:
        queryset = queryset.filter(sex__iexact=sex)

    paginator = PageNumberPagination()
    requested_size = request.query_params.get("page_size")
    paginator.page_size = (
        min(int(requested_size), 100)
        if requested_size and requested_size.isdigit()
        else 20
    )

    page = paginator.paginate_queryset(queryset, request)
    serializer = PatientListSerializer(page, many=True)
    return paginator.get_paginated_response(serializer.data)


@api_view(["GET"])
@permission_classes([IsDoctor])
def patient_detail(request, patient_id):
    """
    GET /api/v1/patients/<patient_id>/

    CHANGED: Response now includes `preview_waveform` — a tiny Lead II
    preview (120 points) embedded directly in the detail response.
    This eliminates the second /waveform/ network call for the preview card.
    Fails silently (preview_waveform = []) if file is unreadable.
    """
    patient, err = _get_assigned_patient_or_404(request, patient_id)
    if err:
        return err

    serializer = PatientDetailSerializer(patient)
    data = serializer.data

    # ── Inline preview waveform (Lead II, heavily downsampled) ───────────────
    # Goal: give the frontend enough points to render a recognisable ECG shape
    # without a second network round-trip. 120 points is sufficient for a
    # thumbnail. downsample=20 means we read every 20th sample from disk.
    preview_signal = []
    first_record = patient.ecg_records.first()
    if first_record and first_record.file_path:
        try:
            signals, fields = read_ecg_record(first_record.file_path)
            channel_names = fields.get("sig_name", [])
            # Prefer Lead II; fall back to first available lead
            lead_index = next(
                (i for i, n in enumerate(channel_names) if n.lower() == "ii"),
                0
            )
            raw = signals[:, lead_index]
            # Downsample heavily — we only need a thumbnail shape
            DOWNSAMPLE = 20
            downsampled = raw[::DOWNSAMPLE]
            # Cap at 150 points — enough for a smooth preview curve
            preview_signal = [round(float(v), 4) for v in downsampled[:150]]
        except Exception:
            preview_signal = []   # silent fail — frontend shows empty state

    data["preview_waveform"] = preview_signal
    data["preview_record_id"] = first_record.id if first_record else None
    return Response(data)


@api_view(["GET"])
@permission_classes([IsDoctor])
def patient_records(request, patient_id):
    """GET /api/v1/patients/<patient_id>/records/"""
    patient, err = _get_assigned_patient_or_404(request, patient_id)
    if err:
        return err

    records = patient.ecg_records.all()
    serializer = ECGRecordSerializer(records, many=True)
    return Response({
        "patient_code": patient.patient_code,
        "count": records.count(),
        "records": serializer.data,
    })


@api_view(["GET"])
@permission_classes([IsDoctor])
def patient_waveform(request, patient_id):
    """
    GET /api/v1/patients/<patient_id>/waveform/
    GET /api/v1/patients/<patient_id>/waveform/?record_id=5&channels=i,ii&downsample=4
    """
    patient, err = _get_assigned_patient_or_404(request, patient_id)
    if err:
        return err

    record_id = request.query_params.get("record_id")
    ecg_record = _get_ecg_record(patient, record_id)
    if not ecg_record:
        return Response({"error": "ECG record not found"}, status=status.HTTP_404_NOT_FOUND)

    try:
        signals, fields = read_ecg_record(ecg_record.file_path)
        channel_names = fields.get("sig_name", [])
    except Exception as e:
        return Response(
            {"error": f"Could not read waveform: {str(e)}"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    downsample = int(request.query_params.get("downsample", 4))
    if downsample > 1:
        signals = signals[::downsample]

    channel_names = fields.get("sig_name", [])
    requested_channels = request.query_params.get("channels")
    if requested_channels:
        requested = requested_channels.split(",")
        indices = [i for i, name in enumerate(channel_names) if name in requested]
        signals = signals[:, indices]
        channel_names = [channel_names[i] for i in indices]

    waveform_data = {
        name: [round(float(v), 4) for v in signals[:, i]]
        for i, name in enumerate(channel_names)
    }

    return Response({
        "patient_code": patient.patient_code,
        "record_name": ecg_record.record_name,
        "diagnosis": patient.diagnosis,
        "age": patient.age,
        "sex": patient.sex,
        "sampling_rate": fields.get("fs"),
        "effective_sampling_rate": fields.get("fs", 1000) / downsample,
        "num_samples": len(signals),
        "duration_seconds": ecg_record.duration_seconds,
        "channel_names": channel_names,
        "units": fields.get("units", []),
        "waveforms": waveform_data,
        "grid": {
            "paper_speed_mm_per_sec": 25,
            "amplitude_mm_per_mv": 10,
            "small_box_ms": 40,
            "large_box_ms": 200,
            "small_box_mv": 0.1,
            "large_box_mv": 0.5,
        },
        "recommended_display_seconds": 10,
    })


@api_view(["GET"])
@permission_classes([IsDoctor])
def patient_clinical_info(request, patient_id):
    """
    GET /api/v1/patients/<patient_id>/clinical-info/
    GET /api/v1/patients/<patient_id>/clinical-info/?record_id=5
    """
    from apps.patients.utils.ecg_analyzer import analyze_ecg_signal

    patient, err = _get_assigned_patient_or_404(request, patient_id)
    if err:
        return err

    record_id = request.query_params.get("record_id")
    ecg_record = _get_ecg_record(patient, record_id)
    if not ecg_record:
        return Response({"error": "ECG record not found"}, status=status.HTTP_404_NOT_FOUND)

    ecg_analysis = {}
    try:
        signals, fields = read_ecg_record(ecg_record.file_path)
        channel_names = fields.get("sig_name", [])
        lead_index = channel_names.index("ii") if "ii" in channel_names else 1
        sampling_rate = int(fields.get("fs", 1000))
        ecg_analysis = analyze_ecg_signal(signals[:, lead_index], sampling_rate=sampling_rate)
        ecg_analysis.pop("r_peaks", None)
    except Exception as e:
        ecg_analysis = {"error": f"Analysis failed: {str(e)}"}

    return Response({
        "patient_code": patient.patient_code,
        "record_name": ecg_record.record_name,
        "demographics": {"age": patient.age, "sex": patient.sex, "diagnosis": patient.diagnosis},
        "clinical_summary": patient.extra_info or {},
        "ecg_analysis": ecg_analysis,
        "record_info": {
            "sampling_rate": ecg_record.sampling_rate,
            "num_channels": ecg_record.num_channels,
            "duration_seconds": ecg_record.duration_seconds,
            "channel_names": ecg_record.channel_names,
        },
        "diagnoses": _build_diagnoses_list(patient),
    })


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def patient_ecg_report(request, patient_id):
    """
    GET /api/v1/patients/<patient_id>/report/
    GET /api/v1/patients/<patient_id>/report/?record_id=5
    """
    if request.user.role not in ("doctor", "admin", "nurse"):
        return Response(
            {"error": "Only doctors can access patient reports."},
            status=status.HTTP_403_FORBIDDEN,
        )

    from apps.patients.utils.pdf_generator import generate_ecg_pdf
    from apps.patients.utils.ecg_analyzer import analyze_ecg_signal
    from django.http import HttpResponse

    patient, err = _get_assigned_patient_or_404(request, patient_id)
    if err:
        return err

    record_id = request.query_params.get("record_id")
    ecg_record = _get_ecg_record(patient, record_id)
    if not ecg_record:
        return Response({"error": "ECG record not found"}, status=status.HTTP_404_NOT_FOUND)

    try:
        signals, fields = read_ecg_record(ecg_record.file_path)
        channel_names = fields.get("sig_name", [])
        sampling_rate = int(fields.get("fs", 1000))
    except Exception as e:
        return Response(
            {"error": f"Could not read ECG: {str(e)}"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    bpm, rhythm, hrv_ms = None, None, None
    try:
        lead_index = channel_names.index("ii") if "ii" in channel_names else 1
        analysis = analyze_ecg_signal(signals[:, lead_index], sampling_rate=sampling_rate)
        bpm = analysis.get("heart_rate_bpm")
        rhythm = analysis.get("rhythm")
        hrv_ms = analysis.get("hrv_ms")
    except Exception:
        pass

    try:
        pdf_bytes = generate_ecg_pdf(
            signals=signals,
            channel_names=channel_names,
            sampling_rate=sampling_rate,
            patient_code=patient.patient_code,
            record_name=ecg_record.record_name,
            diagnosis=patient.diagnosis,
            age=patient.age,
            sex=patient.sex,
            bpm=bpm,
            rhythm=rhythm,
            hrv_ms=hrv_ms,
        )
    except Exception as e:
        return Response(
            {"error": f"PDF generation failed: {str(e)}"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    filename = f"ECG_{patient.patient_code}_{ecg_record.record_name}.pdf"
    response = HttpResponse(pdf_bytes, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["Access-Control-Expose-Headers"] = "Content-Disposition"
    return response


@api_view(["POST"])
@permission_classes([IsDoctor])
def preprocess_patient(request, patient_id):
    """
    POST /api/v1/patients/<patient_id>/preprocess/
    POST /api/v1/patients/<patient_id>/preprocess/?record_id=5
    """
    import os
    import numpy as np
    from django.conf import settings
    from .models import ProcessedECGRecord
    from .serializers import ProcessedECGRecordSerializer
    from .utils.preprocessing_pipeline import run_preprocessing_pipeline

    patient, err = _get_assigned_patient_or_404(request, patient_id)
    if err:
        return err

    record_id = request.query_params.get("record_id")
    if record_id:
        records = patient.ecg_records.filter(id=record_id)
        if not records.exists():
            return Response({"error": "ECG record not found"}, status=status.HTTP_404_NOT_FOUND)
    else:
        records = patient.ecg_records.all()

    beats_dir = os.path.join(settings.MEDIA_ROOT, "beats")
    os.makedirs(beats_dir, exist_ok=True)

    results = []
    for ecg_record in records:
        proc, _ = ProcessedECGRecord.objects.get_or_create(ecg_record=ecg_record)
        proc.status = "processing"
        proc.save(update_fields=["status"])

        pipeline_result = run_preprocessing_pipeline(ecg_record.file_path)

        if pipeline_result["error"]:
            proc.status        = "failed"
            proc.error_message = pipeline_result["error"]
            proc.save(update_fields=["status", "error_message"])
            results.append({
                "record_id":   ecg_record.id,
                "record_name": ecg_record.record_name,
                "status":      "failed",
                "error":       pipeline_result["error"],
            })
            continue

        beats     = pipeline_result["beats"]
        npy_fname = f"patient_{patient_id}_record_{ecg_record.id}.npy"
        npy_path  = os.path.join(beats_dir, npy_fname)
        np.save(npy_path, beats)

        proc.status          = "done"
        proc.beats_file_path = npy_path
        proc.num_beats       = pipeline_result["num_beats"]
        proc.num_leads       = pipeline_result["num_leads"]
        proc.beat_length     = pipeline_result["beat_length"]
        proc.sampling_rate   = pipeline_result["sampling_rate"]
        proc.original_fs     = pipeline_result["original_fs"]
        proc.norm_mean       = pipeline_result["norm_mean"]
        proc.norm_std        = pipeline_result["norm_std"]
        proc.error_message   = None
        proc.save()

        results.append({
            "record_id":     ecg_record.id,
            "record_name":   ecg_record.record_name,
            "status":        "done",
            "num_beats":     pipeline_result["num_beats"],
            "num_leads":     pipeline_result["num_leads"],
            "beat_length":   pipeline_result["beat_length"],
            "sampling_rate": pipeline_result["sampling_rate"],
            "original_fs":   pipeline_result["original_fs"],
            "beats_file":    npy_fname,
        })

    return Response({
        "patient_code":      patient.patient_code,
        "records_processed": len(results),
        "results":           results,
    }, status=status.HTTP_200_OK)


@api_view(["GET"])
@permission_classes([IsDoctor])
def preprocess_status(request, patient_id):
    """GET /api/v1/patients/<patient_id>/preprocess-status/"""
    from .models import ProcessedECGRecord
    from .serializers import ProcessedECGRecordSerializer

    patient, err = _get_assigned_patient_or_404(request, patient_id)
    if err:
        return err

    processed = ProcessedECGRecord.objects.filter(
        ecg_record__patient=patient
    ).select_related("ecg_record")

    serializer = ProcessedECGRecordSerializer(processed, many=True)
    return Response({
        "patient_code":  patient.patient_code,
        "total_records": patient.ecg_records.count(),
        "preprocessed":  processed.count(),
        "results":       serializer.data,
    })


@api_view(["GET"])
@permission_classes([IsDoctor])
def patient_waveform_annotations(request, patient_id):
    """
    GET /api/v1/patients/<patient_id>/waveform-annotations/
    GET /api/v1/patients/<patient_id>/waveform-annotations/?record_id=5&downsample=4
    """
    from apps.patients.utils.ecg_annotator import get_ecg_annotations

    patient, err = _get_assigned_patient_or_404(request, patient_id)
    if err:
        return err

    record_id = request.query_params.get("record_id")
    ecg_record = _get_ecg_record(patient, record_id)
    if not ecg_record:
        return Response({"error": "ECG record not found"}, status=status.HTTP_404_NOT_FOUND)

    downsample = int(request.query_params.get("downsample", 4))

    try:
        signals, fields = read_ecg_record(ecg_record.file_path)
        channel_names = fields.get("sig_name", [])
        sampling_rate = int(fields.get("fs", 1000))
    except Exception as e:
        return Response(
            {"error": f"Could not read ECG file: {str(e)}"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    annotation_data = get_ecg_annotations(
        signals=signals,
        channel_names=channel_names,
        sampling_rate=sampling_rate,
        downsample_factor=downsample,
    )

    return Response({
        "patient_code": patient.patient_code,
        "record_name": ecg_record.record_name,
        "sampling_rate": sampling_rate,
        "downsample_factor": downsample,
        "effective_sampling_rate": sampling_rate / downsample,
        "vitals_lead": annotation_data["vitals_lead"],
        "annotations_per_lead": annotation_data["annotations_per_lead"],
        "wave_counts_per_lead": annotation_data["wave_counts_per_lead"],
        "vitals": annotation_data["vitals"],
        "errors": annotation_data["errors"],
    })


@api_view(["GET"])
@permission_classes([IsDoctor])
def patient_waveform_analysis(request, patient_id):
    """GET /api/v1/patients/<patient_id>/waveform-analysis/"""
    from apps.patients.utils.ecg_analyzer import analyze_ecg_signal
    import neurokit2 as nk
    import numpy as np

    patient, err = _get_assigned_patient_or_404(request, patient_id)
    if err:
        return err

    record_id = request.query_params.get("record_id")
    ecg_record = _get_ecg_record(patient, record_id)
    if not ecg_record:
        return Response({"error": "ECG record not found"}, status=status.HTTP_404_NOT_FOUND)

    try:
        signals, fields = read_ecg_record(ecg_record.file_path)
        channel_names = fields.get("sig_name", [])
        sampling_rate = int(fields.get("fs", 1000))
        lead_index = channel_names.index("ii") if "ii" in channel_names else 1
        lead_signal = signals[:, lead_index]
    except Exception as e:
        return Response(
            {"error": f"Could not read ECG: {str(e)}"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    try:
        basic = analyze_ecg_signal(lead_signal, sampling_rate=sampling_rate)
        basic.pop("r_peaks", None)
    except Exception:
        basic = {}

    wave_counts = {}
    wave_intervals = {}
    try:
        cleaned = nk.ecg_clean(lead_signal, sampling_rate=sampling_rate)
        _, info = nk.ecg_peaks(cleaned, sampling_rate=sampling_rate)
        r_peaks = info.get("ECG_R_Peaks", [])
        if len(r_peaks) == 0:
            raise ValueError("No R peaks detected")

        _, waves_dict = nk.ecg_delineate(
            cleaned, r_peaks,
            sampling_rate=sampling_rate,
            method="dwt",
            show=False,
        )

        def _clean_col(col_name):
            arr = waves_dict.get(col_name, [])
            return sorted([
                int(v) for v in arr
                if v is not None and not np.isnan(float(v)) and v > 0
            ])

        def _count_col(col_name):
            return len(_clean_col(col_name))

        wave_counts = {
            "P": _count_col("ECG_P_Peaks"),
            "Q": _count_col("ECG_Q_Peaks"),
            "R": int(len(r_peaks)),
            "S": _count_col("ECG_S_Peaks"),
            "T": _count_col("ECG_T_Peaks"),
        }

        def _avg(lst):
            return round(float(np.mean(lst)), 1) if len(lst) > 0 else None

        p_peaks = _clean_col("ECG_P_Peaks")
        pr_values = []
        for r in r_peaks:
            candidates = [p for p in p_peaks if p < r and (r - p) < sampling_rate]
            if candidates:
                closest_p = max(candidates)
                pr_values.append(round((r - closest_p) / sampling_rate * 1000, 1))

        q_peaks = _clean_col("ECG_Q_Peaks")
        s_peaks = _clean_col("ECG_S_Peaks")
        qrs_values = []
        for r in r_peaks:
            q_candidates = [q for q in q_peaks if q < r and (r - q) < sampling_rate * 0.1]
            s_candidates = [s for s in s_peaks if s > r and (s - r) < sampling_rate * 0.1]
            if q_candidates and s_candidates:
                q = max(q_candidates)
                s = min(s_candidates)
                qrs_values.append(round((s - q) / sampling_rate * 1000, 1))

        t_peaks = _clean_col("ECG_T_Peaks")
        qt_values = []
        for r in r_peaks:
            q_candidates = [q for q in q_peaks if q < r and (r - q) < sampling_rate * 0.1]
            t_candidates = [t for t in t_peaks if t > r and (t - r) < sampling_rate * 0.5]
            if q_candidates and t_candidates:
                q = max(q_candidates)
                t = min(t_candidates)
                qt_values.append(round((t - q) / sampling_rate * 1000, 1))

        wave_intervals = {
            "pr_interval_ms":  _avg(pr_values),
            "qrs_duration_ms": _avg(qrs_values),
            "qt_interval_ms":  _avg(qt_values),
        }

    except Exception as e:
        wave_counts = {"error": f"Wave detection failed: {str(e)}"}
        wave_intervals = {}

    return Response({
        "patient_code":    patient.patient_code,
        "record_name":     ecg_record.record_name,
        "lead_analyzed":   "ii",
        "sampling_rate":   sampling_rate,
        "wave_counts":     wave_counts,
        "wave_intervals":  wave_intervals,
        "heart_rate_bpm":  basic.get("heart_rate_bpm"),
        "rhythm":          basic.get("rhythm"),
        "hrv_ms":          basic.get("hrv_ms"),
        "num_beats":       basic.get("num_beats"),
        "quality_score":   basic.get("quality_score"),
    })


@api_view(["GET"])
@permission_classes([IsDoctor])
def diagnosis_summary(request):
    """
    GET /api/v1/patients/summary/
    CHANGED: counts only this doctor's assigned patients.
    Response shape: IDENTICAL.
    """
    from django.db.models import Count

    assigned_qs = _get_assigned_patients(request)

    from collections import Counter
    from .utils.code_descriptions import describe_snomed, describe_scp

    def _resolve_display_diagnosis(patient) -> str:
        extra = patient.extra_info or {}
        if patient.dataset_source in ("cpsc_2018", "georgia_12lead"):
            names = describe_snomed(extra.get("snomed_codes"))
            return names[0] if names else (patient.diagnosis or "N/A")
        if patient.dataset_source == "ptb_xl":
            scp = extra.get("scp_codes")
            if scp:
                names = describe_scp(scp)
                return names[0] if names else (patient.diagnosis or "N/A")
        return patient.diagnosis or "N/A"

    display_counts = Counter(
         _resolve_display_diagnosis(p)
        for p in assigned_qs.only("diagnosis", "dataset_source", "extra_info")
    )
    summary = [
        {"diagnosis": name, "display_diagnosis": name, "count": cnt}
        for name, cnt in display_counts.most_common()
    ]
    class_stats = {
        cls: assigned_qs.filter(diagnosis_class=cls).count()
        for cls in ["normal", "mi", "mimic", "other"]
    }

    assigned_ids = assigned_qs.values_list("id", flat=True)
    ecg_count = ECGRecord.objects.filter(patient_id__in=assigned_ids).count()

    return Response({
        "total_patients":        assigned_qs.count(),
        "total_records":         ecg_count,
        "by_diagnosis":          summary,
        "diagnosis_class_stats": class_stats,
    })


@api_view(["GET"])
@permission_classes([IsDoctor])
def split_stats(request):
    """
    GET /api/v1/patients/split-stats/
    CHANGED: stats scoped to this doctor's assigned patients.
    Response shape: IDENTICAL (includes per_dataset key).
    """
    assigned_qs = _get_assigned_patients(request)
    assigned_ids = list(assigned_qs.values_list("id", flat=True))
    ecg_qs = ECGRecord.objects.filter(patient_id__in=assigned_ids)

    total = ecg_qs.count()
    if total == 0:
        return Response({"error": "No ECGRecords found for your assigned patients."})

    train      = ecg_qs.filter(split="train").count()
    val        = ecg_qs.filter(split="validation").count()
    test       = ecg_qs.filter(split="test").count()
    unassigned = ecg_qs.filter(split__isnull=True).count()

    class_stats = {
        cls: assigned_qs.filter(diagnosis_class=cls).count()
        for cls in ["normal", "mi", "mimic", "other"]
    }

    per_dataset = []
    for source_code, source_label in Patient.DATASET_SOURCE_CHOICES:
        pts = assigned_qs.filter(dataset_source=source_code)
        recs = ecg_qs.filter(patient__dataset_source=source_code)
        per_dataset.append({
            "source":          source_code,
            "source_display":  source_label,
            "patient_count":   pts.count(),
            "record_count":    recs.count(),
            "train":           recs.filter(split="train").count(),
            "validation":      recs.filter(split="validation").count(),
            "test":            recs.filter(split="test").count(),
        })

    return Response({
        "ecg_records": {
            "total":      total,
            "train":      {"count": train, "percent": round(train / total * 100, 1)},
            "validation": {"count": val,   "percent": round(val   / total * 100, 1)},
            "test":       {"count": test,  "percent": round(test  / total * 100, 1)},
            "unassigned": unassigned,
        },
        "patient_diagnosis_classes": class_stats,
        "per_dataset": per_dataset,
    })


@api_view(["GET"])
@permission_classes([IsDoctor])
def dataset_overview(request):
    """
    GET /api/v1/patients/dataset-overview/
    CHANGED: stats scoped to this doctor's assigned patients.
    Response shape: IDENTICAL.
    """
    CLASSES = ["normal", "mi", "mimic", "other"]
    assigned_qs = _get_assigned_patients(request)
    assigned_ids = list(assigned_qs.values_list("id", flat=True))

    datasets = []
    for source_code, source_label in Patient.DATASET_SOURCE_CHOICES:
        qs = assigned_qs.filter(dataset_source=source_code)
        total_patients = qs.count()
        if total_patients == 0:
            continue

        class_breakdown = {}
        for cls in CLASSES:
            count = qs.filter(diagnosis_class=cls).count()
            class_breakdown[cls] = {
                "count":   count,
                "percent": round(count / total_patients * 100, 1),
            }

        record_count = ECGRecord.objects.filter(
            patient_id__in=assigned_ids,
            patient__dataset_source=source_code,
        ).count()

        datasets.append({
            "source":          source_code,
            "source_display":  source_label,
            "patient_count":   total_patients,
            "record_count":    record_count,
            "classes":         class_breakdown,
        })

    return Response({
        "datasets":              datasets,
        "grand_total_patients":  assigned_qs.count(),
        "grand_total_records":   ECGRecord.objects.filter(patient_id__in=assigned_ids).count(),
    })


# ─── Patient /me/ endpoints — COMPLETELY UNCHANGED ────────────────────────────

@api_view(["GET"])
@permission_classes([IsPatientWithProfile])
def patient_me(request):
    """GET /api/v1/patients/me/"""
    patient, err = _require_patient_profile(request)
    if err:
        return err
    return Response(PatientMeSerializer(patient).data)


@api_view(["GET"])
@permission_classes([IsPatientWithProfile])
def patient_me_waveform(request):
    """GET /api/v1/patients/me/waveform/?record_id=5&downsample=4"""
    patient, err = _require_patient_profile(request)
    if err:
        return err

    record_id = request.query_params.get("record_id")
    ecg_record = _get_ecg_record(patient, record_id)
    if not ecg_record:
        return Response({"error": "ECG record not found."}, status=status.HTTP_404_NOT_FOUND)

    try:
        signals, fields = read_ecg_record(ecg_record.file_path)
        channel_names = fields.get("sig_name", [])
        fs = fields.get("fs", 500)
    except Exception as e:
        return Response(
            {"error": f"Could not read waveform: {str(e)}"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    downsample = int(request.query_params.get("downsample", 4))
    if downsample > 1:
        signals = signals[::downsample]

    requested_channels = request.query_params.get("channels")
    if requested_channels:
        requested = requested_channels.split(",")
        indices = [i for i, name in enumerate(channel_names) if name in requested]
        signals = signals[:, indices]
        channel_names = [channel_names[i] for i in indices]

    waveform_data = {
        name: [round(float(v), 4) for v in signals[:, i]]
        for i, name in enumerate(channel_names)
    }

    return Response({
        "patient_code": patient.patient_code,
        "record_name": ecg_record.record_name,
        "diagnosis": patient.diagnosis,
        "age": patient.age,
        "sex": patient.sex,
        "sampling_rate": fs,
        "effective_sampling_rate": fs / downsample,
        "num_samples": len(signals),
        "duration_seconds": ecg_record.duration_seconds,
        "channel_names": channel_names,
        "waveforms": waveform_data,
        "grid": {
            "paper_speed_mm_per_sec": 25,
            "amplitude_mm_per_mv": 10,
            "small_box_ms": 40,
            "large_box_ms": 200,
            "small_box_mv": 0.1,
            "large_box_mv": 0.5,
        },
        "recommended_display_seconds": 10,
    })


@api_view(["GET"])
@permission_classes([IsPatientWithProfile])
def patient_me_clinical_info(request):
    """GET /api/v1/patients/me/clinical-info/?record_id=5"""
    from apps.patients.utils.ecg_analyzer import analyze_ecg_signal

    patient, err = _require_patient_profile(request)
    if err:
        return err

    record_id = request.query_params.get("record_id")
    ecg_record = _get_ecg_record(patient, record_id)
    if not ecg_record:
        return Response({"error": "ECG record not found."}, status=status.HTTP_404_NOT_FOUND)

    ecg_analysis = {}
    try:
        signals, fields = read_ecg_record(ecg_record.file_path)
        channel_names = fields.get("sig_name", [])
        lead_index = channel_names.index("ii") if "ii" in channel_names else 1
        sampling_rate = int(fields.get("fs", 1000))
        ecg_analysis = analyze_ecg_signal(signals[:, lead_index], sampling_rate=sampling_rate)
        ecg_analysis.pop("r_peaks", None)
    except Exception as e:
        ecg_analysis = {"error": f"Analysis failed: {str(e)}"}

    return Response({
        "patient_code": patient.patient_code,
        "record_name": ecg_record.record_name,
        "demographics": {"age": patient.age, "sex": patient.sex, "diagnosis": patient.diagnosis},
        "clinical_summary": patient.extra_info or {},
        "ecg_analysis": ecg_analysis,
        "record_info": {
            "sampling_rate": ecg_record.sampling_rate,
            "num_channels": ecg_record.num_channels,
            "duration_seconds": ecg_record.duration_seconds,
            "channel_names": ecg_record.channel_names,
        },
        "diagnoses": _build_diagnoses_list(patient),
    })


@api_view(["GET"])
@permission_classes([IsPatientWithProfile])
def patient_me_report(request):
    """GET /api/v1/patients/me/report/?record_id=5"""
    from apps.patients.utils.pdf_generator import generate_ecg_pdf
    from apps.patients.utils.ecg_analyzer import analyze_ecg_signal
    from django.http import HttpResponse

    patient, err = _require_patient_profile(request)
    if err:
        return err

    record_id = request.query_params.get("record_id")
    ecg_record = _get_ecg_record(patient, record_id)
    if not ecg_record:
        return Response({"error": "ECG record not found"}, status=status.HTTP_404_NOT_FOUND)

    try:
        signals, fields = read_ecg_record(ecg_record.file_path)
        channel_names = fields.get("sig_name", [])
        sampling_rate = int(fields.get("fs", 1000))
    except Exception as e:
        return Response(
            {"error": f"Could not read ECG: {str(e)}"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    bpm, rhythm, hrv_ms = None, None, None
    try:
        lead_index = channel_names.index("ii") if "ii" in channel_names else 1
        analysis = analyze_ecg_signal(signals[:, lead_index], sampling_rate=sampling_rate)
        bpm = analysis.get("heart_rate_bpm")
        rhythm = analysis.get("rhythm")
        hrv_ms = analysis.get("hrv_ms")
    except Exception:
        pass

    try:
        pdf_bytes = generate_ecg_pdf(
            signals=signals,
            channel_names=channel_names,
            sampling_rate=sampling_rate,
            patient_code=patient.patient_code,
            record_name=ecg_record.record_name,
            diagnosis=patient.diagnosis,
            age=patient.age,
            sex=patient.sex,
            bpm=bpm,
            rhythm=rhythm,
            hrv_ms=hrv_ms,
        )
    except Exception as e:
        return Response(
            {"error": f"PDF generation failed: {str(e)}"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    filename = f"ECG_{patient.patient_code}_{ecg_record.record_name}.pdf"
    response = HttpResponse(pdf_bytes, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["Access-Control-Expose-Headers"] = "Content-Disposition"
    return response