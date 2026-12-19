"""Mover arquivos e pastas para a lixeira do Google Drive."""
from __future__ import annotations

import collections
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Callable, Optional

from gtreemap.application.accounts import Accounts
from gtreemap.application.ports import StorageGateway, TrashFailed
from gtreemap.application.scan import log_line, now_stamp
from gtreemap.domain import naming
from gtreemap.domain.models import TrashState

WORKERS = 4
LOG_LINES = 300


@dataclass(frozen=True)
class TrashTarget:
    path: str  # caminho completo, como `gdrive:projeto/node_modules`
    id: str  # ID do Drive visto no escaneamento
    size: int = 0  # só para mostrar quanto foi liberado


class TrashService:
    """Um lote por vez, em segundo plano, com o log recente."""

    def __init__(self, gateway: StorageGateway, accounts: Accounts,
                 on_trashed: Callable[[list], None]):
        self._gateway = gateway
        self._accounts = accounts
        self._on_trashed = on_trashed
        self._lock = threading.Lock()
        self._state = TrashState()
        self._log: collections.deque = collections.deque(maxlen=LOG_LINES)

    def snapshot(self, last_lines: int = 80) -> tuple:
        with self._lock:
            return TrashState(**self._state.to_dict()), list(self._log)[-last_lines:]

    def validate(self, targets: list) -> Optional[str]:
        """Mensagem de erro, ou None se o lote pode ir para a lixeira."""
        if not targets:
            return "Nada selecionado."
        remotes = {r.name: r.type for r in self._accounts.list()}
        for base in {naming.remote_base(t.path) for t in targets}:
            if base not in remotes:
                return f"O remoto {base} não está conectado."
            if remotes[base] != "drive":
                return "A lixeira só existe no Google Drive."
            if not self._accounts.can_write(base):
                return "Falta a permissão de escrita. Clique em Permitir limpeza e faça o login de novo."
        for t in targets:
            if not t.path[len(naming.remote_base(t.path)):].strip("/"):
                return "Não é possível apagar a raiz do Drive."
            if not t.id:
                return f"{t.path} não tem ID do Drive. Escaneie de novo."
        return None

    def start(self, targets: list) -> bool:
        """Devolve False se já houver um lote em andamento. Valide antes com `validate`."""
        with self._lock:
            if self._state.running:
                return False
            self._state = TrashState(running=True, total=len(targets))
            self._log.clear()
        threading.Thread(target=self._run, args=(targets,), daemon=True).start()
        return True

    def _emit(self, line: str) -> None:
        with self._lock:
            self._log.append(line)

    def _trash_one(self, t: TrashTarget) -> bool:
        try:
            current = self._gateway.stat(t.path)
            if current is None:
                raise TrashFailed("não encontrado (talvez já esteja na lixeira)")
            if current.get("ID") != t.id:
                raise TrashFailed("o item no Drive não é o mesmo do relatório; escaneie de novo")
            self._gateway.trash(t.path, bool(current.get("IsDir")))
        except Exception as e:  # noqa: BLE001 - um item com erro não para o lote
            self._emit(f"ERRO: {t.path}: {e}")
            with self._lock:
                self._state.done += 1
                self._state.failed += 1
            return False
        self._emit(f"Na lixeira: {t.path}")
        with self._lock:
            self._state.done += 1
            self._state.freed += t.size
        return True

    def _run(self, targets: list) -> None:
        self._emit(log_line(f"Movendo {len(targets)} itens para a lixeira do Drive..."))
        with ThreadPoolExecutor(WORKERS) as pool:
            results = list(pool.map(self._trash_one, targets))
        trashed = [t.path for t, ok in zip(targets, results) if ok]
        error = ""
        try:
            if trashed:
                self._on_trashed(trashed)
        except Exception as e:  # noqa: BLE001
            error = f"itens na lixeira, mas a lista de limpeza não foi atualizada: {e}"
        with self._lock:
            failed = self._state.failed
            self._state.running = False
            self._state.finished = now_stamp()
            self._state.error = error or (f"{failed} itens não foram para a lixeira" if failed else "")
        self._emit(log_line(f"Pronto: {len(trashed)} na lixeira, {failed} com erro."))
