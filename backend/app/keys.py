"""The TMS key given to us by an eval call: encrypted for reuse, hashed for lookup."""

import hashlib
import hmac

from cryptography.fernet import Fernet, InvalidToken


class KeyBox:
    def __init__(self, secret: str):
        self._fernet = Fernet(secret)  # fails at startup if the secret is not a Fernet key
        self._secret = secret.encode()

    def encrypt(self, api_key: str) -> bytes:
        return self._fernet.encrypt(api_key.encode())

    def decrypt(self, stored: bytes | None) -> str | None:
        """None if the key was deleted, or the secret has changed since it was stored."""
        if stored is None:
            return None
        try:
            return self._fernet.decrypt(stored).decode()
        except InvalidToken:
            return None

    def fingerprint(self, api_key: str) -> str:
        """The same key always gives the same text, so we can find its chats."""
        return hmac.new(self._secret, b"tms-key:" + api_key.encode(), hashlib.sha256).hexdigest()

    def phone_hash(self, phone: str | None) -> str | None:
        """Matches the same phone across orders without storing the number."""
        digits = "".join(c for c in phone or "" if c.isdigit())[-10:]
        if len(digits) < 10:
            return None
        return hmac.new(self._secret, b"phone:" + digits.encode(), hashlib.sha256).hexdigest()
