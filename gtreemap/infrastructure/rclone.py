"""Acesso aos remotos pelo rclone."""
from __future__ import annotations

import base64
import json
import re
import subprocess
from typing import Callable, Optional

from gtreemap.application.ports import AuthorizationFailed, Emit, ListingFailed, TrashFailed
from gtreemap.domain.models import OAuthClient, Remote

REMOTE_SETTINGS = ("type", "scope", "client_id", "client_secret")
NOT_FOUND_CODES = (3, 4)  # códigos de saída do rclone: pasta / arquivo não encontrado
AUTH_URL_RE = re.compile(r"(http://127\.0\.0\.1:\d+/auth\?state=[\w-]+)")
TOKEN_BLOCK_RE = re.compile(r"--->\s*(\S.*?)\s*<---", re.S)


def parse_authorize_token(text: str) -> str:
    """Extrai o token da saída do `rclone authorize`.

    Versões antigas imprimem o token em JSON entre `--->` e `<---`. Quando o
    authorize recebe a configuração em base64 (como aqui), as versões novas
    devolvem um base64 de {"token": "<token em JSON>"}.
    """
    m = TOKEN_BLOCK_RE.search(text)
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


ERROR_MARKERS = ("ERROR", "CRITICAL", "Fatal", "error")
LOG_PREFIX_RE = re.compile(r"^\d{4}/\d\d/\d\d \d\d:\d\d:\d\d ")


def error_lines(text: str) -> str:
    """Linhas de erro do log do rclone, sem a data no começo."""
    return "\n".join(LOG_PREFIX_RE.sub("", l) for l in text.splitlines()
                     if any(m in l for m in ERROR_MARKERS))


def split_parent(remote_path: str) -> tuple:
    """`gdrive:a/b/c` -> (`gdrive:a/b`, `c`); `gdrive:a` -> (`gdrive:`, `a`); a raiz não tem nome."""
    base, rest = remote_path.split(":", 1) if ":" in remote_path else ("", remote_path)
    rest = rest.strip("/")
    if not rest:
        return remote_path, ""
    parent, _, name = rest.rpartition("/")
    return f"{base}:{parent}", name


def pick_entry(entries: list, name: str) -> Optional[dict]:
    """O item com esse nome na listagem da pasta, ou None.

    No Drive, uma pasta pode ter dois itens com o mesmo nome. Como a lixeira
    é chamada pelo caminho, não há como garantir qual dos dois iria: recusa.
    """
    found = [e for e in entries if isinstance(e, dict) and e.get("Name") == name]
    if len(found) > 1:
        raise TrashFailed(f"há {len(found)} itens com esse nome na mesma pasta; apague pelo próprio Drive")
    return found[0] if found else None


class RcloneAuthorization:
    """Processo `rclone authorize` em andamento."""

    def __init__(self, proc: subprocess.Popen):
        self._proc = proc

    def wait_token(self, on_url: Callable[[str], None]) -> str:
        output = []
        for line in self._proc.stdout:
            output.append(line)
            m = AUTH_URL_RE.search(line)
            if m:
                on_url(m.group(1))
        rc = self._proc.wait()
        text = "".join(output)
        token = parse_authorize_token(text)
        if rc != 0 or not token:
            raise AuthorizationFailed(error_lines(text)[-800:])
        return token

    def is_running(self) -> bool:
        return self._proc.poll() is None

    def cancel(self) -> None:
        self._proc.terminate()


