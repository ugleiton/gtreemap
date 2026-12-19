"""Interfaces que a infraestrutura implementa (rclone, arquivos, HTML)."""
from __future__ import annotations

from typing import Callable, Optional, Protocol

from gtreemap.domain.models import OAuthClient, Remote, Report

Emit = Callable[[str], None]


class AuthorizationFailed(Exception):
    """O login no Google não terminou (recusado, cancelado ou erro do rclone)."""


class ListingFailed(Exception):
    """A listagem do remoto falhou."""


class Authorization(Protocol):
    """Um login no Google em andamento."""

    def wait_token(self, on_url: Callable[[str], None]) -> str:
        """Bloqueia até o fim do login e devolve o token (JSON).

        Chama `on_url` com o endereço que o usuário deve abrir. Levanta
        `AuthorizationFailed` se o login não terminar.
        """

    def is_running(self) -> bool: ...

    def cancel(self) -> None: ...


class StorageGateway(Protocol):
    """Acesso aos remotos (no app, o rclone)."""

    def list_remotes(self) -> list[Remote]: ...

    def account_info(self, remote: str) -> dict:
        """E-mail e cota da conta; `{}` se não der para obter."""

    def list_files(self, remote: str, dest_path: str, emit: Emit) -> None:
        """Grava em `dest_path` a listagem recursiva (JSON do `lsjson`).

        Levanta `ListingFailed` em caso de erro.
        """

    def start_authorization(self, client: OAuthClient) -> Authorization: ...

    def create_remote(self, name: str, client: OAuthClient, token: str) -> None:
        """Salva o remoto no rclone.conf. Levanta `AuthorizationFailed` se falhar."""

    def delete_remote(self, name: str) -> None: ...


class ReportStore(Protocol):
    """Pasta onde ficam as listagens e os relatórios."""

    def path(self, name: str) -> str: ...

    def read_listing(self, path: str) -> list: ...

    def replace(self, tmp_path: str, path: str) -> None: ...

    def discard(self, path: str) -> None: ...

    def list_reports(self) -> list[Report]: ...

    def find(self, name: str) -> Optional[str]:
        """Caminho do relatório `name`, se ele existir e o nome for válido."""


class ReportRenderer(Protocol):
    def render(self, data: dict, dst_path: str) -> None: ...
