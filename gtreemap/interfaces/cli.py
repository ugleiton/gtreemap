"""Linha de comando.

Uso:
  python3 -m gtreemap serve            # interface web em http://localhost:8080 (padrão)
  python3 -m gtreemap scan [REMOTO ...]  # escaneia sem interface (ex.: gdrive:)
  python3 -m gtreemap report LISTA.json SAIDA.html [--title T] [--kind K] [--scanned DATA]
                                       # gera o HTML de novo a partir de uma listagem
"""
from __future__ import annotations

import argparse
import os
import shutil

from gtreemap import config, container
from gtreemap.application.ports import ListingFailed
from gtreemap.domain import naming
from gtreemap.domain.models import DEFAULT_REMOTE
from gtreemap.infrastructure.auth_proxy import start_auth_proxy
from gtreemap.interfaces import http


def serve(app: container.Container) -> int:
    s = app.settings
    if shutil.which(s.rclone_bin) is None and not os.path.isfile(s.rclone_bin):
        print("ERRO: rclone não encontrado. Instale em https://rclone.org/install/ ou use o Docker.")
        return 1
    if s.auth_proxy_port:
        start_auth_proxy(s.auth_proxy_port)
    http.serve_forever(app)
    return 0


def scan(app: container.Container, remotes: list) -> int:
    s = app.settings
    if not os.path.isfile(s.rclone_config):
        print(f"ERRO: rclone.conf não encontrado em {s.rclone_config}.")
        print("Rode 'python3 -m gtreemap serve' (ou 'docker compose up') e conecte a conta pelo navegador.")
        return 1
    remotes = remotes or list(s.remotes) or [DEFAULT_REMOTE + ":"]
    for remote in remotes:
        if not app.accounts.exists(naming.remote_base(remote)):
            print(f"ERRO: o remoto {remote} não está no rclone.conf. Conecte a conta pela interface web.")
            return 1
        try:
            app.scan_remote.execute(remote)
        except ListingFailed as e:
            print(f"ERRO: {e}")
            return 1
    return 0


def report(app: container.Container, argv: list) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m gtreemap report")
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--title", default="Drive")
    ap.add_argument("--kind", default="")
    ap.add_argument("--scanned", default="")
    a = ap.parse_args(argv)
    tree = app.generate_report.execute(a.src, a.dst, a.title, a.kind, a.scanned)
    print(f"{tree.files} arquivos, {tree.total_bytes / 1024**3:.2f} GB -> {a.dst}")
    return 0


def main(argv: list) -> int:
    cmd, rest = (argv[0], argv[1:]) if argv else ("serve", [])
    if cmd not in ("serve", "scan", "report"):
        print(__doc__)
        return 2
    settings = config.Settings.from_env()
    if cmd != "report":
        settings = config.prepare(settings)
    app = container.build(settings)
    if cmd == "serve":
        return serve(app)
    if cmd == "scan":
        return scan(app, rest)
    return report(app, rest)
