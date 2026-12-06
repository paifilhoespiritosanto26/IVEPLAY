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

    def create_pilot_folder(self, reserved_id=None):
        """Explicit operator action only; caller must serialize concurrent operations."""
        existing = self.list_pilot_folders()
        if len(existing) > 1:
            raise RuntimeError("Ambiguous pilot folders")
        if existing:
            return existing[0]
        payload = {"name": "CHEF NA TOCA", "mimeType": "application/vnd.google-apps.folder",
                   "appProperties": {"iveplayPurpose": "founderPilot"}}
        if reserved_id:
            payload["id"] = reserved_id
        return json.loads(self._request("/drive/v3/files?fields=id,name", "POST",
                                        json.dumps(payload).encode("utf-8")))

    def reserve_folder_id(self):
        result = json.loads(self._request("/drive/v3/files/generateIds?count=1&space=drive&type=files"))
        ids = result.get("ids", [])
        if len(ids) != 1 or not isinstance(ids[0], str) or not ids[0]:
            raise RuntimeError("Drive ID unavailable")
        return ids[0]

    def ensure_pilot_folder(self, db):
        """Persist a pre-generated ID before creation so retries cannot create duplicates."""
        from google.cloud import firestore
        doc = db.collection("private_integrations").document("founder_drive_pilot")
        existing = self.list_pilot_folders()
        if len(existing) > 1:
            raise RuntimeError("Ambiguous pilot folders")
        candidate = existing[0]["id"] if existing else self.reserve_folder_id()

        @firestore.transactional
        def reserve(tx):
            snapshot = doc.get(transaction=tx)
            current = snapshot.to_dict() or {}
            if current.get("folder_id"):
                return current["folder_id"]
            tx.set(doc, {"folder_id": candidate})
            return candidate

        folder_id = reserve(db.transaction())
        if existing and existing[0]["id"] != folder_id:
            raise RuntimeError("Pilot folder mismatch")
        if existing:
            return existing[0]
        try:
            self.create_pilot_folder(folder_id)
        except RuntimeError:
            # A concurrent request may have created the reserved ID.
            pass
        query = urlencode({"fields": "id,name,mimeType,trashed,appProperties"})
        result = json.loads(self._request("/drive/v3/files/" + quote(folder_id, safe="") + "?" + query))
        if (result.get("id") != folder_id or result.get("trashed") is not False
                or result.get("mimeType") != "application/vnd.google-apps.folder"
                or result.get("appProperties", {}).get("iveplayPurpose") != "founderPilot"):
            raise RuntimeError("Pilot folder verification failed")
        return result

    def ensure_pilot_child(self, db, parent_id, key, name, mime_type):
        """Reserve one stable file ID per child; never share or overwrite files."""
        from google.cloud import firestore
        import re
        if not re.fullmatch(r"[A-Za-z0-9_-]+", parent_id):
            raise RuntimeError("Invalid parent")
        allowed = {"backups": "Backups", "apps": "Aplicativos", "panels": "Painéis",
                   "projects": "Projetos", "reports": "Relatórios", "tests": "Testes",
                   "probe": "conexao-teste.txt"}
        if allowed.get(key) != name:
            raise RuntimeError("Invalid pilot child")
        expected = "text/plain" if key == "probe" else "application/vnd.google-apps.folder"
        if mime_type != expected:
            raise RuntimeError("Invalid child type")
        doc = db.collection("private_integrations").document("founder_drive_child_" + key)
        candidate = self.reserve_folder_id()

        @firestore.transactional
        def reserve(tx):
            current = doc.get(transaction=tx).to_dict() or {}
            if current.get("file_id"):
                if current.get("parent_id") != parent_id:
                    raise RuntimeError("Pilot parent mismatch")
                return current["file_id"]
            tx.set(doc, {"file_id": candidate, "parent_id": parent_id})
            return candidate

        file_id = reserve(db.transaction())
        metadata = {"id": file_id, "name": name, "mimeType": mime_type,
                    "parents": [parent_id], "appProperties": {"iveplayPurpose": "pilot-" + key}}
        probe = b"IVEPLAY CHEF NA TOCA - teste de conexao sem dados reais.\n"
        try:
            if key == "probe":
                import secrets
                boundary = "iveplay_" + secrets.token_hex(16)
                body = (("--" + boundary + "\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n").encode()
                        + json.dumps(metadata).encode()
                        + ("\r\n--" + boundary + "\r\nContent-Type: text/plain\r\n\r\n").encode()
                        + probe + ("\r\n--" + boundary + "--\r\n").encode())
                self._request("/upload/drive/v3/files?uploadType=multipart&fields=id",
                              "POST", body, "multipart/related; boundary=" + boundary)
            else:
                self._request("/drive/v3/files?fields=id", "POST", json.dumps(metadata).encode())
        except RuntimeError:
            # Retry may have encountered an already created reserved ID.
            pass
        path = "/drive/v3/files/" + quote(file_id, safe="")
        fields = urlencode({"fields": "id,name,mimeType,parents,trashed,appProperties"})
        result = json.loads(self._request(path + "?" + fields))
        if (result.get("id") != file_id or result.get("name") != name
                or result.get("mimeType") != mime_type or result.get("trashed") is not False
                or result.get("parents") != [parent_id]
                or result.get("appProperties", {}).get("iveplayPurpose") != "pilot-" + key):
            raise RuntimeError("Pilot child verification failed")
        if key == "probe" and self._request(path + "?alt=media") != probe:
            raise RuntimeError("Pilot readback mismatch")
        return result
