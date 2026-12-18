//! Passwordless raw PKZIP entry merger and `sworcery.dat.cat` catalog builder.
//!
//! `sworcery.dat` is a standard PKZIP container (`PK\x03\x04`) where each individual entry is
//! compressed with `Deflate` and encrypted independently with PKWARE `ZipCrypto`. Because
//! `ZipCrypto` maintains no cross-entry state, pre-encrypted replacement entries produced at
//! CI/build time can be spliced directly into a user's existing `sworcery.dat` at the raw record
//! level without knowing `SWORCERY_PASSWORD` and without redistributing original game assets.

use std::borrow::Cow;
use std::collections::HashMap;
use std::fs::File;
use std::io::{Read, Seek, SeekFrom};
use std::path::Path;

const LOCAL_FILE_HEADER_SIG: u32 = 0x0403_4B50;
const CENTRAL_DIR_HEADER_SIG: u32 = 0x0201_4B50;
const EOCD_SIG: u32 = 0x0605_4B50;

const LOCAL_FILE_HEADER_FIXED_SIZE: usize = 30;
const CENTRAL_DIR_FIXED_SIZE: usize = 46;
const EOCD_FIXED_SIZE: usize = 22;
const EOCD_SEARCH_WINDOW: usize = 65_557; // 22-byte EOCD + max 65535-byte comment

const FLAG_DATA_DESCRIPTOR: u16 = 0x0008;

pub(crate) const PATCH_COMMENT_PREFIX: &str = "sworcery-l10n:locale=";

#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct PkzipTailSummary {
    pub(crate) locale: Option<String>,
    pub(crate) version: Option<String>,
    /// Sorted `(lowercased_normalized_path, crc32, uncompressed_size)` of all file entries.
    pub(crate) entries: Vec<(String, u32, u32)>,
}

pub(crate) fn normalize_patch_version(raw: &str) -> Option<String> {
    let trimmed = raw.trim();
    if trimmed.is_empty() {
        return None;
    }
    let normalized = trimmed
        .strip_prefix('v')
        .or_else(|| trimmed.strip_prefix('V'))
        .filter(|rest| !rest.is_empty())
        .unwrap_or(trimmed);
    if normalized.is_empty()
        || normalized
            .chars()
            .any(|c| c.is_whitespace() || c == ';' || !c.is_ascii())
    {
        return None;
    }
    Some(normalized.to_string())
}

#[cfg(test)]
pub(crate) fn encode_patch_locale_comment(locale: &str) -> Vec<u8> {
    format!("{PATCH_COMMENT_PREFIX}{}", locale.trim().to_lowercase()).into_bytes()
}

#[cfg(test)]
pub(crate) fn encode_patch_metadata_comment(locale: &str, version: Option<&str>) -> Vec<u8> {
    let norm_locale = locale.trim().to_lowercase();
    match version.and_then(normalize_patch_version) {
        Some(ver) => format!("{PATCH_COMMENT_PREFIX}{norm_locale};version={ver}").into_bytes(),
        None => format!("{PATCH_COMMENT_PREFIX}{norm_locale}").into_bytes(),
    }
}

pub(crate) fn parse_patch_metadata_comment(comment: &[u8]) -> (Option<String>, Option<String>) {
    let Ok(decoded) = std::str::from_utf8(comment) else {
        return (None, None);
    };
    let Some(rest) = decoded.trim().strip_prefix(PATCH_COMMENT_PREFIX) else {
        return (None, None);
    };
    let mut parts = rest.split(';');
    let code = parts.next().unwrap_or("").trim().to_lowercase();
    if code.is_empty() || code.chars().any(|c| c.is_whitespace() || !c.is_ascii()) {
        return (None, None);
    }

    let mut version: Option<String> = None;
    for part in parts {
        let token = part.trim();
        if let Some(rest_ver) = token
            .strip_prefix("version=")
            .or_else(|| token.strip_prefix("VERSION="))
        {
            version = normalize_patch_version(rest_ver);
            break;
        }
    }

    (Some(code), version)
}

