from __future__ import annotations

from dataclasses import asdict, dataclass

DEFAULT_REMOTE = "gdrive"
READ_ONLY_SCOPE = "drive.readonly"
WRITE_SCOPE = "drive"


@dataclass(frozen=True)
class Remote:
    """Um remoto do rclone.conf, como `gdrive:` do tipo `drive`."""

    name: str
    type: str


@dataclass(frozen=True)
class OAuthClient:
    client_id: str
    client_secret: str

    def is_complete(self) -> bool:
        return bool(self.client_id and self.client_secret)


@dataclass(frozen=True)
class Report:
    file: str
    size: int
    mtime: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class AuthState:
    status: str = "idle"  # idle, starting, waiting, ok, error, cancelled
    url: str = ""
    error: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class TrashState:
    running: bool = False
    total: int = 0
    done: int = 0
    failed: int = 0
    freed: int = 0
    error: str = ""
    finished: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ScanState:
    running: bool = False
    remote: str = ""
    error: str = ""
    finished: str = ""

    def to_dict(self) -> dict:
        return asdict(self)
