#!/usr/bin/env python3
"""gtreemap: treemap do Google Drive (estilo WinDirStat) a partir dos metadados.

Uso:
  python3 app.py serve        # interface web em http://localhost:8080 (padrão)
  python3 app.py scan [REMOTO ...]   # escaneia sem interface (ex.: gdrive:)

Variáveis de ambiente (todas opcionais):
  HOST, PORT            endereço da interface web (padrão 127.0.0.1:8080)
  RCLONE_CONFIG         caminho do rclone.conf (padrão ./config/rclone.conf)
  RCLONE_CONFIG_SRC     rclone.conf somente leitura a copiar antes (Cloud Run)
  OUT_DIR               pasta dos relatórios (padrão ./saida)
  REMOTES               remotos do modo scan, separados por espaço
  TPS                   limite de requisições por segundo à API (padrão 8)
  GOOGLE_CLIENT_ID      client OAuth do Google (obrigatório, aqui ou na interface)
  GOOGLE_CLIENT_SECRET
  AUTH_PROXY_PORT       repassa esta porta para 127.0.0.1:53682 (usado no Docker)
"""
import base64
import collections
import datetime
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
RCLONE = os.environ.get("RCLONE_BIN") or shutil.which("rclone") or "rclone"
OUT_DIR = os.path.abspath(os.environ.get("OUT_DIR") or os.path.join(HERE, "saida"))
TPS = os.environ.get("TPS", "8")
REMOTE_NAME = "gdrive"
AUTH_PORT = 53682
REPORT_RE = re.compile(r"^(treemap|lista)-[A-Za-z0-9_-]+\.(html|json)$")


def log_ts(msg):
    return f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"


def setup_config():
    """Define o RCLONE_CONFIG e copia o segredo somente leitura, se houver."""
    src = os.environ.get("RCLONE_CONFIG_SRC")
    if src and os.path.isfile(src):
        dst = os.path.join("/tmp", "rclone.conf")
        shutil.copyfile(src, dst)
        os.environ["RCLONE_CONFIG"] = dst
    if not os.environ.get("RCLONE_CONFIG"):
        os.environ["RCLONE_CONFIG"] = os.path.join(HERE, "config", "rclone.conf")
    os.makedirs(os.path.dirname(os.path.abspath(os.environ["RCLONE_CONFIG"])), exist_ok=True)
    os.makedirs(OUT_DIR, exist_ok=True)


def rclone(*args, timeout=60):
    return subprocess.run(
        [RCLONE, *args], capture_output=True, text=True, timeout=timeout
    )


