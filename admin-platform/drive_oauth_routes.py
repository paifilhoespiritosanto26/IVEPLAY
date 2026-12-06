"""Staged OAuth routes; register only in explicitly enabled homologation."""
import os
from flask import request, jsonify, make_response, redirect
import firestore_auth as auth
from drive_founder_access import authorize_drive_session
from drive_oauth_attempt import begin_attempt, consume_attempt
from drive_oauth_policy import exchange_authorization_code, REDIRECT_URI
from drive_token_vault import DriveTokenVault

def register_drive_routes(app, client):
    def session():
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer ") or len(header) > 300:
            raise auth.AuthError("Invalid session")
        return header[7:]

    def enabled():
        return os.environ.get("IVEPLAY_DRIVE_OAUTH_ENABLED") == "yes"

    @app.get("/founder/drive/provision")
    def drive_provision():
        if not enabled() or os.environ.get("IVEPLAY_DRIVE_PROVISIONING") != "yes":
            return jsonify(error="Unavailable"), 404
        response = make_response("""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>CHEF NA TOCA</title></head><body><main><h1>CHEF NA TOCA</h1><p>Autorização privada do Google Drive. Use a conta do Fundador.</p><form id="driveLogin"><p><label>Usuário <input name="username" autocomplete="username" required maxlength="80"></label></p><p><label>Senha <input name="password" type="password" autocomplete="current-password" required maxlength="512"></label></p><button type="submit">Autorizar Google Drive</button></form><p id="driveStatus" role="status"></p></main><script src="/static/drive-provision.js" defer></script></body></html>""")
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = "default-src 'none'; script-src 'self'; connect-src 'self'; form-action 'none'; frame-ancestors 'none'; base-uri 'none'"
        return response

    @app.post("/api/founder/drive/check")
    def drive_check():
        if not enabled() or os.environ.get("IVEPLAY_DRIVE_PROVISIONING") != "yes":
            return jsonify(error="Unavailable"), 404
        token = session()
        authorize_drive_session(client, token)
        try:
            from drive_client import FounderDriveClient
            folders = FounderDriveClient(client).list_pilot_folders()
            authorize_drive_session(client, token)
        except (RuntimeError, ValueError, KeyError):
            return jsonify(error="Drive connection unavailable"), 502
        response = jsonify(ok=True, pilot_folder_count=len(folders))
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/api/founder/drive/create-folder")
    def drive_create_folder():
        if not enabled() or os.environ.get("IVEPLAY_DRIVE_PROVISIONING") != "yes":
            return jsonify(error="Unavailable"), 404
        token = session()
        authorize_drive_session(client, token)
        if request.get_json(silent=True) != {"confirm": "CHEF NA TOCA"}:
            return jsonify(error="Explicit confirmation required"), 400
        try:
            from drive_client import FounderDriveClient
            drive = FounderDriveClient(client)
            authorize_drive_session(client, token)
            folder = drive.ensure_pilot_folder(client)
            authorize_drive_session(client, token)
        except (RuntimeError, ValueError, KeyError):
            app.logger.warning("drive_pilot_folder_failed")
            return jsonify(error="Drive folder operation unavailable"), 502
        response = jsonify(ok=True, folder_name=folder["name"])
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/api/founder/drive/pilot-test")
    def drive_pilot_test():
        if not enabled() or os.environ.get("IVEPLAY_DRIVE_PROVISIONING") != "yes":
            return jsonify(error="Unavailable"), 404
        token = session()
        authorize_drive_session(client, token)
        data = request.get_json(silent=True)
        folders = {"backups": "Backups", "apps": "Aplicativos", "panels": "Painéis",
                   "projects": "Projetos", "reports": "Relatórios", "tests": "Testes"}
        if not isinstance(data, dict) or set(data) != {"confirm", "step"} or data["confirm"] != "CHEF NA TOCA":
            return jsonify(error="Explicit confirmation required"), 400
        step = data["step"]
        if not isinstance(step, str) or step not in {*folders, "probe"}:
            return jsonify(error="Invalid pilot step"), 400
        try:
            from drive_client import FounderDriveClient
            drive = FounderDriveClient(client)
            roots = drive.list_pilot_folders()
            root_doc = client.collection("private_integrations").document("founder_drive_pilot").get().to_dict() or {}
            if len(roots) != 1 or roots[0]["id"] != root_doc.get("folder_id"):
                raise RuntimeError("Pilot root unavailable")
            parent_id = roots[0]["id"]
            authorize_drive_session(client, token)
            if step == "probe":
                tests = drive.ensure_pilot_child(client, parent_id, "tests", "Testes",
                                                  "application/vnd.google-apps.folder")
                authorize_drive_session(client, token)
                drive.ensure_pilot_child(client, tests["id"], "probe", "conexao-teste.txt", "text/plain")
            else:
                drive.ensure_pilot_child(client, parent_id, step, folders[step],
                                         "application/vnd.google-apps.folder")
            authorize_drive_session(client, token)
        except (RuntimeError, ValueError, KeyError):
            app.logger.warning("drive_pilot_test_failed step=%s", step)
            return jsonify(error="Drive pilot operation unavailable"), 502
        response = jsonify(ok=True, step=step, readback_verified=(step == "probe"))
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/api/founder/drive/catalog-backup")
    def drive_catalog_backup():
        if not enabled() or os.environ.get("IVEPLAY_DRIVE_PROVISIONING") != "yes":
            return jsonify(error="Unavailable"), 404
        token = session()
        authorize_drive_session(client, token)
        if request.get_json(silent=True) != {"confirm": "CATALOGO"}:
            return jsonify(error="Explicit confirmation required"), 400
        try:
            from drive_backup_snapshot import catalog_snapshot
            from drive_client import FounderDriveClient
            payload = catalog_snapshot(client, token)
            drive = FounderDriveClient(client)
            authorize_drive_session(client, token)
            result = drive.save_catalog_snapshot(client, payload)
            authorize_drive_session(client, token)
        except (RuntimeError, ValueError, KeyError):
            app.logger.warning("drive_catalog_backup_failed")
            return jsonify(error="Catalog backup unavailable"), 502
        response = jsonify(ok=True, readback_verified=True, **result)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/api/founder/drive/start")
    def drive_start():
        if not enabled() or os.environ.get("IVEPLAY_DRIVE_PROVISIONING") != "yes":
            return jsonify(error="Unavailable"), 404
        token = session()
        authorize_drive_session(client, token)
        try:
            DriveTokenVault(client)
            if os.environ.get("GOOGLE_DRIVE_REDIRECT_URI") != REDIRECT_URI or not os.environ.get("GOOGLE_DRIVE_CLIENT_SECRET"):
                raise ValueError("Invalid configuration")
            url = begin_attempt(client, token, os.environ["GOOGLE_DRIVE_CLIENT_ID"])
        except (KeyError, ValueError):
            return jsonify(error="Drive configuration unavailable"), 503
        response = jsonify(url=url)
        response.set_cookie("drive_provision_session", token, max_age=300, secure=True, httponly=True, samesite="Lax", path="/oauth/google/callback")
        return response

    @app.get("/oauth/google/callback")
    def drive_callback():
        if not enabled() or os.environ.get("IVEPLAY_DRIVE_PROVISIONING") != "yes":
            return jsonify(error="Unavailable"), 404
        token = request.cookies.get("drive_provision_session", "")
        code, state = request.args.get("code", ""), request.args.get("state", "")
        success = False
        stage = "google_response"
        try:
            if request.args.get("error") or not code or len(code) > 4096:
                raise ValueError("Authorization denied")
            stage = "session"
            authorize_drive_session(client, token)
            stage = "vault_configuration"
            vault = DriveTokenVault(client)
            stage = "state"
            verifier = consume_attempt(client, token, state)
            stage = "token_exchange"
            result = exchange_authorization_code(os.environ["GOOGLE_DRIVE_CLIENT_ID"],
                os.environ["GOOGLE_DRIVE_CLIENT_SECRET"], REDIRECT_URI,
                code, state, state, verifier)
            stage = "session_recheck"
            authorize_drive_session(client, token)
            stage = "refresh_token"
            refresh = result.get("refresh_token")
            if not isinstance(refresh, str) or not refresh:
                raise ValueError("Missing refresh token")
            stage = "vault_write"
            vault.save_refresh_token(refresh)
            success = True
        except Exception as exc:
            reason = "unknown"
            if stage == "token_exchange":
                allowed = {"invalid_client", "invalid_grant", "invalid_request", "unauthorized_client", "unsupported_grant_type", "invalid_scope", "access_denied", "server_error", "temporarily_unavailable", "http_error", "transport", "invalid_response"}
                if isinstance(exc, RuntimeError):
                    candidate = str(exc).removeprefix("Google OAuth exchange failed: ")
                    if candidate in allowed:
                        reason = candidate
                    elif str(exc) == "Unexpected Google OAuth scope":
                        reason = "scope_mismatch"
                    elif str(exc) == "Invalid Google OAuth token response":
                        reason = "invalid_response"
            app.logger.warning("drive_provision_failed stage=%s reason=%s", stage, reason)
        response = redirect("/founder/drive/provision?result=" + ("success" if success else "failed") + ("" if success else "&stage=" + stage), code=303)
        response.delete_cookie("drive_provision_session", path="/oauth/google/callback", secure=True, httponly=True, samesite="Lax")
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.post("/api/founder/drive/complete")
    def drive_complete():
        if not enabled() or os.environ.get("IVEPLAY_DRIVE_PROVISIONING") != "yes":
            return jsonify(error="Unavailable"), 404
        token = session()
        authorize_drive_session(client, token)
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or set(data) != {"code", "state"}:
            return jsonify(error="Invalid operation"), 400
        if not isinstance(data["code"], str) or not 1 <= len(data["code"]) <= 4096:
            return jsonify(error="Invalid operation"), 400
        vault = DriveTokenVault(client)
        verifier = consume_attempt(client, token, data["state"])
        try:
            result = exchange_authorization_code(os.environ["GOOGLE_DRIVE_CLIENT_ID"],
                os.environ["GOOGLE_DRIVE_CLIENT_SECRET"], REDIRECT_URI,
                data["code"], data["state"], data["state"], verifier)
            refresh = result.get("refresh_token")
            if not refresh:
                return jsonify(error="Google did not issue an offline token"), 409
            authorize_drive_session(client, token)
            vault.save_refresh_token(refresh)
        except (RuntimeError, ValueError):
            return jsonify(error="Authorization failed"), 502
        return jsonify(ok=True)
