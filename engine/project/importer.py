"""Controlled project import.

Every origin (folder, ZIP, Git repository, GitHub URL) is reduced to a stream of
(path, size, read) entries that goes through the same filters, then copied into an
application-owned snapshot. The origin itself is only ever opened for reading.
"""

from __future__ import annotations

import codecs
import hashlib
import io
import os
import re
import stat
import subprocess
import tokenize
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib
from collections.abc import Callable, Iterable, Iterator
from dataclasses import asdict, dataclass, field
from functools import partial
from pathlib import Path, PurePosixPath
from typing import Any

from engine.diagnostics.errors import ProjectError

DEFAULT_EXCLUDED_DIRS = (
    ".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv", "env", "dist", "build",
    ".next", "coverage", ".mypy_cache", ".pytest_cache", ".ruff_cache", ".tox", ".idea", ".vscode", "target",
)
_LANGUAGES = {
    ".py": "python", ".ts": "typescript", ".tsx": "tsx", ".js": "javascript", ".mjs": "javascript",
    ".cjs": "javascript", ".jsx": "jsx", ".mts": "typescript-mts", ".cts": "typescript-cts", ".pyi": "python-stub",
    ".java": "java", ".go": "go", ".rs": "rust", ".c": "c", ".h": "c", ".cpp": "cpp", ".cc": "cpp", ".cxx": "cpp", ".hpp": "cpp", ".hh": "cpp", ".cs": "csharp",
    ".rb": "ruby", ".pl": "perl", ".pm": "perl", ".php": "php", ".r": "r", ".m": "matlab", ".kt": "kotlin", ".swift": "swift", ".sql": "sql", ".ipynb": "jupyter",
    ".vue": "vue", ".svelte": "svelte",
}
_CONFIG_NAMES = {
    "package.json", "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lock", "pyproject.toml", "setup.py",
    "setup.cfg", "pipfile", "pipfile.lock", "poetry.lock", "uv.lock", "tox.ini", "pytest.ini", "mypy.ini",
    "makefile", "dockerfile", "docker-compose.yml", "docker-compose.yaml", "procfile", ".npmrc",
}
_CONFIG_PATTERN = re.compile(r"^(tsconfig.*\.json|jsconfig.*\.json|requirements.*\.(txt|in)|.+\.config\.(ts|js|mjs|cjs)|.+\.(sh|bat|ps1))$")
_SENSITIVE = re.compile(r"^(\.env(\..+)?|.+\.(pem|key|p12|pfx|keystore)|id_(rsa|dsa|ecdsa|ed25519)|\.npmrc|\.netrc|\.pypirc|credentials\.json)$")
_BINARY_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".gz", ".tar", ".7z", ".whl", ".so", ".dll",
    ".exe", ".dylib", ".pyc", ".class", ".jar", ".wasm", ".woff", ".woff2", ".ttf", ".mp3", ".mp4", ".sqlite", ".db",
}


@dataclass(frozen=True)
class ImportOptions:
    excluded_dirs: tuple[str, ...] = DEFAULT_EXCLUDED_DIRS
    max_file_bytes: int = 1_000_000
    max_files: int = 5_000
    max_total_bytes: int = 100_000_000
    max_archive_ratio: int = 200

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> ImportOptions:
        data = data or {}
        excluded = data.get("excluded_dirs")
        names = DEFAULT_EXCLUDED_DIRS if excluded is None else tuple(
            str(d).strip().strip("/") for d in excluded if str(d).strip().strip("/")
        )
        size = int(data.get("max_file_bytes") or cls.max_file_bytes)
        # .git is never importable: it may hold credentials and is not source code.
        return cls(excluded_dirs=tuple(dict.fromkeys((".git", *names))), max_file_bytes=max(1, min(size, 5_000_000)))


