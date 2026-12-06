"""Isolated OAuth request construction. No live authorization or token storage."""
import base64
import hashlib
import secrets
from urllib.parse import urlencode

SCOPE = "https://www.googleapis.com/auth/drive.file"
REDIRECT_URI = "https://iveplay-painel-homologacao.onrender.com/oauth/google/callback"

def authorization_request(client_id, redirect_uri):
    if not isinstance(client_id, str) or not client_id.endswith(".apps.googleusercontent.com") or any(c.isspace() for c in client_id):
        raise ValueError("Invalid OAuth client ID")
    if redirect_uri != REDIRECT_URI:
        raise ValueError("Unexpected redirect URI")
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    params = {"client_id": client_id, "redirect_uri": redirect_uri,
              "response_type": "code", "scope": SCOPE,
              "access_type": "offline", "prompt": "consent",
              "state": state, "code_challenge": challenge,
              "code_challenge_method": "S256"}
    return {"url": "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(params),
            "state": state, "verifier": verifier}
