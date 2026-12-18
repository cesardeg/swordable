use std::fmt;
use std::fs::{self, OpenOptions};
use std::io::{ErrorKind, Write};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicUsize, Ordering};

use crate::discovery::{self, DetectedInstallation};
use crate::pkzip_merge::{self, PkzipTailSummary};

mod embedded {
    include!(concat!(env!("OUT_DIR"), "/embedded_assets.rs"));
}

pub(crate) const DATA_FILE: &str = "sworcery.dat";
pub(crate) const CATALOG_FILE: &str = "sworcery.dat.cat";
pub(crate) const BACKUP_SUFFIX: &str = ".bak";

static TEMP_FILE_SEQ: AtomicUsize = AtomicUsize::new(0);

#[derive(Debug, Clone, Copy, PartialEq, Eq, serde::Serialize)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum PatchBackendErrorCode {
    PermissionDenied,
    InvalidGamePath,
    BackupNotFound,
    BundleMissing,
    ArchiveCorrupt,
    IoError,
}

#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize)]
pub struct PatchBackendError {
    pub code: PatchBackendErrorCode,
    pub message: String,
}

impl PatchBackendError {
    pub(crate) fn new(code: PatchBackendErrorCode, message: impl Into<String>) -> Self {
        Self {
            code,
            message: message.into(),
        }
    }

    pub(crate) fn archive_corrupt(message: impl Into<String>) -> Self {
        Self::new(PatchBackendErrorCode::ArchiveCorrupt, message)
    }
}

impl fmt::Display for PatchBackendError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.message)
    }
}

impl std::error::Error for PatchBackendError {}

#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize)]
pub struct PatchStatusReport {
    /// Whether the target locale of this patcher/bundle is active in `sworcery.dat`.
    /// False when unpatched OR when patched with a different language (cross-locale).
    pub installed: bool,
    /// Locale code currently active in `sworcery.dat` (e.g. `"es"`, `"pt"`), if detected.
    pub installed_locale: Option<String>,
    /// Target locale code of this patcher build / bundle (e.g. `"es"`, `"pt"`), if known.
    pub target_locale: Option<String>,
    /// Translation version currently stamped in `sworcery.dat` (e.g. `"1.0.0"`), if present.
    pub installed_version: Option<String>,
    /// Translation version carried by this patcher build / bundle (e.g. `"1.1.0"`), if known.
    pub target_version: Option<String>,
    /// True when the same target locale is already installed but with a different/unknown version
    /// compared to `target_version`.
    pub update_available: bool,
    /// True if `sworcery.dat` currently contains any localization patch rather than vanilla assets.
    pub has_any_patch: bool,
    /// True if `sworcery.dat.bak` exists on disk.
    pub has_backup: bool,
}

/// RAII staged temporary sibling file that guarantees fsync durability before atomic rename
/// and automatically removes the `.tmp` file on drop if uncommitted.
struct StagedTempFile {
    tmp_path: PathBuf,
    committed: bool,
}

impl StagedTempFile {
    fn stage_bytes(dest: &Path, bytes: &[u8]) -> Result<Self, PatchBackendError> {
        let parent = dest.parent().ok_or_else(|| {
            PatchBackendError::new(
                PatchBackendErrorCode::InvalidGamePath,
                format!("Invalid destination path: {}", dest.display()),
            )
        })?;
        let file_name = dest
            .file_name()
            .and_then(|n| n.to_str())
            .unwrap_or("sworcery");
        let pid = std::process::id();

        let (tmp_path, mut file) = loop {
            let seq = TEMP_FILE_SEQ.fetch_add(1, Ordering::Relaxed);
            let candidate = parent.join(format!(".{file_name}.tmp.{pid}.{seq}"));
            match OpenOptions::new()
                .write(true)
                .create_new(true)
                .open(&candidate)
            {
                Ok(f) => break (candidate, f),
                Err(e) if e.kind() == ErrorKind::AlreadyExists => continue,
                Err(e) => return Err(classify_io_error(e, dest)),
            }
        };

        let staged = Self {
            tmp_path,
            committed: false,
        };

        file.write_all(bytes)
            .and_then(|()| file.sync_all())
            .map_err(|e| classify_io_error(e, dest))?;
        drop(file);

        Ok(staged)
    }

    fn stage_copy_from(src: &Path, dest: &Path) -> Result<Self, PatchBackendError> {
        let bytes = fs::read(src).map_err(|e| classify_io_error(e, src))?;
        Self::stage_bytes(dest, &bytes)
    }

    fn commit(mut self, dest: &Path) -> Result<(), PatchBackendError> {
        fs::rename(&self.tmp_path, dest).map_err(|e| classify_io_error(e, dest))?;
        self.committed = true;
        Ok(())
    }
}

