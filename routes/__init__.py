"""
Routes package for Hybrid Music Listener.
Registers all blueprints with the Flask application.
"""

from .auth import auth_bp
from .music import music_bp
from .playlists import playlists_bp
from .admin import admin_bp
from .errors import errors_bp
from .subscription import subscription_bp

__all__ = ["auth_bp", "music_bp", "playlists_bp", "admin_bp", "errors_bp", "subscription_bp"]
