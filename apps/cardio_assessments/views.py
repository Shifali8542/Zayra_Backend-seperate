"""
apps/cardio_assessments/views.py
=================================
WHY THIS FILE EXISTS:
  Handles all AI cardiac analysis — calling Orinn, building prompts,
  saving results, returning risk scores.

  Previously: patient_ai_analysis and patient_me_ai_analysis were in
  apps/patients/views.py — WRONG location.

  Now: Correctly in cardio_assessments/views.py because:
  - The Orinn API call is an ASSESSMENT action, not a patient data read
  - ST analysis already lived here
  - All AI/cardiac scoring logic belongs here

WHAT THIS FILE OWNS:
  Doctor AI endpoints:
    GET /api/v1/assessments/patients/<id>/ai-analysis/
    GET /api/v1/assessments/patients/<id>/ai-analysis/?record_id=5&refresh=true

  Patient /me/ AI endpoint:
    GET /api/v1/assessments/me/ai-analysis/
    GET /api/v1/assessments/me/ai-analysis/?record_id=5&refresh=true

WHAT CHANGED vs BEFORE:
  Bug 1 Fixed — 500 error when ecg_record is None:
    Added explicit 404 guard before any DB query that uses ecg_record.
    The old code did AIAnalysisResult.objects.filter(ecg_record=None)
    which crashes on a non-nullable FK → 500. Now we return 404 early.

  Bug 2 Fixed — No assignment guard (security gap):
    patient_ai_analysis now uses _get_assigned_patient_or_404() from
    patients/views.py instead of raw Patient.objects.get(). This ensures
    a doctor can only access their 50 assigned patients, consistent with
    all other doctor endpoints.

  Bug 3 Fixed — ecg_metrics error dict passed to Orinn silently:
    If analyze_ecg_signal fails, we now return 500 immediately instead
    of forwarding {"error": str(e)} as ecg_metrics to build_cardiac_prompt,
    which was producing garbage Orinn analysis with all-None values.
"""

import logging

import wfdb
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from apps.patients.models import Patient, ECGRecord, DoctorPatientAssignment
from apps.users.permissions import IsDoctor, IsPatientWithProfile

from .models import AIAnalysisResult
from .serializers import AIAnalysisResultSerializer

logger = logging.getLogger(__name__)


# ─── Shared helpers ────────────────────────────────────────────────────────────

def _get_ecg_record(patient, record_id=None):
    if record_id:
        return patient.ecg_records.filter(id=record_id).first()
    return patient.ecg_records.first()


def _require_patient_profile(request):
    profile = getattr(request.user, "patient_profile", None)
    if not profile:
        return None, Response(
            {"error": "No patient profile is linked to this account."},
            status=status.HTTP_403_FORBIDDEN,
        )
    return profile, None


def _get_assigned_patient_or_404(request, patient_id):
    """
    FIX FOR BUG 2:
    Mirrors the same helper in apps/patients/views.py.
    Ensures doctors can only access their assigned 50 patients.
    Returns (patient, None) on success, (None, Response 404) if not assigned.

    We use 404 (not 403) intentionally — same reason as patients/views.py:
    we don't want to reveal that a patient exists but belongs to another doctor.
    """
    if request.user.role == "admin":
        try:
            return Patient.objects.prefetch_related("ecg_records").get(id=patient_id), None
        except Patient.DoesNotExist:
            return None, Response({"error": "Patient not found"}, status=status.HTTP_404_NOT_FOUND)

    assigned_ids = DoctorPatientAssignment.objects.filter(
        doctor=request.user
    ).values_list("patient_id", flat=True)

    try:
        patient = Patient.objects.prefetch_related("ecg_records").get(
            id=patient_id,
            id__in=assigned_ids,
        )
        return patient, None
    except Patient.DoesNotExist:
        # Intentional 404 — don't reveal whether patient exists in system
        return None, Response({"error": "Patient not found"}, status=status.HTTP_404_NOT_FOUND)


# ─── Doctor AI Analysis ────────────────────────────────────────────────────────

