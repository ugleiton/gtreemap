"""Servidor da interface web e da API usada por ela."""
from __future__ import annotations

import json
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from gtreemap.application.trash import TrashTarget

from gtreemap.config import WEB_DIR
from gtreemap.container import Container
from gtreemap.domain.models import DEFAULT_REMOTE, OAuthClient

MAX_BODY = 1024 * 1024  # um lote grande de limpeza tem centenas de itens
MAX_TRASH_ITEMS = 5000
LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
TEXT = "text/plain; charset=utf-8"
HTML = "text/html; charset=utf-8"


def make_handler(app: Container):
    class Handler(BaseHTTPRequestHandler):
        server_version = "gtreemap"

        def log_message(self, fmt, *args):
            pass

        def send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
            data = body if isinstance(body, bytes) else body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def send_json(self, code, obj):
            self.send(code, json.dumps(obj, ensure_ascii=False))

        def host_ok(self):
            # Bloqueia DNS rebinding: só aceita acesso por localhost/IP.
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
            return (host in LOCAL_HOSTS or host in app.settings.allowed_hosts
                    or re.fullmatch(r"[\d.]+", host) is not None)

        def do_GET(self):
            if not self.host_ok():
                return self.send(403, "Host não permitido", TEXT)
            url = urlparse(self.path)
            path = url.path
            if path == "/api/cleanup":
                remote = (parse_qs(url.query).get("remote") or [DEFAULT_REMOTE + ":"])[0]
                data = app.cleanup.get(remote)
                if data is None:
                    return self.send_json(404, {"error": "Escaneie este remoto antes."})
                return self.send_json(200, data)
            if path == "/":
                with open(os.path.join(WEB_DIR, "ui.html"), encoding="utf-8") as f:
                    return self.send(200, f.read(), HTML)
            if path == "/api/status":
                return self.send_json(200, app.status.execute())
            if path.startswith("/r/"):
                name = unquote(path[3:])
                fp = app.reports.find(name)
                if fp:
                    is_html = name.endswith(".html")
                    extra = {} if is_html else {
                        "Content-Disposition": f'attachment; filename="{name}"'}
                    with open(fp, "rb") as f:
                        return self.send(200, f.read(), HTML if is_html else "application/json", extra)
            self.send(404, "Não encontrado", TEXT)

        def do_POST(self):
            # Exigir JSON força o preflight de CORS, que este servidor não responde:
            # outra página aberta no navegador não consegue acionar estas ações.
            ctype = self.headers.get("Content-Type") or ""
            if not self.host_ok() or not ctype.startswith("application/json"):
                return self.send_json(403, {"error": "requisição recusada"})
            try:
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(min(n, MAX_BODY)) or b"{}")
            except ValueError:
                return self.send_json(400, {"error": "JSON inválido"})
            route = {
                "/api/connect": self.connect,
                "/api/cancel": self.cancel,
                "/api/scan": self.scan,
                "/api/disconnect": self.disconnect,
                "/api/enable-write": self.enable_write,
                "/api/trash": self.trash,
            }.get(urlparse(self.path).path)
            if not route:
                return self.send_json(404, {"error": "não encontrado"})
            return route(body)

        def connect(self, body):
            s = app.settings
            client = OAuthClient(
                (body.get("client_id") or s.google_client_id or "").strip(),
                (body.get("client_secret") or s.google_client_secret or "").strip())
            if not client.is_complete():
                return self.send_json(400, {"error": "Informe o Client ID e o client secret."})
            return self.send_json(200, app.auth.connect(client).to_dict())

        def cancel(self, body):
            app.auth.cancel()
            return self.send_json(200, {})

        def scan(self, body):
            remote = body.get("remote") or DEFAULT_REMOTE + ":"
            if not app.accounts.exists(remote):
                return self.send_json(400, {"error": "remoto desconhecido"})
            if not app.scans.start(remote):
                return self.send_json(409, {"error": "já existe um escaneamento em andamento"})
            return self.send_json(200, {})

        def enable_write(self, body):
            remote = body.get("remote") or DEFAULT_REMOTE + ":"
            if not app.accounts.exists(remote):
                return self.send_json(400, {"error": "remoto desconhecido"})
            return self.send_json(200, app.auth.enable_write(remote).to_dict())

        def trash(self, body):
            raw = body.get("items")
            if not isinstance(raw, list) or len(raw) > MAX_TRASH_ITEMS:
                return self.send_json(400, {"error": "lista de itens inválida"})
            try:
                targets = [TrashTarget(str(i["path"]), str(i["id"]), int(i.get("size") or 0))
                           for i in raw]
            except (KeyError, TypeError, ValueError, AttributeError):
                return self.send_json(400, {"error": "lista de itens inválida"})
            error = app.trash.validate(targets)
            if error:
                return self.send_json(400, {"error": error})
            if not app.trash.start(targets):
                return self.send_json(409, {"error": "já existe uma limpeza em andamento"})
            return self.send_json(200, {})

        def disconnect(self, body):
            remote = body.get("remote") or DEFAULT_REMOTE + ":"
            if not app.accounts.exists(remote):
                return self.send_json(400, {"error": "remoto desconhecido"})
            app.accounts.disconnect(remote)
            app.auth.reset()
            return self.send_json(200, {})

    return Handler


def serve_forever(app: Container) -> None:
    s = app.settings
    httpd = ThreadingHTTPServer((s.host, s.port), make_handler(app))
    print(f"gtreemap rodando. Abra http://localhost:{s.port} no navegador (Ctrl+C para sair).",
          flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
