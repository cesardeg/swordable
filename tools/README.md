# Sworcery Localization Build Tools (`tools/`)

Pure-Python localization, archive repacking, catalog indexing, and packaging toolkit for **Superbrothers: Sword & Sworcery EP** across **Desktop** (Windows, macOS, Linux) and **iOS / iPadOS**.

---

## Architecture Overview

`tools/` is a self-contained Python package invoked via `python3 -m tools <command>`. Core builds require **zero `pip` / `venv` dependencies**—only Python's standard library plus `7za` / `7z` for desktop `.dat` archives:

| Module | Responsibility |
| :--- | :--- |
| [`locales.py`](locales.py) | Single source of truth for supported locales (`SUPPORTED_LOCALES`), `LocaleSpec`, `FontAsset`, and `font_family(...)` helpers. |
| [`assets.py`](assets.py) | Validates and stages a locale's `.tsv` tables and declared per-platform font files. |
| [`tsv_filter.py`](tsv_filter.py) | Declarative `DropRule` engine (strips iOS-incompatible credit sprites while preserving line endings). |
| [`archive.py`](archive.py) | `SevenZipArchive` wrapper around `7za`/`7z` (`-tzip -mem=ZipCrypto`) with automatic binary discovery and password redaction. |
| [`catalog.py`](catalog.py) | Byte-exact generator and parser for the companion `sworcery.dat.cat` Central Directory index. |
| [`desktop.py`](desktop.py) | Builds standalone pre-encrypted `sworcery.patch.zip` bundles for the Tauri patcher (`patch-bundle`) as well as local `build/desktop/<locale>/sworcery.dat` + `.cat` archives (`desktop`). |
| [`ios.py`](ios.py) | Single or batch `.ipa` localization pipeline + `Info.plist` portrait orientation lock. |
| [`ios_scp.py`](ios_scp.py) | Live atomic SFTP deployment, cross-locale switching, and rollback on jailbroken iOS devices using native OpenSSH (`ssh`/`sftp`, on-device backups, zero `pip` or `_original` dependencies). |
| [`validator.py`](validator.py) | Validates TSV encoding, column counts, optional local reference parity (when unpacked locally from `sworcery.dat`), CSV quotes, and `.fnt` bitmap glyph coverage. |
| [`release.py`](release.py) | Packages Tauri builds into standardized OS release assets, computes `SHA256SUMS.txt`, and generates the dynamic per-locale CI matrix (`release-matrix`). |
| [`cli.py`](cli.py) | Unified `argparse` CLI (`python3 -m tools ...`). |
| [`tests/`](tests/) | Automated unit and end-to-end test suite (`unittest`). |

> **Why `7za` instead of `py7zr` or Python's `zipfile`?**
> `sworcery.dat` is a standard **PKZIP** container (`PK\x03\x04`, `Version = 20`) encrypted with traditional PKWARE **`ZipCrypto` + `Deflate`**—not a `.7z` archive (`py7zr` raises `Bad7zFile`). Meanwhile, Python's stdlib `zipfile` supports decrypting `ZipCrypto` when reading, but cannot write `ZipCrypto`-encrypted entries or replace entries in place without duplicating Central Directory headers. Calling `7za` / `7z` updates modified entries in place in `<0.2s` while keeping untouched game assets intact.

---

## Requirements

