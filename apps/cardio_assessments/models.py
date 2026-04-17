from django.db import models
from apps.patients.models import Patient, ECGRecord


class STElevationResult(models.Model):

    STATUS_NORMAL   = "Normal"
    STATUS_AT_RISK  = "At Risk"
    STATUS_ABNORMAL = "Abnormal"
    STATUS_CRITICAL = "Critical - Possible STEMI"

    STATUS_CHOICES = [
        (STATUS_NORMAL,   "Normal"),
        (STATUS_AT_RISK,  "At Risk"),
        (STATUS_ABNORMAL, "Abnormal"),
        (STATUS_CRITICAL, "Critical - Possible STEMI"),
    ]

    REGION_CHOICES = [
        ("anterior",  "Anterior"),
        ("inferior",  "Inferior"),
        ("lateral",   "Lateral"),
        ("posterior", "Posterior"),
        ("septal",    "Septal"),
        ("diffuse",   "Diffuse (Multiple regions)"),
        ("none",      "None"),
    ]

    ecg_record = models.OneToOneField(
        ECGRecord,
        on_delete=models.CASCADE,
        related_name="st_elevation",
    )
    overall_status      = models.CharField(max_length=40, choices=STATUS_CHOICES, default=STATUS_NORMAL)
    overall_status_note = models.TextField(blank=True)
    stemi_suspected     = models.BooleanField(default=False)
    affected_region     = models.CharField(max_length=20, choices=REGION_CHOICES, default="none")
    lead_results        = models.JSONField(default=list, blank=True)
    reciprocal_leads    = models.JSONField(default=list, blank=True)
    reciprocal_note     = models.TextField(blank=True)
    confidence_score    = models.IntegerField(default=0)
    data_source         = models.CharField(max_length=20, default="ptb_diagnostic")
    analyzed_at         = models.DateTimeField(auto_now_add=True)
    updated_at          = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-analyzed_at"]

    def __str__(self):
        return f"ST [{self.overall_status}] — {self.ecg_record}"