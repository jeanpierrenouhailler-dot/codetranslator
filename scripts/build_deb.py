"""Build the Debian package: `npm run build:deb`. Nothing is downloaded, and no root access is needed.

The package holds the front end, the server bundled in one file, the Python engine and the native
TypeScript compiler of `node_modules`. Node.js, Python and Bubblewrap stay dependencies of the system.
Before it is kept, the package is unpacked, started and asked for a real translation.
"""

from __future__ import annotations

import gzip
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
MODULES = ROOT / "node_modules"
COMPILER = "@typescript/typescript-linux-x64"
# Tracked files only: neither local data nor caches can enter the package.
APPLICATION = ("ai", "engine", "languages", "sandbox", "shared", "examples")
FRONT_END = ("react", "react-dom", "lucide-react", "@monaco-editor/react")
CONTROL = """Package: codetranslator
Version: {version}
Architecture: amd64
Maintainer: CodeTranslator Contributors <noreply@codetranslator.invalid>
Installed-Size: {size}
Depends: nodejs (>= 22.18), python3 (>= 3.11), bubblewrap, systemd, util-linux, xdg-utils
Recommends: git, libnotify-bin
Suggests: openjdk-21-jdk-headless, g++, gcc, ruby, perl, php-cli, r-base-core, octave, dotnet-sdk-10.0
Section: devel
Priority: optional
Description: traduction de code entre langages, en local
 CodeTranslator traduit un sous-ensemble vérifié de dix-huit sens : Python
 vers et depuis TypeScript, Python vers JavaScript, Java, C++ et Rust,
 JavaScript vers TypeScript, C et C++ vers Rust, Ruby, Perl, PHP, R, MATLAB,
 Java et C# vers Python, Java vers Kotlin, C# vers Java.
 Il migre des projets et compare le comportement des deux versions dans une
 sandbox. L'interface s'ouvre dans le navigateur ; le serveur n'écoute que
 sur cette machine.
 .
 Chaque sens demande les outils de ses deux langages : JDK 21 (Java, Kotlin),
 g++ et gcc (C, C++), rustc (Rust, par rustup), ruby, perl, php, Rscript,
 octave-cli (GNU Octave 9, pour MATLAB), kotlinc et le SDK .NET 10 (C#, dans
 /usr/share/dotnet, dépôt de Microsoft). Sans eux, la traduction reste
 possible mais n'est pas vérifiée, et le résultat le dit.
 .
 Version expérimentale : relisez le code produit.
"""


def run(*command: str) -> str:
    return subprocess.run(command, cwd=ROOT, check=True, stdout=subprocess.PIPE, text=True).stdout


def copy(source: Path, target: Path, mode: int = 0o644) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    target.chmod(mode)


def bundle_server(target: Path, work: Path) -> set[str]:
    """One file, without the development branch. Returns the npm packages it contains."""
    report = work / "server.json"
    run(
        str(MODULES / ".bin" / "esbuild"), "server.ts", "--bundle", "--platform=node", "--format=esm", "--target=node22",
        '--define:process.env.NODE_ENV="production"', "--minify-syntax", "--log-level=warning", "--legal-comments=none",
        "--banner:js=import { createRequire } from 'node:module'; const require = createRequire(import.meta.url);",
        f"--metafile={report}", f"--outfile={target}",
    )
    inputs = json.loads(report.read_text(encoding="utf-8"))["inputs"]
    return {m[1] for name in inputs if (m := re.match(r".*node_modules/((?:@[^/]+/)?[^/]+)/", name))}


def with_dependencies(names: set[str]) -> set[str]:
    found: set[str] = set()
    pending = list(names)
    while pending:
        name = pending.pop()
        if name not in found:
            found.add(name)
            pending += json.loads((MODULES / name / "package.json").read_text(encoding="utf-8")).get("dependencies", {})
    return found


def licenses(names: set[str]) -> str:
    """The license of every package shipped. One without any license text stops the build."""
    parts = [f"CodeTranslator\n\n{(ROOT / 'LICENSE').read_text(encoding='utf-8')}"]
    for name in sorted(names):
        about = json.loads((MODULES / name / "package.json").read_text(encoding="utf-8"))
        texts = sorted(p for p in (MODULES / name).iterdir() if p.is_file() and re.match(r"(licen[sc]e|notice|copying)", p.name, re.I))
        if not texts and not about.get("license"):
            raise SystemExit(f"Licence introuvable pour {name}.")
        body = "\n".join(p.read_text(encoding="utf-8") for p in texts) or "(texte non fourni par le paquet)"
        parts.append(f"{name} {about['version']} — {about.get('license', 'voir le texte')}\n\n{body}")
    return f"\n{'=' * 78}\n".join(parts)


