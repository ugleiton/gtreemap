"""Monta a árvore do treemap a partir da listagem do Drive."""
from __future__ import annotations

from dataclasses import dataclass, field

GOOGLE_DOC_PREFIX = "application/vnd.google-apps."


@dataclass
class Tree:
    """Árvore achatada, no formato que o visualizador espera.

    Cada nó é `[nome, índice do pai, tamanho, é pasta (0/1), data (AAAA-MM-DD),
    id, doc Google (0/1)]`. O nó 0 é a raiz.
    """

    nodes: list = field(default_factory=list)
    files: int = 0
    total_bytes: int = 0


def build_tree(items, title: str) -> Tree:
    """`items` segue o formato do `rclone lsjson -R` (Path, Name, Size, IsDir...)."""
    tree = Tree(nodes=[[title, -1, 0, 1, "", "", 0]])
    index = {"": 0}

    def ensure_dir(path: str) -> int:
        if path in index:
            return index[path]
        cur, parent = "", 0
        for part in path.split("/"):
            cur = part if not cur else cur + "/" + part
            if cur not in index:
                tree.nodes.append([part, parent, 0, 1, "", "", 0])
                index[cur] = len(tree.nodes) - 1
            parent = index[cur]
        return parent

    for it in items:
        path = it.get("Path") or it.get("Name") or ""
        if not path:
            continue
        if it.get("IsDir"):
            node = tree.nodes[ensure_dir(path)]
            node[4] = (it.get("ModTime") or "")[:10]
            node[5] = it.get("ID") or ""
            continue
        parent = ensure_dir(path.rsplit("/", 1)[0] if "/" in path else "")
        size = max(it.get("Size") or 0, 0)  # docs do Google vêm com -1
        gdoc = 1 if (it.get("MimeType") or "").startswith(GOOGLE_DOC_PREFIX) else 0
        tree.nodes.append([
            it.get("Name") or path.rsplit("/", 1)[-1],
            parent,
            size,
            0,
            (it.get("ModTime") or "")[:10],
            it.get("ID") or "",
            gdoc,
        ])
        tree.files += 1
        tree.total_bytes += size
    return tree