@dataclass
class FileRecord:
    path: str
    size: int
    category: str  # source | config | asset | binary | oversized | sensitive
    language: str | None = None
    sha256: str | None = None
    encoding: str | None = None
    lines: int = 0
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ImportResult:
    files: list[FileRecord] = field(default_factory=list)
    skipped: list[dict[str, str]] = field(default_factory=list)
    origin: dict[str, Any] = field(default_factory=dict)

    @property
    def fingerprint(self) -> str:
        return fingerprint((f.path, f.sha256 or f"{f.category}:{f.size}") for f in self.files)

    def to_dict(self) -> dict[str, Any]:
        return {
            "files": [f.to_dict() for f in self.files],
            "skipped": self.skipped,
            "origin": self.origin,
            "fingerprint": self.fingerprint,
        }


@dataclass(frozen=True)
class Entry:
    path: str
    size: int
    read: Callable[[int], bytes]


def fingerprint(items: Iterable[tuple[str, str]]) -> str:
    digest = hashlib.sha256()
    for path, value in sorted(items):
        digest.update(f"{path}\0{value}\n".encode())
    return digest.hexdigest()


def safe_relative_path(raw: str) -> str:
    """Normalize a project-relative path, refusing anything that could escape."""
    if not raw or "\0" in raw or "\\" in raw or raw.startswith("/") or re.match(r"^[A-Za-z]:", raw):
        raise ProjectError(f"Chemin dangereux refusé : {raw!r}", code="PATH_SECURITY_ERROR")
    parts = raw.split("/")
    if ".." in parts or any(ord(c) < 32 for c in raw):
        raise ProjectError(f"Traversée de répertoire refusée : {raw!r}", code="PATH_SECURITY_ERROR")
    return str(PurePosixPath(raw))


def decode_source(data: bytes, language: str | None) -> tuple[str, str]:
    """Decode text using declared encodings only; never guess a legacy code page."""
    if data.startswith(codecs.BOM_UTF8):
        return data.decode("utf-8-sig"), "utf-8-sig"
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return data.decode("utf-16"), "utf-16"
    encoding = "utf-8"
    if language == "python":
        try:
            encoding, _ = tokenize.detect_encoding(io.BytesIO(data).readline)
        except SyntaxError as exc:
            raise UnicodeDecodeError("utf-8", data[:1] or b"\0", 0, 1, str(exc)) from exc
    return data.decode(encoding), encoding


def classify(path: str) -> tuple[str, str | None]:
    name = path.rsplit("/", 1)[-1].lower()
    suffix = PurePosixPath(name).suffix
    if _SENSITIVE.match(name) and name not in (".env.example", ".env.sample"):
        return "sensitive", None
    if name in _CONFIG_NAMES or _CONFIG_PATTERN.match(name):
        return "config", _LANGUAGES.get(suffix)
    if name.endswith(".d.ts"):
        return "source", "typescript-declaration"
    if suffix in _LANGUAGES:
        return "source", _LANGUAGES[suffix]
    if suffix in _BINARY_EXTENSIONS:
        return "binary", None
    return "asset", None


def _ingest(entries: Iterable[Entry], destination: Path, options: ImportOptions, result: ImportResult) -> ImportResult:
    excluded = set(options.excluded_dirs)
    seen: set[str] = set()
    total = 0
    for entry in entries:
        path = safe_relative_path(entry.path)
        parents = path.split("/")[:-1]
        hit = next((p for p in parents if p in excluded or p.endswith(".egg-info")), None)
        if hit:
            note = {"path": hit, "reason": "Répertoire exclu"}
            if note not in result.skipped:
                result.skipped.append(note)
            continue
        if path in seen:
            raise ProjectError(f"Entrée dupliquée dans le projet : {path}", code="ARCHIVE_INVALID")
        seen.add(path)
        if len(seen) > options.max_files:
            raise ProjectError(f"Le projet dépasse {options.max_files} fichiers.", code="PROJECT_TOO_LARGE")
        category, language = classify(path)
        record = FileRecord(path=path, size=entry.size, category=category, language=language)
        result.files.append(record)
        if category == "sensitive":
            record.note = "Fichier potentiellement secret : ni lu, ni copié."
            continue
        if category == "binary":
            record.note = "Fichier binaire exclu."
            continue
        if entry.size > options.max_file_bytes:
            record.category, record.note = "oversized", f"Dépasse la limite de {options.max_file_bytes} octets."
            continue
        data = entry.read(options.max_file_bytes)
        total += len(data)
        if total > options.max_total_bytes:
            raise ProjectError("Le projet dépasse la taille totale autorisée.", code="PROJECT_TOO_LARGE")
        record.size = len(data)
        record.sha256 = hashlib.sha256(data).hexdigest()
        if b"\0" in data[:8192] and not data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
            record.category, record.note = "binary", "Contenu binaire détecté."
            continue
        try:
            text, record.encoding = decode_source(data, language)
            record.lines = len(text.splitlines())
        except (UnicodeDecodeError, LookupError):
            record.note = "Encodage non déclaré ou invalide."
        target = destination / path
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "xb") as handle:
            handle.write(data)
    result.files.sort(key=lambda f: f.path)
    if not result.files:
        raise ProjectError("Aucun fichier exploitable dans ce projet.", code="PROJECT_EMPTY")
    return result