def assemble(tree: Path, work: Path, version: str) -> None:
    app = tree / "usr/lib/codetranslator"
    run(str(MODULES / ".bin" / "vite"), "build", "--outDir", str(app / "dist"), "--emptyOutDir", "--logLevel", "warn")
    shipped = with_dependencies(set(FRONT_END)) | bundle_server(app / "server.mjs", work) | {COMPILER, "typescript"}
    for name in run("git", "ls-files", "-z", "--", *APPLICATION).split("\0"):
        if name:
            copy(ROOT / name, app / name)
    compiler = MODULES / COMPILER
    for item in (compiler / "lib").rglob("*"):
        if item.is_file():
            copy(item, app / "node_modules" / COMPILER / item.relative_to(compiler), 0o755 if item.name == "tsc" else 0o644)
    copy(ROOT / "deb/launcher.py", tree / "usr/bin/codetranslator", 0o755)
    copy(ROOT / "deb/codetranslator.service", tree / "usr/lib/systemd/user/codetranslator.service")
    copy(ROOT / "deb/codetranslator.desktop", tree / "usr/share/applications/codetranslator.desktop")
    copy(ROOT / "deb/codetranslator.svg", tree / "usr/share/icons/hicolor/scalable/apps/codetranslator.svg")
    # The installed version and its release date, for the update check (server/updates.ts): taken from the
    # dated heading of CHANGELOG.md, never invented.
    released = re.search(rf"^## {re.escape(version)} — (\d{{4}}-\d{{2}}-\d{{2}})\b", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), re.M)
    if not released:
        raise SystemExit(f"CHANGELOG.md n'a pas de titre daté « ## {version} — AAAA-MM-JJ » : date de sortie inconnue.")
    (app / "release.json").write_text(json.dumps({"name": "codetranslator", "version": version, "released_on": released[1]}) + "\n", encoding="utf-8")
    documentation = tree / "usr/share/doc/codetranslator"
    for name in ("README.md", "SECURITY.md"):
        copy(ROOT / name, documentation / name)
    (documentation / "copyright").write_text(licenses(shipped), encoding="utf-8")
    (documentation / "changelog.gz").write_bytes(gzip.compress((ROOT / "CHANGELOG.md").read_bytes(), mtime=0))
    size = sum(p.stat().st_size for p in tree.rglob("*") if p.is_file()) // 1024
    (tree / "DEBIAN").mkdir()
    (tree / "DEBIAN/control").write_text(CONTROL.format(version=version, size=size), encoding="utf-8")
    for item in tree.rglob("*"):
        if item.is_dir():
            item.chmod(0o755)
        elif not item.stat().st_mode & 0o100:
            item.chmod(0o644)


# One small file per translation direction, run on both sides in the sandbox of the unpacked package: each
# compiler and interpreter must be found, and mounted, from the package and not from the development tree.
SNIPPETS: dict[tuple[str, str], str] = {
    ("python", "typescript"): "def twice(n: int) -> int:\n    return n * 2\n",
    ("python", "javascript"): "def twice(n: int) -> int:\n    return n * 2\n",
    ("python", "java"): "def twice(n: int) -> int:\n    return n * 2\n",
    ("python", "cpp"): "def twice(n: int) -> int:\n    return n * 2\n",
    ("typescript", "python"): "export function twice(n: number): number {\n  return n * 2;\n}\n",
    ("javascript", "typescript"): "/**\n * @param {number} n\n * @returns {number}\n */\nexport function twice(n) {\n  return n * 2;\n}\n",
    ("c", "rust"): "int twice(int n) {\n    return n * 2;\n}\n",
    ("cpp", "rust"): "int twice(int n) {\n    return n * 2;\n}\n",
    ("python", "rust"): "def twice(n: int) -> int:\n    return n * 2\n",
    ("ruby", "python"): "def twice(n)\n  n * 2\nend\n",
    ("perl", "python"): "use strict;\nuse warnings;\n\nsub twice {\n    my ($n) = @_;\n    return $n * 2;\n}\n\n1;\n",
    ("java", "kotlin"): "public class Main {\n    static int twice(int n) {\n        return n * 2;\n    }\n}\n",
    ("java", "python"): "public class Main {\n    static int twice(int n) {\n        return n * 2;\n    }\n}\n",
    ("php", "python"): "<?php\nfunction twice(int $n): int {\n    return $n * 2;\n}\n",
    ("r", "python"): "twice <- function(n) {\n  n * 2\n}\n",
    ("matlab", "python"): "n = 21;\ntwice = n * 2\n",
    ("csharp", "java"): "public static class Program\n{\n    public static int Twice(int n) => n * 2;\n}\n",
    ("csharp", "python"): "public static class Program\n{\n    public static int Twice(int n) => n * 2;\n}\n",
}


def ask(url: str, body: dict[str, Any] | None = None, timeout: int = 60) -> Any:
    request = urllib.request.Request(url, json.dumps(body).encode() if body else None, {"Content-Type": "application/json"})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=timeout) as reply:
            text = reply.read().decode()
    except urllib.error.HTTPError as error:
        raise SystemExit(f"{url} : HTTP {error.code} {error.read().decode(errors='replace')[:500]}") from None
    return json.loads(text) if "json" in reply.headers["Content-Type"] else text


