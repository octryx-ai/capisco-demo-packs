"""Exports the authored content with Capisco's scoped staging export and stores it in the pack.

The export is scoped to the workspace: Capisco brings its two applications, their pages and menu, the workflows the
pages run by name, the datasets, both data sources and the variables they use, and the workspace's published
ontology (ontology/service-desk.json) with the datasets its object types read - nothing of the rest of the
installation. This script checks that nothing foreign or secret is inside and that no two files differ only in case
(they would overwrite each other on macOS and Windows), then writes ../service-desk.zip plus an identical unpacked
copy under ../content/. Needs Capisco 0.0.4 or newer.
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
sys.path.insert(0, str(PACK_CAPISCO.parent))

import content_model as model  # noqa: E402
from deskworld.org import SLA  # noqa: E402
from capisco_api import from_env  # noqa: E402

ZIP_PATH = PACK_CAPISCO / "service-desk.zip"
CONTENT_DIR = PACK_CAPISCO / "content"
PREFIX = "capisco/"
FIXED_TIME = (2026, 1, 1, 0, 0, 0)
SECRET_KEYS = ("password", "apiKey", "apiSecret", "secretValue", "token")
# Not part of the content: the run report of the export itself.
SKIPPED = ("export-report.json",)


def ontology_datasets(documents: dict) -> set:
    """Datasets the accepted ontology reads: object types, the time event and link tables (named after tables)."""
    names = set()
    for path, document in documents.items():
        if not path.startswith("ontology/"):
            continue
        content = document["model"]
        for item in content.get("objectTypes", []) + content.get("timeEvents", []):
            if item.get("status") == "ACCEPTED" and item.get("datasetKey"):
                names.add(item["datasetKey"])
        for relation in content.get("relations", []):
            if relation.get("status") == "ACCEPTED" and relation.get("linkDatasetKey"):
                names.add(relation["linkDatasetKey"])
    return names


def expected_names(documents: dict) -> dict:
    """Per folder, the names this content may contain (folders not listed here must not appear at all)."""
    return {"workspaces": {model.WORKSPACE["name"]}, "applications": {a["name"] for a in model.APPLICATIONS},
            "datasets": {d["name"] for d in model.DATASETS} | ontology_datasets(documents),
            "datasources": set(model.DATA_SOURCES), "environment": set(model.ENVIRONMENT),
            "workflows": set(model.WORKFLOWS), "calendars": {model.CALENDAR["name"]},
            "service-targets": set(model.policies(SLA)), "snippets": {s["name"] for s in model.SNIPPETS}}


def foreign(documents: dict) -> list:
    """Files the scope brought along that do not belong to this content."""
    names, problems = expected_names(documents), []
    applications = {a["name"] for a in model.APPLICATIONS}
    for path, document in documents.items():
        folder = path.split("/")[0]
        if path.startswith(("pages/layout/", "workflows/graph/")):
            continue
        if folder in ("menu", "pages"):
            owner = document.get("applicationName")
            if owner not in applications | {None} or (folder == "pages" and owner is None):
                problems.append(path)
        elif folder == "ontology":
            if document.get("workspace") != model.WORKSPACE["key"]:
                problems.append(path)
        elif folder == "event-triggers":
            # A subscription names its workflow; it must be one of the pack's event workflows and their event.
            if model.EVENT_WORKFLOWS.get(document.get("workflowName")) != document.get("triggerType"):
                problems.append(path)
        elif folder not in names or document.get("name") not in names[folder]:
            problems.append(path)
    return problems


def case_clashes(files: dict) -> list:
    seen, clashes = {}, []
    for path in files:
        other = seen.setdefault(path.lower(), path)
        if other != path:
            clashes.append(f"{other} and {path} differ only in case")
    return clashes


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
    """The files of the scoped export below capisco/; JSON pretty-printed with sorted keys for review."""
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        files = {n[len(PREFIX):]: archive.read(n).decode("utf-8") for n in archive.namelist()
                 if n.startswith(PREFIX) and not n.endswith("/")}
    for name in SKIPPED:
        files.pop(name, None)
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
    problems += case_clashes(files)
    if not any(path.startswith("ontology/") for path in files):
        problems.append("the published ontology is missing (run build_content.py without --skip-ontology first)")
    secrets = [os.environ.get(name) for name in ("DESK_READER_PASSWORD", "DESK_WRITER_PASSWORD",
                                                 "CAPISCO_ADMIN_PASSWORD", "DEMO_USER_PASSWORD")]
    problems += secret_problems(files, secrets)
    if problems:
        raise SystemExit("export check failed:\n" + "\n".join(problems))
    write(files)
    print(f"{len(files)} files -> {ZIP_PATH.name} and content/; kinds: {manifest['counts']}")


if __name__ == "__main__":
    main()
