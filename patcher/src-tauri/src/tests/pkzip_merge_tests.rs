use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::Instant;

use crate::patcher::{check_patch_status_at, install_patch_from_bundle, remove_patch_at};
use crate::pkzip_merge::{build_catalog_bytes, merge_pkzip_entries};
use crate::tests::support::{build_synthetic_pkzip, TempDir};

fn find_7z_binary() -> Option<PathBuf> {
    for name in ["7za", "7z", "7zz"] {
        if let Ok(output) = Command::new(name).arg("--help").output() {
            if output.status.success() {
                return Some(PathBuf::from(name));
            }
        }
    }
    for candidate in [
        "/opt/homebrew/bin/7za",
        "/opt/homebrew/bin/7z",
        "/usr/local/bin/7za",
        "/usr/bin/7za",
        r"C:\Program Files\7-Zip\7z.exe",
    ] {
        let p = Path::new(candidate);
        if p.is_file() {
            return Some(p.to_path_buf());
        }
    }
    None
}

#[test]
fn splices_updated_entries_preserves_untouched_records_and_appends_new_entries() {
    let base_dat = build_synthetic_pkzip(&[
        ("music/track01.ogg", b"ENCRYPTED_AUDIO_BYTES_UNTOUCHED", 0x1111_1111),
        ("Locales/Dialog.tsv", b"ENCRYPTED_ENGLISH_DIALOG", 0x2222_2222),
        ("fonts/conduit_itc.fnt", b"ENCRYPTED_VANILLA_FONT", 0x3333_3333),
    ]);

    let patch_zip = build_synthetic_pkzip(&[
        ("locales/dialog.tsv", b"ENCRYPTED_SPANISH_DIALOG_NEW_PAYLOAD", 0xAAAA_AAAA),
        ("fonts/conduit_itc_4x.fnt", b"ENCRYPTED_HD_FONT_ADDED", 0xBBBB_BBBB),
    ]);

    let merged = merge_pkzip_entries(&base_dat, &patch_zip).expect("raw PKZIP merge failed");
    let cat = build_catalog_bytes(&merged).expect(".cat generation failed");

    // Verify untouched payload remains verbatim while Spanish payload & new HD font exist
    assert!(merged
        .windows(b"ENCRYPTED_AUDIO_BYTES_UNTOUCHED".len())
        .any(|w| w == b"ENCRYPTED_AUDIO_BYTES_UNTOUCHED"));
    assert!(!merged
        .windows(b"ENCRYPTED_ENGLISH_DIALOG".len())
        .any(|w| w == b"ENCRYPTED_ENGLISH_DIALOG"));
    assert!(merged
        .windows(b"ENCRYPTED_SPANISH_DIALOG_NEW_PAYLOAD".len())
        .any(|w| w == b"ENCRYPTED_SPANISH_DIALOG_NEW_PAYLOAD"));
    assert!(merged
        .windows(b"ENCRYPTED_HD_FONT_ADDED".len())
        .any(|w| w == b"ENCRYPTED_HD_FONT_ADDED"));

    // Parse generated .cat and verify 4 lowercased entries with valid Central Directory pointers
    let mut pos = 0usize;
    let mut parsed_entries = Vec::new();
    while pos < cat.len() {
        let len = u32::from_le_bytes(cat[pos..pos + 4].try_into().unwrap()) as usize;
        pos += 4;
        let path = std::str::from_utf8(&cat[pos..pos + len]).unwrap().to_string();
        pos += len;
        let cd_off = u32::from_le_bytes(cat[pos..pos + 4].try_into().unwrap()) as usize;
        let idx = u32::from_le_bytes(cat[pos + 4..pos + 8].try_into().unwrap());
        pos += 8;

        // Every indexed offset must point directly to a `PK\x01\x02` Central Directory signature
        assert_eq!(&merged[cd_off..cd_off + 4], b"PK\x01\x02");
        parsed_entries.push((idx, path));
    }

    assert_eq!(
        parsed_entries,
        vec![
            (0, "music/track01.ogg".to_string()),
            (1, "locales/dialog.tsv".to_string()),
            (2, "fonts/conduit_itc.fnt".to_string()),
            (3, "fonts/conduit_itc_4x.fnt".to_string()),
        ]
    );
}

