#!/usr/bin/env bash
# Instala Vozi para el usuario actual.
# Uso: ./install.sh [--paste] [--key F8] [--stop-key F9]
set -euo pipefail
cd "$(dirname "$0")"

need() { ! command -v "$1" >/dev/null; }

install_deps() {
    if command -v dnf >/dev/null; then
        pkgs=()
        need pw-record && pkgs+=(pipewire-utils)
        need wl-copy && pkgs+=(wl-clipboard)
        need notify-send && pkgs+=(libnotify)
        need uv && pkgs+=(uv)
        ((${#pkgs[@]})) && sudo dnf install -y "${pkgs[@]}"
    elif command -v apt-get >/dev/null; then
        pkgs=()
        need pw-record && pkgs+=(pipewire-bin)
        need wl-copy && pkgs+=(wl-clipboard)
        need notify-send && pkgs+=(libnotify-bin)
        ((${#pkgs[@]})) && sudo apt-get update && sudo apt-get install -y "${pkgs[@]}"
    elif command -v pacman >/dev/null; then
        pkgs=()
        need pw-record && pkgs+=(pipewire)
        need wl-copy && pkgs+=(wl-clipboard)
        need notify-send && pkgs+=(libnotify)
        need uv && pkgs+=(uv)
        ((${#pkgs[@]})) && sudo pacman -S --needed --noconfirm "${pkgs[@]}"
    elif command -v zypper >/dev/null; then
        pkgs=()
        need pw-record && pkgs+=(pipewire-tools)
        need wl-copy && pkgs+=(wl-clipboard)
        need notify-send && pkgs+=(libnotify-tools)
        ((${#pkgs[@]})) && sudo zypper install -y "${pkgs[@]}"
    fi
    if need uv; then
        echo "Instalando uv…"
        curl -LsSf https://astral.sh/uv/install.sh | sh
        export PATH="$HOME/.local/bin:$PATH"
    fi
}

install_deps

echo "Instalando vozi en ~/.local/bin…"
uv tool install --quiet --force --reinstall-package vozi .

exec "$HOME/.local/bin/vozi" install "$@"
