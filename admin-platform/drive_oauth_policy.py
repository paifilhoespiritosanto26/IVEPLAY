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

def token_exchange_parameters(client_id, client_secret, redirect_uri, code, returned_state, expected_state, verifier):
    """Build a token request only after the caller validates and consumes its session-bound attempt."""
    if not isinstance(client_id, str) or not client_id.endswith(".apps.googleusercontent.com") or any(c.isspace() for c in client_id):
        raise ValueError("Invalid OAuth client ID")
    if redirect_uri != REDIRECT_URI:
        raise ValueError("Unexpected redirect URI")
    if not all(isinstance(v, str) and v for v in (client_secret, code, returned_state, expected_state, verifier)):
        raise ValueError("Missing OAuth parameters")
    if not returned_state.isascii() or not expected_state.isascii() or not secrets.compare_digest(returned_state, expected_state):
        raise ValueError("Invalid OAuth state")
    if not 43 <= len(verifier) <= 128 or any(c not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~" for c in verifier):
        raise ValueError("Invalid PKCE verifier")
    return {"client_id": client_id, "client_secret": client_secret,
            "redirect_uri": redirect_uri, "code": code,
            "code_verifier": verifier, "grant_type": "authorization_code"}

TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"

def exchange_authorization_code(client_id, client_secret, redirect_uri, code, returned_state, expected_state, verifier):
    """Exchange a consumed session-bound attempt; never persist or log credentials."""
    params = token_exchange_parameters(client_id, client_secret, redirect_uri, code, returned_state, expected_state, verifier)
    return _token_request(params)

def refresh_access_token(client_id, client_secret, refresh_token):
    """Refresh access without interactive consent; fail closed on unexpected scopes."""
    if not isinstance(client_id, str) or not client_id.endswith(".apps.googleusercontent.com") or any(c.isspace() for c in client_id):
        raise ValueError("Invalid OAuth client ID")
    if not all(isinstance(v, str) and v for v in (client_secret, refresh_token)):
        raise ValueError("Missing OAuth parameters")
    return _token_request({"client_id": client_id, "client_secret": client_secret, "refresh_token": refresh_token, "grant_type": "refresh_token"})

def _token_request(params):
    import json
    from urllib.request import Request, build_opener, HTTPRedirectHandler
    from urllib.error import URLError, HTTPError
    class RejectRedirect(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None
    request = Request(TOKEN_ENDPOINT, data=urlencode(params).encode("ascii"),
                      headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}, method="POST")
    try:
        with build_opener(RejectRedirect()).open(request, timeout=15) as response:
            raw = response.read(65537)
        if len(raw) > 65536:
            raise ValueError("Oversized OAuth response")
        result = json.loads(raw)
    except HTTPError as exc:
        allowed = {"invalid_client", "invalid_grant", "invalid_request", "unauthorized_client", "unsupported_grant_type", "invalid_scope", "access_denied", "server_error", "temporarily_unavailable"}
        reason = "http_error"
        try:
            payload = json.loads(exc.read(8192))
            candidate = payload.get("error") if isinstance(payload, dict) else None
            if isinstance(candidate, str) and candidate in allowed:
                reason = candidate
        except (ValueError, OSError):
            pass
        raise RuntimeError("Google OAuth exchange failed: " + reason) from None
    except (URLError, OSError):
        raise RuntimeError("Google OAuth exchange failed: transport") from None
    except ValueError:
        raise RuntimeError("Google OAuth exchange failed: invalid_response") from None
    if not isinstance(result, dict) or not isinstance(result.get("access_token"), str) or not result["access_token"] or str(result.get("token_type", "")).lower() != "bearer":
        raise RuntimeError("Invalid Google OAuth token response")
    # A refresh response may omit scope when it is unchanged (RFC 6749).
    # Only the refresh token stored after the exact-scope consent is used.
    scope_unchanged = params.get("grant_type") == "refresh_token" and "scope" not in result
    if not scope_unchanged and set(str(result.get("scope", "")).split()) != {SCOPE}:
        raise RuntimeError("Unexpected Google OAuth scope")
    return result