# -- local folder -----------------------------------------------------------------
def _read_regular(path: Path, limit: int) -> bytes:
    """Read a file without following a symlink swapped in after the listing."""
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise ProjectError(f"Fichier non régulier refusé : {path.name}", code="PATH_SECURITY_ERROR")
        data = handle.read(limit + 1)
    if len(data) > limit:
        raise ProjectError(f"Le fichier {path.name} a grossi pendant l'import.", code="PROJECT_CHANGED")
    return data


def _folder_entries(root: Path, options: ImportOptions, result: ImportResult) -> Iterator[Entry]:
    def fail(exc: OSError) -> None:
        raise ProjectError(f"Lecture impossible : {exc.strerror} ({exc.filename})", code="PROJECT_UNREADABLE")

    for current, dirs, files in os.walk(root, followlinks=False, onerror=fail):
        kept = []
        for name in sorted(dirs):
            rel = (Path(current) / name).relative_to(root).as_posix()
            if name in options.excluded_dirs or name.endswith(".egg-info"):
                result.skipped.append({"path": rel, "reason": "Répertoire exclu"})
            elif (Path(current) / name).is_symlink():
                result.skipped.append({"path": rel, "reason": "Lien symbolique non suivi"})
            else:
                kept.append(name)
        dirs[:] = kept
        for name in sorted(files):
            full = Path(current) / name
            rel = full.relative_to(root).as_posix()
            info = full.lstat()
            if not stat.S_ISREG(info.st_mode):
                result.skipped.append({"path": rel, "reason": "Lien symbolique ou fichier spécial non suivi"})
                continue
            yield Entry(rel, info.st_size, partial(_read_regular, full))


def check_local_path(raw: str, allowed_roots: Iterable[Path], forbidden: Path | None = None) -> Path:
    if not raw or "\0" in raw:
        raise ProjectError("Chemin de projet vide ou invalide.", code="PATH_SECURITY_ERROR")
    path = Path(raw).expanduser()
    if not path.is_absolute():
        raise ProjectError("Indiquez le chemin absolu du projet.", code="PATH_SECURITY_ERROR")
    path = path.resolve()
    if not any(path != root and path.is_relative_to(root) for root in (r.resolve() for r in allowed_roots)):
        raise ProjectError("Ce dossier est hors des emplacements d'import autorisés.", code="PATH_SECURITY_ERROR")
    if forbidden is not None:
        workspace = forbidden.resolve()
        if path.is_relative_to(workspace) or workspace.is_relative_to(path):
            raise ProjectError("Ce dossier contient les espaces de travail de l'application.", code="PATH_SECURITY_ERROR")
    if not path.is_dir():
        raise ProjectError(f"Dossier introuvable : {path}", code="PROJECT_NOT_FOUND")
    return path


def import_folder(root: Path, destination: Path, options: ImportOptions) -> ImportResult:
    result = ImportResult(origin={"type": "local", "location": str(root)})
    return _ingest(_folder_entries(root, options, result), destination, options, result)


