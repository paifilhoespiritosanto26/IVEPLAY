"""Optional commercial webhook mounting on the existing Render WSGI service.

Disabled by default. Does not expose commercial device or panel routes,
schedule workers, or activate payments. Existing homologation is unchanged.
"""
import logging
import os

logger = logging.getLogger(__name__)
WEBHOOK_PATH = "/api/asaas/commercial/webhook"


def attach_commercial_webhook(app):
    if os.environ.get("IVEPLAY_COMMERCIAL_WEBHOOK_MOUNT_ENABLED") != "yes":
        return False
    # Do not accept events until the verification and fulfillment worker
    # is explicitly operational. A mounted intake must not silently strand PIX.
    required = ("IVEPLAY_COMMERCIAL_MAC_ENABLED",
                "IVEPLAY_COMMERCIAL_WEBHOOK_ENABLED",
                "IVEPLAY_COMMERCIAL_RECONCILIATION_ENABLED",
                "IVEPLAY_COMMERCIAL_FULFILLMENT_ENABLED",
                "IVEPLAY_COMMERCIAL_WORKER_ENABLED",
                "IVEPLAY_COMMERCIAL_WORKER_READY")
    if any(os.environ.get(name) != "yes" for name in required):
        logger.warning("Commercial webhook mount refused: incomplete configuration")
        return False
    from mac_commercial_client import create_commercial_client
    from mac_commercial_webhook import create_commercial_webhook_app
    client = None
    try:
        client = create_commercial_client()
        commercial = create_commercial_webhook_app(client)
    except Exception as exc:
        if client is not None:
            client.close()
        logger.warning("Commercial webhook unavailable (%s)", type(exc).__name__)
        return False
    previous = app.wsgi_app

    def dispatch(environ, start_response):
        if (environ.get("REQUEST_METHOD") == "POST"
                and environ.get("PATH_INFO") == WEBHOOK_PATH):
            return commercial.wsgi_app(environ, start_response)
        return previous(environ, start_response)

    app.wsgi_app = dispatch
    app.extensions["iveplay_commercial_webhook_client"] = client
    return True