#[cfg(test)]
pub(crate) fn parse_patch_locale_comment(comment: &[u8]) -> Option<String> {
    parse_patch_metadata_comment(comment).0
}

pub(crate) fn extract_archive_comment(bytes: &[u8]) -> Result<&[u8], String> {
    let eocd_pos = find_eocd_offset(bytes)?;
    Ok(&bytes[eocd_pos + EOCD_FIXED_SIZE..])
}

#[cfg(test)]
pub(crate) fn extract_archive_locale(bytes: &[u8]) -> Result<Option<String>, String> {
    let comment = extract_archive_comment(bytes)?;
    Ok(parse_patch_locale_comment(comment))
}

#[derive(Debug, Clone)]
struct RawZipEntry<'a> {
    lower_key: String,
    local_record: Cow<'a, [u8]>,
    central_header: Vec<u8>,
}

fn read_u16_le(buf: &[u8], offset: usize) -> Result<u16, String> {
    let bytes: [u8; 2] = buf
        .get(offset..offset + 2)
        .ok_or_else(|| format!("Unexpected EOF reading u16 at offset {offset}"))?
        .try_into()
        .map_err(|_| "Slice length mismatch reading u16".to_string())?;
    Ok(u16::from_le_bytes(bytes))
}

fn read_u32_le(buf: &[u8], offset: usize) -> Result<u32, String> {
    let bytes: [u8; 4] = buf
        .get(offset..offset + 4)
        .ok_or_else(|| format!("Unexpected EOF reading u32 at offset {offset}"))?
        .try_into()
        .map_err(|_| "Slice length mismatch reading u32".to_string())?;
    Ok(u32::from_le_bytes(bytes))
}

fn find_eocd_offset(bytes: &[u8]) -> Result<usize, String> {
    if bytes.len() < EOCD_FIXED_SIZE {
        return Err("Invalid PKZIP archive: file is smaller than 22-byte EOCD record.".into());
    }

    let search_start = bytes.len().saturating_sub(EOCD_SEARCH_WINDOW);
    let sig_bytes = EOCD_SIG.to_le_bytes();

    for pos in (search_start..=bytes.len() - EOCD_FIXED_SIZE).rev() {
        if bytes[pos..pos + 4] == sig_bytes {
            let comment_len = read_u16_le(bytes, pos + 20)? as usize;
            if pos + EOCD_FIXED_SIZE + comment_len == bytes.len() {
                return Ok(pos);
            }
        }
    }

    Err("Invalid PKZIP archive: End of Central Directory (PK\\x05\\x06) not found.".into())
}

fn normalize_entry_key(raw_name: &str) -> String {
    raw_name.replace('\\', "/").to_lowercase()
}

