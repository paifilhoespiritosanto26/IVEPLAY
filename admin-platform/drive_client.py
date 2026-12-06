"""Restricted Drive client for the founder pilot; no automatic backup or sharing."""
import json
import os
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, quote
from drive_oauth_policy import refresh_access_token
from drive_token_vault import DriveTokenVault

class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

class FounderDriveClient:
    """Caller must authorize the founder before constructing this client."""
    def __init__(self, db):
        refresh = DriveTokenVault(db).load_refresh_token()
        if not refresh:
            raise RuntimeError("Drive authorization missing")
        self._token = refresh_access_token(os.environ["GOOGLE_DRIVE_CLIENT_ID"],
            os.environ["GOOGLE_DRIVE_CLIENT_SECRET"], refresh)["access_token"]

    def _request(self, path, method="GET", data=None, content_type="application/json"):
        req = Request("https://www.googleapis.com" + path, data=data, method=method,
            headers={"Authorization": "Bearer " + self._token,
                     "Content-Type": content_type, "Accept": "application/json"})
        try:
            with build_opener(_NoRedirect()).open(req, timeout=15) as response:
                raw = response.read(1048577)
            if len(raw) > 1048576:
                raise RuntimeError("Drive response too large")
            return raw
        except (HTTPError, URLError, OSError):
            raise RuntimeError("Drive request failed") from None

    def list_pilot_folders(self):
        query = urlencode({"q": "trashed = false and mimeType = 'application/vnd.google-apps.folder' and appProperties has { key='iveplayPurpose' and value='founderPilot' }",
                           "fields": "nextPageToken,files(id,name)", "pageSize": 100})
        result = json.loads(self._request("/drive/v3/files?" + query))
        if result.get("nextPageToken"):
            raise RuntimeError("Ambiguous pilot folders")
        return result["files"]

    def create_pilot_folder(self):
        """Explicit operator action only; caller must serialize concurrent operations."""
        existing = self.list_pilot_folders()
        if len(existing) > 1:
            raise RuntimeError("Ambiguous pilot folders")
        if existing:
            return existing[0]
        payload = {"name": "CHEF NA TOCA", "mimeType": "application/vnd.google-apps.folder",
                   "appProperties": {"iveplayPurpose": "founderPilot"}}
        return json.loads(self._request("/drive/v3/files?fields=id,name", "POST",
                                        json.dumps(payload).encode("utf-8")))
