# Sworcery Patcher

A modern, lightweight desktop application built with [Tauri v2](https://tauri.app/), **React 19**, **TypeScript**, **SCSS Modules**, and **Rust**.

This application serves as an interactive patcher designed to easily deploy Community Translation patches (such as Spanish and Portuguese) for the game **"Superbrothers: Sword & Sworcery EP"**.

## Features

- **Multi-Storefront Auto-Detection:** Automatically locates your game installation across Windows, macOS, and Linux (including Steam Deck) using dynamic launcher manifests/registry lookups and storefront fallbacks:
  - **Steam** (`libraryfolders.vdf`, `appmanifest_204060.acf`, Windows Registry, native/Flatpak/Snap/SD cards, and pre-SteamPipe legacy folders)
  - **Epic Games Store** (`.item` manifests and default install directories)
  - **Heroic Games Launcher & Legendary** (`installed.json`, native and Flatpak)
  - **Lutris & Bottles** (Linux game configs and Wine prefixes)
  - **Humble Bundle / DRM-free & Standalone Installers** (Windows Uninstall Registry, `.dmg`/`.app`, `.tar.gz`, `.deb`)
  - **Mac App Store** (`/Applications` and `~/Applications`)
  - **Legacy Platforms:** Ubuntu Software Center (`/opt`, `/usr/share/games`) and Desura
- **Smart Folder Resolution:** Selecting the game root, `res/`, a `.app` bundle (macOS), or `sworcery.dat` directly automatically resolves to the exact directory where `sworcery.dat` resides.
- **Safe Patching:** Backs up your original `sworcery.dat` (and `sworcery.dat.cat` when present) as a `.bak` copy _before_ applying the language patch.
- **Rollback System:** Allows you to instantly remove the translation and restore your game to its vanilla state.
- **Fully Localized GUI:** The UI adapts to either Spanish (`es`) or Portuguese (`pt`) based on `VITE_APP_LOCALE`, with compile-time key parity enforcement.
- **Cinematic Theme:** Pixel-art Caucasus dusk aesthetic inspired by the game, styled with Sass tokens/mixins and scoped CSS Modules.

> **Note on Permissions:** Modifying installations in system-protected folders (such as Mac App Store `.app` bundles under `/Applications`, or Linux `.deb` installs under `/opt` or `/usr/share/games`) may fail with a permission error or invalidate macOS code signing.

---

## Frontend Architecture & Style Guide

The React + TypeScript frontend follows a **feature-sliced architecture with Dependency Inversion** (`app/`, `features/patcher/`, `services/tauri/`, `shared/`, `styles/`), enforced at build time by ESLint 9 (`strictTypeChecked`), Stylelint (`stylelint-config-standard-scss`), Prettier, and Vitest.

See [**`STYLEGUIDE.md`**](./STYLEGUIDE.md) for the complete architecture reference, layer rules, error-handling model, SCSS conventions, and testing guide.

---

## Local Development Setup

To run and build this project locally, install the Tauri prerequisites and the asset-repacking tools used by the root build scripts.

### 1. Prerequisites

- **Node.js** (v20 or higher recommended) & **npm**
- **Rust & Cargo** — install via [rustup](https://rustup.rs/):
  ```bash
  curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh
  # Reload your shell (or run):
  . "$HOME/.cargo/env"
  ```
- **Python 3.9+** (runs the `python3 -m tools` build pipeline; see [`../tools/README.md`](../tools/README.md))
- **7-Zip (`7za` or `7z`)** (used by `tools` to repack `sworcery.dat`):
  - **macOS:** `brew install p7zip`
  - **Linux (Ubuntu/Debian):** `sudo apt install p7zip-full`
  - **Windows:** `choco install 7zip` (or download `7za.exe` and add it to `PATH`)

#### OS-Specific Tauri Dependencies:

- **macOS:** Xcode Command Line Tools (`xcode-select --install`).
- **Linux (Ubuntu/Debian):** `sudo apt update && sudo apt install libwebkit2gtk-4.1-dev build-essential curl wget file libxdo-dev libssl-dev libayatana-appindicator3-dev librsvg2-dev`
- **Windows:** Microsoft C++ Build Tools (Visual Studio with the _"Desktop development with C++"_ workload).

You can follow the official [Tauri Setup Guide](https://v2.tauri.app/start/prerequisites/) for more detailed, OS-specific instructions.

### 2. Installation

Clone the repository and install the Node frontend dependencies:

```bash
cd patcher
npm install
```

### 3. Running in Development Mode

The patcher embeds the translated `sworcery.dat` (and `sworcery.dat.cat`) files directly into the compiled binary at build time from `src-tauri/assets/` (enabling a true single-file portable `.exe` on Windows with no external assets folder).

1. Copy your original, clean `sworcery.dat` file into the root of the repository (`../sworcery.dat`).
2. Export the decryption password used by `tools`:
   ```bash
   export SWORCERY_PASSWORD="your_password_here"
   ```
3. Start the app in development mode. These scripts build the patched `.dat` files, copy them to `src-tauri/assets/`, and launch Vite + Tauri with the selected locale:
   ```bash
   # Spanish
   npm run dev:es

   # Portuguese
   npm run dev:pt
   ```

> **Tip:** Once `src-tauri/assets/` already contains the generated `sworcery.dat` files, you can restart Tauri directly without rebuilding `.dat` every time:
>
> ```bash
> VITE_APP_LOCALE=es npx tauri dev --config src-tauri/tauri.es.conf.json
> ```

_(If you run on Windows and these aliases fail due to environment variable exportation syntax, you can use Git Bash / WSL or install `cross-env`.)_

### 4. Quality Gates & Running Tests

#### Frontend (React + TypeScript + SCSS)

```bash
# Run all checks: Prettier, ESLint, Stylelint, TypeScript strict check, and Vitest
npm run check

# Run unit & integration tests (Vitest + Testing Library)
npm test

# Run tests with V8 coverage report
npm run test:coverage

# Auto-fix formatting and lint issues
npm run format
npm run lint:fix
```

#### Backend (Rust / Tauri)

Unit and integration tests live in [`src-tauri/src/tests/`](src-tauri/src/tests/), separated from the business logic modules (`discovery.rs` and `patcher.rs`). They cover storefront manifest/registry parsers, symlink deduplication, game-folder resolution, safe install/update backup preservation, rollback, and permission-error contracts:

```bash
cargo test --manifest-path src-tauri/Cargo.toml
```

> **Tip (Git Pre-Commit Hook):** Run `python3 -m tools install-hooks` from the repository root once to automatically validate locale `.tsv` files and run Python + Patcher (frontend & Rust) checks before every commit.

### 5. Building Production Binaries

To compile a standalone installer / `.app` bundle for your OS:

```bash
npm run build:es
# or
npm run build:pt
```

The compiled bundles are placed in `src-tauri/target/release/bundle/` and copied to `../build/patcher/<locale>/`.
