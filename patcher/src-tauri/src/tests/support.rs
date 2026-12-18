use std::fs;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::{SystemTime, UNIX_EPOCH};

static COUNTER: AtomicUsize = AtomicUsize::new(0);

/// RAII temporary directory that automatically cleans itself up when dropped,
/// even if a test assertion panics.
pub(super) struct TempDir {
    path: PathBuf,
}

impl TempDir {
    pub(super) fn new(label: &str) -> Self {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let seq = COUNTER.fetch_add(1, Ordering::Relaxed);
        let path = std::env::temp_dir().join(format!(
            "sworcery_patcher_test_{}_{}_{}_{}",
            label,
            std::process::id(),
            nanos,
            seq
        ));
        fs::create_dir_all(&path).expect("failed to create temp test directory");
        Self { path }
    }

    pub(super) fn path(&self) -> &Path {
        &self.path
    }
}

impl Drop for TempDir {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.path);
    }
}

use crate::pkzip_merge::{encode_patch_locale_comment, encode_patch_metadata_comment};

/// Builds a minimal valid PKZIP archive in memory from `(path, raw_payload, crc32)` tuples
/// for deterministic unit testing without external binary dependencies.
pub(super) fn build_synthetic_pkzip(entries: &[(&str, &[u8], u32)]) -> Vec<u8> {
    build_synthetic_pkzip_with_comment(entries, b"")
}

/// Builds a minimal valid PKZIP archive stamped with `sworcery-l10n:locale=<locale>`.
pub(super) fn build_synthetic_locale_bundle(
    locale: &str,
    entries: &[(&str, &[u8], u32)],
) -> Vec<u8> {
    let comment = encode_patch_locale_comment(locale);
    build_synthetic_pkzip_with_comment(entries, &comment)
}

/// Builds a minimal valid PKZIP archive stamped with `sworcery-l10n:locale=<locale>[;version=<ver>]`.
pub(super) fn build_synthetic_versioned_bundle(
    locale: &str,
    version: Option<&str>,
    entries: &[(&str, &[u8], u32)],
) -> Vec<u8> {
    let comment = encode_patch_metadata_comment(locale, version);
    build_synthetic_pkzip_with_comment(entries, &comment)
}

pub(super) fn build_synthetic_pkzip_with_comment(
    entries: &[(&str, &[u8], u32)],
    comment: &[u8],
) -> Vec<u8> {
    let mut out = Vec::new();
    let mut cd = Vec::new();

    for &(name, payload, crc) in entries {
        let lfh_offset = out.len() as u32;
        let name_bytes = name.as_bytes();
        let name_len = name_bytes.len() as u16;
        let size = payload.len() as u32;

        // Local File Header (30 bytes + filename + payload)
        out.extend_from_slice(&0x0403_4B50u32.to_le_bytes());
        out.extend_from_slice(&20u16.to_le_bytes());
        out.extend_from_slice(&1u16.to_le_bytes()); // bit 0 = ZipCrypto
        out.extend_from_slice(&8u16.to_le_bytes()); // Deflate
        out.extend_from_slice(&0u16.to_le_bytes());
        out.extend_from_slice(&0u16.to_le_bytes());
        out.extend_from_slice(&crc.to_le_bytes());
        out.extend_from_slice(&size.to_le_bytes());
        out.extend_from_slice(&size.to_le_bytes());
        out.extend_from_slice(&name_len.to_le_bytes());
        out.extend_from_slice(&0u16.to_le_bytes());
        out.extend_from_slice(name_bytes);
        out.extend_from_slice(payload);

        // Central Directory Header (46 bytes + filename)
        cd.extend_from_slice(&0x0201_4B50u32.to_le_bytes());
        cd.extend_from_slice(&20u16.to_le_bytes());
        cd.extend_from_slice(&20u16.to_le_bytes());
        cd.extend_from_slice(&1u16.to_le_bytes());
        cd.extend_from_slice(&8u16.to_le_bytes());
        cd.extend_from_slice(&0u16.to_le_bytes());
        cd.extend_from_slice(&0u16.to_le_bytes());
        cd.extend_from_slice(&crc.to_le_bytes());
        cd.extend_from_slice(&size.to_le_bytes());
        cd.extend_from_slice(&size.to_le_bytes());
        cd.extend_from_slice(&name_len.to_le_bytes());
        cd.extend_from_slice(&0u16.to_le_bytes());
        cd.extend_from_slice(&0u16.to_le_bytes());
        cd.extend_from_slice(&0u16.to_le_bytes());
        cd.extend_from_slice(&0u16.to_le_bytes());
        cd.extend_from_slice(&0u32.to_le_bytes());
        cd.extend_from_slice(&lfh_offset.to_le_bytes());
        cd.extend_from_slice(name_bytes);
    }

    let cd_offset = out.len() as u32;
    let cd_size = cd.len() as u32;
    let count = entries.len() as u16;
    let comment_len = comment.len() as u16;
    out.extend_from_slice(&cd);

    // End of Central Directory (22 bytes + optional comment)
    out.extend_from_slice(&0x0605_4B50u32.to_le_bytes());
    out.extend_from_slice(&0u16.to_le_bytes());
    out.extend_from_slice(&0u16.to_le_bytes());
    out.extend_from_slice(&count.to_le_bytes());
    out.extend_from_slice(&count.to_le_bytes());
    out.extend_from_slice(&cd_size.to_le_bytes());
    out.extend_from_slice(&cd_offset.to_le_bytes());
    out.extend_from_slice(&comment_len.to_le_bytes());
    out.extend_from_slice(comment);

    out
}
