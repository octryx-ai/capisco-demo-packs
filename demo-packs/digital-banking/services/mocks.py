"""Starts, stops and reports the pack's two mock services in the background (make mocks / mocks-stop).

    python services/mocks.py start|stop|status|env

Settings from the environment: MOCK_HOST (default 127.0.0.1), LEDGER_API_PORT (55441), RISK_API_PORT (55442),
MOCK_ARGS (extra arguments for both, e.g. "--latency-scale 2"), MOCK_RUN_DIR (default data/mocks).
API keys: LEDGER_API_KEY and RISK_API_KEY. When unset, random keys are created once in
<MOCK_RUN_DIR>/keys.env (mode 600, git-ignored); the installer reads the same file. `env` prints the base URLs
and the path of that file, never a key.
"""
from __future__ import annotations

import os
import secrets
import shlex
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

PACK = Path(__file__).resolve().parent.parent
SERVICES = {"ledger": ("ledger_api.py", "LEDGER_API_PORT", 55441, "LEDGER_API_KEY"),
            "risk": ("risk_api.py", "RISK_API_PORT", 55442, "RISK_API_KEY")}


def run_dir() -> Path:
    path = Path(os.environ.get("MOCK_RUN_DIR", PACK / "data" / "mocks"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def keys() -> dict:
    """Keys from the environment, else from keys.env, else new random ones written there."""
    file = run_dir() / "keys.env"
    stored = {}
    if file.exists():
        for line in file.read_text().splitlines():
            if "=" in line:
                name, value = line.split("=", 1)
                stored[name.strip()] = value.strip()
    out, changed = {}, False
    for _, _, _, env in SERVICES.values():
        out[env] = os.environ.get(env) or stored.get(env)
        if not out[env]:
            out[env] = secrets.token_urlsafe(24)
            changed = True
    if changed:
        file.write_text("".join(f"{k}={v}\n" for k, v in out.items()))
        file.chmod(0o600)
    return out


def base_url(name: str) -> str:
    _, port_env, default, _ = SERVICES[name]
    return f"http://{os.environ.get('MOCK_HOST', '127.0.0.1')}:{os.environ.get(port_env, default)}"


def pid_alive(pid: int, script: str) -> bool:
    """True only for a running process of this mock (a reused pid of another program is never touched)."""
    try:
        command = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True).stdout
    except OSError:
        return False
    return script in command


def read_pid(name: str):
    file = run_dir() / f"{name}.pid"
    return int(file.read_text().strip()) if file.exists() else None


def start() -> int:
    api_keys = keys()
    for name, (script, port_env, default, key_env) in SERVICES.items():
        pid = read_pid(name)
        if pid and pid_alive(pid, script):
            print(f"{name}: already running (pid {pid}) at {base_url(name)}")
            continue
        env = dict(os.environ, **{key_env: api_keys[key_env]})
        command = [sys.executable, str(PACK / "services" / script), "--host", os.environ.get("MOCK_HOST", "127.0.0.1"),
                   "--port", str(os.environ.get(port_env, default))] + shlex.split(os.environ.get("MOCK_ARGS", ""))
        log = (run_dir() / f"{name}.log").open("a")
        process = subprocess.Popen(command, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        (run_dir() / f"{name}.pid").write_text(str(process.pid))
        for _ in range(60):
            try:
                with urllib.request.urlopen(base_url(name) + "/openapi.yaml", timeout=1):
                    break
            except OSError:
                if process.poll() is not None:
                    print(f"{name}: exited, see {run_dir() / (name + '.log')}")
                    return 1
                time.sleep(0.25)
        print(f"{name}: started (pid {process.pid}) at {base_url(name)}")
    return 0


def stop() -> int:
    for name, (script, *_rest) in SERVICES.items():
        pid = read_pid(name)
        if pid and pid_alive(pid, script):
            os.kill(pid, signal.SIGTERM)
            print(f"{name}: stopped (pid {pid})")
        (run_dir() / f"{name}.pid").unlink(missing_ok=True)
    return 0


def status() -> int:
    for name, (script, *_rest) in SERVICES.items():
        pid = read_pid(name)
        state = f"running (pid {pid})" if pid and pid_alive(pid, script) else "stopped"
        print(f"{name}: {state} at {base_url(name)}")
    return 0


def env() -> int:
    print(f"LEDGER_API_URL={base_url('ledger')}\nRISK_API_URL={base_url('risk')}\nkeys file: {run_dir() / 'keys.env'}")
    return 0


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "status"
    sys.exit({"start": start, "stop": stop, "status": status, "env": env}.get(command, status)())
