# Sworcery Localization Scripts

This project provides a set of scripts for generating localized files (`sworcery.dat` and `sworcery.dat.cat`) for the game "Sworcery". These files can be used to change the game's language by replacing the original files with the localized ones.

## Requirements

- Bash
- Python 3.x
- **7-Zip (7za)**: Required to manipulate the `.dat` file.
    - **macOS**: `brew install p7zip`
    - **Linux**: `sudo apt install p7zip-full`
    - **Windows**:
        - Option A: Download `7zr.exe` from [7-zip.org](https://www.7-zip.org/download.html), rename it to `7za.exe` and add it to your PATH.
        - Option B: `choco install 7zip`

## Getting Started

1. Clone the repository to your local machine:

```shell
git clone https://github.com/cesardeg/swordable.git
cd swordable/tools/desktop
```

2. Ensure that you have the necessary requirements installed, as mentioned in the Requirements section.

3. Export the required decryption password as an environment variable in your terminal:
```bash
export SWORCERY_PASSWORD="your_password_here"
```

## Scripts

### build.sh

This script generates the localized files (`sworcery.dat` and `sworcery.dat.cat`) for the "Sworcery" game. It supports generating files for different locales.

#### Usage:

```shell
./build.sh <sworcery_dat_path> [locale]
```

- `<sworcery_dat_path>`: The path to the original `sworcery.dat` file.
- `[locale]` (optional): The desired locale. Default is "es" (Spanish).

The localized files will be generated in the `build/desktop/{locale}` directory.

### unpack.sh

This script is used to unpack the `sworcery.dat` file using 7-Zip.

#### Usage:

```shell
./unpack.sh [res_dir]
```

- `[res_dir]` (optional): The directory containing the `sworcery.dat` file. Default is the current directory.

### repack.sh

This script is used to repack the modified files into a new `sworcery.dat` file using 7-Zip.

#### Usage:

```shell
./repack.sh [res_dir]
```

- `[res_dir]` (optional): The directory containing the modified files. Default is the current directory.

### build-cat.py

This Python script generates the `sworcery.dat.cat` file, which contains information about the resource files in the `sworcery.dat` archive.

#### Usage:

```shell
python build-cat.py [folder]
```

- `[folder]` (optional): The folder containing the `sworcery.dat` and `sworcery.dat.cat` files. Default is the current directory.

## Usage

1. Run the `build.sh` script to generate the localized files. For example, to generate the files for the Spanish locale:

```shell
./build.sh /path/to/sworcery.dat es
```

2. The localized files (`sworcery.dat` and `sworcery.dat.cat`) will be generated in the `build/desktop/{locale}` directory.

3. Copy the generated files to the appropriate location in the game directory to change the game's language.

Please note that the game directory structure may vary depending on the platform. Make sure to follow the game's installation instructions for your specific platform.

### Game File Locations (`sworcery.dat`)

The exact location of `sworcery.dat` depends on your OS, storefront, and build (2023 Refresh vs. legacy):

- **Steam:**
  - **Windows:** `C:\Program Files (x86)\Steam\steamapps\common\Superbrothers Sword & Sworcery EP\res\` (or root on legacy builds)
  - **macOS (2023 Refresh):** `~/Library/Application Support/Steam/steamapps/common/Superbrothers Sword & Sworcery EP/swordandsworcery_pc.app/Contents/Resources/Game/`
  - **macOS (legacy):** `~/Library/Application Support/Steam/steamapps/common/Superbrothers Sword & Sworcery EP/Superbrothers Sword & Sworcery EP.app/Contents/Resources/`
  - **Linux / Steam Deck:** `~/.local/share/Steam/steamapps/common/Superbrothers Sword & Sworcery EP/res/` (also `~/.steam/steam/...`, Flatpak, Snap, or `/run/media/mmcblk0p1/steamapps/common/...`)
- **Epic Games Store:**
  - **Windows:** `C:\Program Files\Epic Games\SuperbrothersSwordAndSworceryEP\res\` (or `Superbrothers Sword & Sworcery EP\res\`)
  - **macOS:** `/Users/Shared/Epic Games/SuperbrothersSwordAndSworceryEP/`
  - **Linux (Heroic / Lutris):** `~/Games/Heroic/SuperbrothersSwordAndSworceryEP/res/`
- **Humble Bundle / DRM-free & Mac App Store:**
  - **Windows:** `C:\Program Files (x86)\Superbrothers Sword & Sworcery EP\res\` (or custom install directory)
  - **macOS:** `/Applications/Superbrothers Sword & Sworcery EP.app/Contents/Resources/` (or `Contents/Resources/res/` / `Contents/Resources/Game/`)
  - **Linux (`.deb` / Ubuntu Software Center legacy):** `/opt/sworcery/` or `/usr/share/games/sworcery/`

*(If you prefer automatic detection across all storefronts and OSes, use the desktop patcher in `patcher/`.)*

## Notes

- The original `sworcery.dat` file should be obtained from a legitimate source. This project only provides the scripts for generating localized files, not the original game files.
- Make sure to backup the original game files before replacing them with the localized files.
- The `build-cat.py` script is automatically called by the `build.sh` script and does not need to be run separately.

## License

This project is licensed under the MIT License. See the [LICENSE](LICENSE) file for more information.
