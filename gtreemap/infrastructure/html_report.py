"""Grava o treemap como um HTML autocontido."""
from __future__ import annotations

import json
import os

DATA_PLACEHOLDER = "/*__DATA__*/null"


class HtmlReportRenderer:
    def __init__(self, template_path: str):
        self._template_path = template_path

    def render(self, data: dict, dst_path: str) -> None:
        # Escapa "<" para o JSON não fechar a tag <script> do template.
        blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
        with open(self._template_path, encoding="utf-8") as f:
            html = f.read().replace(DATA_PLACEHOLDER, blob, 1)
        tmp = dst_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(html)
        os.replace(tmp, dst_path)
