use std::collections::HashSet;
use std::fs;
use std::path::{Path, PathBuf};

const STEAM_APP_ID: &str = "204060";
const DATA_FILE: &str = "sworcery.dat";

const GAME_DIR_NAMES: &[&str] = &[
    "Superbrothers Sword & Sworcery EP",
    "SuperbrothersSwordAndSworceryEP",
    "SuperbrothersSwordSworcery",
    "Superbrothers - Sword & Sworcery EP",
    "Sword & Sworcery",
    "Sword and Sworcery",
    "sworcery",
    "Sworcery",
    "superbrothers-sword-and-sworcery-ep",
];

#[cfg(target_os = "macos")]
const MAC_APP_NAMES: &[&str] = &[
    "swordandsworcery_pc.app",
    "sworcery_pc.app",
    "Superbrothers Sword & Sworcery EP.app",
    "Superbrothers: Sword & Sworcery EP.app",
    "Superbrothers - Sword & Sworcery EP.app",
    "Sworcery.app",
];

const RESOURCE_SUBDIRS: &[&str] = &[
    "res",
    "Res",
    "Resources",
    "Game",
    "Contents/Resources/Game",
    "Contents/Resources/res",
    "Contents/Resources",
];

const MAC_BUNDLE_SUBDIRS: &[&str] = &[
    "Contents/Resources/Game",
    "Contents/Resources/res",
    "Contents/Resources",
];

#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize)]
pub struct DetectedInstallation {
    pub path: String,
    pub store: String,
}

/// Checks whether a name (folder, manifest title, app bundle, executable) likely refers to
/// Superbrothers: Sword & Sworcery EP.
pub fn is_sworcery_name(name: &str) -> bool {
    let lower = name.to_lowercase();
    lower.contains("sworcery")
        || (lower.contains("superbrothers") && lower.contains("sword"))
        || lower.contains("swordandsworcery")
}

/// Resolves any candidate game path (install root, `res/` folder, `.app` bundle, or parent folder
/// containing a `.app` bundle) to the exact directory containing `sworcery.dat`.
pub fn resolve_game_folder(base_path: &Path) -> Option<PathBuf> {
    if !base_path.exists() {
        return None;
    }

    // Allow selecting `sworcery.dat` directly
    if base_path.is_file() {
        let is_data_file = base_path
            .file_name()
            .and_then(|n| n.to_str())
            .map(|n| n.eq_ignore_ascii_case(DATA_FILE))
            .unwrap_or(false);
        if is_data_file {
            return base_path.parent().map(Path::to_path_buf);
        }
        return None;
    }

    // 1. Direct match in base_path
    if base_path.join(DATA_FILE).is_file() {
        return Some(base_path.to_path_buf());
    }

    // 2. Common internal resource subdirectories (Windows/Linux `res/`, macOS `.app/Contents/...`)
    for sub in RESOURCE_SUBDIRS {
        let full_sub = base_path.join(sub);
        if full_sub.join(DATA_FILE).is_file() {
            return Some(full_sub);
        }
    }

    // 3. Nested `.app` bundle inside the directory (macOS Steam / Humble / custom folders)
    if let Ok(entries) = fs::read_dir(base_path) {
        for entry in entries.flatten() {
            let path = entry.path();
            let is_app = path
                .extension()
                .and_then(|e| e.to_str())
                .map(|e| e.eq_ignore_ascii_case("app"))
                .unwrap_or(false);
            if !is_app {
                continue;
            }
            let name = path
                .file_name()
                .unwrap_or_default()
                .to_string_lossy()
                .to_lowercase();
            if is_sworcery_name(&name) || name.contains("sword") {
                for sub in MAC_BUNDLE_SUBDIRS {
                    let full_sub = path.join(sub);
                    if full_sub.join(DATA_FILE).is_file() {
                        return Some(full_sub);
                    }
                }
            }
        }
    }

    None
}

/// Detects all valid installations of Superbrothers: Sword & Sworcery EP across all known
/// storefronts (active and legacy) for the current OS, deduplicated by canonical path.
pub fn detect_all_installations() -> Vec<DetectedInstallation> {
    let mut results = Vec::new();
    let mut seen: HashSet<PathBuf> = HashSet::new();

    // Layer 1: Dynamic discovery (manifests, library configs, registry)
    for (store, candidate) in discover_dynamic_candidates() {
        register_candidate(&store, &candidate, &mut seen, &mut results);
    }

    // Layer 2: Known storefront & legacy fallback paths
    for (store, candidate) in discover_fallback_candidates() {
        register_candidate(&store, &candidate, &mut seen, &mut results);
    }

    results
}

/// Returns the first detected installation path, preserving backwards compatibility.
pub fn detect_first_path() -> Option<String> {
    detect_all_installations().into_iter().next().map(|d| d.path)
}

fn register_candidate(
    store: &str,
    candidate: &Path,
    seen: &mut HashSet<PathBuf>,
    results: &mut Vec<DetectedInstallation>,
) {
    if let Some(resolved) = resolve_game_folder(candidate) {
        let canonical = fs::canonicalize(&resolved).unwrap_or_else(|_| resolved.clone());
        if seen.insert(canonical) {
            results.push(DetectedInstallation {
                path: resolved.to_string_lossy().into_owned(),
                store: store.to_string(),
            });
        }
    }
}

