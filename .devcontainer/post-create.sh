#!/usr/bin/env bash
set -euo pipefail

echo "==> [devcontainer] Installing Tauri v2 Linux GUI & 7-Zip dependencies..."
sudo apt-get update
sudo apt-get install -y --no-install-recommends \
  build-essential \
  pkg-config \
  libssl-dev \
  libgtk-3-dev \
  libwebkit2gtk-4.1-dev \
  libayatana-appindicator3-dev \
  librsvg2-dev \
  patchelf \
  p7zip-full

echo "==> [devcontainer] Installing patcher npm dependencies..."
npm --prefix patcher ci

echo "==> [devcontainer] Setup complete! Open forwarded port 6080 (password: vscode) to view the Linux desktop."
