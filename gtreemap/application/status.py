"""Estado completo mostrado pela interface."""
from __future__ import annotations

from gtreemap.application.accounts import Accounts
from gtreemap.application.auth import AuthService
from gtreemap.application.ports import ReportStore
from gtreemap.application.scan import ScanService
from gtreemap.application.trash import TrashService

AUTH_CALLBACK_PORT = 53682


class GetStatus:
    def __init__(self, accounts: Accounts, auth: AuthService, scans: ScanService,
                 trash: TrashService, store: ReportStore, env_client: bool):
        self._accounts = accounts
        self._auth = auth
        self._scans = scans
        self._trash = trash
        self._store = store
        self._env_client = env_client

    def execute(self) -> dict:
        scan, log = self._scans.snapshot()
        trash, trash_log = self._trash.snapshot()
        return {
            "remotes": [
                {"name": r.name, "type": r.type,
                 "info": self._accounts.info(r.name) if r.type == "drive" else {},
                 "write": self._accounts.can_write(r.name) if r.type == "drive" else False}
                for r in self._accounts.list()
            ],
            "trash": trash.to_dict(),
            "trash_log": trash_log,
            "auth": self._auth.state.to_dict(),
            "scan": scan.to_dict(),
            "log": log,
            "reports": [r.to_dict() for r in self._store.list_reports()],
            "env_client": self._env_client,
            "auth_port": AUTH_CALLBACK_PORT,
        }
