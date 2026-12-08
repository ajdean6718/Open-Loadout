#!/usr/bin/env bash
# OVERWATCH launcher. One command sets everything up and starts the server.
#
#   ./start.sh            set up if needed, build the screen, start
#   ./start.sh --https    same, over https, so microphones work on phones and tablets
#   ./start.sh --check    set up and report what is ready, without starting
#   ./start.sh --rebuild  force a fresh build of the screen
#   ./start.sh --port N   use another port (default 8000)

set -euo pipefail
cd "$(dirname "$0")"

HTTPS=0; CHECK=0; REBUILD=0
while [ $# -gt 0 ]; do
  case "$1" in
    --https) HTTPS=1 ;;
    --check) CHECK=1 ;;
    --rebuild) REBUILD=1 ;;
    --port) shift; export PORT="${1:?--port needs a number}" ;;
    -h|--help) sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "Unknown option: $1 (try ./start.sh --help)"; exit 2 ;;
  esac
  shift
done

say()  { printf '\033[1m==>\033[0m %s\n' "$*"; }
note() { printf '    %s\n' "$*"; }
warn() { printf '\033[33m !  %s\033[0m\n' "$*"; }
die()  { printf '\033[31m x  %s\033[0m\n' "$*"; exit 1; }

IS_MAC=0; [ "$(uname -s)" = "Darwin" ] && IS_MAC=1
INSTALL_HINT="sudo apt install"; [ "$IS_MAC" = 1 ] && INSTALL_HINT="brew install"

# --- 1. Python 3.11 or newer ------------------------------------------------
PY=""
for candidate in python3.13 python3.12 python3.11 python3; do
  if command -v "$candidate" >/dev/null 2>&1 &&
     "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
    PY="$candidate"; break
  fi
done
[ -n "$PY" ] || die "Python 3.11 or newer is needed. Install it with: $INSTALL_HINT python@3.12"

# --- 2. Python packages (only when the requirement files change) -------------
if [ ! -x .venv/bin/python ]; then
  say "Creating the Python environment (first run only)"
  "$PY" -m venv .venv
fi
STAMP_NOW="$(cat requirements.txt requirements-macos.txt | cksum)"
if [ "$(cat .venv/.deps-stamp 2>/dev/null || true)" != "$STAMP_NOW" ]; then
  say "Installing Python packages"
  .venv/bin/python -m pip install --quiet --upgrade pip
  .venv/bin/python -m pip install --quiet -r requirements.txt
  if [ "$IS_MAC" = 1 ]; then
    .venv/bin/python -m pip install --quiet -r requirements-macos.txt ||
      warn "Some Mac extras did not install. Apple Vision text reading or Mac audio may be off."
  fi
  echo "$STAMP_NOW" > .venv/.deps-stamp
fi

# --- 3. Helper tools ---------------------------------------------------------
if ! command -v ffmpeg >/dev/null 2>&1; then
  warn "ffmpeg is not installed, so clips are off. Add it with: $INSTALL_HINT ffmpeg"
fi
if [ "$IS_MAC" = 0 ] && ! command -v tesseract >/dev/null 2>&1; then
  warn "No text reader found, so zone, cash and banners cannot be read. Add one with: $INSTALL_HINT tesseract-ocr"
fi

# --- 4. Settings file --------------------------------------------------------
if [ ! -f .env ]; then
  cp .env.example .env
  note "Created .env from the example. You can also change settings in the browser."
fi

# --- 5. Build the screen (only when its source changes) ----------------------
ui_stamp() {
  { find frontend/src frontend/public -type f -print0 | sort -z | xargs -0 cksum
    cksum frontend/index.html frontend/package.json frontend/package-lock.json frontend/vite.config.ts frontend/tsconfig.json
  } | cksum
}
UI_NOW="$(ui_stamp)"
if [ "$REBUILD" = 1 ] || [ ! -f frontend/dist/index.html ] || [ "$(cat frontend/dist/.build-stamp 2>/dev/null || true)" != "$UI_NOW" ]; then
  if command -v npm >/dev/null 2>&1; then
    say "Building the screen"
    ( cd frontend
      if [ ! -d node_modules ] || [ package-lock.json -nt node_modules ]; then npm ci --no-audit --no-fund --silent; fi
      npm run build --silent )
    echo "$UI_NOW" > frontend/dist/.build-stamp
  elif [ -f frontend/dist/index.html ]; then
    warn "Node.js is not installed, so the screen was not rebuilt. Using the last build."
  else
    die "Node.js is needed once to build the screen. Install it with: $INSTALL_HINT node"
  fi
fi

# --- 6. Optional https, so browsers allow the microphone on other devices ----
PORT="${PORT:-$(grep -E '^PORT=' .env 2>/dev/null | tail -1 | cut -d= -f2 | tr -d '[:space:]')}"
PORT="${PORT:-8000}"
LAN_IP=""
if [ "$IS_MAC" = 1 ]; then
  LAN_IP="$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || true)"
else
  LAN_IP="$(hostname -I 2>/dev/null | awk '{print $1}' || true)"
fi
SCHEME="http"
if [ "$HTTPS" = 1 ]; then
  command -v openssl >/dev/null 2>&1 || die "openssl is needed for --https."
  mkdir -p data/certs
  if [ ! -f data/certs/overwatch.crt ] || [ "$(cat data/certs/.ip 2>/dev/null || true)" != "$LAN_IP" ]; then
    say "Creating a certificate for this Mac"
    openssl req -x509 -newkey rsa:2048 -nodes -days 825 \
      -keyout data/certs/overwatch.key -out data/certs/overwatch.crt \
      -subj "/CN=overwatch.local" \
      -addext "subjectAltName=DNS:localhost,DNS:$(hostname),IP:127.0.0.1${LAN_IP:+,IP:$LAN_IP}" >/dev/null 2>&1 ||
      die "Could not create the certificate."
    echo "$LAN_IP" > data/certs/.ip
  fi
  export SSL_CERTFILE="$PWD/data/certs/overwatch.crt" SSL_KEYFILE="$PWD/data/certs/overwatch.key"
  SCHEME="https"
fi

# --- 7. Go --------------------------------------------------------------------
say "OVERWATCH is ready"
note "On this Mac:        $SCHEME://localhost:$PORT"
[ -n "$LAN_IP" ] && note "Phone, iPad, laptop: $SCHEME://$LAN_IP:$PORT  (same Wi-Fi)"
if [ "$HTTPS" = 1 ]; then
  note "The first visit shows a privacy warning because the certificate is home-made."
  note "Choose Advanced, then Proceed. After that the microphone works on that device."
else
  note "Talking from a phone or iPad needs https: stop this and run ./start.sh --https"
fi
[ "$CHECK" = 1 ] && { note "Check finished. Run ./start.sh to start."; exit 0; }
note "Press Control-C to stop."
echo
exec .venv/bin/python -m backend.main
