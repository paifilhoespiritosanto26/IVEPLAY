"""Mount only explicitly allowed commercial checkout routes, never Sandbox."""
import logging
import os
from commercial_checkout_http import create_commercial_checkout_app, enabled, PREFIX
from commercial_browser_handoff import CommercialBrowserRepository

logger=logging.getLogger(__name__)
POSTS={PREFIX+"/"+name for name in ("ticket","redeem","order","charge","qr","status","device-status","resume")}
GETS={"/commercial-activation","/commercial-activation.js",
      "/commercial-activation/assets/logo.png","/commercial-activation/assets/background.png"}

def allowed(method,path):
    if method=="POST" and path.startswith(PREFIX+"/mp-test"):
        from mp_mac_sandbox import PATHS, enabled as sandbox_enabled
        return path in PATHS and sandbox_enabled()
    if method=="POST" and path==PREFIX+"/mp-preview":
        from mp_mac_preview import enabled as preview_enabled
        return preview_enabled()
    return (method=="POST" and path in POSTS) or (method in ("GET","HEAD") and path in GETS)

def attach_commercial_checkout(app):
    if (os.environ.get("IVEPLAY_COMMERCIAL_BROWSER_MOUNT_ENABLED")!="yes"
            or not enabled() or "iveplay_commercial_checkout" in app.extensions):
        return False
    worker=app.extensions.get("iveplay_commercial_scheduler")
    if worker is None:
        return False
    try:
        commercial=create_commercial_checkout_app(CommercialBrowserRepository(worker.client),
                                                   ready=worker.ready)
    except Exception as exc:
        logger.warning("Commercial checkout mount refused (%s)",type(exc).__name__)
        return False
    previous=app.wsgi_app
    def dispatch(environ,start_response):
        if allowed(environ.get("REQUEST_METHOD",""),environ.get("PATH_INFO","")):
            if os.environ.get("IVEPLAY_COMMERCIAL_BROWSER_MOUNT_ENABLED")!="yes":
                from flask import Response
                return Response('{"error":"commercial_unavailable"}',status=503,
                    mimetype="application/json",headers={"Cache-Control":"no-store"})(environ,start_response)
            return commercial.wsgi_app(environ,start_response)
        return previous(environ,start_response)
    app.wsgi_app=dispatch
    app.extensions["iveplay_commercial_checkout"]=commercial
    return True
