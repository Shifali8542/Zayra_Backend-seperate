# apps/cardio_assessments/admin.py
# AIAnalysisResult moved here from apps/patients/admin.py

from django.contrib import admin
from .models import AIAnalysisResult

@admin.register(AIAnalysisResult)
class AIAnalysisResultAdmin(admin.ModelAdmin):
    list_display = ["ecg_record", "risk_level", "risk_score", "created_at"]
    list_filter = ["risk_level"]
    search_fields = ["ecg_record__patient__patient_code"]