fn parse_raw_pkzip(archive: &[u8]) -> Result<Vec<RawZipEntry<'_>>, String> {
    let eocd_pos = find_eocd_offset(archive)?;

    let disk_num = read_u16_le(archive, eocd_pos + 4)?;
    let cd_disk = read_u16_le(archive, eocd_pos + 6)?;
    if disk_num != 0 || cd_disk != 0 {
        return Err("Multi-disk PKZIP archives are not supported.".into());
    }

    let entry_count = read_u16_le(archive, eocd_pos + 10)? as usize;
    let cd_size = read_u32_le(archive, eocd_pos + 12)? as usize;
    let cd_offset = read_u32_le(archive, eocd_pos + 16)? as usize;

    if entry_count == 0xFFFF || cd_offset == 0xFFFF_FFFF {
        return Err("Zip64 archives are not supported by Sworcery.".into());
    }

    let cd_end = cd_offset
        .checked_add(cd_size)
        .ok_or_else(|| "Central Directory offset overflow.".to_string())?;
    if cd_end > eocd_pos {
        return Err("Invalid PKZIP archive: Central Directory extends past EOCD.".into());
    }

    let mut entries = Vec::with_capacity(entry_count);
    let mut pos = cd_offset;

    for idx in 0..entry_count {
        if pos + CENTRAL_DIR_FIXED_SIZE > cd_end {
            return Err(format!(
                "Truncated Central Directory header at entry index {idx} (offset {pos})."
            ));
        }

        let sig = read_u32_le(archive, pos)?;
        if sig != CENTRAL_DIR_HEADER_SIG {
            return Err(format!(
                "Invalid Central Directory signature at entry {idx} (offset {pos}): 0x{sig:08x}."
            ));
        }

        let cd_flag = read_u16_le(archive, pos + 8)?;
        let crc32 = read_u32_le(archive, pos + 16)?;
        let compressed_size = read_u32_le(archive, pos + 20)? as usize;
        let uncompressed_size = read_u32_le(archive, pos + 24)?;
        let name_len = read_u16_le(archive, pos + 28)? as usize;
        let extra_len = read_u16_le(archive, pos + 30)? as usize;
        let comment_len = read_u16_le(archive, pos + 32)? as usize;
        let lfh_offset = read_u32_le(archive, pos + 42)? as usize;

        let cd_total_len = CENTRAL_DIR_FIXED_SIZE
            .checked_add(name_len)
            .and_then(|v| v.checked_add(extra_len))
            .and_then(|v| v.checked_add(comment_len))
            .ok_or_else(|| "Central Directory entry length overflow.".to_string())?;

        if pos + cd_total_len > cd_end {
            return Err(format!(
                "Truncated Central Directory variable fields at entry {idx}."
            ));
        }

        let name_bytes = &archive[pos + CENTRAL_DIR_FIXED_SIZE..pos + CENTRAL_DIR_FIXED_SIZE + name_len];
        let name_str = std::str::from_utf8(name_bytes)
            .map_err(|e| format!("Non-UTF8 entry path at index {idx}: {e}"))?;

        // Validate corresponding Local File Header (PK\x03\x04)
        if lfh_offset + LOCAL_FILE_HEADER_FIXED_SIZE > cd_offset {
            return Err(format!(
                "Invalid Local File Header offset {lfh_offset} for entry '{name_str}'."
            ));
        }
        let lfh_sig = read_u32_le(archive, lfh_offset)?;
        if lfh_sig != LOCAL_FILE_HEADER_SIG {
            return Err(format!(
                "Invalid Local File Header signature for '{name_str}' at offset {lfh_offset}: 0x{lfh_sig:08x}."
            ));
        }

        let lfh_flag = read_u16_le(archive, lfh_offset + 6)?;
        let lfh_name_len = read_u16_le(archive, lfh_offset + 26)? as usize;
        let lfh_extra_len = read_u16_le(archive, lfh_offset + 28)? as usize;

        let lfh_record_len = LOCAL_FILE_HEADER_FIXED_SIZE
            .checked_add(lfh_name_len)
            .and_then(|v| v.checked_add(lfh_extra_len))
            .and_then(|v| v.checked_add(compressed_size))
            .ok_or_else(|| format!("Local File Header size overflow for '{name_str}'."))?;

        let lfh_end = lfh_offset
            .checked_add(lfh_record_len)
            .ok_or_else(|| format!("Local File Header end overflow for '{name_str}'."))?;

        if lfh_end > cd_offset {
            return Err(format!(
                "Compressed payload for '{name_str}' extends into Central Directory."
            ));
        }

        let raw_local_slice = &archive[lfh_offset..lfh_end];
        let mut cd_header = archive[pos..pos + cd_total_len].to_vec();

        // Normalize streaming Data Descriptor bit (bit 3) if present so merged Local File Headers
        // are always self-contained without trailing descriptor records.
        let local_record = if (lfh_flag & FLAG_DATA_DESCRIPTOR) != 0 || (cd_flag & FLAG_DATA_DESCRIPTOR) != 0 {
            let mut normalized_lfh = raw_local_slice.to_vec();
            let clean_lfh_flag = lfh_flag & !FLAG_DATA_DESCRIPTOR;
            let clean_cd_flag = cd_flag & !FLAG_DATA_DESCRIPTOR;
            normalized_lfh[6..8].copy_from_slice(&clean_lfh_flag.to_le_bytes());
            normalized_lfh[14..18].copy_from_slice(&crc32.to_le_bytes());
            normalized_lfh[18..22].copy_from_slice(&(compressed_size as u32).to_le_bytes());
            normalized_lfh[22..26].copy_from_slice(&uncompressed_size.to_le_bytes());
            cd_header[8..10].copy_from_slice(&clean_cd_flag.to_le_bytes());
            Cow::Owned(normalized_lfh)
        } else {
            Cow::Borrowed(raw_local_slice)
        };

        entries.push(RawZipEntry {
            lower_key: normalize_entry_key(name_str),
            local_record,
            central_header: cd_header,
        });

        pos += cd_total_len;
    }

    if entries.is_empty() {
        return Err("PKZIP archive contains zero entries.".into());
    }

    Ok(entries)
}

