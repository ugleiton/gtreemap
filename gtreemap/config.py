"""Configuração lida das variáveis de ambiente.

  HOST, PORT            endereço da interface web (padrão 127.0.0.1:8080)
  RCLONE_BIN            executável do rclone (padrão: o do PATH)
  RCLONE_CONFIG         caminho do rclone.conf (padrão ./config/rclone.conf)
  RCLONE_CONFIG_SRC     rclone.conf somente leitura a copiar antes (Cloud Run)
  OUT_DIR               pasta dos relatórios (padrão ./saida)
  REMOTES               remotos do modo scan, separados por espaço
  TPS                   limite de requisições por segundo à API (padrão 8)
  GOOGLE_CLIENT_ID      client OAuth do Google (obrigatório, aqui ou na interface)
  GOOGLE_CLIENT_SECRET
  AUTH_PROXY_PORT       repassa esta porta para 127.0.0.1:53682 (usado no Docker)
  ALLOWED_HOSTS         nomes extras aceitos no cabeçalho Host, separados por vírgula
"""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass

PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(PACKAGE_DIR)
WEB_DIR = os.path.join(PACKAGE_DIR, "web")


@dataclass(frozen=True)
class Settings:
    rclone_bin: str
    rclone_config: str
    rclone_config_src: str
    out_dir: str
    tps: str
    host: str
    port: int
    auth_proxy_port: int | None
    allowed_hosts: frozenset
    google_client_id: str
    google_client_secret: str
    remotes: tuple

    @classmethod
    def from_env(cls, env=None) -> "Settings":
        env = os.environ if env is None else env
        proxy = env.get("AUTH_PROXY_PORT")
        return cls(
            rclone_bin=env.get("RCLONE_BIN") or shutil.which("rclone") or "rclone",
            rclone_config=os.path.abspath(
                env.get("RCLONE_CONFIG") or os.path.join(PROJECT_DIR, "config", "rclone.conf")),
            rclone_config_src=env.get("RCLONE_CONFIG_SRC", ""),
            out_dir=os.path.abspath(env.get("OUT_DIR") or os.path.join(PROJECT_DIR, "saida")),
            tps=env.get("TPS", "8"),
            host=env.get("HOST", "127.0.0.1"),
            port=int(env.get("PORT", "8080")),
            auth_proxy_port=int(proxy) if proxy else None,
            allowed_hosts=frozenset(
                h.strip() for h in env.get("ALLOWED_HOSTS", "").split(",") if h.strip()),
            google_client_id=env.get("GOOGLE_CLIENT_ID", "").strip(),
            google_client_secret=env.get("GOOGLE_CLIENT_SECRET", "").strip(),
            remotes=tuple(env.get("REMOTES", "").split()),
        )


def prepare(settings: Settings) -> Settings:
    """Cria as pastas e copia o rclone.conf somente leitura, se houver.

    No Cloud Run o rclone.conf vem de um segredo montado só para leitura, mas o
    rclone precisa gravar nele para renovar o token; por isso usa uma cópia.
    """
    if settings.rclone_config_src and os.path.isfile(settings.rclone_config_src):
        dst = os.path.join("/tmp", "rclone.conf")
        shutil.copyfile(settings.rclone_config_src, dst)
        settings = Settings(**{**settings.__dict__, "rclone_config": dst})
    os.makedirs(os.path.dirname(settings.rclone_config), exist_ok=True)
    os.makedirs(settings.out_dir, exist_ok=True)
    return settings