def check(package: Path, work: Path) -> None:
    """Unpack the package and use it with an empty home. Raises when something is missing."""
    tree, home = work / "unpacked", work / "home"
    home.mkdir()
    run("dpkg-deb", "-x", str(package), str(tree))
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    environment = {k: v for k, v in os.environ.items() if not k.startswith(("XDG_CONFIG", "XDG_DATA", "XDG_CACHE", "CODETRANSLATOR_"))}
    environment |= {"HOME": str(home), "PORT": str(port), "CODETRANSLATOR_APP_DIR": str(tree / "usr/lib/codetranslator")}
    # The tools of this user's home folder (rustup's rustc, kotlinc), seen as the installed service would see them.
    for folder in (".cargo/bin", ".local/bin"):
        if (Path.home() / folder).is_dir():
            (home / folder).parent.mkdir(parents=True, exist_ok=True)
            (home / folder).symlink_to(Path.home() / folder)
    for variable, folder in (("RUSTUP_HOME", ".rustup"), ("CARGO_HOME", ".cargo")):
        if variable not in environment and (Path.home() / folder).is_dir():
            environment[variable] = str(Path.home() / folder)
    url = f"http://127.0.0.1:{port}"
    server = subprocess.Popen([str(tree / "usr/bin/codetranslator"), "serve"], cwd="/", env=environment)
    try:
        for _ in range(100):
            try:
                health = ask(f"{url}/api/v1/health")
                break
            except OSError:
                if server.poll() is not None:
                    raise SystemExit("Le serveur du paquet s'arrête au démarrage.") from None
                time.sleep(0.1)
        else:
            raise SystemExit("Le serveur du paquet ne répond pas.")
        page = ask(url)
        script = re.search(r'src="(/assets/[^"]+\.js)"', page)
        assert script and len(ask(url + script[1])) > 100_000, "interface incomplète"
        code = "def double(n: int) -> int:\n    return n * 2\n"
        reply = ask(f"{url}/api/v1/translation/preview", {
            "source_language": "python", "target_language": "typescript", "file_path": "a.py", "content": code,
        })
        assert "export function double" in json.dumps(reply), reply
        mapping = ask(f"{url}/api/v1/translation/mapping", {
            "source_language": "python", "target_language": "typescript", "file_path": "a.py", "content": code,
        })
        assert mapping.get("contract") == "translation-mapping" and mapping.get("status") == "available", mapping
        about = ask(f"{url}/api/v1/updates")
        assert about["installed"]["source"] == "package" and about["installed"]["released_on"], about
        assert about["automatic"] is False and about["last_check"] is None, "vérification automatique active par défaut"
        matrix = json.dumps(ask(f"{url}/api/v1/languages/compatibility"), ensure_ascii=False)
        assert "SUPPORTED" in matrix and "périmés" not in matrix, "matrice de conformité absente ou périmée"
        assert (home / ".local/share/codetranslator/codetranslator.sqlite").is_file(), "données hors du dossier de l'utilisateur"
        print(f"Paquet vérifié : moteur {health['engine_version']}, sandbox {'disponible' if health['sandbox_isolation_available'] else 'absente'}.")
        print(f"Traduction : {reply.get('message', '')}")
        if health["sandbox_isolation_available"]:
            directions(url)
    finally:
        server.terminate()
        server.wait(10)


def directions(url: str) -> None:
    """Every direction translated, compiled and run on both sides by the package. Raises on a difference."""
    failures = []
    for (source, target), code in SNIPPETS.items():
        report = ask(f"{url}/api/v1/validation/snippet", {
            "source_language": source, "target_language": target, "content": code, "confirm_execution": True, "cases": [],
        }, timeout=300)["report"]
        checks = {side: (report.get("syntax") or {}).get(side, {}).get("status") for side in ("source", "target")}
        runtimes = ", ".join(sorted(report.get("environment", {}).get("runtimes", {}))) or "aucun outil"
        print(f"  {source} → {target} : {report['verdict']} ({runtimes})")
        if report["verdict"] != "no_difference" or set(checks.values()) != {"passed"}:
            failures.append(f"{source} → {target} : {report.get('message', report['verdict'])}")
    if failures:
        raise SystemExit("Sens non vérifiés par le paquet :\n" + "\n".join(failures))


def main() -> int:
    if sys.platform != "linux" or shutil.which("dpkg-deb") is None:
        raise SystemExit("dpkg-deb est nécessaire (Debian ou Ubuntu, x86-64).")
    version = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]
    # Same sources, same package: the dates are those of the commit.
    os.environ.setdefault("SOURCE_DATE_EPOCH", run("git", "log", "-1", "--format=%ct").strip())
    output = ROOT / "release" / f"codetranslator_{version}_amd64.deb"
    output.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="ct-deb-") as folder:
        work = Path(folder)
        tree, package = work / "tree", work / output.name
        tree.mkdir()
        tree.chmod(0o755)
        assemble(tree, work, version)
        run("dpkg-deb", "--root-owner-group", "-Zxz", "--build", str(tree), str(package))
        check(package, work)
        shutil.copyfile(package, output)
    print(f"{output.relative_to(ROOT)} ({output.stat().st_size / 1e6:.1f} Mo)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
