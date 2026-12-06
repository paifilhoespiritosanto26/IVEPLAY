"""Founder-only token vault. Callers must enforce founder authorization."""
import os
from cryptography.fernet import Fernet
from google.cloud import firestore

class DriveTokenVault:
    def __init__(self, db):
        self._cipher = Fernet(os.environ["DRIVE_TOKEN_ENCRYPTION_KEY"].encode("ascii"))
        self._doc = db.collection("private_integrations").document("founder_google_drive")

    def save_refresh_token(self, token):
        if not isinstance(token, str) or not token or len(token) > 16384:
            raise ValueError("Invalid refresh token")
        encrypted = self._cipher.encrypt(token.encode("utf-8")).decode("ascii")
        self._doc.set({"encrypted_refresh_token": encrypted, "updated_at": firestore.SERVER_TIMESTAMP})

    def load_refresh_token(self):
        snapshot = self._doc.get()
        if not snapshot.exists:
            return None
        encrypted = snapshot.to_dict()["encrypted_refresh_token"]
        return self._cipher.decrypt(encrypted.encode("ascii")).decode("utf-8")
