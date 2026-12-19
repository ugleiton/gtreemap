"""Nomes de remotos e dos arquivos de relatório."""
import re

REPORT_FILE_RE = re.compile(r"^(treemap|lista)-[A-Za-z0-9_-]+\.(html|json)$")


def normalize_remote(remote: str) -> str:
    """`gdrive` vira `gdrive:`; `gdrive:pasta` fica como está."""
    return remote if ":" in remote else remote + ":"


def remote_base(remote: str) -> str:
    """`gdrive:pasta` -> `gdrive:` (o nome como aparece no rclone.conf)."""
    return remote.split(":", 1)[0] + ":"


def safe_name(remote: str) -> str:
    """Nome seguro para arquivo: `gdrive:` -> `gdrive`."""
    return re.sub(r"[^A-Za-z0-9_-]", "_", remote).rstrip("_") or "remoto"


def join_remote(remote: str, rel: str) -> str:
    """Caminho completo: (`gdrive:`, `a/b`) -> `gdrive:a/b`; (`gdrive:x`, `a`) -> `gdrive:x/a`."""
    rel = rel.strip("/")
    if not rel:
        return remote
    return remote + rel if remote.endswith(":") else remote.rstrip("/") + "/" + rel


def cleanup_file(remote: str) -> str:
    return f"limpeza-{safe_name(remote)}.json"


def listing_file(remote: str) -> str:
    return f"lista-{safe_name(remote)}.json"


def report_file(remote: str) -> str:
    return f"treemap-{safe_name(remote)}.html"


def is_report_file(name: str) -> bool:
    return REPORT_FILE_RE.match(name) is not None