impl Drop for StagedTempFile {
    fn drop(&mut self) {
        if !self.committed {
            let _ = fs::remove_file(&self.tmp_path);
        }
    }
}

// ---------------------------------------------------------------------------
// Pure Business Logic (framework-independent, directly testable with `&Path`)
// ---------------------------------------------------------------------------

pub(crate) fn backup_path_for(dest: &Path) -> PathBuf {
    let mut backup = dest.to_path_buf();
    let ext = dest.extension().unwrap_or_default().to_string_lossy();
    backup.set_extension(format!("{}{}", ext, BACKUP_SUFFIX));
    backup
}

pub(crate) fn validate_game_path(path: &Path) -> Result<PathBuf, PatchBackendError> {
    if !path.exists() {
        return Err(PatchBackendError::new(
            PatchBackendErrorCode::InvalidGamePath,
            format!("Folder does not exist: {}", path.display()),
        ));
    }
    discovery::resolve_game_folder(path).ok_or_else(|| {
        PatchBackendError::new(
            PatchBackendErrorCode::InvalidGamePath,
            "This doesn't look like the Sworcery game folder (sworcery.dat not found).",
        )
    })
}

pub(crate) fn is_os_permission_denied(err: &std::io::Error) -> bool {
    err.kind() == ErrorKind::PermissionDenied || matches!(err.raw_os_error(), Some(5 | 13))
}

pub(crate) fn classify_io_error(err: std::io::Error, target: &Path) -> PatchBackendError {
    if is_os_permission_denied(&err) {
        PatchBackendError::new(
            PatchBackendErrorCode::PermissionDenied,
            format!(
                "Permission denied writing to {} (system or App Store installs may require elevated permissions or cannot be modified in place): {}",
                target.display(),
                err
            ),
        )
    } else {
        PatchBackendError::new(PatchBackendErrorCode::IoError, err.to_string())
    }
}

#[cfg(test)]
pub(crate) fn format_io_error(err: std::io::Error, target: &Path) -> String {
    classify_io_error(err, target).message
}

fn is_localization_entry_path(lower_key: &str) -> bool {
    lower_key.starts_with("locales/") || lower_key.starts_with("fonts/")
}

fn archive_contains_all_bundle_entries(
    dat: &PkzipTailSummary,
    bundle: &PkzipTailSummary,
) -> bool {
    !bundle.entries.is_empty()
        && bundle
            .entries
            .iter()
            .all(|entry| dat.entries.binary_search(entry).is_ok())
}

fn is_localization_only_diff(dat: &PkzipTailSummary, bak: &PkzipTailSummary) -> bool {
    if dat.entries == bak.entries {
        return false;
    }
    let dat_non_l10n = dat
        .entries
        .iter()
        .filter(|(k, _, _)| !is_localization_entry_path(k));
    let bak_non_l10n = bak
        .entries
        .iter()
        .filter(|(k, _, _)| !is_localization_entry_path(k));
    dat_non_l10n.eq(bak_non_l10n)
}

/// Inspects `sworcery.dat` (and `sworcery.dat.bak` if present) to determine the exact active
/// patch language, detecting Steam/Epic file verification overwrites as well as cross-locale
/// installations (e.g. Spanish installed when opening the Portuguese patcher, or vice versa).
pub(crate) fn inspect_patch_status_with(
    game_path: &Path,
    active_bundle: Option<&[u8]>,
    target_locale_hint: Option<&str>,
) -> Result<PatchStatusReport, PatchBackendError> {
    inspect_patch_status_full(game_path, active_bundle, target_locale_hint, None)
}