// ---------------------------------------------------------------------------
// Parsers (cross-platform, pure Rust + serde_json)
// ---------------------------------------------------------------------------

fn unescape_vdf_string(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    let mut chars = s.chars();
    while let Some(c) = chars.next() {
        if c == '\\' {
            match chars.next() {
                Some('\\') => out.push('\\'),
                Some('"') => out.push('"'),
                Some('n') => out.push('\n'),
                Some('t') => out.push('\t'),
                Some(other) => {
                    out.push('\\');
                    out.push(other);
                }
                None => out.push('\\'),
            }
        } else {
            out.push(c);
        }
    }
    out
}

/// Extracts quoted key-value pairs (`"key"   "value"`) from a single VDF/ACF line.
fn parse_vdf_kv_line(line: &str) -> Option<(String, String)> {
    let trimmed = line.trim();
    if !trimmed.starts_with('"') {
        return None;
    }

    let mut tokens = Vec::with_capacity(2);
    let mut chars = trimmed.chars().peekable();

    while let Some(c) = chars.next() {
        if c == '"' {
            let mut buf = String::new();
            let mut escaped = false;
            for inner in chars.by_ref() {
                if escaped {
                    buf.push('\\');
                    buf.push(inner);
                    escaped = false;
                } else if inner == '\\' {
                    escaped = true;
                } else if inner == '"' {
                    break;
                } else {
                    buf.push(inner);
                }
            }
            tokens.push(unescape_vdf_string(&buf));
            if tokens.len() == 2 {
                break;
            }
        } else if c == '/' && chars.peek() == Some(&'/') {
            break;
        }
    }

    if tokens.len() == 2 {
        Some((tokens.remove(0), tokens.remove(0)))
    } else {
        None
    }
}

/// Parses Steam `libraryfolders.vdf` (modern `"path"` and legacy numeric keys) as well as
/// legacy `config/config.vdf` (`"BaseInstallFolder_*"`) and returns library root paths.
pub fn parse_vdf_library_paths(content: &str) -> Vec<PathBuf> {
    let mut libraries = Vec::new();
    let mut seen = HashSet::new();

    for line in content.lines() {
        if let Some((key, value)) = parse_vdf_kv_line(line) {
            if value.is_empty() {
                continue;
            }
            let key_lower = key.to_lowercase();
            let is_path_key = key_lower == "path"
                || key_lower.starts_with("baseinstallfolder_")
                || (key.chars().all(|c| c.is_ascii_digit())
                    && (value.contains('/') || value.contains('\\')));

            if is_path_key && seen.insert(value.clone()) {
                libraries.push(PathBuf::from(value));
            }
        }
    }

    libraries
}

/// Extracts `"installdir"` from a Steam `appmanifest_<appid>.acf` file.
pub fn parse_acf_installdir(content: &str) -> Option<String> {
    for line in content.lines() {
        if let Some((key, value)) = parse_vdf_kv_line(line) {
            if key.eq_ignore_ascii_case("installdir") && !value.is_empty() {
                return Some(value);
            }
        }
    }
    None
}

/// Parses an Epic Games Launcher `.item` JSON manifest and returns `InstallLocation` if it
/// corresponds to Superbrothers: Sword & Sworcery EP.
pub fn parse_epic_manifest_item(content: &str) -> Option<PathBuf> {
    let val: serde_json::Value = serde_json::from_str(content).ok()?;

    let display_name = val.get("DisplayName").and_then(|v| v.as_str()).unwrap_or("");
    let app_name = val.get("AppName").and_then(|v| v.as_str()).unwrap_or("");
    let launch_exe = val
        .get("LaunchExecutable")
        .and_then(|v| v.as_str())
        .unwrap_or("");

    if is_sworcery_name(display_name)
        || is_sworcery_name(app_name)
        || is_sworcery_name(launch_exe)
    {
        let install_loc = val.get("InstallLocation").and_then(|v| v.as_str())?;
        if !install_loc.is_empty() {
            return Some(PathBuf::from(install_loc));
        }
    }

    None
}

/// Parses Heroic / Legendary `installed.json` and returns all matching `install_path` entries.
pub fn parse_legendary_installed_json(content: &str) -> Vec<PathBuf> {
    let mut paths = Vec::new();
    let Ok(val) = serde_json::from_str::<serde_json::Value>(content) else {
        return paths;
    };
    let Some(obj) = val.as_object() else {
        return paths;
    };

    for (key, entry) in obj {
        let title = entry.get("title").and_then(|v| v.as_str()).unwrap_or("");
        let app_name = entry.get("app_name").and_then(|v| v.as_str()).unwrap_or(key);
        let executable = entry
            .get("executable")
            .and_then(|v| v.as_str())
            .unwrap_or("");

        if is_sworcery_name(title) || is_sworcery_name(app_name) || is_sworcery_name(executable) {
            if let Some(install_path) = entry.get("install_path").and_then(|v| v.as_str()) {
                if !install_path.is_empty() {
                    paths.push(PathBuf::from(install_path));
                }
            }
        }
    }

    paths
}