def list_remotes():
    """Retorna [(nome, tipo)] dos remotos do rclone.conf."""
    try:
        r = rclone("listremotes", "--long", timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return []
    out = []
    for line in r.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2:
            out.append((parts[0], parts[1]))
    return out


def safe_name(remote):
    return re.sub(r"[^A-Za-z0-9_-]", "_", remote).rstrip("_") or "remoto"


# ---------------------------------------------------------------- escaneamento

def scan_remote(remote, emit=print):
    """Lista o remoto (só metadados) e gera o treemap HTML."""
    remote = remote if remote.endswith(":") or ":" in remote else remote + ":"
    base = remote.split(":", 1)[0]
    kind = dict(list_remotes()).get(base + ":", "")
    name = safe_name(remote)
    stamp = f"{datetime.datetime.now():%Y-%m-%d %H:%M}"
    lista = os.path.join(OUT_DIR, f"lista-{name}.json")
    html = os.path.join(OUT_DIR, f"treemap-{name}.html")

    emit(log_ts(f"Listando {remote} (tipo: {kind or '?'}). Só metadados, nada é baixado."))
    with open(lista + ".tmp", "w", encoding="utf-8") as out:
        p = subprocess.Popen(
            [RCLONE, "lsjson", "-R", "--fast-list", "--tpslimit", TPS,
             "--retries", "10", "--low-level-retries", "20",
             "--stats", "15s", "--stats-log-level", "NOTICE", "--stats-one-line",
             remote],
            stdout=out, stderr=subprocess.PIPE, text=True,
        )
        for line in p.stderr:
            line = line.rstrip()
            if line:
                emit(line)
        rc = p.wait()
    if rc != 0:
        os.remove(lista + ".tmp")
        raise RuntimeError(f"rclone terminou com erro ({rc}) ao listar {remote}")
    os.replace(lista + ".tmp", lista)

    emit(log_ts("Gerando o treemap..."))
    r = subprocess.run(
        [sys.executable, os.path.join(HERE, "build_report.py"), lista, html,
         "--title", remote, "--kind", kind, "--scanned", stamp],
        capture_output=True, text=True,
    )
    for line in (r.stdout + r.stderr).splitlines():
        emit(line)
    if r.returncode != 0:
        raise RuntimeError("falha ao gerar o HTML")
    emit(log_ts(f"Pronto: {html}"))
    return html


def cli_scan(remotes):
    setup_config()
    if not os.path.isfile(os.environ["RCLONE_CONFIG"]):
        print(f"ERRO: rclone.conf não encontrado em {os.environ['RCLONE_CONFIG']}.")
        print("Rode 'python3 app.py serve' (ou 'docker compose up') e conecte a conta pelo navegador.")
        return 1
    remotes = remotes or (os.environ.get("REMOTES") or "").split() or [REMOTE_NAME + ":"]
    known = dict(list_remotes())
    for r in remotes:
        if r.split(":", 1)[0] + ":" not in known:
            print(f"ERRO: o remoto {r} não está no rclone.conf. Conecte a conta pela interface web.")
            return 1
        try:
            scan_remote(r)
        except RuntimeError as e:
            print(f"ERRO: {e}")
            return 1
    return 0


# ------------------------------------------------------------- estado do app

class State:
    def __init__(self):
        self.lock = threading.Lock()
        self.auth = {"status": "idle", "url": "", "error": ""}
        self.auth_proc = None
        self.scan = {"running": False, "remote": "", "error": "", "finished": ""}
        self.log = collections.deque(maxlen=300)
        self.info = {}  # cache de conta/cota por remoto


STATE = State()


def remote_info(remote):
    """E-mail e cota do remoto (com cache; só para Google Drive)."""
    with STATE.lock:
        if remote in STATE.info:
            return STATE.info[remote]
    info = {}
    try:
        r = rclone("config", "userinfo", remote, "--json", timeout=30)
        if r.returncode == 0:
            info.update(json.loads(r.stdout or "{}"))
        r = rclone("about", remote, "--json", timeout=30)
        if r.returncode == 0:
            info["about"] = json.loads(r.stdout or "{}")
    except (OSError, subprocess.TimeoutExpired, ValueError):
        pass
    with STATE.lock:
        STATE.info[remote] = info
    return info


def parse_authorize_token(text):
    """Extrai o token da saída do `rclone authorize`.

    Versões antigas imprimem o token em JSON entre `--->` e `<---`. Quando o
    authorize recebe a configuração em base64 (como aqui), as versões novas
    devolvem um base64 de {"token": "<token em JSON>"}.
    """
    m = re.search(r"--->\s*(\S.*?)\s*<---", text, re.S)
    if not m:
        return ""
    raw = m.group(1).strip()
    if raw.startswith("{"):
        return raw
    try:
        data = json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
    except ValueError:
        return ""
    token = data.get("token") if isinstance(data, dict) else None
    return token if isinstance(token, str) else ""


def start_auth(client_id, client_secret):
    with STATE.lock:
        if STATE.auth_proc and STATE.auth_proc.poll() is None:
            return STATE.auth
        STATE.auth = {"status": "starting", "url": "", "error": ""}

    blob = {"scope": "drive.readonly", "client_id": client_id,
            "client_secret": client_secret}
    enc = base64.urlsafe_b64encode(json.dumps(blob).encode()).decode().rstrip("=")
    proc = subprocess.Popen(
        [RCLONE, "authorize", "drive", enc, "--auth-no-open-browser",
         "--template", os.path.join(HERE, "auth_done.html")],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    with STATE.lock:
        STATE.auth_proc = proc
    found = threading.Event()

    def reader():
        output = []
        for line in proc.stdout:
            output.append(line)
            m = re.search(r"(http://127\.0\.0\.1:\d+/auth\?state=[\w-]+)", line)
            if m:
                with STATE.lock:
                    STATE.auth.update(status="waiting", url=m.group(1))
                found.set()
        rc = proc.wait()
        text = "".join(output)
        token = parse_authorize_token(text)
        if rc == 0 and token:
            args = ["config", "create", REMOTE_NAME, "drive",
                    "scope=drive.readonly", "token=" + token,
                    "client_id=" + client_id, "client_secret=" + client_secret]
            r = rclone(*args, "--non-interactive")
            ok = REMOTE_NAME + ":" in dict(list_remotes())
            with STATE.lock:
                STATE.info.pop(REMOTE_NAME + ":", None)
                STATE.auth = ({"status": "ok", "url": "", "error": ""} if ok else
                              {"status": "error", "url": "", "error": r.stderr[-500:]})
        else:
            with STATE.lock:
                if STATE.auth["status"] != "cancelled":
                    err = "\n".join(l for l in text.splitlines()
                                    if "ERROR" in l or "Fatal" in l or "error" in l)
                    STATE.auth = {"status": "error", "url": "",
                                  "error": err[-800:] or "A autorização não foi concluída."}
        found.set()

    threading.Thread(target=reader, daemon=True).start()
    found.wait(15)
    with STATE.lock:
        return dict(STATE.auth)


def cancel_auth():
    with STATE.lock:
        p = STATE.auth_proc
        STATE.auth = {"status": "cancelled", "url": "", "error": ""}
    if p and p.poll() is None:
        p.terminate()


def start_scan(remote):
    with STATE.lock:
        if STATE.scan["running"]:
            return False
        STATE.scan = {"running": True, "remote": remote, "error": "", "finished": ""}
        STATE.log.clear()

    def emit(line):
        with STATE.lock:
            STATE.log.append(line)

    def run():
        err = ""
        try:
            scan_remote(remote, emit)
        except Exception as e:  # noqa: BLE001 - mostra qualquer falha na interface
            err = str(e)
            emit("ERRO: " + err)
        with STATE.lock:
            STATE.scan.update(running=False, error=err,
                              finished=f"{datetime.datetime.now():%Y-%m-%d %H:%M}")

    threading.Thread(target=run, daemon=True).start()
    return True


def list_reports():
    out = []
    for f in sorted(os.listdir(OUT_DIR)):
        if f.startswith("treemap-") and REPORT_RE.match(f):
            st = os.stat(os.path.join(OUT_DIR, f))
            out.append({"file": f, "size": st.st_size,
                        "mtime": f"{datetime.datetime.fromtimestamp(st.st_mtime):%Y-%m-%d %H:%M}"})
    return out


def status():
    remotes = list_remotes()
    with STATE.lock:
        auth = dict(STATE.auth)
        scan = dict(STATE.scan)
        log = list(STATE.log)[-80:]
    env_client = bool(os.environ.get("GOOGLE_CLIENT_ID"))
    return {
        "remotes": [{"name": n, "type": t,
                     "info": remote_info(n) if t == "drive" else {}} for n, t in remotes],
        "auth": auth,
        "scan": scan,
        "log": log,
        "reports": list_reports(),
        "env_client": env_client,
        "auth_port": AUTH_PORT,
    }


# ------------------------------------------------------------------- web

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

    def host_ok(self):
        # Bloqueia DNS rebinding: só aceita acesso por localhost/IP.
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
        allowed = {"localhost", "127.0.0.1", "::1"}
        allowed.update(h.strip() for h in os.environ.get("ALLOWED_HOSTS", "").split(",") if h.strip())
        return host in allowed or re.fullmatch(r"[\d.]+", host) is not None

    def do_GET(self):
        if not self.host_ok():
            return self.send(403, "Host não permitido", "text/plain; charset=utf-8")
        path = urlparse(self.path).path
        if path == "/":
            with open(os.path.join(HERE, "ui.html"), encoding="utf-8") as f:
                return self.send(200, f.read(), "text/html; charset=utf-8")
        if path == "/api/status":
            return self.send(200, json.dumps(status(), ensure_ascii=False))
        if path.startswith("/r/"):
            name = unquote(path[3:])
            fp = os.path.join(OUT_DIR, name)
            if REPORT_RE.match(name) and os.path.isfile(fp):
                ctype = "text/html; charset=utf-8" if name.endswith(".html") else "application/json"
                extra = {} if name.endswith(".html") else {
                    "Content-Disposition": f'attachment; filename="{name}"'}
                with open(fp, "rb") as f:
                    return self.send(200, f.read(), ctype, extra)
        self.send(404, "Não encontrado", "text/plain; charset=utf-8")

    def do_POST(self):
        # Exigir JSON força o preflight de CORS, que este servidor não responde:
        # outra página aberta no navegador não consegue acionar estas ações.
        if not self.host_ok() or not (self.headers.get("Content-Type") or "").startswith("application/json"):
            return self.send(403, json.dumps({"error": "requisição recusada"}))
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(min(n, 65536)) or b"{}")
        except ValueError:
            return self.send(400, json.dumps({"error": "JSON inválido"}))
        path = urlparse(self.path).path

        if path == "/api/connect":
            cid = (body.get("client_id") or os.environ.get("GOOGLE_CLIENT_ID") or "").strip()
            sec = (body.get("client_secret") or os.environ.get("GOOGLE_CLIENT_SECRET") or "").strip()
            if not cid or not sec:
                return self.send(400, json.dumps({"error": "Informe o Client ID e o client secret."}))
            return self.send(200, json.dumps(start_auth(cid, sec)))
        if path == "/api/cancel":
            cancel_auth()
            return self.send(200, "{}")
        if path == "/api/scan":
            remote = body.get("remote") or REMOTE_NAME + ":"
            if remote not in dict(list_remotes()):
                return self.send(400, json.dumps({"error": "remoto desconhecido"}))
            if not start_scan(remote):
                return self.send(409, json.dumps({"error": "já existe um escaneamento em andamento"}))
            return self.send(200, "{}")
        if path == "/api/disconnect":
            remote = body.get("remote") or REMOTE_NAME + ":"
            if remote not in dict(list_remotes()):
                return self.send(400, json.dumps({"error": "remoto desconhecido"}))
            rclone("config", "delete", remote.rstrip(":"))
            with STATE.lock:
                STATE.info.pop(remote, None)
                STATE.auth = {"status": "idle", "url": "", "error": ""}
            return self.send(200, "{}")
        self.send(404, json.dumps({"error": "não encontrado"}))


def auth_proxy(port):
    """Repassa conexões de 0.0.0.0:port para o callback do rclone em 127.0.0.1:53682.

    O rclone só escuta no loopback do contêiner; o Docker publica esta porta
    como 127.0.0.1:53682 no computador, que é para onde o Google redireciona.
    """
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", port))
    srv.listen(16)

    def pipe(a, b):
        try:
            while True:
                data = a.recv(65536)
                if not data:
                    break
                b.sendall(data)
        except OSError:
            pass
        finally:
            for s in (a, b):
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

    while True:
        client, _ = srv.accept()
        try:
            upstream = socket.create_connection(("127.0.0.1", AUTH_PORT), timeout=5)
            upstream.settimeout(None)
        except OSError:
            msg = ("HTTP/1.0 503 Service Unavailable\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n"
                   "Nenhuma conexão com o Google em andamento. "
                   "Volte ao gtreemap e clique em Conectar.").encode()
            client.sendall(msg)
            client.close()
            continue
        threading.Thread(target=pipe, args=(client, upstream), daemon=True).start()
        threading.Thread(target=pipe, args=(upstream, client), daemon=True).start()


def serve():
    setup_config()
    if shutil.which(RCLONE) is None and not os.path.isfile(RCLONE):
        print("ERRO: rclone não encontrado. Instale em https://rclone.org/install/ ou use o Docker.")
        return 1
    proxy = os.environ.get("AUTH_PROXY_PORT")
    if proxy:
        threading.Thread(target=auth_proxy, args=(int(proxy),), daemon=True).start()
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8080"))
    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"gtreemap rodando. Abra http://localhost:{port} no navegador (Ctrl+C para sair).", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "serve"
    if cmd == "serve":
        return serve()
    if cmd == "scan":
        return cli_scan(argv[2:])
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
