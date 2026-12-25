#!/usr/bin/env bash
# Siapkan notifier di Linux atau macOS. Aman dijalankan berulang kali.
#
#   ./setup.sh             Python dan library, cukup untuk mulai
#   ./setup.sh --browser   + browser Camoufox, untuk provider bookingtogo
#   ./setup.sh --webhook   + cloudflared, untuk webhook.enabled: true
#   ./setup.sh --service   jalan terus di background lewat systemd (Linux)
#   ./setup.sh --check     cek saja, tidak mengubah apa pun
set -Eeuo pipefail

readonly CLOUDFLARED_VERSION="2026.7.2"
readonly CLOUDFLARED_SHA256="ec905ea7b7e327ff8abdde8cb64697a2152de74dbcdbf6aec9db8364eb3886cd"
readonly SERVICE="tiket-kereta-notifier"

cd "$(dirname "${BASH_SOURCE[0]}")"
ROOT_DIR="$(pwd -P)"
readonly ROOT_DIR
readonly PY=".venv/bin/python"

log() { printf '[setup] %s\n' "$*"; }
fail() { printf '[setup] ERROR: %s\n' "$*" >&2; exit 1; }
has() { command -v "$1" >/dev/null 2>&1; }
as_root() {
  if [[ ${EUID} -eq 0 ]]; then "$@"; return; fi
  has sudo || fail "butuh sudo untuk: $*"
  sudo "$@"
}

find_python() {
  local candidate
  for candidate in python3 python3.14 python3.13 python3.12 python3.11 python3.10; do
    if has "$candidate" && "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
      echo "$candidate"
      return
    fi
  done
  return 1
}

core_ready() { [[ -x $PY ]] && "$PY" -c "import aiohttp, bs4, cryptography, curl_cffi, httpx, yaml" >/dev/null 2>&1; }
browser_ready() { [[ -x $PY ]] && "$PY" -W ignore -c "import camoufox" >/dev/null 2>&1; }

setup_core() {
  local python
  python="$(find_python)" || fail "butuh Python 3.10 atau lebih baru"
  if ! { [[ -x $PY ]] && "$PY" -m pip --version >/dev/null 2>&1; }; then
    log "Membuat .venv dengan $("$python" --version)"
    if ! "$python" -m venv --clear .venv >/dev/null 2>&1; then
      has apt-get || fail "modul venv tidak ada, pasang paket venv untuk $python lalu ulangi"
      log "Memasang python3-venv"
      as_root apt-get update -qq
      as_root apt-get install -y -qq python3-venv
      "$python" -m venv --clear .venv
    fi
  fi
  log "Memasang library Python"
  "$PY" -m pip install -q --disable-pip-version-check -r requirements.txt
}

setup_browser() {
  log "Memasang Camoufox"
  "$PY" -m pip install -q --disable-pip-version-check -r requirements-browser.txt
  if has apt-get; then
    "$PY" -m playwright install-deps firefox
  fi
  "$PY" -W ignore -m camoufox fetch
}

setup_webhook() {
  if has cloudflared; then
    log "cloudflared sudah ada"
    return
  fi
  [[ "$(uname -s)-$(uname -m)" == "Linux-x86_64" ]] ||
    fail "pasang cloudflared sendiri (macOS: brew install cloudflared), lalu ulangi"
  log "Memasang cloudflared $CLOUDFLARED_VERSION"
  local tmp
  tmp="$(mktemp)"
  curl -fsSL -o "$tmp" \
    "https://github.com/cloudflare/cloudflared/releases/download/${CLOUDFLARED_VERSION}/cloudflared-linux-amd64"
  printf '%s  %s\n' "$CLOUDFLARED_SHA256" "$tmp" | sha256sum --check --status || fail "checksum cloudflared tidak cocok"
  as_root install -m 0755 "$tmp" /usr/local/bin/cloudflared
  rm -f "$tmp"
}

service_unit() {
  cat <<EOF
[Unit]
Description=Tiket Kereta Notifier
Wants=network-online.target
After=network-online.target

[Service]
User=$(id -un)
WorkingDirectory=$ROOT_DIR
ExecStart="$ROOT_DIR/$PY" main.py -c config.yml
Environment=PYTHONUNBUFFERED=1
Restart=on-failure
RestartSec=30
# 2 = config salah. Dicoba ulang pun hasilnya sama.
RestartPreventExitStatus=2
NoNewPrivileges=true

[Install]
WantedBy=multi-user.target
EOF
}

setup_service() {
  has systemctl || fail "systemd tidak ada. Pakai Docker (docs/docker.md) atau tmux"
  [[ -f config.yml ]] || fail "config.yml belum ada. Jalankan dulu: $PY main.py init"
  local status=0
  "$PY" -W ignore main.py check || status=$?
  [[ $status -ne 2 ]] || fail "perbaiki config.yml dulu"
  [[ $status -eq 0 ]] || log "Ada yang gagal di atas. Service tetap dipasang dan akan mencoba lagi."
  service_unit | as_root tee "/etc/systemd/system/$SERVICE.service" >/dev/null
  as_root systemctl daemon-reload
  as_root systemctl enable -q "$SERVICE"
  as_root systemctl restart "$SERVICE"
  log "Service jalan, dan ikut menyala setelah server restart."
  log "  Log      : journalctl -u $SERVICE -f"
  log "  Restart  : sudo systemctl restart $SERVICE   (setelah mengubah config.yml)"
  log "  Matikan  : sudo systemctl disable --now $SERVICE"
}

report() {
  local status=0
  if core_ready; then
    log "Python dan library : OK ($("$PY" --version))"
  else
    log "Python dan library : BELUM, jalankan ./setup.sh"
    status=1
  fi
  if browser_ready; then log "Camoufox (opsional): OK"; else log "Camoufox (opsional): belum, hanya untuk provider bookingtogo"; fi
  if has cloudflared; then log "cloudflared (opsional): OK"; else log "cloudflared (opsional): belum, hanya untuk webhook"; fi
  if [[ -f config.yml ]]; then log "config.yml : ada"; else log "config.yml : belum, buat dengan $PY main.py init"; fi
  return "$status"
}

browser=0 webhook=0 service=0
for arg in "$@"; do
  case "$arg" in
    --browser) browser=1 ;;
    --webhook) webhook=1 ;;
    --service) service=1 ;;
    --check) report; exit ;;
    -h | --help) sed -n '2,8s/^# \{0,1\}//p' "${BASH_SOURCE[0]}"; exit ;;
    *) fail "pilihan tidak dikenal: $arg (lihat ./setup.sh --help)" ;;
  esac
done

setup_core
if [[ $browser -eq 1 ]]; then setup_browser; fi
if [[ $webhook -eq 1 ]]; then setup_webhook; fi
report
if [[ $service -eq 1 ]]; then setup_service; fi