/// Parses a Lutris game YAML config file (`~/.config/lutris/games/*.yml`) and extracts candidate
/// game directories if the YAML (or its filename) refers to Sworcery.
#[allow(dead_code)]
pub fn parse_lutris_game_yml(filename: &str, content: &str) -> Vec<PathBuf> {
    let mut paths = Vec::new();
    if !is_sworcery_name(filename) && !is_sworcery_name(content) {
        return paths;
    }

    for line in content.lines() {
        let trimmed = line.trim();
        let Some((raw_key, raw_val)) = trimmed.split_once(':') else {
            continue;
        };
        let key = raw_key.trim().to_lowercase();
        let val = raw_val
            .trim()
            .trim_matches('"')
            .trim_matches('\'')
            .trim();
        if val.is_empty() {
            continue;
        }

        match key.as_str() {
            "working_dir" | "dir" | "directory" => {
                paths.push(PathBuf::from(val));
            }
            "exe" | "main_file" => {
                let p = PathBuf::from(val);
                if let Some(parent) = p.parent() {
                    if !parent.as_os_str().is_empty() {
                        paths.push(parent.to_path_buf());
                    }
                }
            }
            _ => {}
        }
    }

    paths
}

/// Extracts a registry value from `reg query` stdout output (used on Windows, testable anywhere).
#[allow(dead_code)]
pub fn parse_reg_query_value(output: &str, value_name: &str) -> Option<String> {
    for line in output.lines() {
        let trimmed = line.trim();
        if trimmed.is_empty() {
            continue;
        }
        // Standard `reg query` format: `<Name>    REG_SZ    <Value>`
        let matches_prefix = trimmed
            .get(..value_name.len())
            .map(|prefix| prefix.eq_ignore_ascii_case(value_name))
            .unwrap_or(false);
        if !matches_prefix {
            continue;
        }
        let rest = &trimmed[value_name.len()..];
        if !rest.starts_with(char::is_whitespace) {
            continue;
        }
        let rest = rest.trim_start();
        // Skip registry type token (REG_SZ, REG_EXPAND_SZ, etc.)
        if let Some(idx) = rest.find(char::is_whitespace) {
            let val = rest[idx..].trim();
            if !val.is_empty() {
                return Some(val.to_string());
            }
        }
    }
    None
}

/// Extracts matching HKEY subkey paths from `reg query ... /s /f ...` output.
#[allow(dead_code)]
pub fn parse_reg_matching_subkeys(output: &str) -> Vec<String> {
    let mut keys = Vec::new();
    let mut seen = HashSet::new();
    for line in output.lines() {
        let trimmed = line.trim();
        if (trimmed.starts_with("HKEY_") || trimmed.starts_with("HKLM\\") || trimmed.starts_with("HKCU\\"))
            && seen.insert(trimmed.to_string())
        {
            keys.push(trimmed.to_string());
        }
    }
    keys
}

// ---------------------------------------------------------------------------
// Layer 1: Dynamic Discovery
// ---------------------------------------------------------------------------

fn discover_dynamic_candidates() -> Vec<(String, PathBuf)> {
    let mut candidates = Vec::new();

    // 1. Steam libraries + appmanifest_204060.acf
    for steam_root in collect_steam_roots() {
        let mut libraries = vec![steam_root.clone()];

        for vdf_rel in [
            "steamapps/libraryfolders.vdf",
            "config/libraryfolders.vdf",
            "config/config.vdf",
        ] {
            let vdf_path = steam_root.join(vdf_rel);
            if let Ok(content) = fs::read_to_string(&vdf_path) {
                libraries.extend(parse_vdf_library_paths(&content));
            }
        }

        let mut seen_libs = HashSet::new();
        for lib in libraries {
            if !seen_libs.insert(lib.clone()) {
                continue;
            }
            let steamapps = if lib
                .file_name()
                .and_then(|n| n.to_str())
                .map(|n| n.eq_ignore_ascii_case("steamapps"))
                .unwrap_or(false)
            {
                lib.clone()
            } else {
                lib.join("steamapps")
            };

            let manifest = steamapps.join(format!("appmanifest_{}.acf", STEAM_APP_ID));
            if let Ok(content) = fs::read_to_string(&manifest) {
                if let Some(installdir) = parse_acf_installdir(&content) {
                    candidates.push(("Steam".into(), steamapps.join("common").join(installdir)));
                }
            }

            // Also probe known folder names in every discovered Steam library
            for dir_name in GAME_DIR_NAMES {
                candidates.push(("Steam".into(), steamapps.join("common").join(dir_name)));
            }
        }
    }

    // 2. Epic Games Launcher `.item` manifests
    for manifest_dir in collect_epic_manifest_dirs() {
        if let Ok(entries) = fs::read_dir(&manifest_dir) {
            for entry in entries.flatten() {
                let path = entry.path();
                if path
                    .extension()
                    .and_then(|e| e.to_str())
                    .map(|e| e.eq_ignore_ascii_case("item"))
                    .unwrap_or(false)
                {
                    if let Ok(content) = fs::read_to_string(&path) {
                        if let Some(install_loc) = parse_epic_manifest_item(&content) {
                            candidates.push(("Epic Games".into(), install_loc));
                        }
                    }
                }
            }
        }
    }

    // 3. Heroic Games Launcher / Legendary `installed.json`
    for installed_json in collect_legendary_installed_files() {
        if let Ok(content) = fs::read_to_string(&installed_json) {
            for install_path in parse_legendary_installed_json(&content) {
                candidates.push(("Heroic / Legendary".into(), install_path));
            }
        }
    }

    // 4. Lutris YAML game configs (Linux)
    #[cfg(target_os = "linux")]
    for lutris_games_dir in collect_lutris_games_dirs() {
        if let Ok(entries) = fs::read_dir(&lutris_games_dir) {
            for entry in entries.flatten() {
                let path = entry.path();
                let ext = path
                    .extension()
                    .and_then(|e| e.to_str())
                    .unwrap_or("")
                    .to_lowercase();
                if ext == "yml" || ext == "yaml" {
                    let fname = path
                        .file_name()
                        .unwrap_or_default()
                        .to_string_lossy()
                        .to_string();
                    if let Ok(content) = fs::read_to_string(&path) {
                        for dir in parse_lutris_game_yml(&fname, &content) {
                            candidates.push(("Lutris".into(), dir));
                        }
                    }
                }
            }
        }
    }

    // 5. Windows Uninstall Registry (Humble DRM-free / standalone installers)
    #[cfg(target_os = "windows")]
    for path in collect_windows_uninstall_paths() {
        candidates.push(("Humble / Standalone".into(), path));
    }

    candidates
}

