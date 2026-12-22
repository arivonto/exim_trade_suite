#!/usr/bin/env python3
"""Offline static checks on a built EXIM zip. Not Odoo runtime QA or vendor approval."""
from ast import literal_eval, parse, walk, Import, ImportFrom, Call, Name
from pathlib import PurePosixPath
from posixpath import normpath
import re
import sys
from xml.etree import ElementTree
from zipfile import ZipFile

DISALLOWED_IMPORTS = {"subprocess", "socket", "ftplib", "urllib.request", "requests", "httpx", "paramiko"}
SECRETS = re.compile(rb"-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{20,}|sk-proj-[A-Za-z0-9_-]{20,}")
ENTRY = "exim_trade_suite_full"

def verify(path):
    with ZipFile(path) as archive:
        names = archive.namelist()
        files = set(names)
        assert len(names) == len(files), "duplicate ZIP entries"
        assert archive.testzip() is None, "CRC verification"
        manifests = {}
        for name in names:
            p = PurePosixPath(name)
            data = archive.read(name)
            assert not p.is_absolute() and ".." not in p.parts, name
            assert not any(bit.startswith(".") or bit in ("__pycache__", "exim_public_demo_guard") for bit in p.parts), name
            assert p.suffix not in (".dump", ".so", ".sh", ".db", ".pyc", ".php"), name
            if p.name == "__manifest__.py":
                assert len(p.parts) == 2, name
                manifests[p.parts[0]] = literal_eval(data.decode())
            if p.suffix == ".xml":
                ElementTree.fromstring(data)
            if p.suffix in (".py",".js",".xml",".csv",".html",".rst",".md"):
                assert not SECRETS.search(data), name
            if p.suffix == ".py":
                for node in walk(parse(data)):
                    modules = ([a.name for a in node.names] if isinstance(node, Import)
                               else [node.module or ""] if isinstance(node, ImportFrom) else [])
                    assert not DISALLOWED_IMPORTS.intersection(modules), (name,modules)
                    if isinstance(node, Call) and isinstance(node.func, Name):
                        assert node.func.id not in ("eval","exec","__import__"), name
            if name.endswith("/static/description/index.html"):
                assert not re.search(rb"<\s*(?:script|iframe|form)\b|\bon[a-z]+=|\bhref\s*=\s*[\"']https?://",data,re.I), name
                for img in re.findall(rb"<img\b[^>]*?\bsrc\s*=\s*[\"']([^\"']+)",data,re.I):
                    assert normpath(str(p.parent / img.decode())) in files, (name,img)
        assert ENTRY in manifests, "full-suite installer missing"
        assert set(manifests) == {PurePosixPath(n).parts[0] for n in names}, "stray top-level files"
        for name,m in manifests.items():
            assert 0 < len(m["name"]) <= 25 and re.fullmatch(r"20\.0\.\d+\.\d+\.\d+",m["version"]), name
            assert m["license"] == "LGPL-3" and not m.get("price") and m["installable"], name
            assert m.get("category") == "Hidden" if name != ENTRY else m["application"], name
            assert all(d in manifests for d in m["depends"] if d.startswith("exim_")), name
            assert not m.get("external_dependencies"), name
            for bundle, assets in m.get("assets", {}).items():
                for asset in assets:
                    if isinstance(asset, str) and asset.startswith(name + "/"):
                        if "*" in asset:
                            from fnmatch import fnmatchcase
                            assert any(fnmatchcase(f, asset) for f in files), (name,bundle,asset)
                        else:
                            assert asset in files, (name,bundle,asset)
            for target in m.get("data", [])+m.get("demo", [])+m.get("images", []):
                assert f"{name}/{target}" in files, (name,target)
        seen=set()
        visiting=set()
        def visit(name):
            assert name not in visiting, ("cycle",name)
            if name in seen:
                return
            visiting.add(name)
            for dep in manifests[name]["depends"]:
                if dep in manifests:
                    visit(dep)
            visiting.remove(name)
            seen.add(name)
        visit(ENTRY)
        assert seen == set(manifests), ("add-ons not installed by the pack",sorted(set(manifests)-seen))
        print(f"Static pass: {len(manifests)} add-ons; full dependency closure; {len(names)} safe-path files.")
        print("No store submission or endorsement. Runtime tests are separate.")

if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: validate_store_candidate.py CANDIDATE.zip")
    verify(sys.argv[1])
