# Superbrothers Sword & Sworcery EP Localization

This repository contains the community localization files and tools for Superbrothers: Sword & Sworcery EP. It provides everything necessary to translate the game into Spanish, Portuguese, and other custom languages.

The project is organized into the following core folders:

- **`data/`**: Community localization assets.
  - `locales/`: Community TSV translation dictionaries and localization style guides (`spanish/`, `portuguese/`).
  - `fonts/`: Font-patching script (`patch.py`), XML glyph-coordinate remappings (`patched/`), and open-source Cyrillic bitmap fonts (`cyrillic/`).
- **`tools/`**: Pure-Python localization and packaging toolkit (`python3 -m tools ...`) to inject custom fonts/locales and build desktop (`.dat` + `.cat` across Steam, Epic Games, Humble/DRM-free, Mac App Store, and legacy installs) and `ios` (`.ipa`) packages.
- **`patcher/`**: A modern, lightweight Desktop Application built with Tauri v2 (Rust + React + TypeScript). It automatically detects installations across Steam, Epic Games Store, Heroic/Legendary, Lutris, Humble/DRM-free, Mac App Store, and legacy storefronts, and handles safe patching, backup, and rollback on Windows, macOS, and Linux.

---

## 🚀 Game Patcher (For Users)

If you just want to play the game in Spanish or Portuguese, you don't need to compile anything manually. Simply download and run our automated patcher.

Please refer to the Desktop App instructions here: **[patcher/README.md](patcher/README.md)**

---

## 🛠️ Manual Compilation & Inspecting Base Game Files (For Developers)

This repository does **not** include copyrighted original game archives, English source tables, or original font textures. If you are a developer or translator looking to inspect the base files from your own game copy or contribute a new language:

1. Locate `sworcery.dat` inside your legally purchased installation (*see platform-specific paths in **[tools/README.md](tools/README.md#desktop-sworcerydat-locations)***).
2. Unpack your local `sworcery.dat` and follow the build pipeline & new-locale guide in **[tools/README.md](tools/README.md)**.

## Contributing

If you would like to contribute translations, fix typos, or improve the patcher's codebase, feel free to submit a pull request!

## License & Legal

This repository separates licensing by scope (see **[LICENSE](LICENSE)** and **[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)**):

| Scope | License |
| :--- | :--- |
| **Original code** (`patcher/`, `tools/`, `data/fonts/patch.py`) | [MIT License](LICENSES/MIT.txt) (see also [patcher/LICENSE](patcher/LICENSE)) |
| **Community translations** (`data/locales/spanish/`, `data/locales/portuguese/`) | [CC BY-NC-SA 4.0](LICENSES/CC-BY-NC-SA-4.0.txt) |
| **Original game assets, scripts & commercial fonts** | Excluded — all rights belong to their respective owners ([THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)) |

Please note that any modifications made to your game files are at your own risk (though the patcher creates `.bak` backups automatically). Ensure that you own a legally purchased copy of *Superbrothers: Sword & Sworcery EP* before using these tools. This is an unofficial, non-commercial fan project.

## Credits

Special thanks to all contributors for their efforts in localizing and improving the game experience for the community.