fn collect_steam_roots() -> Vec<PathBuf> {
    #[allow(unused_mut)]
    let mut roots: Vec<PathBuf> = Vec::new();

    #[cfg(target_os = "windows")]
    {
        for (key, value) in [
            (r"HKCU\Software\Valve\Steam", "SteamPath"),
            (r"HKLM\SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
            (r"HKLM\SOFTWARE\Valve\Steam", "InstallPath"),
        ] {
            if let Some(path) = query_windows_registry(key, value) {
                roots.push(PathBuf::from(path));
            }
        }
        for drive in mounted_windows_drives() {
            roots.push(drive.join(r"Program Files (x86)\Steam"));
            roots.push(drive.join(r"Program Files\Steam"));
            roots.push(drive.join("Steam"));
        }
    }

    #[cfg(target_os = "macos")]
    {
        if let Ok(home) = std::env::var("HOME") {
            roots.push(PathBuf::from(home).join("Library/Application Support/Steam"));
        }
    }

    #[cfg(target_os = "linux")]
    {
        if let Ok(home) = std::env::var("HOME") {
            let h = PathBuf::from(home);
            roots.push(h.join(".local/share/Steam"));
            roots.push(h.join(".steam/steam"));
            roots.push(h.join(".steam/root"));
            roots.push(h.join(".steam/debian-installation"));
            roots.push(h.join(".var/app/com.valvesoftware.Steam/.local/share/Steam"));
            roots.push(h.join(".var/app/com.valvesoftware.Steam/.steam/steam"));
            roots.push(h.join("snap/steam/common/.local/share/Steam"));
            roots.push(h.join("snap/steam/common/.steam/steam"));
        }
    }

    roots.into_iter().filter(|p| p.exists()).collect()
}

fn collect_epic_manifest_dirs() -> Vec<PathBuf> {
    #[allow(unused_mut)]
    let mut dirs: Vec<PathBuf> = Vec::new();

    #[cfg(target_os = "windows")]
    {
        if let Ok(program_data) = std::env::var("PROGRAMDATA") {
            dirs.push(
                PathBuf::from(program_data).join(r"Epic\EpicGamesLauncher\Data\Manifests"),
            );
        }
        dirs.push(PathBuf::from(
            r"C:\ProgramData\Epic\EpicGamesLauncher\Data\Manifests",
        ));
    }

    #[cfg(target_os = "macos")]
    {
        if let Ok(home) = std::env::var("HOME") {
            dirs.push(
                PathBuf::from(home)
                    .join("Library/Application Support/Epic/EpicGamesLauncher/Data/Manifests"),
            );
        }
        dirs.push(PathBuf::from(
            "/Users/Shared/Epic/EpicGamesLauncher/Data/Manifests",
        ));
    }

    dirs.into_iter().filter(|p| p.exists()).collect()
}

fn collect_legendary_installed_files() -> Vec<PathBuf> {
    #[allow(unused_mut)]
    let mut files: Vec<PathBuf> = Vec::new();

    #[cfg(target_os = "windows")]
    {
        if let Ok(appdata) = std::env::var("APPDATA") {
            files.push(
                PathBuf::from(appdata).join(r"heroic\legendaryConfig\legendary\installed.json"),
            );
        }
        if let Ok(profile) = std::env::var("USERPROFILE") {
            files.push(PathBuf::from(profile).join(r".config\legendary\installed.json"));
        }
    }

    #[cfg(target_os = "macos")]
    {
        if let Ok(home) = std::env::var("HOME") {
            let h = PathBuf::from(home);
            files.push(
                h.join("Library/Application Support/heroic/legendaryConfig/legendary/installed.json"),
            );
            files.push(h.join(".config/legendary/installed.json"));
        }
    }

    #[cfg(target_os = "linux")]
    {
        if let Ok(home) = std::env::var("HOME") {
            let h = PathBuf::from(home);
            files.push(h.join(".config/heroic/legendaryConfig/legendary/installed.json"));
            files.push(h.join(".config/legendary/installed.json"));
            files.push(
                h.join(".var/app/com.heroicgameslauncher.hgl/config/heroic/legendaryConfig/legendary/installed.json"),
            );
            files.push(
                h.join(".var/app/com.heroicgameslauncher.hgl/config/legendary/installed.json"),
            );
        }
    }

    files.into_iter().filter(|p| p.is_file()).collect()
}

#[cfg(target_os = "linux")]
fn collect_lutris_games_dirs() -> Vec<PathBuf> {
    let mut dirs = Vec::new();
    if let Ok(home) = std::env::var("HOME") {
        let h = PathBuf::from(home);
        dirs.push(h.join(".config/lutris/games"));
        dirs.push(h.join(".var/app/net.lutris.Lutris/config/lutris/games"));
    }
    dirs.into_iter().filter(|p| p.is_dir()).collect()
}

// ---------------------------------------------------------------------------
// Layer 2: OS-Specific Fallback & Legacy Paths
// ---------------------------------------------------------------------------

fn discover_fallback_candidates() -> Vec<(String, PathBuf)> {
    #[allow(unused_mut)]
    let mut candidates: Vec<(String, PathBuf)> = Vec::new();

    #[cfg(target_os = "windows")]
    {
        for drive in mounted_windows_drives() {
            // Steam (standard + extra libraries)
            for steam_base in [
                r"Program Files (x86)\Steam\steamapps\common",
                r"Program Files\Steam\steamapps\common",
                r"Steam\steamapps\common",
                r"SteamLibrary\steamapps\common",
                r"Games\SteamLibrary\steamapps\common",
                r"Games\Steam\steamapps\common",
            ] {
                let base = drive.join(steam_base);
                if base.is_dir() {
                    for dir in GAME_DIR_NAMES {
                        candidates.push(("Steam".into(), base.join(dir)));
                    }
                }
            }

            // Steam legacy pre-SteamPipe: steamapps\<username>\<game>
            for steamapps_rel in [
                r"Program Files (x86)\Steam\steamapps",
                r"Program Files\Steam\steamapps",
            ] {
                let steamapps = drive.join(steamapps_rel);
                if let Ok(entries) = fs::read_dir(&steamapps) {
                    for entry in entries.flatten() {
                        let sub = entry.path();
                        if !sub.is_dir() {
                            continue;
                        }
                        let name = sub
                            .file_name()
                            .unwrap_or_default()
                            .to_string_lossy()
                            .to_lowercase();
                        if matches!(
                            name.as_str(),
                            "common"
                                | "downloading"
                                | "temp"
                                | "workshop"
                                | "shadercache"
                                | "compatdata"
                                | "sourcemods"
                        ) {
                            continue;
                        }
                        for dir in GAME_DIR_NAMES {
                            candidates.push(("Steam (Legacy)".into(), sub.join(dir)));
                        }
                    }
                }
            }

            // Epic Games Store
            for epic_base in [
                r"Program Files\Epic Games",
                r"Program Files (x86)\Epic Games",
                r"Epic Games",
                r"Games\Epic Games",
            ] {
                let base = drive.join(epic_base);
                if base.is_dir() {
                    for dir in GAME_DIR_NAMES {
                        candidates.push(("Epic Games".into(), base.join(dir)));
                    }
                }
            }

            // Humble / DRM-free / Standalone
            for standalone_base in [
                r"Program Files (x86)",
                r"Program Files",
                r"Program Files (x86)\Capybara Games",
                r"Program Files\Capybara Games",
                r"Games",
            ] {
                let base = drive.join(standalone_base);
                if base.is_dir() {
                    for dir in GAME_DIR_NAMES {
                        candidates.push(("Humble / DRM-free".into(), base.join(dir)));
                    }
                }
            }

            // Desura (legacy)
            for desura_base in [
                r"Program Files (x86)\Desura\Common",
                r"Program Files\Desura\Common",
            ] {
                let base = drive.join(desura_base);
                if base.is_dir() {
                    for dir in GAME_DIR_NAMES {
                        candidates.push(("Desura (Legacy)".into(), base.join(dir)));
                    }
                }
            }
        }

        if let Ok(profile) = std::env::var("USERPROFILE") {
            let p = PathBuf::from(profile);
            for dir in GAME_DIR_NAMES {
                candidates.push(("Heroic".into(), p.join(r"Games\Heroic").join(dir)));
                candidates.push(("Humble / DRM-free".into(), p.join("Games").join(dir)));
            }
        }
        if let Ok(local_appdata) = std::env::var("LOCALAPPDATA") {
            let p = PathBuf::from(local_appdata).join("Programs");
            if p.is_dir() {
                for dir in GAME_DIR_NAMES {
                    candidates.push(("Humble / DRM-free".into(), p.join(dir)));
                }
            }
        }
    }

    #[cfg(target_os = "macos")]
    {
        if let Ok(home) = std::env::var("HOME") {
            let h = PathBuf::from(&home);

            // Steam default library
            let steam_common = h.join("Library/Application Support/Steam/steamapps/common");
            for dir in GAME_DIR_NAMES {
                candidates.push(("Steam".into(), steam_common.join(dir)));
            }

            // Mac App Store & Humble .dmg in /Applications and ~/Applications
            for apps_dir in [
                PathBuf::from("/Applications"),
                PathBuf::from("/Applications/Games"),
                h.join("Applications"),
            ] {
                if !apps_dir.is_dir() {
                    continue;
                }
                for app in MAC_APP_NAMES {
                    candidates.push(("Mac App Store / Humble".into(), apps_dir.join(app)));
                }
                for dir in GAME_DIR_NAMES {
                    candidates.push(("Mac App Store / Humble".into(), apps_dir.join(dir)));
                }
                // Scan top-level entries in Applications to catch punctuation variants (e.g. `:` vs `/`)
                if let Ok(entries) = fs::read_dir(&apps_dir) {
                    for entry in entries.flatten() {
                        let p = entry.path();
                        let fname = p
                            .file_name()
                            .unwrap_or_default()
                            .to_string_lossy()
                            .to_string();
                        if is_sworcery_name(&fname) {
                            candidates.push(("Mac App Store / Humble".into(), p));
                        }
                    }
                }
            }

            // Heroic / custom Games folder
            for dir in GAME_DIR_NAMES {
                candidates.push(("Heroic".into(), h.join("Games/Heroic").join(dir)));
                candidates.push(("Humble / DRM-free".into(), h.join("Games").join(dir)));
            }
        }

        // Epic Games Launcher default macOS folder
        let epic_shared = PathBuf::from("/Users/Shared/Epic Games");
        if epic_shared.is_dir() {
            for dir in GAME_DIR_NAMES {
                candidates.push(("Epic Games".into(), epic_shared.join(dir)));
            }
        }

        // External volumes (SteamLibrary / Epic Games)
        if let Ok(volumes) = fs::read_dir("/Volumes") {
            for entry in volumes.flatten() {
                let vol = entry.path();
                if !vol.is_dir() {
                    continue;
                }
                for rel in [
                    "SteamLibrary/steamapps/common",
                    "Steam/steamapps/common",
                    "Epic Games",
                ] {
                    let base = vol.join(rel);
                    if base.is_dir() {
                        let store = if rel.starts_with("Epic") {
                            "Epic Games"
                        } else {
                            "Steam"
                        };
                        for dir in GAME_DIR_NAMES {
                            candidates.push((store.into(), base.join(dir)));
                        }
                    }
                }
            }
        }
    }

    #[cfg(target_os = "linux")]
    {
        if let Ok(home) = std::env::var("HOME") {
            let h = PathBuf::from(&home);

            // Steam (native, Flatpak, Snap)
            for steam_common in [
                ".local/share/Steam/steamapps/common",
                ".steam/steam/steamapps/common",
                ".steam/root/steamapps/common",
                ".steam/debian-installation/steamapps/common",
                ".var/app/com.valvesoftware.Steam/.local/share/Steam/steamapps/common",
                ".var/app/com.valvesoftware.Steam/.steam/steam/steamapps/common",
                "snap/steam/common/.local/share/Steam/steamapps/common",
                "snap/steam/common/.steam/steam/steamapps/common",
            ] {
                let base = h.join(steam_common);
                if base.is_dir() {
                    for dir in GAME_DIR_NAMES {
                        candidates.push(("Steam".into(), base.join(dir)));
                    }
                }
            }

            // Heroic / Lutris / Wine Epic
            for (store, rel) in [
                ("Heroic", "Games/Heroic"),
                ("Lutris / Humble", "Games"),
                (
                    "Lutris (Epic)",
                    "Games/epic-games-store/drive_c/Program Files/Epic Games",
                ),
                (
                    "Lutris (Epic)",
                    "Games/epic-games-store/drive_c/Program Files (x86)/Epic Games",
                ),
                ("Humble / DRM-free", ".local/share"),
            ] {
                let base = h.join(rel);
                if base.is_dir() {
                    for dir in GAME_DIR_NAMES {
                        candidates.push((store.into(), base.join(dir)));
                    }
                }
            }

            // Bottles prefixes (native & Flatpak)
            for bottles_root in [
                h.join(".local/share/bottles/bottles"),
                h.join(".var/app/com.usebottles.bottles/data/bottles/bottles"),
            ] {
                if let Ok(entries) = fs::read_dir(&bottles_root) {
                    for entry in entries.flatten() {
                        let bottle = entry.path();
                        for sub in [
                            "drive_c/Program Files/Epic Games",
                            "drive_c/Program Files (x86)/Epic Games",
                            "drive_c/Program Files (x86)",
                            "drive_c/Program Files",
                        ] {
                            let base = bottle.join(sub);
                            if base.is_dir() {
                                for dir in GAME_DIR_NAMES {
                                    candidates.push(("Bottles".into(), base.join(dir)));
                                }
                            }
                        }
                    }
                }
            }

            // Manual tar.gz extraction & Desura (legacy)
            for dir in GAME_DIR_NAMES {
                candidates.push(("Humble / DRM-free".into(), h.join(dir)));
                candidates.push(("Desura (Legacy)".into(), h.join("desura/common").join(dir)));
            }
        }

        // Steam Deck SD cards & removable media (/run/media/mmcblk0p1, /run/media/<user>/<drive>)
        let run_media = Path::new("/run/media");
        if let Ok(entries) = fs::read_dir(run_media) {
            for entry in entries.flatten() {
                let p1 = entry.path();
                if !p1.is_dir() {
                    continue;
                }
                let direct_common = p1.join("steamapps/common");
                if direct_common.is_dir() {
                    for dir in GAME_DIR_NAMES {
                        candidates.push(("Steam (External)".into(), direct_common.join(dir)));
                    }
                }
                if let Ok(sub_entries) = fs::read_dir(&p1) {
                    for sub in sub_entries.flatten() {
                        let sub_common = sub.path().join("steamapps/common");
                        if sub_common.is_dir() {
                            for dir in GAME_DIR_NAMES {
                                candidates
                                    .push(("Steam (External)".into(), sub_common.join(dir)));
                            }
                        }
                    }
                }
            }
        }

        // Humble .deb / Ubuntu Software Center / System-wide & Desura (legacy)
        for (store, sys_path) in [
            ("Ubuntu Software Center / .deb", "/opt/sworcery"),
            (
                "Ubuntu Software Center / .deb",
                "/opt/superbrothers-sword-and-sworcery-ep",
            ),
            (
                "Ubuntu Software Center / .deb",
                "/opt/extras.ubuntu.com/sworcery",
            ),
            ("System / .deb", "/usr/share/games/sworcery"),
            ("System / .deb", "/usr/local/games/sworcery"),
            ("Desura (Legacy)", "/opt/desura/common/sworcery"),
        ] {
            candidates.push((store.into(), PathBuf::from(sys_path)));
        }
    }

    candidates
}

// ---------------------------------------------------------------------------
// Windows-only OS helpers
// ---------------------------------------------------------------------------

#[cfg(target_os = "windows")]
fn mounted_windows_drives() -> Vec<PathBuf> {
    (b'A'..=b'Z')
        .map(|letter| PathBuf::from(format!("{}:\\", letter as char)))
        .filter(|p| p.exists())
        .collect()
}

#[cfg(target_os = "windows")]
fn run_reg_query(args: &[&str]) -> Option<String> {
    use std::os::windows::process::CommandExt;
    const CREATE_NO_WINDOW: u32 = 0x08000000;

    let output = std::process::Command::new("reg")
        .args(args)
        .creation_flags(CREATE_NO_WINDOW)
        .output()
        .ok()?;
    if !output.status.success() {
        return None;
    }
    Some(String::from_utf8_lossy(&output.stdout).into_owned())
}

#[cfg(target_os = "windows")]
fn query_windows_registry(key: &str, value_name: &str) -> Option<String> {
    let stdout = run_reg_query(&["query", key, "/v", value_name])?;
    parse_reg_query_value(&stdout, value_name)
}

#[cfg(target_os = "windows")]
fn collect_windows_uninstall_paths() -> Vec<PathBuf> {
    let mut paths = Vec::new();
    let uninstall_roots = [
        r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
        r"HKLM\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
        r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
    ];

    for root in uninstall_roots {
        if let Some(stdout) = run_reg_query(&["query", root, "/s", "/f", "Sworcery", "/d"]) {
            for subkey in parse_reg_matching_subkeys(&stdout) {
                if let Some(loc) = query_windows_registry(&subkey, "InstallLocation") {
                    paths.push(PathBuf::from(loc));
                } else if let Some(uninst) = query_windows_registry(&subkey, "UninstallString") {
                    let cleaned = uninst.trim().trim_matches('"');
                    if let Some(parent) = Path::new(cleaned).parent() {
                        paths.push(parent.to_path_buf());
                    }
                }
            }
        }
    }

    paths
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::{SystemTime, UNIX_EPOCH};

    fn make_temp_dir(label: &str) -> PathBuf {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let dir = std::env::temp_dir().join(format!(
            "sworcery_patcher_test_{}_{}_{}",
            label,
            std::process::id(),
            nanos
        ));
        fs::create_dir_all(&dir).unwrap();
        dir
    }

    #[test]
    fn parses_modern_and_legacy_vdf_libraries() {
        let modern = r#"
"libraryfolders"
{
	"0"
	{
		"path"		"C:\\Program Files (x86)\\Steam"
		"label"		""
	}
	"1"
	{
		"path"		"D:\\SteamLibrary"
	}
	"2"
	{
		"path"		"/run/media/mmcblk0p1"
	}
}
"#;
        let libs = parse_vdf_library_paths(modern);
        assert_eq!(
            libs,
            vec![
                PathBuf::from(r"C:\Program Files (x86)\Steam"),
                PathBuf::from(r"D:\SteamLibrary"),
                PathBuf::from("/run/media/mmcblk0p1"),
            ]
        );

        let legacy = r#"
"LibraryFolders"
{
	"TimeNextStatsReport"		"1600000000"
	"1"		"E:\\Games\\Steam"
	"BaseInstallFolder_1"		"/mnt/games/Steam"
}
"#;
        let legacy_libs = parse_vdf_library_paths(legacy);
        assert_eq!(
            legacy_libs,
            vec![
                PathBuf::from(r"E:\Games\Steam"),
                PathBuf::from("/mnt/games/Steam"),
            ]
        );
    }

    #[test]
    fn parses_steam_acf_installdir() {
        let acf = r#"
"AppState"
{
	"appid"		"204060"
	"name"		"Superbrothers: Sword & Sworcery EP"
	"installdir"		"Superbrothers Sword & Sworcery EP"
}
"#;
        assert_eq!(
            parse_acf_installdir(acf).as_deref(),
            Some("Superbrothers Sword & Sworcery EP")
        );
    }

    #[test]
    fn parses_epic_manifest_item() {
        let matching = r#"{
            "DisplayName": "Superbrothers: Sword & Sworcery EP",
            "AppName": "SomeEpicAppCode",
            "LaunchExecutable": "swordandsworcery_pc.exe",
            "InstallLocation": "C:\\Program Files\\Epic Games\\SuperbrothersSwordAndSworceryEP"
        }"#;
        assert_eq!(
            parse_epic_manifest_item(matching),
            Some(PathBuf::from(
                r"C:\Program Files\Epic Games\SuperbrothersSwordAndSworceryEP"
            ))
        );

        let other_game = r#"{
            "DisplayName": "Hades",
            "AppName": "Hades",
            "InstallLocation": "C:\\Program Files\\Epic Games\\Hades"
        }"#;
        assert_eq!(parse_epic_manifest_item(other_game), None);
    }

    #[test]
    fn parses_legendary_installed_json() {
        let json = r#"{
            "abc123": {
                "app_name": "abc123",
                "title": "Superbrothers: Sword & Sworcery EP",
                "executable": "swordandsworcery_pc.exe",
                "install_path": "/home/deck/Games/Heroic/SuperbrothersSwordAndSworceryEP"
            },
            "other": {
                "app_name": "other",
                "title": "Celeste",
                "install_path": "/home/deck/Games/Heroic/Celeste"
            }
        }"#;
        assert_eq!(
            parse_legendary_installed_json(json),
            vec![PathBuf::from(
                "/home/deck/Games/Heroic/SuperbrothersSwordAndSworceryEP"
            )]
        );
    }

    #[test]
    fn parses_lutris_game_yml() {
        let yml = r#"
game:
  exe: /home/user/Games/sworcery/swordandsworcery_pc.exe
  working_dir: /home/user/Games/sworcery
"#;
        let dirs = parse_lutris_game_yml("superbrothers-sword-and-sworcery-ep.yml", yml);
        assert!(dirs.contains(&PathBuf::from("/home/user/Games/sworcery")));
    }

    #[test]
    fn parses_windows_reg_query_output() {
        let out = r#"
HKEY_CURRENT_USER\Software\Valve\Steam
    SteamPath    REG_SZ    c:/program files (x86)/steam
    Language    REG_SZ    english
"#;
        assert_eq!(
            parse_reg_query_value(out, "SteamPath").as_deref(),
            Some("c:/program files (x86)/steam")
        );

        let search_out = r#"
HKEY_LOCAL_MACHINE\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Sworcery_is1
    DisplayName    REG_SZ    Superbrothers: Sword & Sworcery EP

End of search: 1 match(es) found.
"#;
        assert_eq!(
            parse_reg_matching_subkeys(search_out),
            vec![r"HKEY_LOCAL_MACHINE\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Sworcery_is1"]
        );
    }

    #[test]
    fn resolves_game_folder_layouts() {
        let root = make_temp_dir("layouts");

        // 1. Direct root layout (legacy)
        let legacy = root.join("legacy");
        fs::create_dir_all(&legacy).unwrap();
        fs::write(legacy.join("sworcery.dat"), b"test").unwrap();
        assert_eq!(resolve_game_folder(&legacy), Some(legacy.clone()));
        assert_eq!(
            resolve_game_folder(&legacy.join("sworcery.dat")),
            Some(legacy.clone())
        );

        // 2. Windows / Linux Refresh (`res/sworcery.dat`)
        let refresh = root.join("refresh");
        fs::create_dir_all(refresh.join("res")).unwrap();
        fs::write(refresh.join("swordandsworcery_pc.exe"), b"exe").unwrap();
        fs::write(refresh.join("res/sworcery.dat"), b"test").unwrap();
        assert_eq!(resolve_game_folder(&refresh), Some(refresh.join("res")));
        assert_eq!(
            resolve_game_folder(&refresh.join("res")),
            Some(refresh.join("res"))
        );

        // 3. macOS Steam Refresh (nested `.app/Contents/Resources/Game`)
        let mac_steam = root.join("mac_steam");
        let mac_game_dir = mac_steam.join("swordandsworcery_pc.app/Contents/Resources/Game");
        fs::create_dir_all(&mac_game_dir).unwrap();
        fs::write(mac_game_dir.join("sworcery.dat"), b"test").unwrap();
        assert_eq!(resolve_game_folder(&mac_steam), Some(mac_game_dir.clone()));
        assert_eq!(
            resolve_game_folder(&mac_steam.join("swordandsworcery_pc.app")),
            Some(mac_game_dir)
        );

        // 4. macOS App Store / Humble (`Contents/Resources/res`)
        let mac_app = root.join("Superbrothers Sword & Sworcery EP.app");
        let mac_res = mac_app.join("Contents/Resources/res");
        fs::create_dir_all(&mac_res).unwrap();
        fs::write(mac_res.join("sworcery.dat"), b"test").unwrap();
        assert_eq!(resolve_game_folder(&mac_app), Some(mac_res));

        // 5. Rejects folder with only executable and no sworcery.dat
        let invalid = root.join("invalid");
        fs::create_dir_all(&invalid).unwrap();
        fs::write(invalid.join("swordandsworcery_pc.exe"), b"exe").unwrap();
        assert_eq!(resolve_game_folder(&invalid), None);

        let _ = fs::remove_dir_all(&root);
    }
}
