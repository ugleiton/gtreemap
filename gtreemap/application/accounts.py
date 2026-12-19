"""Contas conectadas: lista, informações (com cache) e desconexão."""
from __future__ import annotations

import threading

from gtreemap.application.ports import StorageGateway
from gtreemap.domain.models import Remote


class Accounts:
    def __init__(self, gateway: StorageGateway):
        self._gateway = gateway
        self._lock = threading.Lock()
        self._info: dict[str, dict] = {}

    def list(self) -> list[Remote]:
        return self._gateway.list_remotes()

    def exists(self, remote: str) -> bool:
        return any(r.name == remote for r in self.list())

    def kind(self, remote: str) -> str:
        return next((r.type for r in self.list() if r.name == remote), "")

    def info(self, remote: str) -> dict:
        """E-mail e cota, consultados uma vez por remoto."""
        with self._lock:
            if remote in self._info:
                return self._info[remote]
        info = self._gateway.account_info(remote)
        with self._lock:
            self._info[remote] = info
        return info

    def forget(self, remote: str) -> None:
        with self._lock:
            self._info.pop(remote, None)

    def disconnect(self, remote: str) -> None:
        self._gateway.delete_remote(remote.rstrip(":"))
        self.forget(remote)
