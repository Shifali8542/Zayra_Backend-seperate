"""
apps/patients/migrations/0008_doctorpatientassignment.py

Migration that adds the DoctorPatientAssignment table.
Run: python manage.py migrate
"""

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("patients", "0007_processedecgrecord_sqi_applied_and_more"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="DoctorPatientAssignment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("dataset_source", models.CharField(
                    choices=[
                        ("ptb_diagnostic", "PTB Diagnostic"),
                        ("ptb_xl", "PTB-XL"),
                        ("cpsc_2018", "CPSC 2018"),
                        ("georgia_12lead", "Georgia 12-Lead"),
                    ],
                    help_text="Which dataset this patient came from (denormalized for fast filtering).",
                    max_length=20,
                )),
                ("assigned_at", models.DateTimeField(auto_now_add=True)),
                ("doctor", models.ForeignKey(
                    help_text="Doctor this assignment belongs to.",
                    limit_choices_to={"role": "doctor"},
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name="assigned_patients",
                    to=settings.AUTH_USER_MODEL,
                )),
                ("patient", models.ForeignKey(
                    help_text="Patient assigned to the doctor.",
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name="doctor_assignments",
                    to="patients.patient",
                )),
            ],
            options={
                "ordering": ["doctor", "dataset_source", "patient__patient_code"],
            },
        ),
        migrations.AlterUniqueTogether(
            name="doctorpatientassignment",
            unique_together={("doctor", "patient")},
        ),
        migrations.AddConstraint(
            model_name="doctorpatientassignment",
            constraint=models.UniqueConstraint(
                fields=["patient"],
                name="patient_assigned_to_one_doctor_only",
            ),
        ),
    ]