/// Merges pre-encrypted entries from `patch_zip` into `base_dat` at the raw PKZIP record level
/// without decrypting or re-encrypting any entry payloads.
///
/// - Existing entries in `base_dat` matching a path in `patch_zip` (case-insensitive) are replaced
///   in place at their original index order.
/// - Untouched entries in `base_dat` are copied verbatim byte-for-byte.
/// - Any new entries in `patch_zip` not present in `base_dat` are appended at the end.
pub(crate) fn merge_pkzip_entries(base_dat: &[u8], patch_zip: &[u8]) -> Result<Vec<u8>, String> {
    let base_entries = parse_raw_pkzip(base_dat)?;
    let patch_entries = parse_raw_pkzip(patch_zip)?;
    let patch_comment = extract_archive_comment(patch_zip)?;

    let mut patch_index_by_key: HashMap<&str, usize> = HashMap::with_capacity(patch_entries.len());
    for (idx, entry) in patch_entries.iter().enumerate() {
        // Ignore directory-only entries (`locales/`, `fonts/`) that some ZIP tools emit
        if entry.lower_key.ends_with('/') {
            continue;
        }
        patch_index_by_key.insert(entry.lower_key.as_str(), idx);
    }

    if patch_index_by_key.is_empty() {
        return Err("Patch bundle contains no file entries to apply.".into());
    }

    let mut consumed_patch = vec![false; patch_entries.len()];
    let mut out = Vec::with_capacity(base_dat.len() + patch_zip.len());
    let mut central_dir = Vec::with_capacity(base_entries.len() * 80);
    let mut total_written: usize = 0;

    let mut append_entry = |entry: &RawZipEntry<'_>| -> Result<(), String> {
        let new_lfh_offset = u32::try_from(out.len())
            .map_err(|_| "Merged archive exceeds 4 GiB PKZIP limit.".to_string())?;
        out.extend_from_slice(&entry.local_record);

        let mut cd = entry.central_header.clone();
        cd[42..46].copy_from_slice(&new_lfh_offset.to_le_bytes());
        central_dir.extend_from_slice(&cd);
        total_written += 1;
        Ok(())
    };

    // 1. Emit all base entries, splicing replacement records from `patch_entries` where matched
    for base_entry in &base_entries {
        if let Some(&patch_idx) = patch_index_by_key.get(base_entry.lower_key.as_str()) {
            consumed_patch[patch_idx] = true;
            append_entry(&patch_entries[patch_idx])?;
        } else {
            append_entry(base_entry)?;
        }
    }

    // 2. Append any brand-new file entries from `patch_entries` that did not exist in `base_dat`
    for (idx, patch_entry) in patch_entries.iter().enumerate() {
        if !consumed_patch[idx] && !patch_entry.lower_key.ends_with('/') {
            append_entry(patch_entry)?;
        }
    }

    let entry_count_u16 = u16::try_from(total_written)
        .map_err(|_| "Merged archive exceeds 65535 PKZIP entry limit.".to_string())?;
    let cd_offset_u32 = u32::try_from(out.len())
        .map_err(|_| "Central Directory offset exceeds 4 GiB PKZIP limit.".to_string())?;
    let cd_size_u32 = u32::try_from(central_dir.len())
        .map_err(|_| "Central Directory size exceeds 4 GiB PKZIP limit.".to_string())?;
    let comment_len_u16 = u16::try_from(patch_comment.len())
        .map_err(|_| "PKZIP archive comment exceeds 65535-byte limit.".to_string())?;

    out.extend_from_slice(&central_dir);

    // 3. Write End of Central Directory (PK\x05\x06) preserving patch bundle metadata comment
    out.extend_from_slice(&EOCD_SIG.to_le_bytes());
    out.extend_from_slice(&0u16.to_le_bytes()); // Number of this disk
    out.extend_from_slice(&0u16.to_le_bytes()); // Disk where Central Directory starts
    out.extend_from_slice(&entry_count_u16.to_le_bytes()); // Entries on this disk
    out.extend_from_slice(&entry_count_u16.to_le_bytes()); // Total entries
    out.extend_from_slice(&cd_size_u32.to_le_bytes());
    out.extend_from_slice(&cd_offset_u32.to_le_bytes());
    out.extend_from_slice(&comment_len_u16.to_le_bytes()); // Archive comment length
    out.extend_from_slice(patch_comment);

    Ok(out)
}

