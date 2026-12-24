#!/usr/bin/python3
"""The `codetranslator` command of the Debian package.

codetranslator          start the local server if needed and open the interface
codetranslator stop     stop the server
codetranslator status   say whether it runs, and where
codetranslator serve    run the server in this terminal (Ctrl+C stops it)

Settings, one NAME=value per line: ~/.config/codetranslator/env (for example PORT=3300).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

APP = Path(os.environ.get("CODETRANSLATOR_APP_DIR", "/usr/lib/codetranslator"))
UNIT = "codetranslator.service"
DEFAULT_PORT = "3210"  # not 3000: `npm run dev` uses it


def folder(variable: str, fallback: str) -> Path:
    base = os.environ.get(variable, "")
    return (Path(base) if base.startswith("/") else Path.home() / fallback) / "codetranslator"


def settings() -> dict[str, str]:
    """The settings file, overridden by the variables of the current terminal."""
    found = {"PORT": DEFAULT_PORT}
    try:
        lines = (folder("XDG_CONFIG_HOME", ".config") / "env").read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        lines = []
    for line in lines:
        name, separator, value = line.strip().partition("=")
        if separator and not name.startswith("#"):
            found[name.strip()] = value.strip().strip("\"'")
    found.update({k: v for k, v in os.environ.items() if k == "PORT" or k.startswith("CODETRANSLATOR_")})
    return found


def search_path() -> str:
    """The system folders first, then those where rustup and user installs put their tools (rustc, kotlinc)."""
    user = [str(Path.home() / f) for f in (".cargo/bin", ".local/bin") if (Path.home() / f).is_dir()]
    return ":".join(["/usr/local/bin", "/usr/bin", "/bin", *user])


def serve() -> None:
    """Replace this process with the server. Data stays in the user's own folders."""
    data = folder("XDG_DATA_HOME", ".local/share")
    os.umask(0o077)  # projects and history are private
    data.mkdir(parents=True, exist_ok=True)
    environment = {k: v for k, v in os.environ.items() if k not in ("PYTHONHOME", "PYTHONPATH", "NODE_OPTIONS")}
    environment.update(
        {
            "CODETRANSLATOR_DB_PATH": str(data / "codetranslator.sqlite"),
            "CODETRANSLATOR_WORKSPACE": str(data / "workspaces"),
            **settings(),
            "NODE_ENV": "production",
            "PATH": search_path(),
            # The application folder is read-only: without this, Python would compile the engine at every call.
            "PYTHONPYCACHEPREFIX": str(folder("XDG_CACHE_HOME", ".cache") / "pycache"),
        }
    )
    os.execve("/usr/bin/node", ["node", "--disable-warning=ExperimentalWarning", str(APP / "server.mjs")], environment)


def answers(url: str) -> bool:
    """True when CodeTranslator, and not another program, answers at this address."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"{url}/api/v1/health", timeout=10) as reply:
            return bool(json.load(reply).get("service") == "codetranslator-express-gateway")
    except (OSError, ValueError, AttributeError):
        return False


def systemctl(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["systemctl", "--user", *arguments], capture_output=True, text=True, check=False)


def fail(message: str) -> int:
    print(message, file=sys.stderr)
    if not sys.stderr.isatty() and shutil.which("notify-send"):  # started from the menu
        subprocess.run(["notify-send", "--app-name=CodeTranslator", "CodeTranslator", message], check=False)
    return 1


def start(url: str) -> int:
    if not answers(url):
        started = systemctl("start", UNIT)
        if started.returncode:
            return fail(f"Démarrage impossible : {started.stderr.strip()}\nEssayez : codetranslator serve")
        deadline = time.monotonic() + 20
        while not answers(url):
            if systemctl("is-active", UNIT).stdout.strip() != "active" or time.monotonic() > deadline:
                return fail(f"Le serveur ne répond pas sur {url}. Détails : journalctl --user -u {UNIT} -n 20")
            time.sleep(0.2)
    print(f"CodeTranslator : {url}  (arrêt : codetranslator stop)")
    open_browser(url)
    return 0


def open_browser(url: str) -> None:
    """Without waiting: a browser started here would keep the terminal. Its messages are not ours to show."""
    try:
        subprocess.Popen(
            ["xdg-open", url], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError:
        print(f"Ouvrez {url} dans votre navigateur.")


def main(arguments: list[str]) -> int:
    action = arguments[0] if arguments else "open"
    url = f"http://localhost:{settings()['PORT']}"
    if len(arguments) > 1 or action not in ("open", "stop", "status", "serve"):
        print((__doc__ or "").strip())
        return 0 if action in ("-h", "--help", "help") else 2
    if action == "serve":
        serve()
    if action == "stop":
        stopped = systemctl("stop", UNIT)
        return fail(stopped.stderr.strip()) if stopped.returncode else 0
    if action == "status":
        running = answers(url)
        print(f"En marche : {url}" if running else "Arrêté.")
        return 0 if running else 3
    return start(url)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