- **Python 3.9+** (zero `pip` / `venv` dependencies across all commands)
- **7-Zip CLI (`7za` or `7z`)** — required for desktop `.dat` / `patch-bundle` commands (`patch-bundle`, `desktop`, `unpack`, `repack`):
  - **macOS:** `brew install p7zip`
  - **Linux (Ubuntu/Debian):** `sudo apt install p7zip-full`
  - **Windows:** `choco install 7zip` (or install 7-Zip to `C:\Program Files\7-Zip\`)
- *(Optional, `ios-scp` only)*: Native OpenSSH client (`ssh` and `sftp`, pre-installed on macOS, Linux, and Windows 10/11)

---

## CLI Usage

Run all commands from the **repository root**:

```bash
export SWORCERY_PASSWORD="your_password_here"
```

### 1. Build Patcher Bundle (`sworcery.patch.zip`) & Local Desktop Archives
```bash
# Build lightweight (~44 KB) pre-encrypted patch bundle for the Tauri patcher (no sworcery.dat required!)
python3 -m tools patch-bundle -l es --copy-to patcher/src-tauri/assets

# Or build a full local sworcery.dat + sworcery.dat.cat into build/desktop/es/ for manual testing
python3 -m tools desktop sworcery.dat -l es
```

### 2. Build iOS / iPadOS `.ipa` Package(s)
Accepts either a single `.ipa` file or a directory containing multiple `.ipa` files:
```bash
python3 -m tools ios path/to/Sworcery.ipa -l es
# Outputs to: build/ios/es/Sworcery-es.ipa
```

### 3. Unpacking Base Game Files & Additional Utilities

Original game files (such as base `locales/*.tsv` tables and `fonts/*` textures) are **not** distributed in this repository. To inspect them locally, locate `sworcery.dat` in your own game installation (see **[Desktop `sworcery.dat` Locations](#desktop-sworcerydat-locations)** below) and unpack it:

```bash
# Unpack your legally owned sworcery.dat locally to inspect base locales/ and fonts/
python3 -m tools unpack /path/to/your/game/res/sworcery.dat -o build/unpacked

# Repack a folder into a new sworcery.dat (+ .cat)
python3 -m tools repack build/unpacked -o build/custom/sworcery.dat

# Regenerate sworcery.dat.cat for an existing sworcery.dat
python3 -m tools cat build/desktop/es/sworcery.dat

# Patch an iOS Info.plist orientation lock standalone
python3 -m tools plist path/to/Info.plist

# Live deploy over SFTP to a jailbroken iOS device (backs up originals on-device & handles cross-locale switching automatically)
python3 -m tools ios-scp 192.168.1.50 -l es
python3 -m tools ios-scp 192.168.1.50 --status
python3 -m tools ios-scp 192.168.1.50 --remove

# Validate all locale TSVs (UTF-8, columns, English parity, quotes, and .fnt glyph coverage)
python3 -m tools validate

# Package Tauri build outputs into standardized release assets
python3 -m tools package-release -l es --tag v1.0.0 --output-dir final-assets

# Generate SHA256SUMS.txt for release artifacts
python3 -m tools checksums release-artifacts

# Enable Git pre-commit checks (.githooks/pre-commit)
python3 -m tools install-hooks
```

Add `-v` / `--verbose` before any subcommand for detailed debug logs and full tracebacks.

---

## Running Tests & Pre-Commit Checks

The test suite uses Python's built-in `unittest` module (no external test runner needed):

```bash
python3 -m unittest discover -s tools/tests -v
```

To automatically validate locale `.tsv` files and run Python (and conditional Rust/Patcher) tests before every `git commit`, enable the versioned Git hook once per clone:

```bash
python3 -m tools install-hooks
```

---

### Local / Private Locales via `_locales.json` or `SWORCERY_EXTRA_LOCALES`

To test an unofficial or work-in-progress language locally (e.g. inside a gitignored `data/locales/_custom/` folder) without adding it to `SUPPORTED_LOCALES`, copy [`data/locales/locales.example.json`](../data/locales/locales.example.json) to `data/locales/_locales.json`. Whenever `data/locales/_locales.json` exists and is non-empty, it is loaded automatically by all `tools` commands:

```bash
# Once `data/locales/_locales.json` defines `"xx"`, you can run directly:
python3 -m tools validate -l xx
python3 -m tools patch-bundle -l xx --copy-to patcher/src-tauri/assets
python3 -m tools ios-scp 192.168.1.50 -l xx

# Optionally override `_locales.json` via `SWORCERY_EXTRA_LOCALES` (inline JSON or file path):
export SWORCERY_EXTRA_LOCALES="path/to/custom_locales.json"
```

Supported `font_preset` values: `"latin"`, `"cyrillic"`, and `"none"`. You may also supply `"font_families"` or explicit `"fonts"` entries.

---

## How to Add a New Locale

Adding a new language requires no changes to build scripts—only declarative data and configuration:

### Step 1: Add Translation Tables
Create a folder under `data/locales/<language_name>/` containing:
- `dialog.tsv` (dialogue & credits script)
- `strings.tsv` (236-row UI string table; see [`data/locales/readme.md`](../data/locales/readme.md))

### Step 2: Prepare Font Files (if needed)
Place any custom or modified bitmap font `.fnt` (and optional `_0.png` glyph atlas textures) inside `data/fonts/<your_font_folder>/`.

Sworcery uses distinct font filenames per platform:
- **Desktop (`sworcery.dat`):** base `1x` (`fonts/<stem>.fnt`) and HD `ipad` (`fonts/<stem>_ipad.fnt`), with **no** `_2x` files.
- **iOS (`.app`):** `1x` (`fonts/<stem>.fnt`), Retina `2x` (`fonts/<stem>_2x.fnt`), and iPad `4x` (`fonts/<stem>_4x.fnt`).

### Step 3: Register the Locale and Its Fonts in [`tools/locales.py`](locales.py)
Add a `LocaleSpec` entry to `SUPPORTED_LOCALES` in [`tools/locales.py`](locales.py). You have three flexible ways to specify fonts for that language:

#### Option A — Reuse an existing font preset (e.g., Western European Latin languages)
If your language uses standard Latin characters covered by `data/fonts/latin/`:
```python
"fr": LocaleSpec(
    code="fr",
    directory="french",
    display_name="French",
    native_name="Français",
    fonts=LATIN_FONTS,
),
```

#### Option B — Expand full 1x / 2x / 4x font families from a custom folder
If you created a full multi-DPI font folder `data/fonts/greek/` with `<stem>.fnt`, `<stem>_2x.fnt`, `<stem>_4x.fnt` (and `*_0.png` textures), `font_family(...)` automatically maps `_4x` → `_ipad` on desktop and skips `_2x` on desktop:
```python
"el": LocaleSpec(
    code="el",
    directory="greek",
    display_name="Greek",
    fonts=(
        *font_family("greek", "conduit_itc", include_textures=True),
        *font_family("greek", "arial_narrow", include_textures=True),
    ),
),
```

#### Option C — Specify exact individual font files (`FontAsset`)
If your language only overrides specific files or uses custom filenames:
```python
"pl": LocaleSpec(
    code="pl",
    directory="polish",
    display_name="Polish",
    fonts=(
        FontAsset(
            source="polish/conduit_itc.fnt",
            desktop_target="fonts/conduit_itc.fnt",
            mobile_target="fonts/conduit_itc.fnt",
        ),
        FontAsset(
            source="polish/conduit_itc_4x.fnt",
            desktop_target="fonts/conduit_itc_ipad.fnt",
            mobile_target="fonts/conduit_itc_4x.fnt",
        ),
        # Mobile-only 2x font (`desktop_target=None` omits it on desktop)
        FontAsset(
            source="polish/conduit_itc_2x.fnt",
            desktop_target=None,
            mobile_target="fonts/conduit_itc_2x.fnt",
        ),
    ),
),
```

> Every declared `FontAsset` is strictly validated during staging: if a source file is missing on disk, the build fails immediately with a clear `ValidationError` instead of silently producing an incomplete archive.

### Step 4: Verify & Integrate with the Desktop Patcher (Optional)
1. Test building your new locale's patch bundle:
   ```bash
   python3 -m tools patch-bundle -l <code_here>
   python3 -m unittest discover -s tools/tests -v
   ```
2. Dedicated Desktop Patcher binary & GitHub Release for the new locale:
   - Registering the locale in `SUPPORTED_LOCALES` in [`tools/locales.py`](locales.py) **automatically** includes it in [`.github/workflows/build-patcher.yml`](../.github/workflows/build-patcher.yml) (`python -m tools release-matrix`) and publishes its own dedicated GitHub Release (`<code>-<tag>`, e.g. `fr-v1.0.0` titled `Sworcery — Français (v1.0.0)`) — no workflow YAML edits required.
   - *(Optional)* Add `patcher/src/locales/<code>.json` and register it in `patcher/src/shared/i18n/i18n.ts` (otherwise the UI automatically falls back to English `en.json`).
   - *(Optional)* Add `patcher/src-tauri/tauri.<code>.conf.json` to customize the window title and product name (otherwise CI and `scripts/run-locale.mjs` automatically fall back to `tauri.conf.json`).

---

## Platform-Specific Technical Notes

### Desktop `sworcery.dat` Locations
- **Steam:**
  - **Windows:** `C:\Program Files (x86)\Steam\steamapps\common\Superbrothers Sword & Sworcery EP\res\` (or root on legacy builds)
  - **macOS (2023 Refresh):** `~/Library/Application Support/Steam/steamapps/common/Superbrothers Sword & Sworcery EP/swordandsworcery_pc.app/Contents/Resources/Game/`
  - **macOS (legacy):** `~/Library/Application Support/Steam/steamapps/common/Superbrothers Sword & Sworcery EP/Superbrothers Sword & Sworcery EP.app/Contents/Resources/`
  - **Linux / Steam Deck:** `~/.local/share/Steam/steamapps/common/Superbrothers Sword & Sworcery EP/res/`
- **Epic Games Store:**
  - **Windows:** `C:\Program Files\Epic Games\SuperbrothersSwordAndSworceryEP\res\`
  - **macOS:** `/Users/Shared/Epic Games/SuperbrothersSwordAndSworceryEP/`
  - **Linux (Heroic):** `~/Games/Heroic/SuperbrothersSwordAndSworceryEP/res/`
- **Humble Bundle / DRM-free & Mac App Store:**
  - **Windows:** `C:\Program Files (x86)\Superbrothers Sword & Sworcery EP\res\`
  - **macOS:** `/Applications/Superbrothers Sword & Sworcery EP.app/Contents/Resources/` (or `Contents/Resources/res/` / `Contents/Resources/Game/`)
  - **Linux (`.deb` / legacy):** `/opt/sworcery/` or `/usr/share/games/sworcery/`

### iOS / iPadOS Notes
1. **iPadOS 16+ Orientation Lock (`patch_info_plist`):**
   Modern iPadOS multitasking (Stage Manager / Split View) can ignore legacy orientation locks and rotate the game into landscape, breaking the "unsheathe" mechanic. `tools/ios.py` sets `UIRequiresFullScreen = True`, enforces `UIInterfaceOrientationPortrait`, and removes `UISupportedDevices`. Ensure Stage Manager is turned **OFF** on iPadOS when playing.
2. **Missing Credit Logos on iOS (`tsv_filter.py`):**
   `Logos/DolbyDigital` and `Logos/DigitalSurround` exist in the desktop sprite sheet (`sprites/logos`) cleanly, but are absent on iOS—referencing them in `dialog.tsv` crashes the credits on iOS. Keep those rows intact in `data/locales/*/dialog.tsv` for desktop builds; `DROP_RULES` in [`tsv_filter.py`](tsv_filter.py) automatically strips them whenever `platform == "mobile"` (`ios` and `ios-scp`).