#[test]
fn bundle_install_update_and_rollback_preserves_vanilla_archive_without_corruption() {
    let tmp = TempDir::new("bundle_lifecycle");
    let res_dir = tmp.path().join("Sworcery/res");
    fs::create_dir_all(&res_dir).unwrap();

    let vanilla_dat = build_synthetic_pkzip(&[
        ("audio/song.ogg", b"VANILLA_SONG", 0x0102_0304),
        ("locales/dialog.tsv", b"VANILLA_DIALOG", 0x0506_0708),
    ]);
    let vanilla_cat = build_catalog_bytes(&vanilla_dat).unwrap();

    fs::write(res_dir.join("sworcery.dat"), &vanilla_dat).unwrap();
    fs::write(res_dir.join("sworcery.dat.cat"), &vanilla_cat).unwrap();

    // Corrupt bundle must fail cleanly in memory BEFORE creating any `.bak` file
    assert!(install_patch_from_bundle(&res_dir, b"NOT_A_VALID_ZIP").is_err());
    assert!(!res_dir.join("sworcery.dat.bak").exists());

    // Apply v1 bundle
    let bundle_v1 = build_synthetic_pkzip(&[("locales/dialog.tsv", b"SPANISH_V1", 0x1111_2222)]);
    install_patch_from_bundle(&res_dir, &bundle_v1).unwrap();
    assert!(check_patch_status_at(&res_dir).unwrap());

    // Apply v2 bundle (which only patches a new file — must merge onto clean `.bak`!)
    let bundle_v2 = build_synthetic_pkzip(&[("locales/dialog.tsv", b"SPANISH_V2", 0x3333_4444)]);
    install_patch_from_bundle(&res_dir, &bundle_v2).unwrap();

    let active_dat = fs::read(res_dir.join("sworcery.dat")).unwrap();
    assert!(active_dat.windows(b"SPANISH_V2".len()).any(|w| w == b"SPANISH_V2"));
    assert!(!active_dat.windows(b"SPANISH_V1".len()).any(|w| w == b"SPANISH_V1"));
    assert_eq!(fs::read(res_dir.join("sworcery.dat.bak")).unwrap(), vanilla_dat);

    // Rollback restores exact vanilla bytes
    remove_patch_at(&res_dir).unwrap();
    assert!(!check_patch_status_at(&res_dir).unwrap());
    assert_eq!(fs::read(res_dir.join("sworcery.dat")).unwrap(), vanilla_dat);
    assert_eq!(fs::read(res_dir.join("sworcery.dat.cat")).unwrap(), vanilla_cat);
}

#[test]
fn merges_real_7za_zipcrypto_archives_and_decrypts_cleanly_without_password() {
    let Some(bin_7z) = find_7z_binary() else {
        eprintln!("Skipping real 7za ZipCrypto test: 7za/7z not installed on PATH");
        return;
    };

    let tmp = TempDir::new("real_7za_zipcrypto");
    let secret_pwd = "Sworcery_PoC_Secret_Key_2026!";

    let vanilla_src = tmp.path().join("vanilla_src");
    fs::create_dir_all(vanilla_src.join("music")).unwrap();
    fs::create_dir_all(vanilla_src.join("locales")).unwrap();
    fs::create_dir_all(vanilla_src.join("fonts")).unwrap();

    let audio_payload = b"OggS\x00\x02ORIGINAL_GAME_AUDIO_STREAM_REPEAT_".repeat(250);
    let english_dialog = "id\ttext\n1\tHello Traveler, welcome to the Caucasus.\n".repeat(80);
    let vanilla_font = "info face=\"Conduit ITC\" size=24\nchars count=95\n".repeat(40);

    fs::write(vanilla_src.join("music/caucasus.ogg"), &audio_payload).unwrap();
    fs::write(vanilla_src.join("locales/dialog.tsv"), english_dialog.as_bytes()).unwrap();
    fs::write(vanilla_src.join("fonts/conduit_itc.fnt"), vanilla_font.as_bytes()).unwrap();

    let vanilla_dat_path = tmp.path().join("vanilla_sworcery.dat");
    let status = Command::new(&bin_7z)
        .args([
            "a",
            "-tzip",
            "-mem=ZipCrypto",
            "-y",
            vanilla_dat_path.to_str().unwrap(),
            "music/caucasus.ogg",
            "locales/dialog.tsv",
            "fonts/conduit_itc.fnt",
            &format!("-p{secret_pwd}"),
        ])
        .current_dir(&vanilla_src)
        .status()
        .unwrap();
    assert!(status.success(), "7za failed creating encrypted vanilla.dat");

    // Build pre-encrypted patch bundle (simulating CI where secret_pwd exists)
    let patch_src = tmp.path().join("patch_src");
    fs::create_dir_all(patch_src.join("locales")).unwrap();
    fs::create_dir_all(patch_src.join("fonts")).unwrap();

    let spanish_dialog = "id\ttext\n1\tHola viajero, bienvenido al Cáucaso.\n".repeat(90);
    let patched_hd_font = "info face=\"Conduit ITC\" size=48 unicode=1\nchars count=190\n".repeat(40);

    fs::write(patch_src.join("locales/dialog.tsv"), spanish_dialog.as_bytes()).unwrap();
    fs::write(patch_src.join("fonts/conduit_itc_4x.fnt"), patched_hd_font.as_bytes()).unwrap();

    let patch_bundle_path = tmp.path().join("sworcery.patch.zip");
    let status = Command::new(&bin_7z)
        .args([
            "a",
            "-tzip",
            "-mem=ZipCrypto",
            "-y",
            patch_bundle_path.to_str().unwrap(),
            "locales/dialog.tsv",
            "fonts/conduit_itc_4x.fnt",
            &format!("-p{secret_pwd}"),
        ])
        .current_dir(&patch_src)
        .status()
        .unwrap();
    assert!(status.success(), "7za failed creating encrypted sworcery.patch.zip");

    // --- CLIENT SIDE: Rust merges raw PKZIP entries with ZERO knowledge of `secret_pwd` ---
    let vanilla_bytes = fs::read(&vanilla_dat_path).unwrap();
    let patch_bytes = fs::read(&patch_bundle_path).unwrap();
    let merged_bytes = merge_pkzip_entries(&vanilla_bytes, &patch_bytes).unwrap();
    let merged_cat = build_catalog_bytes(&merged_bytes).unwrap();
    assert!(!merged_cat.is_empty());

    let merged_dat_path = tmp.path().join("merged_sworcery.dat");
    fs::write(&merged_dat_path, &merged_bytes).unwrap();

    // --- VERIFICATION: 7za tests & extracts the Rust-merged archive using `secret_pwd` ---
    let extracted_dir = tmp.path().join("extracted");
    let extract_output = Command::new(&bin_7z)
        .args([
            "x",
            "-tzip",
            "-y",
            merged_dat_path.to_str().unwrap(),
            &format!("-o{}", extracted_dir.display()),
            &format!("-p{secret_pwd}"),
        ])
        .output()
        .unwrap();
    assert!(
        extract_output.status.success(),
        "7za failed decrypting Rust-merged archive: {}",
        String::from_utf8_lossy(&extract_output.stderr)
    );

    // Every untouched AND patched file must decrypt with 100% CRC & content integrity!
    assert_eq!(
        fs::read(extracted_dir.join("music/caucasus.ogg")).unwrap(),
        audio_payload
    );
    assert_eq!(
        fs::read_to_string(extracted_dir.join("locales/dialog.tsv")).unwrap(),
        spanish_dialog
    );
    assert_eq!(
        fs::read_to_string(extracted_dir.join("fonts/conduit_itc.fnt")).unwrap(),
        vanilla_font
    );
    assert_eq!(
        fs::read_to_string(extracted_dir.join("fonts/conduit_itc_4x.fnt")).unwrap(),
        patched_hd_font
    );
}

