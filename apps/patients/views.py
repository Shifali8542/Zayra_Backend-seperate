import wfdb
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .models import Patient, ECGRecord, AIAnalysisResult
from .serializers import PatientListSerializer, PatientDetailSerializer, AIAnalysisResultSerializer


@api_view(["GET"])
@permission_classes([AllowAny])
def patient_list(request):
    """
    GET /api/v1/patients/
    GET /api/v1/patients/?search=patient001
    GET /api/v1/patients/?diagnosis=Myocardial infarction
    GET /api/v1/patients/?sex=male
    """
    queryset = Patient.objects.prefetch_related("ecg_records").all()

    # Search by patient_code or diagnosis
    search = request.query_params.get("search")
    if search:
        queryset = queryset.filter(
            patient_code__icontains=search
        ) | queryset.filter(
            diagnosis__icontains=search
        )

    # Filter by diagnosis
    diagnosis = request.query_params.get("diagnosis")
    if diagnosis:
        queryset = queryset.filter(diagnosis__icontains=diagnosis)

    # Filter by sex
    sex = request.query_params.get("sex")
    if sex:
        queryset = queryset.filter(sex__iexact=sex)

    serializer = PatientListSerializer(queryset, many=True)
    return Response({
        "count": queryset.count(),
        "results": serializer.data,
    })


@api_view(["GET"])
@permission_classes([AllowAny])
def patient_detail(request, patient_id):
    """
    GET /api/v1/patients/<patient_id>/
    """
    try:
        patient = Patient.objects.prefetch_related("ecg_records").get(id=patient_id)
    except Patient.DoesNotExist:
        return Response(
            {"error": "Patient not found"},
            status=status.HTTP_404_NOT_FOUND,
        )

    serializer = PatientDetailSerializer(patient)
    return Response(serializer.data)


@api_view(["GET"])
@permission_classes([AllowAny])
def patient_waveform(request, patient_id):
    """
    GET /api/v1/patients/<patient_id>/waveform/
    GET /api/v1/patients/<patient_id>/waveform/?record_id=5
    GET /api/v1/patients/<patient_id>/waveform/?channels=i,ii,iii
    GET /api/v1/patients/<patient_id>/waveform/?downsample=4
    """
    try:
        patient = Patient.objects.get(id=patient_id)
    except Patient.DoesNotExist:
        return Response(
            {"error": "Patient not found"},
            status=status.HTTP_404_NOT_FOUND,
        )

    record_id = request.query_params.get("record_id")

    if not record_id:
        ecg_record = patient.ecg_records.first()
    else:
        ecg_record = patient.ecg_records.filter(id=record_id).first()

    if not ecg_record:
        return Response(
            {"error": "ECG record not found"},
            status=status.HTTP_404_NOT_FOUND,
        )

    try:
        record = wfdb.rdrecord(ecg_record.file_path)
        signals = record.p_signal   # physical units (mV)
        fields = {
            "fs": record.fs,
            "sig_name": record.sig_name,
            "units": record.units,
        }
    except Exception as e:
        return Response(
            {"error": f"Could not read waveform: {str(e)}"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    # Downsample for performance (default 4x)
    downsample = int(request.query_params.get("downsample", 4))
    if downsample > 1:
        signals = signals[::downsample]

    # Optional channel filtering
    channel_names = fields.get("sig_name", [])
    requested_channels = request.query_params.get("channels")

    if requested_channels:
        requested = requested_channels.split(",")
        indices = [i for i, name in enumerate(channel_names) if name in requested]
        signals = signals[:, indices]
        channel_names = [channel_names[i] for i in indices]

    # Build waveform data — values are already in mV from wfdb.rdrecord
    waveform_data = {}
    for i, name in enumerate(channel_names):
        waveform_data[name] = [round(float(v), 4) for v in signals[:, i]]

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
        # Grid calibration — same standard as WebSocket stream
        "grid": {
            "paper_speed_mm_per_sec": 25,
            "amplitude_mm_per_mv": 10,
            "small_box_ms": 40,
            "large_box_ms": 200,
            "small_box_mv": 0.1,
            "large_box_mv": 0.5,
        },
        "recommended_display_seconds": 10,  # static view shows full 10-sec snapshot
    })


