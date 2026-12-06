"""Minimal client for Capisco's REST API (standard library only), used by install.py and the authoring scripts."""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid


class CapiscoError(RuntimeError):
    def __init__(self, method: str, path: str, status: int, body):
        detail = body if isinstance(body, str) else json.dumps(body)[:800]
        super().__init__(f"{method} {path} -> HTTP {status}: {detail}")
        self.status = status
        self.body = body


class Capisco:
    """One signed-in session; every call raises CapiscoError on a non-2xx answer unless `ok` lists the status."""

    def __init__(self, base_url: str, timeout: float = 120.0):
        self.base = base_url.rstrip("/")
        self.timeout = timeout
        self.token = None

    # ---- transport -------------------------------------------------------
    def _send(self, method, path, data=None, headers=None, ok=()):
        request = urllib.request.Request(self.base + path, data=data, method=method)
        for key, value in (headers or {}).items():
            request.add_header(key, value)
        if self.token:
            request.add_header("Authorization", "Bearer " + self.token)
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return response.status, response.read(), dict(response.headers)
        except urllib.error.HTTPError as error:
            raw = error.read()
            if error.code in ok:
                return error.code, raw, dict(error.headers)
            raise CapiscoError(method, path, error.code, _decode(raw)) from None

    def call(self, method: str, path: str, body=None, ok=()):
        data = None if body is None else json.dumps(body).encode("utf-8")
        status, raw, _ = self._send(method, path, data, {"Content-Type": "application/json"}, ok)
        decoded = _decode(raw)
        return (status, decoded) if ok else decoded

    def get(self, path, **kw):
        return self.call("GET", path, **kw)

    def post(self, path, body=None, **kw):
        return self.call("POST", path, {} if body is None else body, **kw)

    def put(self, path, body=None, **kw):
        return self.call("PUT", path, body, **kw)

    def delete(self, path, **kw):
        return self.call("DELETE", path, **kw)

    def post_raw_json(self, path: str, text: str):
        """Posts a JSON document given as text (page layouts are stored exactly as sent)."""
        _, raw, _ = self._send("POST", path, text.encode("utf-8"), {"Content-Type": "application/json"})
        return _decode(raw)

    def upload(self, path: str, file_name: str, payload: bytes, fields: dict | None = None):
        """multipart/form-data POST with one file part named 'file' and optional query parameters."""
        boundary = "----capisco-" + uuid.uuid4().hex
        parts = [f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{file_name}\"\r\n"
                 "Content-Type: application/zip\r\n\r\n".encode(), payload, f"\r\n--{boundary}--\r\n".encode()]
        query = ("?" + urllib.parse.urlencode(fields)) if fields else ""
        _, raw, _ = self._send("POST", path + query, b"".join(parts),
                               {"Content-Type": f"multipart/form-data; boundary={boundary}"})
        return _decode(raw)

    def download(self, path: str) -> tuple[bytes, dict]:
        _, raw, headers = self._send("GET", path)
        return raw, headers

    # ---- session ---------------------------------------------------------
    def login(self, username: str, password: str, initial_password: str | None = None) -> None:
        """Signs in; with an initial password the first sign-in also sets `password` (Capisco requires it)."""
        for _ in range(60):  # a Capisco that is still starting answers 503 until its start-up work is done
            status, answer = self.call("POST", "/api/auth/login", {"username": username, "password": password},
                                       ok=(401, 503))
            if status != 503:
                break
            time.sleep(2)
        if status == 503:
            raise CapiscoError("POST", "/api/auth/login", 503, "Capisco did not finish starting")
        if status == 401 and initial_password:
            answer = self.call("POST", "/api/auth/login", {"username": username, "password": initial_password})
            self.token = answer["token"]
            answer = self.post("/api/auth/change-password",
                               {"currentPassword": initial_password, "newPassword": password})
        elif status == 401:
            raise CapiscoError("POST", "/api/auth/login", 401, "sign-in failed for " + username)
        self.token = answer["token"]
        if answer.get("mustChangePassword"):
            raise CapiscoError("POST", "/api/auth/login", 403,
                               "the password must be changed first; pass the initial password as well")

    # ---- lookups by name -------------------------------------------------
    def find(self, path: str, **match):
        for item in self.get(path) or []:
            if all(item.get(key) == value for key, value in match.items()):
                return item
        return None


def _decode(raw: bytes):
    if not raw:
        return None
    text = raw.decode("utf-8", errors="replace")
    try:
        return json.loads(text)
    except ValueError:
        return text


def from_env() -> Capisco:
    """A signed-in client from CAPISCO_URL, CAPISCO_ADMIN_USER, CAPISCO_ADMIN_PASSWORD (+ _INITIAL_PASSWORD)."""
    client = Capisco(os.environ.get("CAPISCO_URL", "http://127.0.0.1:8081"))
    password = os.environ.get("CAPISCO_ADMIN_PASSWORD")
    if not password:
        raise SystemExit("CAPISCO_ADMIN_PASSWORD is not set")
    client.login(os.environ.get("CAPISCO_ADMIN_USER", "admin"), password,
                 os.environ.get("CAPISCO_ADMIN_INITIAL_PASSWORD") or None)
    return client