#[test]
fn verifies_real_sworcery_dat_catalog_parity_and_benchmarks_25mb_merge() {
    let manifest_dir = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
    let repo_root = manifest_dir.join("../..");
    let real_dat_path = repo_root.join("sworcery.dat");
    let real_cat_path = repo_root.join("sworcery.dat.cat");

    if !real_dat_path.is_file() || !real_cat_path.is_file() {
        eprintln!("Skipping real 25MB sworcery.dat benchmark (sworcery.dat not present locally)");
        return;
    }

    let real_dat = fs::read(&real_dat_path).unwrap();
    let real_cat = fs::read(&real_cat_path).unwrap();

    // 1. Prove 100% byte-for-byte parity between Rust's `build_catalog_bytes` and vanilla `.cat`
    let rust_cat = build_catalog_bytes(&real_dat).unwrap();
    assert_eq!(
        rust_cat, real_cat,
        "Rust .cat generator must match vanilla sworcery.dat.cat byte-for-byte"
    );

    // 2. Benchmark merging a 4-entry pre-encrypted patch bundle onto the real 24.94 MB archive
    let simulated_bundle = build_synthetic_pkzip(&[
        ("fonts/conduit_itc.fnt", &[0xAA; 3255], 0x1234_5678),
        ("fonts/conduit_itc_ipad.fnt", &[0xBB; 9799], 0x2345_6789),
        ("locales/dialog.tsv", &[0xCC; 26884], 0x3456_789A),
        ("locales/strings.tsv", &[0xDD; 4545], 0x4567_89AB),
    ]);

    let start = Instant::now();
    let merged_dat = merge_pkzip_entries(&real_dat, &simulated_bundle).unwrap();
    let merged_cat = build_catalog_bytes(&merged_dat).unwrap();
    let elapsed = start.elapsed();

    eprintln!(
        "[PoC Benchmark] Merged 24.94 MB sworcery.dat ({} bytes) + {:.1} KB patch bundle + generated {} byte .cat in {:.2?}",
        merged_dat.len(),
        simulated_bundle.len() as f64 / 1024.0,
        merged_cat.len(),
        elapsed
    );

    assert_eq!(merged_cat.len(), real_cat.len());
}
