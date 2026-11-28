"""
Dlix Bot Detection & Proof-of-Work Verification Service.
Integrates self-hosted Dlix bot protection (http://localhost:8000) for website forms.
Follows the Dlix API specification documented at http://localhost:8000/docs.
"""

import logging
from typing import Tuple, Optional
import requests
from flask import current_app, request

logger = logging.getLogger(__name__)


class BotDetectionService:
    """Service to verify Dlix Proof-of-Work challenge tokens submitted by website forms."""

    @staticmethod
    def is_enabled() -> bool:
        """Check whether bot detection is enabled."""
        if not current_app:
            return False
        if current_app.config.get("TESTING", False):
            return False
        return bool(current_app.config.get("DLIX_ENABLED", False))

    @staticmethod
    def is_placeholder_key(key: Optional[str]) -> bool:
        """Check if a site key or secret key is empty or a placeholder."""
        if not key:
            return True
        k = key.strip().lower()
        return any(
            marker in k
            for marker in ("your-", "placeholder", "example", "xxx", "change-this")
        )

    @classmethod
    def verify_token(cls, token: Optional[str], remote_ip: Optional[str] = None) -> Tuple[bool, str]:
        """
        Verify the Dlix token against the Dlix verification endpoint (/api/v1/siteverify).

        Args:
            token: The token submitted in the form field 'dlix-response'.
            remote_ip: Client's IP address (optional).

        Returns:
            Tuple of (is_valid: bool, message: str)
        """
        if not current_app or current_app.config.get("TESTING", False):
            return True, "testing-mode"

        if not current_app.config.get("DLIX_ENABLED", False):
            return True, "disabled"

        secret_key = current_app.config.get("DLIX_SECRET_KEY", "").strip()
        verify_url = current_app.config.get(
            "DLIX_VERIFY_URL", "https://evergreen-diminish-blandness.ngrok-free.dev/api/v1/siteverify"
        ).strip()

        # If keys are placeholders, log an audit notice and allow the developer to continue
        if cls.is_placeholder_key(secret_key):
            current_app.logger.info(
                "[DLIX] Placeholder secret key in use in .env; skipping verification in dev mode."
            )
            return True, "placeholder-key"

        # Missing token when live keys are configured
        if not token or not token.strip():
            return False, "Please complete the bot security challenge."

        client_ip = remote_ip
        if not client_ip and request:
            client_ip = (
                request.headers.get("CF-Connecting-IP")
                or request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
                or request.remote_addr
                or "127.0.0.1"
            )

        try:
            response = requests.post(
                verify_url,
                data={
                    "secret": secret_key,
                    "response": token.strip(),
                    "remoteip": client_ip or "",
                },
                timeout=5,
            )

            if response.status_code == 200:
                result = response.json()
                if result.get("success", False):
                    return True, "verified"

                error_codes = result.get("error-codes", [])
                error_str = ", ".join(error_codes) if error_codes else "unknown"
                current_app.logger.warning(
                    f"[DLIX] Bot verification rejected: error-codes={error_str}"
                )

                if "token-expired" in error_codes:
                    return False, "Bot challenge expired. Please verify again."
                elif "token-already-redeemed" in error_codes:
                    return False, "Bot challenge already used. Please verify again."
                elif "origin_not_allowed" in error_codes:
                    return False, "Domain origin not permitted by bot protection."
                return False, "Bot protection challenge failed. Please try again."

            current_app.logger.error(
                f"[DLIX] Verification service responded with status {response.status_code}: {response.text}"
            )
            return False, "Bot verification service error. Please try again later."

        except requests.RequestException as exc:
            current_app.logger.warning(
                f"[DLIX] Could not contact verification server at {verify_url}: {exc}"
            )
            # If Dlix service is temporarily unreachable, return descriptive error
            return False, "Could not reach bot protection service. Please ensure it is running."
