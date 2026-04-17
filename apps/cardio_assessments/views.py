"""
ST Elevation views for ZAYRA Cardio Health AI.
"""
import wfdb
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from apps.patients.models import Patient, ECGRecord
from apps.patients.permissions import IsDoctor, IsPatientWithProfile
from .models import STElevationResult
from .serializers import STElevationResultSerializer
from .utils.st_analyzer import analyze_st_elevation


def _get_ecg_record(patient, record_id=None):
    if record_id:
        return patient.ecg_records.filter(id=record_id).first()
    return patient.ecg_records.first()


@api_view(["POST"])
@permission_classes([IsDoctor])
def analyze_patient_st(request, patient_id):
    """
    POST /api/v1/assessments/st-elevation/<patient_id>/analyze/
    POST /api/v1/assessments/st-elevation/<patient_id>/analyze/?record_id=5
    """
    try:
        patient = Patient.objects.get(id=patient_id)
    except Patient.DoesNotExist:
        return Response({"error": "Patient not found"}, status=status.HTTP_404_NOT_FOUND)

    record_id  = request.query_params.get("record_id")
    ecg_record = _get_ecg_record(patient, record_id)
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
    """
    try:
        patient = Patient.objects.get(id=patient_id)
    except Patient.DoesNotExist:
        return Response({"error": "Patient not found"}, status=status.HTTP_404_NOT_FOUND)

    record_id  = request.query_params.get("record_id")
    ecg_record = _get_ecg_record(patient, record_id)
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
    """
    patient = getattr(request.user, "patient_profile", None)
    if not patient:
        return Response({"error": "No patient profile linked."}, status=status.HTTP_403_FORBIDDEN)

    record_id  = request.query_params.get("record_id")
    ecg_record = _get_ecg_record(patient, record_id)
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