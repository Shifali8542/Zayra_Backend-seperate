import wfdb
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from .models import Patient, ECGRecord, AIAnalysisResult
from .permissions import IsDoctor, IsPatientWithProfile
from .serializers import PatientListSerializer, PatientDetailSerializer, AIAnalysisResultSerializer


@api_view(["GET"])
@permission_classes([IsDoctor])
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
@permission_classes([IsDoctor])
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
@permission_classes([IsDoctor])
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
@permission_classes([IsDoctor])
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
@permission_classes([IsDoctor])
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
@permission_classes([IsAuthenticated])
def patient_ecg_report(request, patient_id):
    if request.user.role not in ("doctor", "admin", "nurse"):
        return Response(
            {"error": "Only doctors can access patient reports."},
            status=status.HTTP_403_FORBIDDEN,
        )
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
@permission_classes([IsDoctor])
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


# ─── Shared helpers ────────────────────────────────────────────────────────────

def _get_ecg_record(patient: Patient, record_id=None):
    """Return ECGRecord for a patient given optional record_id. Returns first if None."""
    if record_id:
        return patient.ecg_records.filter(id=record_id).first()
    return patient.ecg_records.first()


def _require_patient_profile(request):
    """
    Returns (patient, None) if the logged-in user has a patient_profile.
    Returns (None, Response) with 403 if not.
    """
    profile = getattr(request.user, "patient_profile", None)
    if not profile:
        return None, Response(
            {"error": "No patient profile linked to this account."},
            status=status.HTTP_403_FORBIDDEN,
        )
    return profile, None