pub(crate) fn inspect_patch_status_full(
    game_path: &Path,
    active_bundle: Option<&[u8]>,
    target_locale_hint: Option<&str>,
    target_version_hint: Option<&str>,
) -> Result<PatchStatusReport, PatchBackendError> {
    let game_dir = validate_game_path(game_path)?;
    let dat_dest = game_dir.join(DATA_FILE);
    let dat_backup = backup_path_for(&dat_dest);
    let has_backup = dat_backup.is_file();

    let dat_summary =
        pkzip_merge::read_pkzip_tail_summary(&dat_dest).map_err(PatchBackendError::archive_corrupt)?;
    let bak_summary = if has_backup {
        pkzip_merge::read_pkzip_tail_summary(&dat_backup).ok()
    } else {
        None
    };

    let bundle_summary = active_bundle
        .filter(|b| !b.is_empty())
        .and_then(|b| pkzip_merge::summarize_pkzip_bytes(b).ok());

    let target_locale = bundle_summary
        .as_ref()
        .and_then(|s| s.locale.clone())
        .or_else(|| {
            target_locale_hint
                .map(|s| s.trim().to_lowercase())
                .filter(|s| !s.is_empty())
        });

    let target_version = bundle_summary
        .as_ref()
        .and_then(|s| s.version.clone())
        .or_else(|| target_version_hint.and_then(pkzip_merge::normalize_patch_version));

    let installed_version = dat_summary.version.clone();

    let (installed_locale, has_any_patch) = if let Some(ref loc) = dat_summary.locale {
        (Some(loc.clone()), true)
    } else {
        let matches_active_bundle = bundle_summary
            .as_ref()
            .map(|b| archive_contains_all_bundle_entries(&dat_summary, b))
            .unwrap_or(false)
            && bak_summary
                .as_ref()
                .map(|bak| dat_summary.entries != bak.entries)
                .unwrap_or(true);

        if matches_active_bundle {
            (target_locale.clone(), true)
        } else if let Some(ref bak) = bak_summary {
            if is_localization_only_diff(&dat_summary, bak) {
                (None, true)
            } else {
                (None, false)
            }
        } else {
            (None, false)
        }
    };

    let installed = match (&installed_locale, &target_locale) {
        // Cross-locale check: only true when installed language matches target patcher language.
        (Some(inst), Some(target)) => inst.eq_ignore_ascii_case(target),
        (Some(_), None) => true,
        (None, Some(_)) => false,
        (None, None) => has_any_patch,
    };

    let update_available = if installed {
        match (&installed_version, &target_version) {
            (Some(inst), Some(target)) => !inst.eq_ignore_ascii_case(target),
            (None, Some(_)) => true,
            _ => false,
        }
    } else {
        false
    };

    Ok(PatchStatusReport {
        installed,
        installed_locale,
        target_locale,
        installed_version,
        target_version,
        update_available,
        has_any_patch,
        has_backup,
    })
}

#[cfg(test)]
pub(crate) fn check_patch_status_at(game_path: &Path) -> Result<bool, PatchBackendError> {
    inspect_patch_status_with(game_path, None, None).map(|report| report.installed)
}

/// Applies a pre-encrypted PKZIP patch bundle (`sworcery.patch.zip`) directly onto the user's
/// installed `sworcery.dat` without requiring `SWORCERY_PASSWORD` or redistributing game assets.
///
/// - Merges against `sworcery.dat.bak` whenever a clean vanilla backup exists and `sworcery.dat`
///   currently holds an active patch (same-locale v1->v2 update OR cross-locale ES<->PT switch).
/// - Refreshes `sworcery.dat.bak` from `sworcery.dat` if Steam/Epic restored or updated
///   `sworcery.dat` back to vanilla while leaving an old `.bak` behind.
/// - Stages all disk writes via fsynced temporary sibling files and commits via atomic `rename`.
pub(crate) fn install_patch_from_bundle(
    game_path: &Path,
    patch_zip_bytes: &[u8],
) -> Result<(), PatchBackendError> {
    let game_dir = validate_game_path(game_path)?;

    if patch_zip_bytes.is_empty() {
        return Err(PatchBackendError::new(
            PatchBackendErrorCode::BundleMissing,
            "Missing translation patch bundle: sworcery.patch.zip",
        ));
    }

    let dat_dest = game_dir.join(DATA_FILE);
    let dat_backup = backup_path_for(&dat_dest);
    let cat_dest = game_dir.join(CATALOG_FILE);
    let cat_backup = backup_path_for(&cat_dest);

    let current = inspect_patch_status_with(&game_dir, Some(patch_zip_bytes), None)?;
    let reuse_existing_backup = current.has_backup
        && current.has_any_patch
        && pkzip_merge::read_pkzip_tail_summary(&dat_backup)
            .map(|bak| bak.locale.is_none())
            .unwrap_or(false);

    let base_dat_source = if reuse_existing_backup {
        &dat_backup
    } else {
        &dat_dest
    };
    let vanilla_dat_bytes =
        fs::read(base_dat_source).map_err(|e| classify_io_error(e, base_dat_source))?;

    // 1. Perform raw PKZIP splice and .cat index generation in memory before mutating disk files
    let merged_dat = pkzip_merge::merge_pkzip_entries(&vanilla_dat_bytes, patch_zip_bytes)
        .map_err(PatchBackendError::archive_corrupt)?;
    let merged_cat =
        pkzip_merge::build_catalog_bytes(&merged_dat).map_err(PatchBackendError::archive_corrupt)?;

    // 2. Stage both output files on disk (fsynced) before touching live game files or backups
    let staged_dat = StagedTempFile::stage_bytes(&dat_dest, &merged_dat)?;
    let staged_cat = StagedTempFile::stage_bytes(&cat_dest, &merged_cat)?;

    // 3. Create or refresh `.bak` atomically when starting from an unpatched `sworcery.dat`
    if !reuse_existing_backup {
        let staged_dat_bak = StagedTempFile::stage_bytes(&dat_backup, &vanilla_dat_bytes)?;
        let staged_cat_bak = if cat_dest.is_file() {
            Some(StagedTempFile::stage_copy_from(&cat_dest, &cat_backup)?)
        } else {
            None
        };

        staged_dat_bak.commit(&dat_backup)?;
        if let Some(cat_bak) = staged_cat_bak {
            cat_bak.commit(&cat_backup)?;
        } else if cat_backup.exists() {
            let _ = fs::remove_file(&cat_backup);
        }
    }

    // 4. Atomically swap staged `.dat` and `.cat` into place
    staged_dat.commit(&dat_dest)?;
    if let Err(cat_err) = staged_cat.commit(&cat_dest) {
        // Best-effort rollback of `sworcery.dat` from `.bak` if `.cat` rename failed
        if let Ok(rollback_dat) = StagedTempFile::stage_copy_from(&dat_backup, &dat_dest) {
            let _ = rollback_dat.commit(&dat_dest);
        }
        return Err(cat_err);
    }

    Ok(())
}

