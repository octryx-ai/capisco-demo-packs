"""Exports the authored content with Capisco's staging export and stores it in the pack.

Capisco exports a whole installation; this keeps only the objects of this pack (built-in roles, menus, languages
and translations would overwrite those of the installation it is imported into), checks that no secret is inside,
and writes ../industrial-intelligence.zip plus an identical unpacked copy under ../content/.
"""
from __future__ import annotations

import io
import json
import os
import shutil
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACK_CAPISCO = HERE.parent
sys.path.insert(0, str(PACK_CAPISCO))
sys.path.insert(0, str(HERE))

import content_model as model  # noqa: E402
from capisco_api import from_env  # noqa: E402

ZIP_PATH = PACK_CAPISCO / "industrial-intelligence.zip"
CONTENT_DIR = PACK_CAPISCO / "content"
PREFIX = "capisco/"
FIXED_TIME = (2026, 1, 1, 0, 0, 0)
SECRET_KEYS = ("password", "apiKey", "apiSecret", "secretValue", "token")


def keep(path: str, document: dict, ours: dict) -> bool:
    """True for the files that belong to the Industrial Intelligence content."""
    kind = path.split("/")[0]
    if kind == "applications":
        return document.get("name") == model.APPLICATION["name"]
    if kind == "datasets":
        return document.get("name") in {d["name"] for d in model.DATASETS}
    if kind == "datasources":
        return document.get("name") in model.DATA_SOURCES
    if kind == "environment":
        return document.get("name") in model.ENVIRONMENT
    if kind in ("menu", "pages") and path.count("/") == 1:
        return document.get("applicationName") == model.APPLICATION["name"]
    if path.startswith("pages/layout/"):
        return document.get("pageUuid") in ours["pages"]
    if path.startswith("workflows/graph/"):
        return Path(path).stem in ours["workflows"]
    if kind == "workflows":
        return document.get("name") == model.WORKFLOW_NAME
    return False


def secret_problems(files: dict, secrets: list) -> list:
    """Every reason a file could carry a secret: a known secret value, a filled secret key, secrets marked to travel."""
    problems = []
    for path, text in files.items():
        for value in secrets:
            if value and value in text:
                problems.append(f"{path}: contains a configured secret value")

        def walk(node):
            if isinstance(node, dict):
                for key, value in node.items():
                    if key in SECRET_KEYS and value not in (None, "", False):
                        problems.append(f"{path}: key '{key}' has a value")
                    if key in ("_secretsTravel", "_valueTravels") and value is True:
                        problems.append(f"{path}: '{key}' is true")
                    walk(value)
            elif isinstance(node, list):
                for item in node:
                    walk(item)
        walk(json.loads(text))
    return problems


def narrow(raw: bytes) -> dict:
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        everything = {n[len(PREFIX):]: archive.read(n).decode("utf-8") for n in archive.namelist()
                      if n.startswith(PREFIX) and not n.endswith("/")}
    documents = {path: json.loads(text) for path, text in everything.items() if path != "manifest.json"}
    ours = {"pages": {d["uuid"] for p, d in documents.items() if p.count("/") == 1 and p.startswith("pages/")
                      and d.get("applicationName") == model.APPLICATION["name"]},
            "workflows": {d["uuid"] for p, d in documents.items() if p.startswith("workflows/") and p.count("/") == 1
                          and d.get("name") == model.WORKFLOW_NAME}}
    kept = {path: everything[path] for path, doc in documents.items() if keep(path, doc, ours)}
    manifest = json.loads(everything["manifest.json"])
    counts = {}
    for path in kept:
        kind = path.rsplit("/", 1)[0] if path.startswith(("pages/layout", "workflows/graph")) else path.split("/")[0]
        if "/" not in kind:
            counts[kind] = counts.get(kind, 0) + 1
    manifest.update(counts=dict(sorted(counts.items())), kinds=sorted(counts))
    kept["manifest.json"] = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    return kept


def write(files: dict) -> None:
    """A reproducible ZIP (sorted entries, fixed times) and the same files unpacked under content/."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(files):
            info = zipfile.ZipInfo(PREFIX + path, FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, files[path].encode("utf-8"))
    ZIP_PATH.write_bytes(buffer.getvalue())
    if CONTENT_DIR.exists():
        shutil.rmtree(CONTENT_DIR)
    for path, text in files.items():
        target = CONTENT_DIR / PREFIX / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")


def main() -> None:
    api = from_env()
    preview = api.get("/api/staging/preview")
    if preview.get("failed") or preview.get("idLeaks"):
        raise SystemExit(f"export not clean: {preview}")
    raw, _ = api.download("/api/staging/export")
    files = narrow(raw)
    secrets = [os.environ.get(name) for name in ("IIOT_READER_PASSWORD", "IIOT_WRITER_PASSWORD",
                                                 "CAPISCO_ADMIN_PASSWORD")]
    problems = secret_problems(files, secrets)
    if problems:
        raise SystemExit("secret check failed:\n" + "\n".join(problems))
    write(files)
    print(f"{len(files)} files -> {ZIP_PATH.name} and content/; kinds: {json.loads(files['manifest.json'])['counts']}")


if __name__ == "__main__":
    main()
