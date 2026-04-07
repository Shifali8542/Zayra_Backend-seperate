from django.db import models
class Patient(models.Model):
    """Patient from PTB Diagnostic ECG Database."""
    patient_code = models.CharField(max_length=20, unique=True, db_index=True)
    age = models.IntegerField(null=True, blank=True)
    sex = models.CharField(max_length=10, null=True, blank=True)
    diagnosis = models.TextField(null=True, blank=True)
    extra_info = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["patient_code"]

    def __str__(self):
        return f"{self.patient_code} - {self.diagnosis or 'No diagnosis'}"
class ECGRecord(models.Model):
    """Individual ECG recording session for a patient."""
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="ecg_records")
    record_name = models.CharField(max_length=50)
    file_path = models.CharField(max_length=500)
    sampling_rate = models.FloatField(null=True, blank=True)
    num_channels = models.IntegerField(null=True, blank=True)
    channel_names = models.JSONField(default=list, blank=True)
    num_samples = models.IntegerField(null=True, blank=True)
    duration_seconds = models.FloatField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["record_name"]
        unique_together = ["patient", "record_name"]

    def __str__(self):
        return f"{self.patient.patient_code}/{self.record_name}"
