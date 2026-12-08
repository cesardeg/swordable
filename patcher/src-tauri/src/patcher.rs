use std::fs;
use std::io::ErrorKind;
use std::path::{Path, PathBuf};

use crate::discovery::{self, DetectedInstallation};
use crate::pkzip_merge;

mod embedded {
    include!(concat!(env!("OUT_DIR"), "/embedded_assets.rs"));
}

pub(crate) const DATA_FILE: &str = "sworcery.dat";
pub(crate) const CATALOG_FILE: &str = "sworcery.dat.cat";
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
    let dat_dest = game_dir.join(DATA_FILE);
    Ok(backup_path_for(&dat_dest).exists())
}

/// Applies a pre-encrypted PKZIP patch bundle (`sworcery.patch.zip`) directly onto the user's
/// installed `sworcery.dat` without requiring `SWORCERY_PASSWORD` or redistributing game assets.
///
/// Always merges against `sworcery.dat.bak` when a vanilla backup already exists so updates
/// (v1 -> v2) start from a clean unpatched archive and preserve the original backup.
pub(crate) fn install_patch_from_bundle(
    game_path: &Path,
    patch_zip_bytes: &[u8],
) -> Result<(), String> {
    let game_dir = validate_game_path(game_path)?;

    if patch_zip_bytes.is_empty() {
        return Err("Missing translation patch bundle: sworcery.patch.zip".into());
    }

    let dat_dest = game_dir.join(DATA_FILE);
    let dat_backup = backup_path_for(&dat_dest);
    let cat_dest = game_dir.join(CATALOG_FILE);
    let cat_backup = backup_path_for(&cat_dest);

    let base_dat_source = if dat_backup.is_file() {
        &dat_backup
    } else {
        &dat_dest
    };
    let vanilla_dat_bytes =
        fs::read(base_dat_source).map_err(|e| format_io_error(e, base_dat_source))?;

    // Perform raw PKZIP splice and .cat index generation in memory before mutating disk files
    let merged_dat = pkzip_merge::merge_pkzip_entries(&vanilla_dat_bytes, patch_zip_bytes)?;
    let merged_cat = pkzip_merge::build_catalog_bytes(&merged_dat)?;

    if !dat_backup.exists() {
        fs::copy(&dat_dest, &dat_backup).map_err(|e| format_io_error(e, &dat_backup))?;
        if cat_dest.exists() && !cat_backup.exists() {
            fs::copy(&cat_dest, &cat_backup).map_err(|e| format_io_error(e, &cat_backup))?;
        }
    }

    fs::write(&dat_dest, &merged_dat).map_err(|e| format_io_error(e, &dat_dest))?;
    fs::write(&cat_dest, &merged_cat).map_err(|e| format_io_error(e, &cat_dest))?;

    Ok(())
}

pub(crate) fn remove_patch_at(game_path: &Path) -> Result<(), String> {
    let game_dir = validate_game_path(game_path)?;

    let dat_dest = game_dir.join(DATA_FILE);
    let dat_backup = backup_path_for(&dat_dest);
    if !dat_backup.exists() {
        return Err("No backup files found — translation may not be installed.".into());
    }

    fs::copy(&dat_backup, &dat_dest).map_err(|e| format_io_error(e, &dat_dest))?;
    fs::remove_file(&dat_backup).map_err(|e| format_io_error(e, &dat_backup))?;

    let cat_dest = game_dir.join(CATALOG_FILE);
    let cat_backup = backup_path_for(&cat_dest);
    if cat_backup.exists() {
        fs::copy(&cat_backup, &cat_dest).map_err(|e| format_io_error(e, &cat_dest))?;
        fs::remove_file(&cat_backup).map_err(|e| format_io_error(e, &cat_backup))?;
    } else if cat_dest.exists() {
        // If no `.cat` existed before patching, re-index `.cat` from restored vanilla `.dat`
        if let Ok(restored_dat) = fs::read(&dat_dest) {
            if let Ok(fresh_cat) = pkzip_merge::build_catalog_bytes(&restored_dat) {
                let _ = fs::write(&cat_dest, fresh_cat);
            }
        }
    }

    Ok(())
}

// ---------------------------------------------------------------------------
// Tauri IPC Adapters
// ---------------------------------------------------------------------------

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

pub(crate) fn embedded_patch_bundle() -> Option<&'static [u8]> {
    embedded::EMBEDDED_PATCH_BUNDLE
}

#[tauri::command]
pub fn install_patch(path: String) -> Result<(), String> {
    let bundle_bytes = embedded_patch_bundle().ok_or_else(|| {
        "Embedded translation bundle not found — run `npm run copy:es` or `npm run copy:pt` before building."
            .to_string()
    })?;
    install_patch_from_bundle(Path::new(&path), bundle_bytes)
}

#[tauri::command]
pub fn remove_patch(path: String) -> Result<(), String> {
    remove_patch_at(Path::new(&path))
}
