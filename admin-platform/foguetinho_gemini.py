"""Founder-only Gemini connectivity pilot. No customer data or project secrets."""
import os
import json
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def test_connection():
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("missing_key")
    model = "gemini-flash-lite-latest"
    payload = {"contents": [{"parts": [{"text": "Responda em português com uma saudação curta de teste da assistente Foguetinho."}]}],
               "generationConfig": {"maxOutputTokens": 128}}
    req = Request("https://generativelanguage.googleapis.com/v1beta/models/" + model + ":generateContent",
                  data=json.dumps(payload).encode("utf-8"), method="POST",
                  headers={"Content-Type": "application/json", "x-goog-api-key": key})
    try:
        with build_opener(NoRedirect()).open(req, timeout=15) as response:
            raw = response.read(65537)
    except HTTPError as exc:
        raise RuntimeError("gemini_http_" + str(exc.code)) from None
    except (URLError, OSError):
        raise RuntimeError("gemini_transport") from None
    if len(raw) > 65536:
        raise RuntimeError("gemini_response_limit")
    result = json.loads(raw)
    candidates = result.get("candidates", [])
    if not candidates:
        raise RuntimeError("gemini_no_answer")
    answer = " ".join(p["text"] for p in candidates[0].get("content", {}).get("parts", [])
                      if isinstance(p.get("text"), str) and not p.get("thought")).strip()
    if not answer:
        raise RuntimeError("gemini_no_answer")
    return {"model": model, "answer": answer[:1000]}
