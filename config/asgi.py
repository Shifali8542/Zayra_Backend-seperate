"""
ASGI config for ZAYRA project.
Handles both HTTP and WebSocket protocols.
"""
import os

from django.core.asgi import get_asgi_application

# Set Django settings BEFORE importing anything else
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

# Initialize Django ASGI app first (this sets up Django properly)
django_asgi_app = get_asgi_application()

# Now import Channels — must be after Django setup
from channels.routing import ProtocolTypeRouter, URLRouter
from channels.auth import AuthMiddlewareStack
from config.routing import websocket_urlpatterns

# Main application — routes requests by protocol type
application = ProtocolTypeRouter({
    # HTTP requests → Django's normal views
    "http": django_asgi_app,

    # WebSocket requests → Our consumers
    "websocket": AuthMiddlewareStack(
        URLRouter(websocket_urlpatterns)
    ),
})