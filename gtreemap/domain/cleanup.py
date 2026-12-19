"""Pastas de desenvolvimento que podem ser apagadas e recriadas (node_modules, venv...)."""
from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Category:
    key: str
    label: str
    description: str


CATEGORIES = (
    Category("node_modules", "node_modules",
             "Dependências do npm, yarn e pnpm. Recrie com npm install."),
    Category("python_env", "Ambientes Python",
             "venv, .venv, site-packages e .python_packages. "
             "Recrie com pip install -r requirements.txt."),
    Category("python_cache", "Caches Python",
             "__pycache__, .pytest_cache, .mypy_cache, .ruff_cache e .tox. "
             "São recriados sozinhos."),
    Category("git", "Repositórios .git",
             "Histórico do Git. Só apague se o repositório também estiver num remoto "
             "(GitHub, GitLab)."),
)

DIR_CATEGORY = {
    "node_modules": "node_modules",
    "venv": "python_env",
    ".venv": "python_env",
    "site-packages": "python_env",
    ".python_packages": "python_env",
    "python_packages": "python_env",
    "__pypackages__": "python_env",
    "__pycache__": "python_cache",
    ".pytest_cache": "python_cache",
    ".mypy_cache": "python_cache",
    ".ruff_cache": "python_cache",
    ".tox": "python_cache",
    ".nox": "python_cache",
    ".git": "git",
}
# Pasta com este arquivo é um ambiente virtual do Python, qualquer que seja o nome.
VENV_MARKER = "pyvenv.cfg"


@dataclass
class Candidate:
    category: str
    path: str  # relativo à raiz escaneada
    id: str
    size: int = 0
    files: int = 0
    modified: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def ancestors(path: str) -> list:
    """`a/b/c` -> `["a", "a/b"]` (as pastas acima, da mais alta para a mais baixa)."""
    parts = path.split("/")
    return ["/".join(parts[:i]) for i in range(1, len(parts))]


def find_candidates(items) -> list:
    """Acha as pastas de desenvolvimento na listagem do `rclone lsjson -R`.

    Só devolve a pasta mais externa: um `__pycache__` dentro de um `venv` já
    entra junto com o `venv`.
    """
    dirs: dict = {}
    found: dict = {}
    for it in items:
        path = it.get("Path") or ""
        if not path:
            continue
        name = path.rsplit("/", 1)[-1]
        if it.get("IsDir"):
            dirs[path] = it
            category = DIR_CATEGORY.get(name)
            if category:
                found.setdefault(path, category)
        elif name == VENV_MARKER and "/" in path:
            found[path.rsplit("/", 1)[0]] = "python_env"

    result = {}
    for path, category in found.items():
        if any(a in found for a in ancestors(path)):
            continue
        d = dirs.get(path) or {}
        result[path] = Candidate(category, path, d.get("ID") or "",
                                 modified=(d.get("ModTime") or "")[:10])

    for it in items:
        if it.get("IsDir"):
            continue
        for a in ancestors(it.get("Path") or ""):
            c = result.get(a)
            if c:
                c.size += max(it.get("Size") or 0, 0)
                c.files += 1
                break
    return sorted(result.values(), key=lambda c: (-c.size, c.path))


def is_inside(path: str, parents) -> bool:
    """True se `path` é uma das pastas de `parents` ou está dentro de uma delas."""
    return any(path == p or path.startswith(p.rstrip("/") + "/") for p in parents)