@api_view(["GET"])
@permission_classes([IsDoctor])
def patient_ai_analysis(request, patient_id):
    """
    GET /api/v1/assessments/patients/<patient_id>/ai-analysis/
    GET /api/v1/assessments/patients/<patient_id>/ai-analysis/?record_id=5&refresh=true

    Returns Orinn AI cardiac risk analysis for a specific patient.
    Uses DB cache — pass ?refresh=true to force re-analysis.
    """
    from apps.patients.utils.ecg_analyzer import analyze_ecg_signal
    from apps.patients.utils.prompt_builder import build_cardiac_prompt
    from apps.patients.utils.orinn_analyzer import analyze_with_orinn

    # ── BUG 2 FIX: use assignment-scoped lookup, not raw Patient.objects.get() ──
    patient, err = _get_assigned_patient_or_404(request, patient_id)
    if err:
        return err

    record_id = request.query_params.get("record_id")
    refresh = request.query_params.get("refresh", "false").lower() == "true"

    ecg_record = _get_ecg_record(patient, record_id)

    # ── BUG 1 FIX: explicit 404 before any DB query that uses ecg_record ────────
    # Old code: filter(ecg_record=None) on a non-nullable FK → 500 crash.
    # Fix: return 404 here so we never reach the DB query with a None value.
    if not ecg_record:
        logger.warning(
            f"[AI Analysis] ECG record not found | "
            f"patient_id={patient_id} | record_id={record_id}"
        )
        return Response(
            {"error": "ECG record not found. The record_id may not belong to this patient."},
            status=status.HTTP_404_NOT_FOUND,
        )

    # Return cached result unless refresh=true
    if not refresh:
        existing = AIAnalysisResult.objects.filter(ecg_record=ecg_record).first()
        if existing:
            logger.info(
                f"[AI Analysis] Returning cached result | "
                f"patient_id={patient_id} | record_id={ecg_record.id}"
            )
            return Response({
                "source": "cache",
                "analysis": AIAnalysisResultSerializer(existing).data,
            })

    # Step 1: Read ECG signal
    try:
        record = wfdb.rdrecord(ecg_record.file_path)
        signals = record.p_signal
        channel_names = record.sig_name
        sampling_rate = int(record.fs)
    except Exception as e:
        logger.error(
            f"[AI Analysis] Could not read ECG file | "
            f"patient_id={patient_id} | record_id={ecg_record.id} | "
            f"file_path={ecg_record.file_path} | error={e}"
        )
        return Response(
            {"error": f"Could not read ECG: {str(e)}"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    # Step 2: NeuroKit2 ECG analysis
    # ── BUG 3 FIX: fail fast if ECG analysis fails instead of forwarding
    # {"error": str(e)} as ecg_metrics into build_cardiac_prompt, which
    # would silently produce a garbage Orinn analysis with all-None values.
    try:
        lead_index = channel_names.index("ii") if "ii" in channel_names else 1
        ecg_metrics = analyze_ecg_signal(signals[:, lead_index], sampling_rate=sampling_rate)
        ecg_metrics.pop("r_peaks", None)
        logger.info(
            f"[AI Analysis] ECG metrics computed | "
            f"patient_id={patient_id} | bpm={ecg_metrics.get('heart_rate_bpm')} | "
            f"rhythm={ecg_metrics.get('rhythm')}"
        )
    except Exception as e:
        logger.error(
            f"[AI Analysis] ECG signal analysis failed | "
            f"patient_id={patient_id} | record_id={ecg_record.id} | error={e}"
        )
        return Response(
            {"error": f"ECG signal analysis failed: {str(e)}"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    # Step 3: Build clinical prompt
    prompt = build_cardiac_prompt(
        age=patient.age,
        sex=patient.sex,
        diagnosis=patient.diagnosis,
        ecg_metrics=ecg_metrics,
        extra_info=patient.extra_info,
    )
    logger.info(
        f"[AI Analysis] Prompt built | "
        f"patient_id={patient_id} | prompt_length={len(prompt)} chars"
    )

    # Step 4: Call Orinn API
    orinn_result = analyze_with_orinn(prompt)
    if "error" in orinn_result:
        logger.error(
            f"[AI Analysis] Orinn API error | "
            f"patient_id={patient_id} | error={orinn_result['error']}"
        )
        return Response(
            {"error": orinn_result["error"]},
            status=status.HTTP_502_BAD_GATEWAY,
        )

    # Step 5: Save to DB
    ai_result, created = AIAnalysisResult.objects.update_or_create(
        ecg_record=ecg_record,
        defaults={
            "risk_level":     orinn_result.get("risk_level"),
            "risk_score":     orinn_result.get("risk_score"),
            "findings":       orinn_result.get("findings", []),
            "differential":   orinn_result.get("differential", []),
            "narrative":      orinn_result.get("narrative"),
            "recommendation": orinn_result.get("recommendation"),
            "raw_response":   orinn_result,
        },
    )
    logger.info(
        f"[AI Analysis] Result saved | "
        f"patient_id={patient_id} | record_id={ecg_record.id} | "
        f"risk_level={ai_result.risk_level} | risk_score={ai_result.risk_score} | "
        f"{'created' if created else 'updated'}"
    )

    return Response({
        "source": "orinn",
        "analysis": AIAnalysisResultSerializer(ai_result).data,
    })


# ─── ST Elevation ──────────────────────────────────────────────────────────────

from .models import STElevationResult
from .serializers import STElevationResultSerializer


def _get_st_ecg_record(patient, record_id=None):
    if record_id:
        return patient.ecg_records.filter(id=record_id).first()
    return patient.ecg_records.first()


@api_view(["POST"])
@permission_classes([IsDoctor])
def analyze_patient_st(request, patient_id):
    """
    POST /api/v1/assessments/st-elevation/<patient_id>/analyze/
    POST /api/v1/assessments/st-elevation/<patient_id>/analyze/?record_id=5
    Reads ECG file, runs ST analysis, saves and returns result.
    """
    from apps.cardio_assessments.utils.st_analyzer import analyze_st_elevation

    try:
        patient = Patient.objects.get(id=patient_id)
    except Patient.DoesNotExist:
        return Response({"error": "Patient not found"}, status=status.HTTP_404_NOT_FOUND)

    record_id  = request.query_params.get("record_id")
    ecg_record = _get_st_ecg_record(patient, record_id)
    if not ecg_record:
        return Response({"error": "ECG record not found"}, status=status.HTTP_404_NOT_FOUND)

    try:
        record        = wfdb.rdrecord(ecg_record.file_path)
        signals       = record.p_signal
        channel_names = record.sig_name
        sampling_rate = int(record.fs)
    except Exception as e:
        return Response(
            {"error": f"Could not read ECG file: {str(e)}"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    try:
        result = analyze_st_elevation(signals, channel_names, sampling_rate)
    except Exception as e:
        return Response(
            {"error": f"ST analysis failed: {str(e)}"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    fp          = ecg_record.file_path.lower()
    data_source = "ptb_xl" if ("ptb-xl" in fp or "ptbxl" in fp) else "ptb_diagnostic"

    st_result, created = STElevationResult.objects.update_or_create(
        ecg_record=ecg_record,
        defaults={
            "overall_status":      result["overall_status"],
            "overall_status_note": result["overall_status_note"],
            "stemi_suspected":     result["stemi_suspected"],
            "affected_region":     result["affected_region"],
            "lead_results":        result["lead_results"],
            "reciprocal_leads":    result["reciprocal_leads"],
            "reciprocal_note":     result["reciprocal_note"],
            "confidence_score":    result["confidence_score"],
            "data_source":         data_source,
        },
    )

    serializer = STElevationResultSerializer(st_result)
    return Response(
        {
            "message":   "Analysis complete" if created else "Analysis updated",
            "patient":   patient.patient_code,
            "record":    ecg_record.record_name,
            "diagnosis": patient.diagnosis,
            "result":    serializer.data,
        },
        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
    )


@api_view(["GET"])
@permission_classes([IsDoctor])
def get_patient_st_result(request, patient_id):
    """
    GET /api/v1/assessments/st-elevation/<patient_id>/result/
    GET /api/v1/assessments/st-elevation/<patient_id>/result/?record_id=5
    Returns saved ST result. 404 if analysis has not been run yet.
    """
    try:
        patient = Patient.objects.get(id=patient_id)
    except Patient.DoesNotExist:
        return Response({"error": "Patient not found"}, status=status.HTTP_404_NOT_FOUND)

    record_id  = request.query_params.get("record_id")
    ecg_record = _get_st_ecg_record(patient, record_id)
    if not ecg_record:
        return Response({"error": "ECG record not found"}, status=status.HTTP_404_NOT_FOUND)

    try:
        st_result = STElevationResult.objects.get(ecg_record=ecg_record)
    except STElevationResult.DoesNotExist:
        return Response(
            {"error": "No ST analysis found. Run POST /analyze/ first."},
            status=status.HTTP_404_NOT_FOUND,
        )

    serializer = STElevationResultSerializer(st_result)
    return Response({
        "patient":   patient.patient_code,
        "record":    ecg_record.record_name,
        "diagnosis": patient.diagnosis,
        "result":    serializer.data,
    })


@api_view(["GET"])
@permission_classes([IsDoctor])
def st_elevation_summary(request):
    """
    GET /api/v1/assessments/st-elevation/summary/
    GET /api/v1/assessments/st-elevation/summary/?stemi=true
    GET /api/v1/assessments/st-elevation/summary/?status=Critical - Possible STEMI
    Returns all ST results with optional filters.
    """
    from django.db.models import Count

    queryset = STElevationResult.objects.select_related("ecg_record__patient").all()

    filter_status = request.query_params.get("status")
    if filter_status:
        queryset = queryset.filter(overall_status__icontains=filter_status)

    if request.query_params.get("stemi", "").lower() == "true":
        queryset = queryset.filter(stemi_suspected=True)

    counts = (
        STElevationResult.objects
        .values("overall_status")
        .annotate(count=Count("id"))
        .order_by("-count")
    )

    results = []
    for r in queryset.order_by("-analyzed_at")[:100]:
        results.append({
            "patient_id":      r.ecg_record.patient.id,
            "patient_code":    r.ecg_record.patient.patient_code,
            "record_name":     r.ecg_record.record_name,
            "diagnosis":       r.ecg_record.patient.diagnosis,
            "overall_status":  r.overall_status,
            "stemi_suspected": r.stemi_suspected,
            "affected_region": r.affected_region,
            "confidence":      r.confidence_score,
            "analyzed_at":     r.analyzed_at.isoformat(),
        })

    return Response({
        "total_analyzed":   STElevationResult.objects.count(),
        "stemi_count":      STElevationResult.objects.filter(stemi_suspected=True).count(),
        "status_breakdown": list(counts),
        "results":          results,
    })


@api_view(["GET"])
@permission_classes([IsPatientWithProfile])
def patient_me_st_result(request):
    """
    GET /api/v1/assessments/st-elevation/me/
    Returns ST result for the logged-in patient in a patient-friendly format.
    """
    patient = getattr(request.user, "patient_profile", None)
    if not patient:
        return Response({"error": "No patient profile linked."}, status=status.HTTP_403_FORBIDDEN)

    record_id  = request.query_params.get("record_id")
    ecg_record = _get_st_ecg_record(patient, record_id)
    if not ecg_record:
        return Response({"error": "No ECG record found."}, status=status.HTTP_404_NOT_FOUND)

    try:
        st_result = STElevationResult.objects.get(ecg_record=ecg_record)
    except STElevationResult.DoesNotExist:
        return Response(
            {"message": "Your ST results are not yet available. Please ask your doctor."},
            status=status.HTTP_404_NOT_FOUND,
        )

    return Response({
        "your_result":     st_result.overall_status,
        "what_this_means": st_result.overall_status_note,
        "heart_region":    (
            st_result.affected_region.replace("_", " ").title()
            if st_result.affected_region != "none"
            else "No specific region affected"
        ),
        "emergency_alert": st_result.stemi_suspected,
        "last_checked":    st_result.analyzed_at.strftime("%d %B %Y, %I:%M %p"),
    })


# ─── Patient /me/ AI Analysis ──────────────────────────────────────────────────

@api_view(["GET"])
@permission_classes([IsPatientWithProfile])
def patient_me_ai_analysis(request):
    """
    GET /api/v1/assessments/me/ai-analysis/
    GET /api/v1/assessments/me/ai-analysis/?record_id=5&refresh=true

    Returns Orinn AI cardiac risk analysis for the logged-in patient.
    """
    from apps.patients.utils.ecg_analyzer import analyze_ecg_signal
    from apps.patients.utils.prompt_builder import build_cardiac_prompt
    from apps.patients.utils.orinn_analyzer import analyze_with_orinn

    patient, err = _require_patient_profile(request)
    if err:
        return err

    record_id = request.query_params.get("record_id")
    refresh = request.query_params.get("refresh", "false").lower() == "true"

    ecg_record = _get_ecg_record(patient, record_id)

    # ── BUG 1 FIX (same as doctor endpoint): explicit 404 before DB query ───────
    if not ecg_record:
        logger.warning(
            f"[AI Analysis /me/] ECG record not found | "
            f"patient_code={patient.patient_code} | record_id={record_id}"
        )
        return Response(
            {"error": "ECG record not found."},
            status=status.HTTP_404_NOT_FOUND,
        )

    if not refresh:
        existing = AIAnalysisResult.objects.filter(ecg_record=ecg_record).first()
        if existing:
            return Response({
                "source": "cache",
                "analysis": AIAnalysisResultSerializer(existing).data,
            })

    try:
        record = wfdb.rdrecord(ecg_record.file_path)
        signals = record.p_signal
        channel_names = record.sig_name
        sampling_rate = int(record.fs)
    except Exception as e:
        logger.error(
            f"[AI Analysis /me/] Could not read ECG file | "
            f"patient_code={patient.patient_code} | error={e}"
        )
        return Response(
            {"error": f"Could not read ECG: {str(e)}"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    # ── BUG 3 FIX: fail fast if ECG analysis fails (same as doctor endpoint) ────
    try:
        lead_index = channel_names.index("ii") if "ii" in channel_names else 1
        ecg_metrics = analyze_ecg_signal(signals[:, lead_index], sampling_rate=sampling_rate)
        ecg_metrics.pop("r_peaks", None)
    except Exception as e:
        logger.error(
            f"[AI Analysis /me/] ECG signal analysis failed | "
            f"patient_code={patient.patient_code} | error={e}"
        )
        return Response(
            {"error": f"ECG signal analysis failed: {str(e)}"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    prompt = build_cardiac_prompt(
        age=patient.age,
        sex=patient.sex,
        diagnosis=patient.diagnosis,
        ecg_metrics=ecg_metrics,
        extra_info=patient.extra_info,
    )

    orinn_result = analyze_with_orinn(prompt)
    if "error" in orinn_result:
        logger.error(
            f"[AI Analysis /me/] Orinn API error | "
            f"patient_code={patient.patient_code} | error={orinn_result['error']}"
        )
        return Response(
            {"error": orinn_result["error"]},
            status=status.HTTP_502_BAD_GATEWAY,
        )

    ai_result, created = AIAnalysisResult.objects.update_or_create(
        ecg_record=ecg_record,
        defaults={
            "risk_level":     orinn_result.get("risk_level"),
            "risk_score":     orinn_result.get("risk_score"),
            "findings":       orinn_result.get("findings", []),
            "differential":   orinn_result.get("differential", []),
            "narrative":      orinn_result.get("narrative"),
            "recommendation": orinn_result.get("recommendation"),
            "raw_response":   orinn_result,
        },
    )
    logger.info(
        f"[AI Analysis /me/] Result saved | "
        f"patient_code={patient.patient_code} | "
        f"risk_level={ai_result.risk_level} | "
        f"{'created' if created else 'updated'}"
    )

    return Response({
        "source": "orinn",
        "analysis": AIAnalysisResultSerializer(ai_result).data,
    })