fn parse_central_directory_summary_entries(
    cd_slice: &[u8],
    entry_count: usize,
) -> Result<Vec<(String, u32, u32)>, String> {
    let mut entries = Vec::with_capacity(entry_count);
    let mut pos = 0usize;

    for idx in 0..entry_count {
        if pos + CENTRAL_DIR_FIXED_SIZE > cd_slice.len() {
            return Err(format!(
                "Truncated Central Directory header at entry index {idx} (offset {pos})."
            ));
        }
        let sig = read_u32_le(cd_slice, pos)?;
        if sig != CENTRAL_DIR_HEADER_SIG {
            return Err(format!(
                "Invalid Central Directory signature at entry {idx} (offset {pos}): 0x{sig:08x}."
            ));
        }

        let crc32 = read_u32_le(cd_slice, pos + 16)?;
        let uncompressed_size = read_u32_le(cd_slice, pos + 24)?;
        let name_len = read_u16_le(cd_slice, pos + 28)? as usize;
        let extra_len = read_u16_le(cd_slice, pos + 30)? as usize;
        let comment_len = read_u16_le(cd_slice, pos + 32)? as usize;

        let cd_total_len = CENTRAL_DIR_FIXED_SIZE
            .checked_add(name_len)
            .and_then(|v| v.checked_add(extra_len))
            .and_then(|v| v.checked_add(comment_len))
            .ok_or_else(|| "Central Directory entry length overflow.".to_string())?;

        if pos + cd_total_len > cd_slice.len() {
            return Err(format!(
                "Truncated Central Directory variable fields at entry {idx}."
            ));
        }

        let name_bytes =
            &cd_slice[pos + CENTRAL_DIR_FIXED_SIZE..pos + CENTRAL_DIR_FIXED_SIZE + name_len];
        let name_str = std::str::from_utf8(name_bytes)
            .map_err(|e| format!("Non-UTF8 entry path at index {idx}: {e}"))?;
        let key = normalize_entry_key(name_str);
        if !key.ends_with('/') {
            entries.push((key, crc32, uncompressed_size));
        }

        pos += cd_total_len;
    }

    entries.sort_unstable_by(|a, b| a.0.cmp(&b.0));
    Ok(entries)
}

