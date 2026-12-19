"""Listagens e relatórios na pasta de saída."""
from __future__ import annotations

import datetime
import json
import os
from typing import Optional

from gtreemap.domain import naming
from gtreemap.domain.models import Report


class ReportFiles:
    def __init__(self, out_dir: str):
        self._dir = out_dir

    def path(self, name: str) -> str:
        return os.path.join(self._dir, name)

    def read_listing(self, path: str) -> list:
        return self.read_json(path)

    def read_json(self, path: str):
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    def write_json(self, path: str, data) -> None:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, path)

    def exists(self, path: str) -> bool:
        return os.path.isfile(path)

    def mtime(self, path: str) -> float:
        return os.path.getmtime(path)

    def names(self, prefix: str) -> list[str]:
        return sorted(n for n in os.listdir(self._dir)
                      if n.startswith(prefix) and not n.endswith(".tmp"))

    def replace(self, tmp_path: str, path: str) -> None:
        os.replace(tmp_path, path)

    def discard(self, path: str) -> None:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass

    def list_reports(self) -> list[Report]:
        out = []
        for name in sorted(os.listdir(self._dir)):
            if name.startswith("treemap-") and naming.is_report_file(name):
                st = os.stat(self.path(name))
                mtime = datetime.datetime.fromtimestamp(st.st_mtime)
                out.append(Report(name, st.st_size, f"{mtime:%Y-%m-%d %H:%M}"))
        return out

    def find(self, name: str) -> Optional[str]:
        if not naming.is_report_file(name):
            return None
        fp = self.path(name)
        return fp if os.path.isfile(fp) else None
