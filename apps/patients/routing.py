"""
WebSocket URL routing for the patients app.
Handles real-time ECG streaming endpoints.
"""
from django.urls import re_path
from . import consumers

websocket_urlpatterns = [
    # ws://server/ws/ecg/<patient_id>/<record_id>/
    re_path(
        r"ws/ecg/(?P<patient_id>\d+)/(?P<record_id>\d+)/$",
        consumers.ECGStreamConsumer.as_asgi(),
        name="ecg-stream",
    ),
]