/// Summarizes an in-memory PKZIP archive's EOCD locale metadata and Central Directory CRCs.
pub(crate) fn summarize_pkzip_bytes(archive: &[u8]) -> Result<PkzipTailSummary, String> {
    let eocd_pos = find_eocd_offset(archive)?;
    let disk_num = read_u16_le(archive, eocd_pos + 4)?;
    let cd_disk = read_u16_le(archive, eocd_pos + 6)?;
    if disk_num != 0 || cd_disk != 0 {
        return Err("Multi-disk PKZIP archives are not supported.".into());
    }

    let entry_count = read_u16_le(archive, eocd_pos + 10)? as usize;
    let cd_size = read_u32_le(archive, eocd_pos + 12)? as usize;
    let cd_offset = read_u32_le(archive, eocd_pos + 16)? as usize;
    if entry_count == 0xFFFF || cd_offset == 0xFFFF_FFFF {
        return Err("Zip64 archives are not supported by Sworcery.".into());
    }

    let cd_end = cd_offset
        .checked_add(cd_size)
        .ok_or_else(|| "Central Directory offset overflow.".to_string())?;
    if cd_end > eocd_pos {
        return Err("Invalid PKZIP archive: Central Directory extends past EOCD.".into());
    }

    let (locale, version) = parse_patch_metadata_comment(&archive[eocd_pos + EOCD_FIXED_SIZE..]);
    let entries = parse_central_directory_summary_entries(&archive[cd_offset..cd_end], entry_count)?;
    Ok(PkzipTailSummary {
        locale,
        version,
        entries,
    })
}

/// Reads only the trailing EOCD and Central Directory (~55 KB) of a PKZIP file on disk without
/// loading multi-megabyte compressed asset payloads into memory.
pub(crate) fn read_pkzip_tail_summary(path: &Path) -> Result<PkzipTailSummary, String> {
    let mut file =
        File::open(path).map_err(|e| format!("Failed to open '{}': {e}", path.display()))?;
    let file_len = file
        .metadata()
        .map_err(|e| format!("Failed to inspect '{}': {e}", path.display()))?
        .len();

    if file_len < EOCD_FIXED_SIZE as u64 {
        return Err(format!(
            "Invalid PKZIP archive '{}': file is smaller than 22-byte EOCD record.",
            path.display()
        ));
    }

    let tail_len =
        usize::try_from(file_len.min(EOCD_SEARCH_WINDOW as u64)).unwrap_or(EOCD_SEARCH_WINDOW);
    let tail_start = file_len - tail_len as u64;

    file.seek(SeekFrom::Start(tail_start))
        .map_err(|e| format!("Failed seeking EOCD in '{}': {e}", path.display()))?;
    let mut tail = vec![0u8; tail_len];
    file.read_exact(&mut tail)
        .map_err(|e| format!("Failed reading EOCD in '{}': {e}", path.display()))?;

    let rel_eocd = find_eocd_offset(&tail)?;
    let abs_eocd = tail_start + rel_eocd as u64;

    let disk_num = read_u16_le(&tail, rel_eocd + 4)?;
    let cd_disk = read_u16_le(&tail, rel_eocd + 6)?;
    if disk_num != 0 || cd_disk != 0 {
        return Err("Multi-disk PKZIP archives are not supported.".into());
    }

    let entry_count = read_u16_le(&tail, rel_eocd + 10)? as usize;
    let cd_size = read_u32_le(&tail, rel_eocd + 12)? as usize;
    let cd_offset = read_u32_le(&tail, rel_eocd + 16)? as u64;
    if entry_count == 0xFFFF || cd_offset == 0xFFFF_FFFF {
        return Err("Zip64 archives are not supported by Sworcery.".into());
    }

    let cd_end = cd_offset
        .checked_add(cd_size as u64)
        .ok_or_else(|| "Central Directory offset overflow.".to_string())?;
    if cd_end > abs_eocd {
        return Err("Invalid PKZIP archive: Central Directory extends past EOCD.".into());
    }

    let (locale, version) = parse_patch_metadata_comment(&tail[rel_eocd + EOCD_FIXED_SIZE..]);

    let entries = if cd_offset >= tail_start {
        let rel_cd_start = usize::try_from(cd_offset - tail_start)
            .map_err(|_| "Central Directory relative offset overflow.".to_string())?;
        let rel_cd_end = rel_cd_start
            .checked_add(cd_size)
            .ok_or_else(|| "Central Directory slice end overflow.".to_string())?;
        parse_central_directory_summary_entries(&tail[rel_cd_start..rel_cd_end], entry_count)?
    } else {
        file.seek(SeekFrom::Start(cd_offset))
            .map_err(|e| format!("Failed seeking Central Directory in '{}': {e}", path.display()))?;
        let mut cd_buf = vec![0u8; cd_size];
        file.read_exact(&mut cd_buf)
            .map_err(|e| format!("Failed reading Central Directory in '{}': {e}", path.display()))?;
        parse_central_directory_summary_entries(&cd_buf, entry_count)?
    };

    Ok(PkzipTailSummary {
        locale,
        version,
        entries,
    })
}

