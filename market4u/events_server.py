"""Servidor HTTP mínimo para o sistema de pagamento avisar sobre as sessões.

POST /events   {"type": "session_start"|"session_end"|"pause"|"resume", ...}
GET  /state    contadores atuais
GET  /health

Autenticação: ``Authorization: Bearer <token>`` (obrigatória fora de loopback).
"""
from __future__ import annotations

import hmac
import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Optional

from .rules import RuleEngine

log = logging.getLogger(__name__)
MAX_BODY = 8 * 1024


def make_server(
    engine: RuleEngine, host: str, port: int, token: Optional[str]
) -> ThreadingHTTPServer:
    if not token and host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError(
            "Defina events_server.token ao expor o servidor fora de localhost."
        )

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, payload: dict) -> None:
            body = json.dumps(payload).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _authorized(self) -> bool:
            if not token:
                return True
            supplied = self.headers.get("Authorization", "")
            return hmac.compare_digest(supplied, f"Bearer {token}")

        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/health":
                return self._send(200, {"ok": True})
            if not self._authorized():
                return self._send(401, {"error": "unauthorized"})
            if self.path == "/state":
                return self._send(200, engine.state())
            self._send(404, {"error": "not found"})

        def do_POST(self) -> None:  # noqa: N802
            if self.path != "/events":
                return self._send(404, {"error": "not found"})
            if not self._authorized():
                return self._send(401, {"error": "unauthorized"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= MAX_BODY:
                    raise ValueError("corpo inválido")
                event = json.loads(self.rfile.read(length))
                if not isinstance(event, dict):
                    raise ValueError("evento deve ser um objeto JSON")
                engine.on_event(event)
            except (ValueError, KeyError, json.JSONDecodeError) as exc:
                return self._send(400, {"error": str(exc)})
            self._send(200, {"ok": True})

        def log_message(self, fmt: str, *args) -> None:  # silencia o stderr padrão
            log.debug("http: " + fmt, *args)

    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    return server


def serve_in_thread(server: ThreadingHTTPServer) -> threading.Thread:
    thread = threading.Thread(target=server.serve_forever, daemon=True, name="events")
    thread.start()
    return thread
