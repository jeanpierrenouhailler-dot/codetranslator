#!/bin/sh
# CodeTranslator : installation depuis les sources, sans droits d'administrateur.
#
#   curl -fsSL https://raw.githubusercontent.com/jeanpierrenouhailler-dot/codetranslator/main/install.sh | sh
#
# Le script télécharge les sources de la version publiée (tag Git), installe les dépendances npm aux
# versions exactes de package-lock.json, construit l'interface et ajoute la commande `codetranslator`
# dans ~/.local/bin. Il demande Node.js >= 22.18 et Python >= 3.11, déjà installés.
#
# Essayé sous Linux x86-64 (Debian 13). macOS : non essayé, et sans Bubblewrap la sandbox manque :
# les traductions ne sont alors pas vérifiées, et le résultat le dit. Windows : pas encore pris en charge.
#
# Variables facultatives :
#   CODETRANSLATOR_VERSION  version à installer (par défaut celle ci-dessous)
#   CODETRANSLATOR_HOME     dossier de l'application (par défaut ~/.local/opt/codetranslator)
#   CODETRANSLATOR_BIN      dossier de la commande (par défaut ~/.local/bin)
#
# Désinstallation : codetranslator stop, puis supprimez ces deux emplacements. Vos projets restent dans
# ~/.local/share/codetranslator.

# Tout est dans des fonctions appelées à la dernière ligne : un téléchargement interrompu n'exécute rien.

set -eu

DEFAULT_VERSION="0.24.0"
REPOSITORY="https://github.com/jeanpierrenouhailler-dot/codetranslator"

say() { printf '%s\n' "$*"; }
warn() { printf 'Attention : %s\n' "$*" >&2; }
die() {
  printf 'Erreur : %s\n' "$*" >&2
  exit 1
}
have() { command -v "$1" >/dev/null 2>&1; }

check_system() {
  system=$(uname -s)
  machine=$(uname -m)
  case "$system" in
    Linux)
      [ "$machine" = "x86_64" ] || warn "architecture $machine : la sandbox n'existe que pour x86-64, les traductions ne seront pas vérifiées."
      for tool in bwrap systemd-run systemctl unshare; do
        have "$tool" || warn "$tool absent : la sandbox sera indisponible et les traductions ne seront pas vérifiées (paquets bubblewrap, systemd, util-linux)."
      done
      ;;
    Darwin)
      warn "macOS n'a pas encore été essayé. La sandbox repose sur Bubblewrap, qui n'existe que sous Linux : les traductions ne seront pas vérifiées."
      ;;
    MINGW* | MSYS* | CYGWIN*)
      die "Windows n'est pas encore pris en charge. Une piste, non essayée : lancer cette commande dans WSL 2 (Ubuntu ou Debian)."
      ;;
    *)
      die "système $system non pris en charge."
      ;;
  esac

  if [ -e /usr/lib/codetranslator/server.mjs ]; then
    die "le paquet Debian codetranslator est déjà installé ; mettez-le à jour avec apt plutôt que de mélanger les deux installations."
  fi

  for tool in curl tar node npm python3; do
    have "$tool" || die "$tool est introuvable. Installez Node.js >= 22.18 (avec npm), Python >= 3.11, curl et tar, puis relancez."
  done
  node -e 'const [a, b] = process.versions.node.split(".").map(Number); process.exit(a > 22 || (a === 22 && b >= 18) ? 0 : 1)' \
    || die "Node.js $(node -v) est trop ancien : il faut la version 22.18 ou plus récente."
  python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' \
    || die "$(python3 --version 2>&1) est trop ancien : il faut Python 3.11 ou plus récent."
}

write_launcher() {
  cat >"$1" <<'LAUNCHER'
#!/bin/sh
# Commande `codetranslator` écrite par install.sh.
#   codetranslator          démarre le serveur local si besoin et ouvre l'interface
#   codetranslator stop     arrête le serveur
#   codetranslator status   dit s'il est en marche
#   codetranslator serve    lance le serveur dans ce terminal (Ctrl+C l'arrête)
# Réglages, une ligne NOM=valeur : ~/.config/codetranslator/env (par exemple PORT=3300).
set -eu
APP="@APP@"
CONFIG="${XDG_CONFIG_HOME:-$HOME/.config}/codetranslator/env"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}/codetranslator"
STATE="${XDG_STATE_HOME:-$HOME/.local/state}/codetranslator"
PORT_FROM_SHELL="${PORT:-}"
PORT=3210
if [ -f "$CONFIG" ]; then
  while IFS='=' read -r name value || [ -n "$name" ]; do
    case "$name" in
      *[!A-Za-z0-9_]* | '') ;;
      PORT | CODETRANSLATOR_*)
        value=$(printf '%s' "$value" | sed -e "s/^[\"']//" -e "s/[\"']\$//")
        eval "$name=\$value"
        export "$name"
        ;;
    esac
  done <"$CONFIG"
