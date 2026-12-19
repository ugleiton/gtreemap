#!/usr/bin/env python3
"""Converte a saída de `rclone lsjson -R` num treemap HTML autocontido.

Uso: build_report.py lista.json saida.html [--title T] [--kind drive|onedrive] [--scanned "data"]
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--title", default="Drive")
    ap.add_argument("--kind", default="")
    ap.add_argument("--scanned", default="")
    a = ap.parse_args()

    with open(a.src, encoding="utf-8") as f:
        items = json.load(f)

    # nó: [nome, índice do pai, tamanho, é pasta (0/1), data (AAAA-MM-DD), id, doc Google (0/1)]
    nodes = [[a.title, -1, 0, 1, "", "", 0]]
    index = {"": 0}

    def ensure_dir(path):
        if path in index:
            return index[path]
        parts = path.split("/")
        cur = ""
        parent = 0
        for p in parts:
            cur = p if not cur else cur + "/" + p
            if cur not in index:
                nodes.append([p, parent, 0, 1, "", "", 0])
                index[cur] = len(nodes) - 1
            parent = index[cur]
        return parent

    files = 0
    total = 0
    for it in items:
        path = it.get("Path") or it.get("Name") or ""
        if not path:
            continue
        if it.get("IsDir"):
            i = ensure_dir(path)
            nodes[i][4] = (it.get("ModTime") or "")[:10]
            nodes[i][5] = it.get("ID") or ""
            continue
        parent_path = path.rsplit("/", 1)[0] if "/" in path else ""
        pi = ensure_dir(parent_path)
        size = it.get("Size") or 0
        size = size if size > 0 else 0
        mime = it.get("MimeType") or ""
        gdoc = 1 if mime.startswith("application/vnd.google-apps.") else 0
        nodes.append([
            it.get("Name") or path.rsplit("/", 1)[-1],
            pi,
            size,
            0,
            (it.get("ModTime") or "")[:10],
            it.get("ID") or "",
            gdoc,
        ])
        files += 1
        total += size

    data = {"title": a.title, "kind": a.kind, "scanned": a.scanned, "nodes": nodes}
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")

    with open(os.path.join(HERE, "template.html"), encoding="utf-8") as f:
        tpl = f.read()
    html = tpl.replace("/*__DATA__*/null", blob, 1)

    tmp = a.dst + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(html)
    os.replace(tmp, a.dst)
    print(f"{files} arquivos, {total / 1024**3:.2f} GB -> {a.dst}", file=sys.stderr)


if __name__ == "__main__":
    main()
