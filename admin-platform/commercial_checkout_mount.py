"""Mount only explicitly allowed commercial checkout routes, never Sandbox."""
import logging
import os
from commercial_checkout_http import create_commercial_checkout_app, enabled, PREFIX
from commercial_browser_handoff import CommercialBrowserRepository

logger=logging.getLogger(__name__)
POSTS={PREFIX+"/"+name for name in ("seller-code","mp-webhook","mp-checkout","mp-status","ticket","redeem","order","charge","qr","status","device-status","resume")}
GETS={"/commercial-activation","/commercial-activation.js",
      "/commercial-activation/assets/logo.png","/commercial-activation/assets/background.png"}

def allowed(method,path):
    return (method=="POST" and path in POSTS) or (method in ("GET","HEAD") and path in GETS)

def attach_commercial_checkout(app):
    if (os.environ.get("IVEPLAY_COMMERCIAL_BROWSER_MOUNT_ENABLED")!="yes"
            or not enabled() or "iveplay_commercial_checkout" in app.extensions):
        return False
    worker=app.extensions.get("iveplay_commercial_scheduler")
    if worker is None:
        return False
    try:
        repo=CommercialBrowserRepository(worker.client,catalog_client=app.extensions.get("iveplay_catalog_client"))
        commercial=create_commercial_checkout_app(repo,ready=worker.ready)
        if repo.catalog_client is not None:
            from catalog_checkout import check_mount
            from catalog_trial_check import run as check_trial
            commercial.extensions["iveplay_catalog_status"]=repo.read_native_status
            from panel_registry import customer_service
            check_mount(repo)
            from reseller_codes import enabled as code_enabled
            logger.warning("app_seller_codes available=%s", code_enabled())
            if not customer_service():
                check_trial(repo)
    except Exception as exc:
        logger.warning("Commercial checkout mount refused (%s)",type(exc).__name__)
        return False
    if "panel_pix_notice" in app.extensions:
        commercial.extensions["panel_pix_notice"]=app.extensions["panel_pix_notice"]
    if "stream_pix_wake" in app.extensions:
        commercial.extensions["stream_pix_wake"]=app.extensions["stream_pix_wake"]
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
    if "panel_pix_start" in app.extensions:
        try:
            app.extensions["panel_pix_start"]()
        except Exception as exc:
            logger.warning("panel_pix monitor_failed type=%s",type(exc).__name__)
    return True