fi
[ -n "$PORT_FROM_SHELL" ] && PORT="$PORT_FROM_SHELL"
URL="http://localhost:$PORT"

answers() { curl -fsS --noproxy '*' --max-time 5 "$URL/api/v1/health" 2>/dev/null | grep -q '"codetranslator-express-gateway"'; }

serve() {
  umask 077
  mkdir -p "$DATA"
  cd "$APP"
  unset PYTHONHOME PYTHONPATH NODE_OPTIONS
  CODETRANSLATOR_DB_PATH="$DATA/codetranslator.sqlite" CODETRANSLATOR_WORKSPACE="$DATA/workspaces" \
    NODE_ENV=production PORT="$PORT" exec ./node_modules/.bin/tsx server.ts
}

open_browser() {
  if command -v xdg-open >/dev/null 2>&1; then
    xdg-open "$URL" >/dev/null 2>&1 &
  elif command -v open >/dev/null 2>&1; then
    open "$URL"
  else
    echo "Ouvrez $URL dans votre navigateur."
  fi
}

case "${1:-open}" in
  serve) serve ;;
  status)
    if answers; then echo "En marche : $URL"; else echo "Arrêté."; exit 3; fi
    ;;
  stop)
    if [ -f "$STATE/server.pid" ] && kill "$(cat "$STATE/server.pid")" 2>/dev/null; then rm -f "$STATE/server.pid"; fi
    ;;
  open)
    if ! answers; then
      mkdir -p "$STATE"
      nohup "$0" serve >"$STATE/server.log" 2>&1 &
      echo $! >"$STATE/server.pid"
      tries=0
      until answers; do
        tries=$((tries + 1))
        if [ "$tries" -gt 100 ] || ! kill -0 "$(cat "$STATE/server.pid")" 2>/dev/null; then
          echo "Le serveur ne répond pas sur $URL. Détails : $STATE/server.log" >&2
          exit 1
        fi
        sleep 0.3
      done
    fi
    echo "CodeTranslator : $URL  (arrêt : codetranslator stop)"
    open_browser
    ;;
  *)
    sed -n '2,7p' "$0"
    exit 2
    ;;
esac
LAUNCHER
  sed "s|@APP@|$2|" "$1" >"$1.tmp" && mv "$1.tmp" "$1"
  chmod 755 "$1"
}

install_codetranslator() {
  version="${CODETRANSLATOR_VERSION:-$DEFAULT_VERSION}"
  home="${CODETRANSLATOR_HOME:-$HOME/.local/opt/codetranslator}"
  bin="${CODETRANSLATOR_BIN:-$HOME/.local/bin}"
  check_system

  work=$(mktemp -d)
  trap 'rm -rf "$work"' EXIT INT TERM
  say "Téléchargement de CodeTranslator $version…"
  curl -fsSL "$REPOSITORY/archive/refs/tags/v$version.tar.gz" | tar -xz -C "$work" \
    || die "téléchargement impossible : la version $version existe-t-elle ? ($REPOSITORY/releases)"
  source_dir="$work/codetranslator-$version"
  [ -f "$source_dir/package-lock.json" ] || die "archive inattendue : package-lock.json manque."

  say "Dépendances npm (versions exactes de package-lock.json)…"
  (cd "$source_dir" && npm ci --no-audit --no-fund --no-update-notifier --loglevel=error) \
    || die "npm ci a échoué (messages ci-dessus)."
  say "Construction de l'interface…"
  (cd "$source_dir" && npm run build --silent >"$work/build.log" 2>&1) || {
    cat "$work/build.log" >&2
    die "la construction de l'interface a échoué."
  }

  mkdir -p "$home" "$bin"
  if [ -x "$bin/codetranslator" ]; then "$bin/codetranslator" stop || true; fi
  rm -rf "$home/app.old"
  [ -d "$home/app" ] && mv "$home/app" "$home/app.old"
  mv "$source_dir" "$home/app"
  rm -rf "$home/app.old"
  write_launcher "$bin/codetranslator" "$home/app"

  say ""
  say "CodeTranslator $version est installé dans $home/app."
  say "Lancez-le avec : codetranslator   (arrêt : codetranslator stop)"
  case ":$PATH:" in
    *":$bin:"*) ;;
    *) say "Ajoutez d'abord $bin à votre PATH, ou lancez $bin/codetranslator." ;;
  esac
  say "Chaque sens demande les outils de ses deux langages (JDK, g++, rustc…) : sans eux, la traduction n'est pas vérifiée."
}

install_codetranslator