# ─── Patient /me/ endpoints ────────────────────────────────────────────────────
# All four mirror the doctor endpoints but are locked to request.user.patient_profile.
# Doctor endpoints stay AllowAny for now — auth can be tightened in production.

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def patient_me(request):
    """
    GET /api/v1/patients/me/
    Returns the logged-in patient's own profile + ECG records.
    """
    from .serializers import PatientMeSerializer
    patient, err = _require_patient_profile(request)
    if err:
        return err

    serializer = PatientMeSerializer(patient)
    return Response(serializer.data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def patient_me_waveform(request):
    """
    GET /api/v1/patients/me/waveform/
    GET /api/v1/patients/me/waveform/?record_id=5&downsample=4
    """
    patient, err = _require_patient_profile(request)
    if err:
        return err

    record_id = request.query_params.get("record_id")
    ecg_record = _get_ecg_record(patient, record_id)
    if not ecg_record:
        return Response({"error": "ECG record not found"}, status=status.HTTP_404_NOT_FOUND)

    try:
        record = wfdb.rdrecord(ecg_record.file_path)
        signals = record.p_signal
        channel_names = record.sig_name
        fields_fs = record.fs
    except Exception as e:
        return Response({"error": f"Could not read waveform: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    downsample = int(request.query_params.get("downsample", 4))
    if downsample > 1:
        signals = signals[::downsample]

    requested_channels = request.query_params.get("channels")
    if requested_channels:
        requested = requested_channels.split(",")
        indices = [i for i, name in enumerate(channel_names) if name in requested]
        signals = signals[:, indices]
        channel_names = [channel_names[i] for i in indices]

    waveform_data = {name: [round(float(v), 4) for v in signals[:, i]]
                    for i, name in enumerate(channel_names)}

    return Response({
        "patient_code": patient.patient_code,
        "record_name": ecg_record.record_name,
        "diagnosis": patient.diagnosis,
        "age": patient.age,
        "sex": patient.sex,
        "sampling_rate": fields_fs,
        "effective_sampling_rate": fields_fs / downsample,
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
@permission_classes([IsAuthenticated])
def patient_me_clinical_info(request):
    """
    GET /api/v1/patients/me/clinical-info/
    GET /api/v1/patients/me/clinical-info/?record_id=5
    """
    from apps.patients.utils.ecg_analyzer import analyze_ecg_signal

    patient, err = _require_patient_profile(request)
    if err:
        return err

    record_id = request.query_params.get("record_id")
    ecg_record = _get_ecg_record(patient, record_id)
    if not ecg_record:
        return Response({"error": "ECG record not found"}, status=status.HTTP_404_NOT_FOUND)

    ecg_analysis = {}
    try:
        signals, fields = wfdb.rdsamp(ecg_record.file_path)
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


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def patient_me_ai_analysis(request):
    """
    GET /api/v1/patients/me/ai-analysis/
    GET /api/v1/patients/me/ai-analysis/?record_id=5&refresh=true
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
    if not ecg_record:
        return Response({"error": "ECG record not found"}, status=status.HTTP_404_NOT_FOUND)

    if not refresh:
        existing = AIAnalysisResult.objects.filter(ecg_record=ecg_record).first()
        if existing:
            serializer = AIAnalysisResultSerializer(existing)
            return Response({"source": "cache", "analysis": serializer.data})

    try:
        record = wfdb.rdrecord(ecg_record.file_path)
        signals = record.p_signal
        channel_names = record.sig_name
        sampling_rate = int(record.fs)
    except Exception as e:
        return Response({"error": f"Could not read ECG: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    ecg_metrics = {}
    try:
        lead_index = channel_names.index("ii") if "ii" in channel_names else 1
        ecg_metrics = analyze_ecg_signal(signals[:, lead_index], sampling_rate=sampling_rate)
        ecg_metrics.pop("r_peaks", None)
    except Exception as e:
        ecg_metrics = {"error": str(e)}

    prompt = build_cardiac_prompt(
        age=patient.age,
        sex=patient.sex,
        diagnosis=patient.diagnosis,
        ecg_metrics=ecg_metrics,
        extra_info=patient.extra_info,
    )
    orinn_result = analyze_with_orinn(prompt)
    if "error" in orinn_result:
        return Response({"error": orinn_result["error"]}, status=status.HTTP_502_BAD_GATEWAY)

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
@permission_classes([IsDoctor])
def patient_clinical_info(request, patient_id):
    """
    GET /api/v1/patients/<patient_id>/clinical-info/
    GET /api/v1/patients/<patient_id>/clinical-info/?record_id=5

    Returns full clinical summary + ECG analysis (heart rate, HRV, etc.)
    """
    from apps.patients.utils.ecg_analyzer import analyze_ecg_signal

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


# ─── Shared private helpers ────────────────────────────────────────────────────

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


# ─── Patient /me/ endpoints ────────────────────────────────────────────────────

@api_view(["GET"])
@permission_classes([IsPatientWithProfile])
def patient_me(request):
    """
    GET /api/v1/patients/me/
    Returns logged-in patient's own profile + ECG records.
    """
    from .serializers import PatientMeSerializer
    patient, err = _require_patient_profile(request)
    if err:
        return err
    return Response(PatientMeSerializer(patient).data)


@api_view(["GET"])
@permission_classes([IsPatientWithProfile])
def patient_me_waveform(request):
    """
    GET /api/v1/patients/me/waveform/
    GET /api/v1/patients/me/waveform/?record_id=5&downsample=4
    """
    patient, err = _require_patient_profile(request)
    if err:
        return err

    record_id = request.query_params.get("record_id")
    ecg_record = _get_ecg_record(patient, record_id)
    if not ecg_record:
        return Response(
            {"error": "ECG record not found."},
            status=status.HTTP_404_NOT_FOUND,
        )

    try:
        record = wfdb.rdrecord(ecg_record.file_path)
        signals = record.p_signal
        channel_names = record.sig_name
        fs = record.fs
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
    """
    GET /api/v1/patients/me/clinical-info/
    GET /api/v1/patients/me/clinical-info/?record_id=5
    """
    from apps.patients.utils.ecg_analyzer import analyze_ecg_signal

    patient, err = _require_patient_profile(request)
    if err:
        return err

    record_id = request.query_params.get("record_id")
    ecg_record = _get_ecg_record(patient, record_id)
    if not ecg_record:
        return Response(
            {"error": "ECG record not found."},
            status=status.HTTP_404_NOT_FOUND,
        )

    ecg_analysis = {}
    try:
        signals, fields = wfdb.rdsamp(ecg_record.file_path)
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


@api_view(["GET"])
@permission_classes([IsPatientWithProfile])
def patient_me_ai_analysis(request):
    """
    GET /api/v1/patients/me/ai-analysis/
    GET /api/v1/patients/me/ai-analysis/?record_id=5&refresh=true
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
    if not ecg_record:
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
        return Response(
            {"error": f"Could not read ECG: {str(e)}"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    ecg_metrics = {}
    try:
        lead_index = channel_names.index("ii") if "ii" in channel_names else 1
        ecg_metrics = analyze_ecg_signal(signals[:, lead_index], sampling_rate=sampling_rate)
        ecg_metrics.pop("r_peaks", None)
    except Exception as e:
        ecg_metrics = {"error": str(e)}

    prompt = build_cardiac_prompt(
        age=patient.age,
        sex=patient.sex,
        diagnosis=patient.diagnosis,
        ecg_metrics=ecg_metrics,
        extra_info=patient.extra_info,
    )
    orinn_result = analyze_with_orinn(prompt)
    if "error" in orinn_result:
        return Response(
            {"error": orinn_result["error"]},
            status=status.HTTP_502_BAD_GATEWAY,
        )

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
    return Response({
        "source": "orinn",
        "analysis": AIAnalysisResultSerializer(ai_result).data,
    })

@api_view(["GET"])
@permission_classes([IsPatientWithProfile])
def patient_me_report(request):
    """
    GET /api/v1/patients/me/report/
    GET /api/v1/patients/me/report/?record_id=5
    Patient downloads their own ECG PDF report.
    """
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
        record = wfdb.rdrecord(ecg_record.file_path)
        signals = record.p_signal
        channel_names = record.sig_name
        sampling_rate = int(record.fs)
    except Exception as e:
        return Response({"error": f"Could not read ECG: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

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
        return Response({"error": f"PDF generation failed: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    filename = f"ECG_{patient.patient_code}_{ecg_record.record_name}.pdf"
    response = HttpResponse(pdf_bytes, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["Access-Control-Expose-Headers"] = "Content-Disposition"
    return response

@api_view(["GET"])
@permission_classes([IsDoctor])
def patient_waveform_analysis(request, patient_id):
    """
    GET /api/v1/patients/<patient_id>/waveform-analysis/
    GET /api/v1/patients/<patient_id>/waveform-analysis/?record_id=5

    Returns P, Q, R, S, T wave counts + intervals + rhythm.
    Doctor only.
    """
    from apps.patients.utils.ecg_analyzer import analyze_ecg_signal
    import neurokit2 as nk

    try:
        patient = Patient.objects.get(id=patient_id)
    except Patient.DoesNotExist:
        return Response({"error": "Patient not found"}, status=status.HTTP_404_NOT_FOUND)

    record_id = request.query_params.get("record_id")
    ecg_record = _get_ecg_record(patient, record_id)
    if not ecg_record:
        return Response({"error": "ECG record not found"}, status=status.HTTP_404_NOT_FOUND)

    try:
        import wfdb
        signals, fields = wfdb.rdsamp(ecg_record.file_path)
        channel_names = fields.get("sig_name", [])
        sampling_rate = int(fields.get("fs", 1000))
        lead_index = channel_names.index("ii") if "ii" in channel_names else 1
        lead_signal = signals[:, lead_index]
    except Exception as e:
        return Response({"error": f"Could not read ECG: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    # Basic metrics from existing analyzer
    try:
        basic = analyze_ecg_signal(lead_signal, sampling_rate=sampling_rate)
        basic.pop("r_peaks", None)
    except Exception:
        basic = {}

   # Wave delineation — P, Q, R, S, T counts and intervals
    # Uses method="dwt" for full delineation including onsets/offsets for intervals
    wave_counts = {}
    wave_intervals = {}
    try:
        import numpy as np

        # Step 1: Clean signal
        cleaned = nk.ecg_clean(lead_signal, sampling_rate=sampling_rate)

        # Step 2: Detect R peaks reliably
        _, info = nk.ecg_peaks(cleaned, sampling_rate=sampling_rate)
        r_peaks = info.get("ECG_R_Peaks", [])
        if len(r_peaks) == 0:
            raise ValueError("No R peaks detected")

        # Step 3: Full delineation with DWT
        # Returns: (signal_df_with_annotations, waves_dict)
        # waves_dict keys: ECG_P_Peaks, ECG_Q_Peaks, ECG_S_Peaks, ECG_T_Peaks etc.
        # Each value is a list of sample indices (integers) or NaN for missed beats
        _, waves_dict = nk.ecg_delineate(
            cleaned, r_peaks,
            sampling_rate=sampling_rate,
            method="dwt",
            show=False,
        )

        def _clean_col(col_name):
            """
            waves_dict values are lists of sample indices per beat.
            NaN means that wave was not detected for that beat.
            """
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

        # PR interval: P_Peak → R_Peak (ms)
        p_peaks = _clean_col("ECG_P_Peaks")
        pr_values = []
        for r in r_peaks:
            # Find closest P peak before this R peak
            candidates = [p for p in p_peaks if p < r and (r - p) < sampling_rate]
            if candidates:
                closest_p = max(candidates)
                pr_values.append(round((r - closest_p) / sampling_rate * 1000, 1))

        # QRS duration: Q_Peak → S_Peak (ms)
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

        # QT interval: Q_Peak → T_Peak (ms)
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
            "pr_interval_ms": _avg(pr_values),
            "qrs_duration_ms": _avg(qrs_values),
            "qt_interval_ms": _avg(qt_values),
        }

    except Exception as e:
        wave_counts = {"error": f"Wave detection failed: {str(e)}"}
        wave_intervals = {}

    return Response({
        "patient_code": patient.patient_code,
        "record_name": ecg_record.record_name,
        "lead_analyzed": "ii",
        "sampling_rate": sampling_rate,
        "wave_counts": wave_counts,
        "wave_intervals": wave_intervals,
        "heart_rate_bpm": basic.get("heart_rate_bpm"),
        "rhythm": basic.get("rhythm"),
        "hrv_ms": basic.get("hrv_ms"),
        "num_beats": basic.get("num_beats"),
        "quality_score": basic.get("quality_score"),
    })

# ─── Step 3 Verification Endpoint ────────────────────────────
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from .models import ECGRecord, Patient

@api_view(["GET"])
@permission_classes([IsDoctor])
def split_stats(request):
    """
    Returns split distribution stats for Step 3 verification.
    GET /api/v1/patients/split-stats/
    """
    total = ECGRecord.objects.count()
    if total == 0:
        return Response({"error": "No ECGRecords found"})

    train = ECGRecord.objects.filter(split="train").count()
    val = ECGRecord.objects.filter(split="validation").count()
    test = ECGRecord.objects.filter(split="test").count()
    unassigned = ECGRecord.objects.filter(split__isnull=True).count()

    class_stats = {}
    for cls in ["normal", "mi", "mimic", "other"]:
        count = Patient.objects.filter(diagnosis_class=cls).count()
        class_stats[cls] = count

    return Response({
        "ecg_records": {
            "total": total,
            "train": {"count": train, "percent": round(train / total * 100, 1)},
            "validation": {"count": val, "percent": round(val / total * 100, 1)},
            "test": {"count": test, "percent": round(test / total * 100, 1)},
            "unassigned": unassigned,
        },
        "patient_diagnosis_classes": class_stats,
    })