class RcloneGateway:
    def __init__(self, binary: str, config_path: str, tps: str, auth_template: str):
        self._bin = binary
        self._config = config_path
        self._tps = tps
        self._auth_template = auth_template

    def _cmd(self, *args: str) -> list:
        return [self._bin, "--config", self._config, *args]

    def _run(self, *args: str, timeout: int = 60) -> subprocess.CompletedProcess:
        return subprocess.run(self._cmd(*args), capture_output=True, text=True, timeout=timeout)

    def list_remotes(self) -> list[Remote]:
        try:
            r = self._run("listremotes", "--long", timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            return []
        out = []
        for line in r.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 2:
                out.append(Remote(parts[0], parts[1]))
        return out

    def account_info(self, remote: str) -> dict:
        info: dict = {}
        try:
            r = self._run("config", "userinfo", remote, "--json", timeout=30)
            if r.returncode == 0:
                info.update(json.loads(r.stdout or "{}"))
            r = self._run("about", remote, "--json", timeout=30)
            if r.returncode == 0:
                info["about"] = json.loads(r.stdout or "{}")
        except (OSError, subprocess.TimeoutExpired, ValueError):
            pass
        return info

    def list_files(self, remote: str, dest_path: str, emit: Emit) -> None:
        with open(dest_path, "w", encoding="utf-8") as out:
            p = subprocess.Popen(
                self._cmd("lsjson", "-R", "--fast-list", "--tpslimit", self._tps,
                          "--retries", "10", "--low-level-retries", "20",
                          "--stats", "15s", "--stats-log-level", "NOTICE",
                          "--stats-one-line", remote),
                stdout=out, stderr=subprocess.PIPE, text=True,
            )
            for line in p.stderr:
                line = line.rstrip()
                if line:
                    emit(line)
            rc = p.wait()
        if rc != 0:
            raise ListingFailed(f"rclone terminou com erro ({rc}) ao listar {remote}")

    def remote_settings(self, remote: str) -> dict:
        try:
            r = self._run("config", "dump", timeout=20)
            data = json.loads(r.stdout or "{}") if r.returncode == 0 else {}
        except (OSError, subprocess.TimeoutExpired, ValueError):
            data = {}
        section = data.get(remote.rstrip(":")) or {}
        return {k: section.get(k, "") for k in REMOTE_SETTINGS}  # o token fica de fora

    def stat(self, remote_path: str) -> Optional[dict]:
        # `lsjson --stat` numa pasta devolve a própria pasta como raiz, sem `ID`.
        # Por isso a consulta lista a pasta-pai e procura o item pelo nome.
        parent, name = split_parent(remote_path)
        if not name:
            return None
        r = self._run("lsjson", "--no-mimetype", parent, timeout=120)
        if r.returncode in NOT_FOUND_CODES:
            return None
        if r.returncode != 0:
            raise TrashFailed(error_lines(r.stderr)[-500:] or f"rclone terminou com erro ({r.returncode})")
        try:
            entries = json.loads(r.stdout or "[]")
        except ValueError:
            return None
        return pick_entry(entries if isinstance(entries, list) else [], name)

    def trash(self, remote_path: str, is_dir: bool) -> None:
        # No Drive, "purge" de uma pasta com a lixeira ligada é uma única chamada à API,
        # que move a pasta inteira para a lixeira.
        cmd = "purge" if is_dir else "deletefile"
        r = self._run(cmd, remote_path, "--drive-use-trash=true", timeout=600)
        if r.returncode != 0:
            raise TrashFailed(error_lines(r.stderr)[-500:] or f"rclone terminou com erro ({r.returncode})")

    def start_authorization(self, client: OAuthClient, scope: str) -> RcloneAuthorization:
        blob = {"scope": scope, "client_id": client.client_id,
                "client_secret": client.client_secret}
        enc = base64.urlsafe_b64encode(json.dumps(blob).encode()).decode().rstrip("=")
        proc = subprocess.Popen(
            self._cmd("authorize", "drive", enc, "--auth-no-open-browser",
                      "--template", self._auth_template),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        return RcloneAuthorization(proc)

    def create_remote(self, name: str, client: OAuthClient, token: str, scope: str) -> None:
        # Se o remoto já existe, o "config create" o sobrescreve (usado para trocar o escopo).
        r = self._run("config", "create", name, "drive", "scope=" + scope, "token=" + token,
                      "client_id=" + client.client_id,
                      "client_secret=" + client.client_secret, "--non-interactive")
        if not any(rem.name == name + ":" for rem in self.list_remotes()):
            raise AuthorizationFailed(r.stderr[-500:] or "Não foi possível salvar o login.")

    def delete_remote(self, name: str) -> None:
        self._run("config", "delete", name)
