"""Exports the authored content with Capisco's scoped staging export and stores it in the pack.

The export is scoped to the workspace: Capisco brings its application, pages, menu, the two workflows the page
buttons run by name, the datasets, the data source and variable registrations they use, and nothing of the rest of
the installation. Service connections and connectors are not part of a scoped export (Capisco 0.0.3); the installer
registers them from the services' OpenAPI documents. This script checks that nothing foreign or secret is inside and
writes ../digital-banking.zip plus an identical unpacked copy under ../content/. Needs Capisco 0.0.3 or newer.
"""
from __future__ import annotations

import io
import json
import os
import shutil
import sys
import zipfile
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
PACK_CAPISCO = HERE.parent
sys.path.insert(0, str(PACK_CAPISCO))
sys.path.insert(0, str(HERE))

import connectors  # noqa: E402
import content_model as model  # noqa: E402
from capisco_api import from_env  # noqa: E402

ZIP_PATH = PACK_CAPISCO / "digital-banking.zip"
CONTENT_DIR = PACK_CAPISCO / "content"
PREFIX = "capisco/"
FIXED_TIME = (2026, 1, 1, 0, 0, 0)
SECRET_KEYS = ("password", "apiKey", "apiSecret", "secretValue", "token")


def expected_names() -> dict:
    """Per folder, the names this content may contain (folders not listed here must not appear at all)."""
    return {"workspaces": {model.WORKSPACE["name"]}, "applications": {model.APPLICATION["name"]},
            "datasets": {d["name"] for d in model.DATASETS}, "datasources": set(model.DATA_SOURCES),
            "environment": set(model.ENVIRONMENT), "workflows": set(model.WORKFLOWS)}


def foreign(documents: dict) -> list:
    """Files the scope brought along that do not belong to this content."""
    names, problems = expected_names(), []
    for path, document in documents.items():
        folder = path.split("/")[0]
        if path.startswith(("pages/layout/", "workflows/graph/")):
            continue
        if folder in ("menu", "pages"):
            owner = document.get("applicationName")
            if owner not in (None, model.APPLICATION["name"]) or (folder == "pages" and owner is None):
                problems.append(path)
        elif folder not in names or document.get("name") not in names[folder]:
            problems.append(path)
    return problems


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


def unpack(raw: bytes) -> dict:
    """The files of the scoped export below capisco/; the manifest pretty-printed for review."""
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        files = {n[len(PREFIX):]: archive.read(n).decode("utf-8") for n in archive.namelist()
                 if n.startswith(PREFIX) and not n.endswith("/")}
    files["manifest.json"] = json.dumps(json.loads(files["manifest.json"]), indent=2, sort_keys=True) + "\n"
    return files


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
    raw, _ = api.download("/api/staging/export?workspace=" + quote(model.WORKSPACE["key"]))
    files = unpack(raw)
    manifest = json.loads(files["manifest.json"])
    if manifest.get("failed"):
        raise SystemExit(f"export not complete, failed kinds: {manifest['failed']}")
    documents = {path: json.loads(text) for path, text in files.items() if path != "manifest.json"}
    problems = [f"{path}: not part of this content" for path in foreign(documents)]
    secrets = [os.environ.get(name) for name in ("BANK_READER_PASSWORD", "CAPISCO_ADMIN_PASSWORD", "LEDGER_API_KEY",
                                                 "RISK_API_KEY")]
    secrets += [connectors.api_key(name) for name in model.SERVICE_CONNECTIONS]
    problems += secret_problems(files, secrets)
    if problems:
        raise SystemExit("export check failed:\n" + "\n".join(problems))
    write(files)
    print(f"{len(files)} files -> {ZIP_PATH.name} and content/; kinds: {manifest['counts']}")


if __name__ == "__main__":
    main()
