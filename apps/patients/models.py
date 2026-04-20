from django.db import models
class Patient(models.Model):
    """Patient from PTB Diagnostic ECG Database."""

    DIAGNOSIS_CLASS_CHOICES = [
        ("normal", "Normal"),
        ("mi", "MI - Myocardial Infarction"),
        ("mimic", "Mimic Condition (LBBB/LVH/Pericarditis/Brugada)"),
        ("other", "Other Arrhythmia"),
    ]

    patient_code = models.CharField(max_length=20, unique=True, db_index=True)
    age = models.IntegerField(null=True, blank=True)
    sex = models.CharField(max_length=10, null=True, blank=True)
    diagnosis = models.TextField(null=True, blank=True)
    diagnosis_class = models.CharField(
        max_length=10,
        choices=DIAGNOSIS_CLASS_CHOICES,
        null=True,
        blank=True,
        db_index=True,
        help_text="Mapped class: normal / mi / mimic / other"
    )
    extra_info = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["patient_code"]

    def __str__(self):
        return f"{self.patient_code} - {self.diagnosis or 'No diagnosis'}"
class ECGRecord(models.Model):
    """Individual ECG recording session for a patient."""

    SPLIT_CHOICES = [
        ("train", "Train"),
        ("validation", "Validation"),
        ("test", "Test"),
    ]

    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="ecg_records")
    record_name = models.CharField(max_length=50)
    file_path = models.CharField(max_length=500)
    sampling_rate = models.FloatField(null=True, blank=True)
    num_channels = models.IntegerField(null=True, blank=True)
    channel_names = models.JSONField(default=list, blank=True)
    num_samples = models.IntegerField(null=True, blank=True)
    duration_seconds = models.FloatField(null=True, blank=True)
    split = models.CharField(
        max_length=10,
        choices=SPLIT_CHOICES,
        null=True,
        blank=True,
        db_index=True,
        help_text="Dataset split: train (70%), validation (15%), test (15%)"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["record_name"]
        unique_together = ["patient", "record_name"]

    def __str__(self):
        return f"{self.patient.patient_code}/{self.record_name}"
    
class AIAnalysisResult(models.Model):
    """Stores Orinn AI cardiac risk analysis for an ECG record."""

    RISK_CHOICES = [
        ("Low", "Low"),
        ("Moderate", "Moderate"),
        ("High", "High"),
        ("Critical", "Critical"),
    ]

    ecg_record = models.OneToOneField(
        ECGRecord,
        on_delete=models.CASCADE,
        related_name="ai_analysis",
    )
    risk_level = models.CharField(max_length=20, choices=RISK_CHOICES, null=True, blank=True)
    risk_score = models.IntegerField(null=True, blank=True)          # 0-100
    findings = models.JSONField(default=list, blank=True)            # list of strings
    differential = models.JSONField(default=list, blank=True)        # list of diagnoses
    narrative = models.TextField(null=True, blank=True)              # clinical summary
    recommendation = models.TextField(null=True, blank=True)         # what to do next
    raw_response = models.JSONField(default=dict, blank=True)        # full Orinn response
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"AI Analysis — {self.ecg_record} — {self.risk_level}"