# -- ZIP archive --------------------------------------------------------------------
def _read_zip_member(archive: zipfile.ZipFile, info: zipfile.ZipInfo, limit: int) -> bytes:
    with archive.open(info) as handle:
        data = handle.read(limit + 1)
        if len(data) > limit or len(data) != info.file_size:
            raise ProjectError(f"Taille déclarée mensongère : {info.filename}", code="ARCHIVE_INVALID")
        return data


def import_zip(archive_path: Path, destination: Path, options: ImportOptions, origin: dict[str, Any] | None = None) -> ImportResult:
    result = ImportResult(origin=origin or {"type": "zip", "location": archive_path.name})
    try:
        with zipfile.ZipFile(archive_path) as archive:
            infos = archive.infolist()
            if len(infos) > options.max_files * 4:
                raise ProjectError("L'archive contient trop d'entrées.", code="PROJECT_TOO_LARGE")
            members: list[tuple[str, zipfile.ZipInfo]] = []
            for info in infos:
                # orig_filename keeps what zipfile would silently truncate or rewrite.
                name = safe_relative_path(info.orig_filename.rstrip("/") or "/")
                if info.flag_bits & 0x1:
                    raise ProjectError("Archive chiffrée non prise en charge.", code="ARCHIVE_INVALID")
                mode = info.external_attr >> 16
                if stat.S_ISLNK(mode):
                    raise ProjectError(f"Lien symbolique refusé dans l'archive : {name}", code="PATH_SECURITY_ERROR")
                if not info.is_dir():
                    members.append((name, info))
            expanded = sum(i.file_size for _, i in members)
            packed = sum(i.compress_size for _, i in members)
            if expanded > options.max_total_bytes or expanded > 1_000_000 and expanded > packed * options.max_archive_ratio:
                raise ProjectError("Archive refusée : taille décompressée excessive.", code="PROJECT_TOO_LARGE")
            # GitHub and most tools wrap everything in one folder: drop that level.
            tops = {name.split("/", 1)[0] for name, _ in members}
            prefix = f"{tops.pop()}/" if len(tops) == 1 and all("/" in name for name, _ in members) else ""
            entries = (
                Entry(name[len(prefix):], info.file_size, partial(_read_zip_member, archive, info))
                for name, info in members
            )
            return _ingest(entries, destination, options, result)
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError, OSError, ValueError) as exc:
        raise ProjectError(f"Archive ZIP illisible ou corrompue : {exc}", code="ARCHIVE_INVALID") from exc


# -- local Git repository --------------------------------------------------------------
_REF = re.compile(r"^(?!-)(?!.*\.\.)[A-Za-z0-9._/\-]{1,200}$")


def check_ref(ref: str) -> str:
    if not _REF.match(ref):
        raise ProjectError(f"Référence Git invalide : {ref!r}", code="GIT_INVALID_REF")
    return ref


def _read_blob(root: Path, oid: str, _limit: int) -> bytes:
    return _git(root, "cat-file", "blob", oid)


def _git(root: Path, *args: str, stdin: bytes | None = None) -> bytes:
    """Run a plumbing command that triggers no hook, filter, pager or network access."""
    env = {
        "PATH": os.environ.get("PATH", ""), "HOME": os.devnull, "LC_ALL": "C",
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0",
        "GIT_NO_LAZY_FETCH": "1", "GIT_NO_REPLACE_OBJECTS": "1", "GIT_ALLOW_PROTOCOL": "",
        "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "safe.directory", "GIT_CONFIG_VALUE_0": str(root),
    }
    try:
        proc = subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "-C", str(root), *args],
            input=stdin, capture_output=True, env=env, timeout=60, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ProjectError(f"Git indisponible : {exc}", code="GIT_ERROR") from exc
    if proc.returncode != 0:
        raise ProjectError(f"Dépôt Git illisible : {proc.stderr.decode(errors='replace').strip()[:300]}", code="GIT_ERROR")
    return proc.stdout


