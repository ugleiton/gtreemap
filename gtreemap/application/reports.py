"""Geração do relatório (treemap HTML) a partir de uma listagem."""
from __future__ import annotations

from gtreemap.application.ports import ReportRenderer, ReportStore
from gtreemap.domain.tree import Tree, build_tree


class GenerateReport:
    def __init__(self, store: ReportStore, renderer: ReportRenderer):
        self._store = store
        self._renderer = renderer

    def execute(self, listing_path: str, html_path: str, title: str,
                kind: str = "", scanned: str = "") -> Tree:
        tree = build_tree(self._store.read_listing(listing_path), title)
        data = {"title": title, "kind": kind, "scanned": scanned, "nodes": tree.nodes}
        self._renderer.render(data, html_path)
        return tree
