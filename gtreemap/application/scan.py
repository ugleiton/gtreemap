"""Escaneamento de um remoto: lista os metadados e gera o treemap."""
from __future__ import annotations

import collections
import datetime
import threading
from typing import Callable

from gtreemap.application.accounts import Accounts
from gtreemap.application.cleanup import CleanupCandidates
from gtreemap.application.ports import Emit, ListingFailed, ReportStore, StorageGateway
from gtreemap.application.reports import GenerateReport
from gtreemap.domain import naming
from gtreemap.domain.models import ScanState

LOG_LINES = 300


def now_stamp() -> str:
    return f"{datetime.datetime.now():%Y-%m-%d %H:%M}"


def log_line(msg: str) -> str:
    return f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"


class ScanRemote:
    """Caso de uso: escaneia um remoto e devolve o caminho do HTML gerado."""

    def __init__(self, gateway: StorageGateway, accounts: Accounts,
                 store: ReportStore, generate: GenerateReport, cleanup: CleanupCandidates,
                 clock: Callable[[], str] = now_stamp):
        self._gateway = gateway
        self._accounts = accounts
        self._store = store
        self._generate = generate
        self._cleanup = cleanup
        self._clock = clock

    def execute(self, remote: str, emit: Emit = print) -> str:
        remote = naming.normalize_remote(remote)
        kind = self._accounts.kind(naming.remote_base(remote))
        listing = self._store.path(naming.listing_file(remote))
        html = self._store.path(naming.report_file(remote))

        emit(log_line(f"Listando {remote} (tipo: {kind or '?'}). Só metadados, nada é baixado."))
        tmp = listing + ".tmp"
        try:
            self._gateway.list_files(remote, tmp, emit)
        except ListingFailed:
            self._store.discard(tmp)
            raise
        self._store.replace(tmp, listing)

        emit(log_line("Gerando o treemap..."))
        items = self._store.read_listing(listing)
        tree = self._generate.from_items(items, html, remote, kind, self._clock())
        emit(f"{tree.files} arquivos, {tree.total_bytes / 1024**3:.2f} GB -> {html}")
        found = self._cleanup.refresh(remote, items)
        if found:
            emit(log_line(f"{found} pastas de desenvolvimento encontradas (veja Limpeza)."))
        emit(log_line(f"Pronto: {html}"))
        return html


class ScanService:
    """Roda um escaneamento por vez em segundo plano e guarda o log recente."""

    def __init__(self, scan: ScanRemote):
        self._scan = scan
        self._lock = threading.Lock()
        self._state = ScanState()
        self._log: collections.deque = collections.deque(maxlen=LOG_LINES)

    def snapshot(self, last_lines: int = 80) -> tuple:
        with self._lock:
            return ScanState(**self._state.to_dict()), list(self._log)[-last_lines:]

    def start(self, remote: str) -> bool:
        """Devolve False se já houver um escaneamento em andamento."""
        with self._lock:
            if self._state.running:
                return False
            self._state = ScanState(running=True, remote=remote)
            self._log.clear()

        def emit(line: str) -> None:
            with self._lock:
                self._log.append(line)

        def run() -> None:
            err = ""
            try:
                self._scan.execute(remote, emit)
            except Exception as e:  # noqa: BLE001 - mostra qualquer falha na interface
                err = str(e)
                emit("ERRO: " + err)
            with self._lock:
                self._state = ScanState(running=False, remote=remote, error=err,
                                        finished=now_stamp())

        threading.Thread(target=run, daemon=True).start()
        return True