def import_git(root: Path, destination: Path, options: ImportOptions, ref: str = "HEAD") -> ImportResult:
    """Import the files committed at `ref`; uncommitted changes are not included."""
    commit = _git(root, "rev-parse", "--verify", "--end-of-options", f"{check_ref(ref)}^{{commit}}").decode().strip()
    result = ImportResult(origin={"type": "git", "location": str(root), "ref": ref, "commit": commit})
    entries: list[Entry] = []
    for raw in _git(root, "ls-tree", "-r", "-z", "-l", "--full-tree", commit).split(b"\0"):
        if not raw:
            continue
        meta, _, name = raw.partition(b"\t")
        mode, kind, oid, size = meta.decode().split()
        try:
            path = name.decode("utf-8")
        except UnicodeDecodeError:
            result.skipped.append({"path": name.decode("utf-8", "replace"), "reason": "Nom de fichier non UTF-8"})
            continue
        if kind != "blob" or mode == "120000":
            result.skipped.append({"path": path, "reason": "Sous-module ou lien symbolique non suivi"})
            continue
        entries.append(Entry(path, int(size), partial(_read_blob, root, oid)))
    return _ingest(entries, destination, options, result)


# -- public GitHub repository ------------------------------------------------------------
_GITHUB = re.compile(r"^/([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/([A-Za-z0-9._-]{1,100}?)(?:\.git)?(?:/tree/(.+))?/?$")
_DOWNLOAD_HOSTS = {"github.com", "codeload.github.com"}


def parse_github_url(url: str, ref: str | None = None) -> tuple[str, str, str]:
    parts = urllib.parse.urlsplit(url.strip())
    match = _GITHUB.match(parts.path)
    if parts.scheme != "https" or parts.netloc.lower() not in ("github.com", "www.github.com") or not match or parts.query:
        raise ProjectError("Seules les URL https://github.com/<propriétaire>/<dépôt> sont acceptées.", code="GITHUB_INVALID_URL")
    owner, repo, url_ref = match.groups()
    if repo in (".", ".."):
        raise ProjectError("Nom de dépôt invalide.", code="GITHUB_INVALID_URL")
    return owner, repo, check_ref(ref or url_ref or "HEAD")


class _GitHubRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        target = urllib.parse.urlsplit(newurl)
        if target.scheme != "https" or target.hostname not in _DOWNLOAD_HOSTS:
            raise ProjectError("Redirection hors de GitHub refusée.", code="GITHUB_DOWNLOAD_ERROR")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download_github(
    url: str,
    archive_path: Path,
    *,
    confirmed: bool,
    ref: str | None = None,
    max_bytes: int = 50_000_000,
    opener: Any = None,
) -> dict[str, Any]:
    """Download one public repository archive. Requires an explicit confirmation."""
    owner, repo, ref = parse_github_url(url, ref)
    if not confirmed:
        raise ProjectError("Le téléchargement depuis GitHub doit être confirmé explicitement.", code="DOWNLOAD_NOT_CONFIRMED")
    source = f"https://codeload.github.com/{owner}/{repo}/zip/{urllib.parse.quote(ref)}"
    opener = opener or urllib.request.build_opener(_GitHubRedirects)
    request = urllib.request.Request(source, headers={"User-Agent": "codetranslator"})
    size = 0
    try:
        with opener.open(request, timeout=30) as response, open(archive_path, "xb") as output:
            while chunk := response.read(65_536):
                size += len(chunk)
                if size > max_bytes:
                    raise ProjectError(f"Dépôt trop volumineux (limite {max_bytes // 1_000_000} Mo).", code="PROJECT_TOO_LARGE")
                output.write(chunk)
    except urllib.error.HTTPError as exc:
        reason = "dépôt ou référence introuvable, ou dépôt privé" if exc.code == 404 else f"HTTP {exc.code}"
        raise ProjectError(f"Téléchargement GitHub refusé : {reason}.", code="GITHUB_DOWNLOAD_ERROR") from exc
    except OSError as exc:
        raise ProjectError(f"Téléchargement GitHub impossible : {exc}", code="GITHUB_DOWNLOAD_ERROR") from exc
    return {"type": "github", "location": f"https://github.com/{owner}/{repo}", "ref": ref, "downloaded_bytes": size}
