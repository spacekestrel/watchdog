#!/bin/sh
# Use from a verified checkout/ZIP, or run the standalone installer with --download.
set -eu
umask 077

fail() { printf '\n  ! %s\n' "$*" >&2; exit 1; }
ok() { printf '  ✓ %-18s %s\n' "$1" "$2"; }
have() { command -v "$1" >/dev/null 2>&1; }

printf '\n  /ᐠ •ᴥ• ᐟ\\   WATCHDOG   /   INSTALLATION\n\n'
[ "$(uname -s)" = Linux ] || fail "Watchdog Desktop requires Linux."
[ "$(id -u)" != 0 ] || fail "Run as your regular user, without sudo."
[ -n "${HOME:-}" ] || fail "Set HOME to your home directory first."
os=linux
if [ -r /etc/os-release ]; then
    os=$(sed -n 's/^ID=//p' /etc/os-release | tr -d '"')
fi
ok "Linux" "$os · $(uname -m)"
missing=
if ! have python3 || ! python3 -IB -c 'import sys; sys.exit(sys.version_info < (3,11))'; then
    missing="$missing python3(3.11+)"
fi
if ! have openssl || ! openssl version | grep -Eq '^OpenSSL [34]\.'; then
    missing="$missing openssl(3+)"
fi
if ! have setpriv; then missing="$missing setpriv"; fi
if [ "${1:-}" = --download ] && ! have curl; then missing="$missing curl"; fi
if [ -z "$missing" ] && ! python3 -IB -c 'import ssl,sys; sys.exit(not (ssl.create_default_context().cert_store_stats()["x509_ca"] or ssl.get_default_verify_paths().capath))' 2>/dev/null; then
    missing="$missing ca-certificates"
fi
if [ -n "$missing" ]; then
    printf '  ! Missing or too old ·%s\n' "$missing" >&2
    case "$os" in
      ubuntu|debian|linuxmint|pop|elementary|kali) hint="sudo apt install python3 openssl util-linux ca-certificates curl" ;;
      fedora|rhel|centos|rocky|almalinux) hint="sudo dnf install python3 openssl util-linux ca-certificates curl" ;;
      arch|manjaro|endeavouros) hint="sudo pacman -S --needed python openssl util-linux ca-certificates curl" ;;
      opensuse*|sles) hint="sudo zypper install python3 openssl util-linux ca-certificates curl" ;;
      *) hint="Look for Python 3.11+, OpenSSL 3, util-linux, CA certificates and curl in your system packages." ;;
    esac
    printf '  %s\n' "$hint" >&2
    fail "Check the versions offered by your distribution, then retry. No packages installed."
fi
ok "Dependencies" "$(python3 -V) · OpenSSL · setpriv · CA certificates"
if [ "${1:-}" = --check ]; then exit 0; fi
if [ "${1:-}" = --download ]; then
    shift
    for target in "$HOME/.local/bin/watchdog" "$HOME/.local/share/watchdog-desktop"; do
        if [ -e "$target" ] || [ -L "$target" ]; then
            fail "Existing launcher or installation found. Nothing changed. For Watchdog Desktop, use watchdog update."
        fi
    done
    work=$(mktemp -d)
    trap 'rm -rf -- "$work"' EXIT
    trap 'exit 1' HUP INT TERM
    feed=https://github.com/spacekestrel/watchdog/releases/latest/download
    cat > "$work/release.pub" <<'KEY'
-----BEGIN PUBLIC KEY-----
MCowBQYDK2VwAyEAvvylddUshXId48ob4k1li6xFpl6qjNAuLHn5RiAPmWk=
-----END PUBLIC KEY-----
KEY
    printf '  · Downloading Watchdog Desktop…\n'
    for asset in watchdog-desktop.zip watchdog-desktop.zip.sig; do
        curl -qfsSL --proto '=https' --proto-redir '=https' --max-time 120 --max-filesize 12582912 \
            -o "$work/$asset" "$feed/$asset" || fail "Download failed. Retry or use the signed offline package."
    done
    openssl pkeyutl -verify -rawin -pubin -inkey "$work/release.pub" \
        -in "$work/watchdog-desktop.zip" -sigfile "$work/watchdog-desktop.zip.sig" >/dev/null 2>&1 ||
        fail "Release signature verification failed. Nothing installed."
    ok "Release signature" "Verified"
    python3 -IB -m zipfile -e "$work/watchdog-desktop.zip" "$work/release"
    # Run only the signed payload. Keep stdin attached to the terminal for setup.
    python3 -IB "$work/release/manage.py" install "$@"
    exit 0
fi
base=$(dirname "$0")
# Releases are flat. A source checkout keeps the program under src/.
if [ -f "$base/manage.py" ]; then
    if [ -f "$base/xray-offline.zip" ]; then
        set -- --xray-zip "$base/xray-offline.zip" "$@"
    fi
    exec python3 -IB "$base/manage.py" install "$@"
fi
[ -f "$base/src/manage.py" ] || fail "For a standalone installer, run sh install.sh --download"
exec python3 -IB "$base/src/manage.py" install "$@"
