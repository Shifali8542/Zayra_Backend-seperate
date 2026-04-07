"""
Master WebSocket URL routing for ZAYRA project.
Combines WebSocket routes from all apps.
"""
from apps.patients.routing import websocket_urlpatterns as patients_ws_urls

# All WebSocket URL patterns from all apps
websocket_urlpatterns = [
    *patients_ws_urls,
    # Future: *cardio_assessments_ws_urls, *notifications_ws_urls, etc.
]