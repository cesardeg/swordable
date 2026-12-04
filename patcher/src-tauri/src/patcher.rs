use std::fs;
use std::io::ErrorKind;
use std::path::{Path, PathBuf};
use tauri::path::BaseDirectory;
use tauri::Manager;

use crate::discovery::{self, DetectedInstallation};

const TRANSLATION_FILES: &[&str] = &["sworcery.dat"];
const OPTIONAL_FILES: &[&str] = &["sworcery.dat.cat"];
const BACKUP_SUFFIX: &str = ".bak";

fn validate(path: &str) -> Result<PathBuf, String> {
    let p = Path::new(path);
    if !p.exists() {
        return Err(format!("Folder does not exist: {}", path));
    }
    discovery::resolve_game_folder(p).ok_or_else(|| {
        "This doesn't look like the Sworcery game folder (sworcery.dat not found).".into()
    })
}

fn format_io_error(err: std::io::Error, target: &Path) -> String {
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

#[tauri::command]
pub fn detect_path() -> Option<String> {
    discovery::detect_first_path()
}

#[tauri::command]
pub fn detect_all_paths() -> Vec<DetectedInstallation> {
    discovery::detect_all_installations()
}

#[tauri::command]
pub fn check_patch_status(path: String) -> Result<bool, String> {
    let game_dir = validate(&path)?;
    
    for filename in TRANSLATION_FILES {
        let dest = game_dir.join(filename);
        let mut backup = dest.clone();
        backup.set_extension(format!("{}{}", dest.extension().unwrap_or_default().to_string_lossy(), BACKUP_SUFFIX));
        if backup.exists() {
            return Ok(true);
        }
    }
    Ok(false)
}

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
pub fn install_patch(app_handle: tauri::AppHandle, path: String) -> Result<(), String> {
    let game_dir = validate(&path)?;

    let src_dir = resolve_assets_dir(&app_handle)?;

    for file_list in &[TRANSLATION_FILES, OPTIONAL_FILES] {
        for filename in *file_list {
            let src = src_dir.join(filename);
            let dest = game_dir.join(filename);

            let is_required = *file_list == TRANSLATION_FILES;
            
            if is_required && !src.exists() {
                return Err(format!("Missing translation file: {}", filename));
            }
            if !src.exists() {
                continue;
            }

            let mut backup = dest.clone();
            backup.set_extension(format!("{}{}", dest.extension().unwrap_or_default().to_string_lossy(), BACKUP_SUFFIX));
            if dest.exists() && !backup.exists() {
                fs::copy(&dest, &backup).map_err(|e| format_io_error(e, &backup))?;
            }

            fs::copy(&src, &dest).map_err(|e| format_io_error(e, &dest))?;
        }
    }
    Ok(())
}

#[tauri::command]
pub fn remove_patch(path: String) -> Result<(), String> {
    let game_dir = validate(&path)?;
    let mut restored = 0;

    for file_list in &[TRANSLATION_FILES, OPTIONAL_FILES] {
        for filename in *file_list {
            let dest = game_dir.join(filename);
            let mut backup = dest.clone();
            backup.set_extension(format!("{}{}", dest.extension().unwrap_or_default().to_string_lossy(), BACKUP_SUFFIX));

            if backup.exists() {
                fs::copy(&backup, &dest).map_err(|e| format_io_error(e, &dest))?;
                fs::remove_file(&backup).unwrap_or_default();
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
