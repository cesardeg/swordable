use std::fs;
use std::io::ErrorKind;
use std::path::{Path, PathBuf};
use tauri::path::BaseDirectory;
use tauri::Manager;

use crate::discovery::{self, DetectedInstallation};

pub(crate) const TRANSLATION_FILES: &[&str] = &["sworcery.dat"];
pub(crate) const OPTIONAL_FILES: &[&str] = &["sworcery.dat.cat"];
pub(crate) const BACKUP_SUFFIX: &str = ".bak";

// ---------------------------------------------------------------------------
// Pure Business Logic (framework-independent, directly testable with `&Path`)
// ---------------------------------------------------------------------------

pub(crate) fn backup_path_for(dest: &Path) -> PathBuf {
    let mut backup = dest.to_path_buf();
    let ext = dest.extension().unwrap_or_default().to_string_lossy();
    backup.set_extension(format!("{}{}", ext, BACKUP_SUFFIX));
    backup
}

pub(crate) fn validate_game_path(path: &Path) -> Result<PathBuf, String> {
    if !path.exists() {
        return Err(format!("Folder does not exist: {}", path.display()));
    }
    discovery::resolve_game_folder(path).ok_or_else(|| {
        "This doesn't look like the Sworcery game folder (sworcery.dat not found).".into()
    })
}

pub(crate) fn format_io_error(err: std::io::Error, target: &Path) -> String {
    if err.kind() == ErrorKind::PermissionDenied {
        format!(
            "Permission denied writing to {} (system or App Store installs may require elevated permissions or cannot be modified in place): {}",
            target.display(),
            err
        )
    } else {
        err.to_string()
    }
}

pub(crate) fn check_patch_status_at(game_path: &Path) -> Result<bool, String> {
    let game_dir = validate_game_path(game_path)?;

    for filename in TRANSLATION_FILES {
        let dest = game_dir.join(filename);
        if backup_path_for(&dest).exists() {
            return Ok(true);
        }
    }
    Ok(false)
}

pub(crate) fn install_patch_from_dir(game_path: &Path, src_dir: &Path) -> Result<(), String> {
    let game_dir = validate_game_path(game_path)?;

    if !src_dir.exists() {
        return Err(format!(
            "Translation source not found: {}",
            src_dir.display()
        ));
    }

    // Pre-validate required source files before touching any game files
    for filename in TRANSLATION_FILES {
        if !src_dir.join(filename).is_file() {
            return Err(format!("Missing translation file: {}", filename));
        }
    }

    for file_list in &[TRANSLATION_FILES, OPTIONAL_FILES] {
        for filename in *file_list {
            let src = src_dir.join(filename);
            if !src.is_file() {
                continue;
            }

            let dest = game_dir.join(filename);
            let backup = backup_path_for(&dest);

            // Preserve the original vanilla backup across reinstalls/updates
            if dest.exists() && !backup.exists() {
                fs::copy(&dest, &backup).map_err(|e| format_io_error(e, &backup))?;
            }

            fs::copy(&src, &dest).map_err(|e| format_io_error(e, &dest))?;
        }
    }

    Ok(())
}

pub(crate) fn remove_patch_at(game_path: &Path) -> Result<(), String> {
    let game_dir = validate_game_path(game_path)?;
    let mut restored = 0;

    for file_list in &[TRANSLATION_FILES, OPTIONAL_FILES] {
        for filename in *file_list {
            let dest = game_dir.join(filename);
            let backup = backup_path_for(&dest);

            if backup.exists() {
                fs::copy(&backup, &dest).map_err(|e| format_io_error(e, &dest))?;
                fs::remove_file(&backup).map_err(|e| format_io_error(e, &backup))?;
                if *file_list == TRANSLATION_FILES {
                    restored += 1;
                }
            }
        }
    }

    if restored == 0 {
        return Err("No backup files found — translation may not be installed.".into());
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// Tauri IPC Adapters
// ---------------------------------------------------------------------------

fn resolve_assets_dir(app_handle: &tauri::AppHandle) -> Result<PathBuf, String> {
    let resource_dir = app_handle
        .path()
        .resolve("assets", BaseDirectory::Resource)
        .map_err(|e| format!("Could not resolve resources: {}", e))?;

    if resource_dir.exists() {
        return Ok(resource_dir);
    }

    // In `tauri dev`, resources are not bundled into `target/debug/assets`; fall back to `src-tauri/assets`.
    #[cfg(debug_assertions)]
    {
        let dev_assets = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("assets");
        if dev_assets.exists() {
            return Ok(dev_assets);
        }
    }

    Err(format!(
        "Translation source not found: {}",
        resource_dir.display()
    ))
}

#[tauri::command]
pub fn detect_path() -> Option<String> {
    discovery::detect_first_path()
}

#[tauri::command]
pub fn detect_all_paths() -> Vec<DetectedInstallation> {
    discovery::detect_all_installations()
}

#[tauri::command]
pub fn resolve_path(path: String) -> Option<String> {
    discovery::canonical_game_path(Path::new(&path)).map(|p| p.to_string_lossy().into_owned())
}

#[tauri::command]
pub fn check_patch_status(path: String) -> Result<bool, String> {
    check_patch_status_at(Path::new(&path))
}

#[tauri::command]
pub fn install_patch(app_handle: tauri::AppHandle, path: String) -> Result<(), String> {
    let src_dir = resolve_assets_dir(&app_handle)?;
    install_patch_from_dir(Path::new(&path), &src_dir)
}

#[tauri::command]
pub fn remove_patch(path: String) -> Result<(), String> {
    remove_patch_at(Path::new(&path))
}