@api_view(["GET"])
@permission_classes([AllowAny])
def patient_records(request, patient_id):
    """
    GET /api/v1/patients/<patient_id>/records/
    """
    try:
        patient = Patient.objects.get(id=patient_id)
    except Patient.DoesNotExist:
        return Response(
            {"error": "Patient not found"},
            status=status.HTTP_404_NOT_FOUND,
        )

    records = patient.ecg_records.all()
    from .serializers import ECGRecordSerializer
    serializer = ECGRecordSerializer(records, many=True)
    return Response({
        "patient_code": patient.patient_code,
        "count": records.count(),
        "records": serializer.data,
    })


@api_view(["GET"])
@permission_classes([AllowAny])
def diagnosis_summary(request):
    """
    GET /api/v1/patients/summary/
    Returns count of patients per diagnosis.
    """
    from django.db.models import Count
    summary = (
        Patient.objects
        .values("diagnosis")
        .annotate(count=Count("id"))
        .order_by("-count")
    )
    return Response({
        "total_patients": Patient.objects.count(),
        "total_records": ECGRecord.objects.count(),
        "by_diagnosis": list(summary),
    })

@api_view(["GET"])
@permission_classes([AllowAny])
def patient_ecg_report(request, patient_id):
    """
    GET /api/v1/patients/<patient_id>/report/
    GET /api/v1/patients/<patient_id>/report/?record_id=5

    Returns a downloadable 12-lead ECG PDF report.
    """
    from apps.patients.utils.pdf_generator import generate_ecg_pdf
    from apps.patients.utils.ecg_analyzer import analyze_ecg_signal
    from django.http import HttpResponse

    try:
        patient = Patient.objects.get(id=patient_id)
    except Patient.DoesNotExist:
        return Response({"error": "Patient not found"}, status=status.HTTP_404_NOT_FOUND)

    record_id = request.query_params.get("record_id")
    ecg_record = (
        patient.ecg_records.filter(id=record_id).first()
        if record_id
        else patient.ecg_records.first()
    )

    if not ecg_record:
        return Response({"error": "ECG record not found"}, status=status.HTTP_404_NOT_FOUND)

    try:
        record = wfdb.rdrecord(ecg_record.file_path)
        signals = record.p_signal
        channel_names = record.sig_name
        sampling_rate = int(record.fs)
    except Exception as e:
        return Response({"error": f"Could not read ECG: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    # Get ECG metrics for header
    bpm, rhythm, hrv_ms = None, None, None
    try:
        lead_index = channel_names.index("ii") if "ii" in channel_names else 1
        analysis = analyze_ecg_signal(signals[:, lead_index], sampling_rate=sampling_rate)
        bpm     = analysis.get("heart_rate_bpm")
        rhythm  = analysis.get("rhythm")
        hrv_ms  = analysis.get("hrv_ms")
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
        return Response({"error": f"PDF generation failed: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    filename = f"ECG_{patient.patient_code}_{ecg_record.record_name}.pdf"
    response = HttpResponse(pdf_bytes, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["Access-Control-Expose-Headers"] = "Content-Disposition"
    return response


@api_view(["GET"])
@permission_classes([AllowAny])
def patient_ai_analysis(request, patient_id):
    """
    GET /api/v1/patients/<patient_id>/ai-analysis/
    GET /api/v1/patients/<patient_id>/ai-analysis/?record_id=5
    GET /api/v1/patients/<patient_id>/ai-analysis/?refresh=true

    Returns Orinn AI cardiac risk analysis.
    Uses DB cache to avoid repeated API calls — pass ?refresh=true to force re-analysis.
    """
    from apps.patients.utils.ecg_analyzer import analyze_ecg_signal
    from apps.patients.utils.prompt_builder import build_cardiac_prompt
    from apps.patients.utils.orinn_analyzer import analyze_with_orinn

    try:
        patient = Patient.objects.get(id=patient_id)
    except Patient.DoesNotExist:
        return Response({"error": "Patient not found"}, status=status.HTTP_404_NOT_FOUND)

    record_id = request.query_params.get("record_id")
    refresh = request.query_params.get("refresh", "false").lower() == "true"

    ecg_record = (
        patient.ecg_records.filter(id=record_id).first()
        if record_id
        else patient.ecg_records.first()
    )
    if not ecg_record:
        return Response({"error": "ECG record not found"}, status=status.HTTP_404_NOT_FOUND)

    # Return cached result unless refresh=true
    if not refresh:
        existing = AIAnalysisResult.objects.filter(ecg_record=ecg_record).first()
        if existing:
            serializer = AIAnalysisResultSerializer(existing)
            return Response({"source": "cache", "analysis": serializer.data})

    # Step 1: Read ECG signal
    try:
        record = wfdb.rdrecord(ecg_record.file_path)
        signals = record.p_signal
        channel_names = record.sig_name
        sampling_rate = int(record.fs)
    except Exception as e:
        return Response({"error": f"Could not read ECG: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    # Step 2: NeuroKit2 analysis
    ecg_metrics = {}
    try:
        lead_index = channel_names.index("ii") if "ii" in channel_names else 1
        ecg_metrics = analyze_ecg_signal(signals[:, lead_index], sampling_rate=sampling_rate)
        ecg_metrics.pop("r_peaks", None)
    except Exception as e:
        ecg_metrics = {"error": str(e)}

    # Step 3: Build clinical prompt
    prompt = build_cardiac_prompt(
        age=patient.age,
        sex=patient.sex,
        diagnosis=patient.diagnosis,
        ecg_metrics=ecg_metrics,
        extra_info=patient.extra_info,
    )

    # Step 4: Call Orinn API
    orinn_result = analyze_with_orinn(prompt)
    if "error" in orinn_result:
        return Response({"error": orinn_result["error"]}, status=status.HTTP_502_BAD_GATEWAY)

    # Step 5: Save to DB
    ai_result, _ = AIAnalysisResult.objects.update_or_create(
        ecg_record=ecg_record,
        defaults={
            "risk_level": orinn_result.get("risk_level"),
            "risk_score": orinn_result.get("risk_score"),
            "findings": orinn_result.get("findings", []),
            "differential": orinn_result.get("differential", []),
            "narrative": orinn_result.get("narrative"),
            "recommendation": orinn_result.get("recommendation"),
            "raw_response": orinn_result,
        },
    )

    serializer = AIAnalysisResultSerializer(ai_result)
    return Response({"source": "orinn", "analysis": serializer.data})


@api_view(["GET"])
@permission_classes([AllowAny])
def patient_clinical_info(request, patient_id):
    """
    GET /api/v1/patients/<patient_id>/clinical-info/
    GET /api/v1/patients/<patient_id>/clinical-info/?record_id=5

    Returns full clinical summary + ECG analysis (heart rate, HRV, etc.)
    """
    from apps.patients.utils.ecg_analyzer import analyze_ecg_signal
    import wfdb

    try:
        patient = Patient.objects.get(id=patient_id)
    except Patient.DoesNotExist:
        return Response(
            {"error": "Patient not found"},
            status=status.HTTP_404_NOT_FOUND,
        )

    record_id = request.query_params.get("record_id")
    if record_id:
        ecg_record = patient.ecg_records.filter(id=record_id).first()
    else:
        ecg_record = patient.ecg_records.first()

    if not ecg_record:
        return Response(
            {"error": "ECG record not found"},
            status=status.HTTP_404_NOT_FOUND,
        )

    # Analyze the ECG signal for heart rate metrics
    ecg_analysis = {}
    try:
        signals, fields = wfdb.rdsamp(ecg_record.file_path)
        # Use Lead II for analysis (most reliable for R-peak detection)
        channel_names = fields.get("sig_name", [])
        lead_index = 1  # Default to second channel
        if "ii" in channel_names:
            lead_index = channel_names.index("ii")

        lead_signal = signals[:, lead_index]
        sampling_rate = int(fields.get("fs", 1000))
        ecg_analysis = analyze_ecg_signal(lead_signal, sampling_rate=sampling_rate)
        # Don't return raw r_peaks list (too large)
        ecg_analysis.pop("r_peaks", None)
    except Exception as e:
        ecg_analysis = {"error": f"Analysis failed: {str(e)}"}

    return Response({
        "patient_code": patient.patient_code,
        "record_name": ecg_record.record_name,
        "demographics": {
            "age": patient.age,
            "sex": patient.sex,
            "diagnosis": patient.diagnosis,
        },
        "clinical_summary": patient.extra_info or {},
        "ecg_analysis": ecg_analysis,
        "record_info": {
            "sampling_rate": ecg_record.sampling_rate,
            "num_channels": ecg_record.num_channels,
            "duration_seconds": ecg_record.duration_seconds,
            "channel_names": ecg_record.channel_names,
        },
    })