/// Generates the exact binary contents of `sworcery.dat.cat` from raw `sworcery.dat` bytes.
///
/// Format per Central Directory entry (`PK\x01\x02`):
/// - `u32_le`: byte length of lowercased UTF-8 path
/// - `bytes`:  lowercased UTF-8 path
/// - `u32_le`: byte offset of the Central Directory File Header inside `sworcery.dat`
/// - `u32_le`: 0-based sequential entry index
pub(crate) fn build_catalog_bytes(dat_bytes: &[u8]) -> Result<Vec<u8>, String> {
    let eocd_pos = find_eocd_offset(dat_bytes)?;
    let cd_offset = read_u32_le(dat_bytes, eocd_pos + 16)? as usize;
    if cd_offset >= dat_bytes.len() {
        return Err(format!(
            "Invalid sworcery.dat archive: Central Directory offset {cd_offset} exceeds file size."
        ));
    }

    let mut pos = cd_offset;
    let mut out = Vec::new();
    let mut index: u32 = 0;

    while pos + CENTRAL_DIR_FIXED_SIZE <= eocd_pos {
        let sig = read_u32_le(dat_bytes, pos)?;
        if sig != CENTRAL_DIR_HEADER_SIG {
            break;
        }

        let name_len = read_u16_le(dat_bytes, pos + 28)? as usize;
        let extra_len = read_u16_le(dat_bytes, pos + 30)? as usize;
        let comment_len = read_u16_le(dat_bytes, pos + 32)? as usize;

        let name_start = pos + CENTRAL_DIR_FIXED_SIZE;
        let name_end = name_start
            .checked_add(name_len)
            .ok_or_else(|| "Filename offset overflow while building .cat.".to_string())?;
        if name_end > eocd_pos {
            return Err(format!(
                "Truncated Central Directory entry at offset {pos} in sworcery.dat."
            ));
        }

        let raw_name = std::str::from_utf8(&dat_bytes[name_start..name_end])
            .map_err(|e| format!("Non-UTF8 entry path at offset {pos}: {e}"))?;
        let lowered_bytes = raw_name.to_lowercase().into_bytes();

        let path_len_u32 = u32::try_from(lowered_bytes.len())
            .map_err(|_| "Entry path length overflow.".to_string())?;
        let header_offset_u32 = u32::try_from(pos)
            .map_err(|_| "Header offset exceeds u32 in .cat.".to_string())?;

        out.extend_from_slice(&path_len_u32.to_le_bytes());
        out.extend_from_slice(&lowered_bytes);
        out.extend_from_slice(&header_offset_u32.to_le_bytes());
        out.extend_from_slice(&index.to_le_bytes());

        index = index
            .checked_add(1)
            .ok_or_else(|| "Catalog entry index overflow.".to_string())?;
        pos = name_end
            .checked_add(extra_len)
            .and_then(|v| v.checked_add(comment_len))
            .ok_or_else(|| "Central Directory cursor overflow.".to_string())?;
    }

    if index == 0 {
        return Err("No Central Directory entries found in sworcery.dat.".into());
    }

    Ok(out)
}
