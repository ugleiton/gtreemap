"""Pastas de desenvolvimento encontradas no último escaneamento."""
from __future__ import annotations

import threading
from typing import Optional

from gtreemap.application.ports import ReportStore
from gtreemap.domain import naming
from gtreemap.domain.cleanup import CATEGORIES, find_candidates, is_inside


class CleanupCandidates:
    """Calcula os candidatos a partir da listagem e guarda em `limpeza-*.json`.

    A listagem de um Drive grande tem centenas de MB; o cache evita relê-la a
    cada visita. Ele é refeito quando a listagem é mais nova.
    """

    def __init__(self, store: ReportStore):
        self._store = store
        self._lock = threading.Lock()

    def refresh(self, remote: str, items: list) -> int:
        """Recalcula a partir de uma listagem já carregada; devolve quantas pastas achou."""
        candidates = find_candidates(items)
        self._save(remote, [c.to_dict() for c in candidates])
        return len(candidates)

    def get(self, remote: str) -> Optional[dict]:
        """Candidatos do remoto, ou None se ele ainda não foi escaneado."""
        remote = naming.normalize_remote(remote)
        listing = self._store.path(naming.listing_file(remote))
        cache = self._store.path(naming.cleanup_file(remote))
        if not self._store.exists(listing):
            return None
        with self._lock:
            if not self._store.exists(cache) or self._store.mtime(cache) < self._store.mtime(listing):
                self.refresh(remote, self._store.read_listing(listing))
            data = self._store.read_json(cache)
        return self._view(data)

    def forget(self, full_paths: list) -> None:
        """Tira do cache o que foi para a lixeira (e o que estava dentro)."""
        with self._lock:
            for name in self._store.names("limpeza-"):
                path = self._store.path(name)
                data = self._store.read_json(path)
                remote = data.get("remote", "")
                items = data.get("items", [])
                keep = [i for i in items
                        if not is_inside(naming.join_remote(remote, i["path"]), full_paths)]
                if len(keep) != len(items):
                    self._save(remote, keep)

    def _save(self, remote: str, items: list) -> None:
        self._store.write_json(self._store.path(naming.cleanup_file(remote)),
                               {"remote": remote, "items": items})

    @staticmethod
    def _view(data: dict) -> dict:
        remote = data.get("remote", "")
        items = [{**i, "full": naming.join_remote(remote, i["path"])}
                 for i in data.get("items", [])]
        categories = []
        for c in CATEGORIES:
            mine = [i for i in items if i["category"] == c.key]
            categories.append({"key": c.key, "label": c.label, "description": c.description,
                               "count": len(mine), "size": sum(i["size"] for i in mine)})
        return {"remote": remote, "categories": categories, "items": items}
