"""
apps/cardio_assessments/models.py
==================================
WHY THIS FILE EXISTS:
  This file owns all CARDIAC ASSESSMENT DATA — AI analysis results, ST segment
  analysis, and any future cardiac scoring models.

  Previously: AIAnalysisResult was in apps/patients/models.py
  Now: Correctly lives here in cardio_assessments/models.py

WHY THE MOVE:
  AIAnalysisResult is NOT patient data.
  It is the OUTPUT of running the Orinn AI model on a patient's ECG.
  It belongs in cardio_assessments/ — the "AI cardiac analysis" app.

  This way:
  - patients/ = raw ECG files + demographics
  - cardio_assessments/ = AI analysis, ST analysis, future model results

RELATIONSHIP:
  AIAnalysisResult → ECGRecord (ForeignKey from patients app)
  This cross-app FK is fine and correct in Django.

NO DATA CHANGE: Exact same fields as before. Just in the right app now.
"""

from django.db import models


class AIAnalysisResult(models.Model):
    """
    Stores Orinn AI cardiac risk analysis for an ECG record.
    
    Created when a doctor or patient calls the /ai-analysis/ endpoint.
    Cached in DB to avoid calling Orinn API every time.
    Pass ?refresh=true to force re-analysis.
    """

    RISK_CHOICES = [
        ("Low", "Low"),
        ("Moderate", "Moderate"),
        ("High", "High"),
        ("Critical", "Critical"),
    ]

    # Points to the ECG record that was analyzed
    # Cross-app FK: cardio_assessments → patients (acceptable one-way dependency)
    ecg_record = models.OneToOneField(
        "patients.ECGRecord",
        on_delete=models.CASCADE,
        related_name="ai_analysis",
    )

    risk_level = models.CharField(max_length=20, choices=RISK_CHOICES, null=True, blank=True)
    risk_score = models.IntegerField(null=True, blank=True)       # 0-100
    findings = models.JSONField(default=list, blank=True)         # list of clinical findings
    differential = models.JSONField(default=list, blank=True)     # differential diagnoses
    narrative = models.TextField(null=True, blank=True)           # clinical summary text
    recommendation = models.TextField(null=True, blank=True)      # what doctor should do next
    raw_response = models.JSONField(default=dict, blank=True)     # full Orinn API response

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"AI Analysis — {self.ecg_record} — {self.risk_level}"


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
        "patients.ECGRecord",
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