pub(crate) fn remove_patch_at(game_path: &Path) -> Result<(), PatchBackendError> {
    let game_dir = validate_game_path(game_path)?;

    let dat_dest = game_dir.join(DATA_FILE);
    let dat_backup = backup_path_for(&dat_dest);
    if !dat_backup.is_file() {
        return Err(PatchBackendError::new(
            PatchBackendErrorCode::BackupNotFound,
            "No backup files found — translation may not be installed.",
        ));
    }

    let cat_dest = game_dir.join(CATALOG_FILE);
    let cat_backup = backup_path_for(&cat_dest);

    let restored_dat_bytes = fs::read(&dat_backup).map_err(|e| classify_io_error(e, &dat_backup))?;
    let staged_dat = StagedTempFile::stage_bytes(&dat_dest, &restored_dat_bytes)?;

    let staged_cat = if cat_backup.is_file() {
        Some(StagedTempFile::stage_copy_from(&cat_backup, &cat_dest)?)
    } else if cat_dest.exists() {
        // If no `.cat` existed before patching, regenerate `.cat` from restored vanilla `.dat`
        let fresh_cat = pkzip_merge::build_catalog_bytes(&restored_dat_bytes)
            .map_err(PatchBackendError::archive_corrupt)?;
        Some(StagedTempFile::stage_bytes(&cat_dest, &fresh_cat)?)
    } else {
        None
    };

    staged_dat.commit(&dat_dest)?;
    if let Some(cat_tmp) = staged_cat {
        cat_tmp.commit(&cat_dest)?;
    }

    fs::remove_file(&dat_backup).map_err(|e| classify_io_error(e, &dat_backup))?;
    if cat_backup.exists() {
        fs::remove_file(&cat_backup).map_err(|e| classify_io_error(e, &cat_backup))?;
    }

    Ok(())
}

// ---------------------------------------------------------------------------
// Tauri IPC Adapters
// ---------------------------------------------------------------------------

#[tauri::command]
pub fn detect_all_paths() -> Vec<DetectedInstallation> {
    discovery::detect_all_installations()
}

#[tauri::command]
pub fn resolve_path(path: String) -> Option<String> {
    discovery::canonical_game_path(Path::new(&path)).map(|p| p.to_string_lossy().into_owned())
}

pub(crate) fn embedded_patch_bundle() -> Option<&'static [u8]> {
    embedded::EMBEDDED_PATCH_BUNDLE
}

pub(crate) fn embedded_build_locale() -> Option<&'static str> {
    embedded::EMBEDDED_BUILD_LOCALE
}

pub(crate) fn embedded_build_version() -> Option<&'static str> {
    embedded::EMBEDDED_BUILD_VERSION
}

#[tauri::command]
pub fn check_patch_status(path: String) -> Result<PatchStatusReport, PatchBackendError> {
    inspect_patch_status_full(
        Path::new(&path),
        embedded_patch_bundle(),
        embedded_build_locale(),
        embedded_build_version(),
    )
}

#[tauri::command]
pub fn install_patch(path: String) -> Result<(), PatchBackendError> {
    let bundle_bytes = embedded_patch_bundle().ok_or_else(|| {
        PatchBackendError::new(
            PatchBackendErrorCode::BundleMissing,
            "Embedded translation bundle not found — run `npm run copy -- <locale>` before building.",
        )
    })?;
    install_patch_from_bundle(Path::new(&path), bundle_bytes)
}

#[tauri::command]
pub fn remove_patch(path: String) -> Result<(), PatchBackendError> {
    remove_patch_at(Path::new(&path))
}
