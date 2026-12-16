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
- **Asset-Free & Passwordless Patching:** Embeds only a tiny (~44 KB) pre-encrypted `sworcery.patch.zip` bundle containing localized `.tsv` and `.fnt` entries. At install time, Rust splices those raw PKZIP records directly into the user's installed `sworcery.dat` and regenerates `sworcery.dat.cat` in milliseconds — without embedding `SWORCERY_PASSWORD` or redistributing original game assets.
- **Safe Backup & Rollback System:** Backs up your original `sworcery.dat` (and `sworcery.dat.cat` when present) as `.bak` copies _before_ applying the patch, merges updates cleanly onto the vanilla backup, and restores your game to its exact original state on removal.
- **Fully Localized GUI (with English Fallback):** Adapts to Spanish (`es`), Portuguese (`pt`), or English (`en`) via `VITE_APP_LOCALE`, with compile-time key parity enforcement. Any custom or experimental locale without its own UI dictionary automatically falls back to English (`en.json`).
- **Hybrid Headless CLI Mode:** Launching the binary with no arguments opens the graphical desktop window; passing subcommands (`detect`, `status`, `install`, `remove`) runs headlessly in the terminal in milliseconds without opening a window.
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

The patcher embeds a lightweight pre-encrypted `sworcery.patch.zip` bundle (~44 KB, containing only localized `.tsv` and `.fnt` entries) directly into the compiled binary at build time from `src-tauri/assets/` — enabling a single-file portable executable with zero original game assets included.

1. Export the archive password used by `tools` to pre-encrypt the patch bundle (no base `sworcery.dat` is needed to build the patcher):
   ```bash
   export SWORCERY_PASSWORD="your_password_here"
   ```
2. Start the app in development mode. The cross-platform runner script (`scripts/run-locale.mjs`) generates `sworcery.patch.zip`, copies it to `src-tauri/assets/`, loads `src-tauri/tauri.<locale>.conf.json` when present (or falls back to the default `tauri.conf.json`), and launches Vite + Tauri with `VITE_APP_LOCALE=<locale>`:
   ```bash
   # Official locales (Spanish / Portuguese)
   npm run dev:app -- es
   npm run dev:app -- pt

   # Any local/experimental locale registered via SWORCERY_EXTRA_LOCALES (UI falls back to English)
   npm run dev:app -- xx
   ```

> **Tip:** You can also pass the locale via `LOCALE=es npm run dev:app`, or copy only the bundle with `npm run copy -- es`. Once `src-tauri/assets/sworcery.patch.zip` exists, restart Tauri directly with:
>
> ```bash
> VITE_APP_LOCALE=es npx tauri dev --config src-tauri/tauri.es.conf.json
> ```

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

Unit and integration tests live in [`src-tauri/src/tests/`](src-tauri/src/tests/), separated from the business logic modules (`discovery.rs`, `patcher.rs`, and `pkzip_merge.rs`). They cover storefront manifest/registry parsers, symlink deduplication, game-folder resolution, passwordless raw PKZIP entry splicing, byte-exact `.cat` catalog generation, safe install/update backup preservation, rollback, and permission-error contracts:

```bash
cargo test --manifest-path src-tauri/Cargo.toml
```

> **Tip (Git Pre-Commit Hook):** Run `python3 -m tools install-hooks` from the repository root once to automatically validate locale `.tsv` files and run Python + Patcher (frontend & Rust) checks before every commit.

### 5. Building Production Binaries

To compile a standalone installer / `.app` bundle for your OS:

```bash
npm run build:app -- es
# or
npm run build:app -- pt
# or any locale from SWORCERY_EXTRA_LOCALES
npm run build:app -- xx
```

The compiled bundles are placed in `src-tauri/target/release/bundle/` and copied to `../build/patcher/<locale>/`.

### 6. Headless CLI Mode (Terminal / Steam Deck / Fast Dev Iteration)

The same patcher binary supports a zero-window headless CLI whenever arguments are passed (`detect`, `status`, `install`, `remove`, `--help`):

```bash
# During local development (from patcher/):
# Generate patch bundle for any locale and install directly from the terminal (no GUI window)
npm run cli -- es install
npm run cli -- pt install

# Fast subsequent runs reusing the bundle already copied in src-tauri/assets/:
npm run cli -- detect
npm run cli -- status
npm run cli -- install --index 0
npm run cli -- install --path "/path/to/Superbrothers Sword & Sworcery EP"
npm run cli -- install --bundle ../build/patch-bundle/pt/sworcery.patch.zip
npm run cli -- remove
npm run cli -- --help

# Using a compiled release binary directly:
./Sworcery-ES.exe install
./Sworcery-ES-Linux-x86_64.AppImage status --json
```

---

## License

The Sworcery Patcher source code (`patcher/`) is licensed under the **[MIT License](./LICENSE)**.

Original game assets, scripts, trademarks, and commercial fonts referenced by the localization pipeline are **excluded** from the MIT grant and remain the property of their respective copyright holders. See [`../THIRD_PARTY_NOTICES.md`](../THIRD_PARTY_NOTICES.md) for details.
