"""Login no Google pelo navegador."""
from __future__ import annotations

import threading
from typing import Optional

from gtreemap.application.accounts import Accounts
from gtreemap.application.ports import Authorization, AuthorizationFailed, StorageGateway
from gtreemap.domain.models import (DEFAULT_REMOTE, READ_ONLY_SCOPE, WRITE_SCOPE, AuthState,
                                    OAuthClient)

URL_WAIT_SECONDS = 15


class AuthService:
    def __init__(self, gateway: StorageGateway, accounts: Accounts,
                 remote_name: str = DEFAULT_REMOTE):
        self._gateway = gateway
        self._accounts = accounts
        self._remote_name = remote_name
        self._lock = threading.Lock()
        self._state = AuthState()
        self._current: Optional[Authorization] = None

    @property
    def state(self) -> AuthState:
        with self._lock:
            return AuthState(**self._state.to_dict())

    def enable_write(self, remote: str) -> AuthState:
        """Refaz o login do remoto pedindo permissão de escrita, com o mesmo client."""
        s = self._gateway.remote_settings(remote)
        client = OAuthClient(s.get("client_id", ""), s.get("client_secret", ""))
        if not client.is_complete():
            with self._lock:
                self._state = AuthState(
                    status="error",
                    error="Este login não tem Client ID salvo. Desconecte e conecte de novo.")
            return self.state
        return self.connect(client, WRITE_SCOPE)

    def connect(self, client: OAuthClient, scope: str = READ_ONLY_SCOPE) -> AuthState:
        """Inicia o login e espera (até 15 s) o endereço que o usuário deve abrir."""
        with self._lock:
            if self._current and self._current.is_running():
                return AuthState(**self._state.to_dict())
            self._state = AuthState(status="starting")
        try:
            authorization = self._gateway.start_authorization(client, scope)
        except Exception as e:  # noqa: BLE001 - ex.: rclone ausente
            with self._lock:
                self._state = AuthState(status="error", error=f"Não foi possível iniciar o login: {e}")
            return self.state
        with self._lock:
            self._current = authorization
        url_ready = threading.Event()

        def on_url(url: str) -> None:
            with self._lock:
                self._state.status, self._state.url = "waiting", url
            url_ready.set()

        def run() -> None:
            try:
                token = authorization.wait_token(on_url)
                self._gateway.create_remote(self._remote_name, client, token, scope)
                self._accounts.forget(self._remote_name + ":")
                with self._lock:
                    self._state = AuthState(status="ok")
            except Exception as e:  # noqa: BLE001 - qualquer falha vira erro na interface
                msg = str(e) if isinstance(e, AuthorizationFailed) else f"Erro inesperado: {e}"
                with self._lock:
                    if self._state.status != "cancelled":
                        self._state = AuthState(
                            status="error", error=msg or "A autorização não foi concluída.")
            url_ready.set()

        threading.Thread(target=run, daemon=True).start()
        url_ready.wait(URL_WAIT_SECONDS)
        return self.state

    def cancel(self) -> None:
        with self._lock:
            current = self._current
            self._state = AuthState(status="cancelled")
        if current and current.is_running():
            current.cancel()

    def reset(self) -> None:
        with self._lock:
            self._state = AuthState()
