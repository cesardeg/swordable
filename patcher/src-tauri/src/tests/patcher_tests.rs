use std::fs;
use std::io::{self, ErrorKind};
use std::path::Path;

use crate::patcher::{
    backup_path_for, check_patch_status_at, classify_io_error, format_io_error,
    inspect_patch_status_with, install_patch_from_bundle, remove_patch_at, PatchBackendErrorCode,
};
use crate::pkzip_merge::{build_catalog_bytes, extract_archive_locale};
use crate::tests::support::{
    build_synthetic_locale_bundle, build_synthetic_pkzip, build_synthetic_versioned_bundle,
    TempDir,
};

#[test]
fn computes_expected_backup_filenames() {
    assert_eq!(
        backup_path_for(Path::new("/game/res/sworcery.dat")),
        Path::new("/game/res/sworcery.dat.bak")
    );
    assert_eq!(
        backup_path_for(Path::new("/game/res/sworcery.dat.cat")),
        Path::new("/game/res/sworcery.dat.cat.bak")
    );
}

#[test]
fn full_install_status_and_remove_lifecycle() {
    let tmp = TempDir::new("lifecycle");
    let game_root = tmp.path().join("Superbrothers Sword & Sworcery EP");
    let res_dir = game_root.join("res");
    fs::create_dir_all(&res_dir).unwrap();

    let vanilla_dat = build_synthetic_pkzip(&[
        ("music/theme.ogg", b"VANILLA_MUSIC", 0x1010_1010),
        ("locales/dialog.tsv", b"VANILLA_ENGLISH_DIALOG", 0x2020_2020),
    ]);
    let vanilla_cat = build_catalog_bytes(&vanilla_dat).unwrap();
    let spanish_bundle = build_synthetic_pkzip(&[(
        "locales/dialog.tsv",
        b"SPANISH_PATCHED_DIALOG",
        0x3030_3030,
    )]);

    fs::write(res_dir.join("sworcery.dat"), &vanilla_dat).unwrap();
    fs::write(res_dir.join("sworcery.dat.cat"), &vanilla_cat).unwrap();

    // 1. Initially unpatched (even when queried via parent `game_root`)
    assert!(!check_patch_status_at(&game_root).unwrap());

    // 2. Install via parent `game_root` — must resolve into `res/`
    install_patch_from_bundle(&game_root, &spanish_bundle).unwrap();
    assert!(check_patch_status_at(&game_root).unwrap());
    assert!(!game_root.join("sworcery.dat").exists());

    let patched_dat = fs::read(res_dir.join("sworcery.dat")).unwrap();
    let patched_cat = fs::read(res_dir.join("sworcery.dat.cat")).unwrap();
    assert!(patched_dat
        .windows(b"VANILLA_MUSIC".len())
        .any(|w| w == b"VANILLA_MUSIC"));
    assert!(patched_dat
        .windows(b"SPANISH_PATCHED_DIALOG".len())
        .any(|w| w == b"SPANISH_PATCHED_DIALOG"));
    assert_eq!(patched_cat, build_catalog_bytes(&patched_dat).unwrap());
    assert_eq!(fs::read(res_dir.join("sworcery.dat.bak")).unwrap(), vanilla_dat);
    assert_eq!(
        fs::read(res_dir.join("sworcery.dat.cat.bak")).unwrap(),
        vanilla_cat
    );

    // 3. Remove patch — restores exact vanilla bytes and deletes `.bak` files
    remove_patch_at(&game_root).unwrap();
    assert!(!check_patch_status_at(&game_root).unwrap());
    assert_eq!(fs::read(res_dir.join("sworcery.dat")).unwrap(), vanilla_dat);
    assert_eq!(
        fs::read(res_dir.join("sworcery.dat.cat")).unwrap(),
        vanilla_cat
    );
    assert!(!res_dir.join("sworcery.dat.bak").exists());
    assert!(!res_dir.join("sworcery.dat.cat.bak").exists());
}

#[test]
fn reinstalling_update_preserves_original_vanilla_backup() {
    let tmp = TempDir::new("reinstall");
    let game_dir = tmp.path().join("game");
    fs::create_dir_all(&game_dir).unwrap();

    let vanilla_dat = build_synthetic_pkzip(&[
        ("locales/dialog.tsv", b"ORIGINAL_VANILLA_DIALOG", 0x1111_1111),
        ("locales/strings.tsv", b"ORIGINAL_VANILLA_STRINGS", 0x2222_2222),
    ]);
    let bundle_v1 = build_synthetic_pkzip(&[("locales/dialog.tsv", b"PATCH_V1_DIALOG", 0xAAAA_1111)]);
    let bundle_v2 = build_synthetic_pkzip(&[("locales/strings.tsv", b"PATCH_V2_STRINGS", 0xBBBB_2222)]);

    fs::write(game_dir.join("sworcery.dat"), &vanilla_dat).unwrap();

    install_patch_from_bundle(&game_dir, &bundle_v1).unwrap();
    install_patch_from_bundle(&game_dir, &bundle_v2).unwrap();

    // v2 merged against clean `.dat.bak`: dialog returns to vanilla while strings has v2,
    // and `.bak` still holds untouched `vanilla_dat`!
    let active_dat = fs::read(game_dir.join("sworcery.dat")).unwrap();
    assert!(active_dat
        .windows(b"ORIGINAL_VANILLA_DIALOG".len())
        .any(|w| w == b"ORIGINAL_VANILLA_DIALOG"));
    assert!(active_dat
        .windows(b"PATCH_V2_STRINGS".len())
        .any(|w| w == b"PATCH_V2_STRINGS"));
    assert_eq!(fs::read(game_dir.join("sworcery.dat.bak")).unwrap(), vanilla_dat);

    // Removing after update restores `vanilla_dat` and keeps regenerated `.cat` valid
    remove_patch_at(&game_dir).unwrap();
    assert_eq!(fs::read(game_dir.join("sworcery.dat")).unwrap(), vanilla_dat);
    assert_eq!(
        fs::read(game_dir.join("sworcery.dat.cat")).unwrap(),
        build_catalog_bytes(&vanilla_dat).unwrap()
    );
}

#[test]
fn rejects_empty_or_corrupt_bundle_without_mutating_game_files() {
    let tmp = TempDir::new("invalid_bundle");
    let res_dir = tmp.path().join("game/res");
    fs::create_dir_all(&res_dir).unwrap();

    let vanilla_dat = build_synthetic_pkzip(&[("locales/dialog.tsv", b"VANILLA", 0x1234_5678)]);
    fs::write(res_dir.join("sworcery.dat"), &vanilla_dat).unwrap();

    // Empty bundle fails cleanly without touching files
    let empty_err = install_patch_from_bundle(&tmp.path().join("game"), b"").unwrap_err();
    assert_eq!(empty_err.code, PatchBackendErrorCode::BundleMissing);
    assert!(empty_err.message.contains("Missing translation patch bundle"));
    assert!(!res_dir.join("sworcery.dat.bak").exists());

    // Malformed ZIP bundle fails in memory before creating any backup
    let corrupt_err =
        install_patch_from_bundle(&tmp.path().join("game"), b"CORRUPT_DATA").unwrap_err();
    assert_eq!(corrupt_err.code, PatchBackendErrorCode::ArchiveCorrupt);
    assert!(!res_dir.join("sworcery.dat.bak").exists());
    assert_eq!(fs::read(res_dir.join("sworcery.dat")).unwrap(), vanilla_dat);
}

#[test]
fn errors_cleanly_on_invalid_folder_or_unpatched_remove() {
    let tmp = TempDir::new("errors");
    let missing_dir = tmp.path().join("missing");
    let missing_err = check_patch_status_at(&missing_dir).unwrap_err();
    assert_eq!(missing_err.code, PatchBackendErrorCode::InvalidGamePath);
    assert!(missing_err.message.contains("Folder does not exist"));

    let not_game = tmp.path().join("not_game");
    fs::create_dir_all(&not_game).unwrap();
    let not_game_err = check_patch_status_at(&not_game).unwrap_err();
    assert_eq!(not_game_err.code, PatchBackendErrorCode::InvalidGamePath);
    assert!(not_game_err.message.contains("sworcery.dat not found"));

    let unpatched_game = tmp.path().join("unpatched");
    fs::create_dir_all(&unpatched_game).unwrap();
    fs::write(unpatched_game.join("sworcery.dat"), b"vanilla").unwrap();
    let remove_err = remove_patch_at(&unpatched_game).unwrap_err();
    assert_eq!(remove_err.code, PatchBackendErrorCode::BackupNotFound);
    assert!(remove_err.message.contains("No backup files found"));
}

#[test]
fn permission_denied_error_matches_typed_ipc_and_string_contracts() {
    let target = Path::new("/Applications/Sworcery.app");
    let err = io::Error::new(ErrorKind::PermissionDenied, "access denied");
    let classified = classify_io_error(err, target);
    assert_eq!(classified.code, PatchBackendErrorCode::PermissionDenied);
    assert!(classified.message.to_lowercase().contains("permission denied"));
    assert!(classified.message.contains("/Applications/Sworcery.app"));

    // Raw Win32 ERROR_ACCESS_DENIED (5) also classifies deterministically as PermissionDenied
    let win_err = io::Error::from_raw_os_error(5);
    let win_classified = classify_io_error(win_err, Path::new(r"C:\Program Files\Sworcery"));
    assert_eq!(win_classified.code, PatchBackendErrorCode::PermissionDenied);

    let msg = format_io_error(
        io::Error::new(ErrorKind::PermissionDenied, "denied"),
        target,
    );
    assert!(msg.to_lowercase().contains("permission denied"));
}

#[test]
fn cross_locale_detection_treats_es_and_pt_as_new_installs_and_preserves_vanilla_backup() {
    let tmp = TempDir::new("cross_locale_es_pt");
    let res_dir = tmp.path().join("Sworcery/res");
    fs::create_dir_all(&res_dir).unwrap();

    let vanilla_dat = build_synthetic_pkzip(&[
        ("music/theme.ogg", b"VANILLA_MUSIC", 0x1010_1010),
        ("locales/dialog.tsv", b"ENGLISH_VANILLA_DIALOG", 0x2020_2020),
        ("locales/strings.tsv", b"ENGLISH_VANILLA_STRINGS", 0x2121_2121),
    ]);
    let vanilla_cat = build_catalog_bytes(&vanilla_dat).unwrap();
    fs::write(res_dir.join("sworcery.dat"), &vanilla_dat).unwrap();
    fs::write(res_dir.join("sworcery.dat.cat"), &vanilla_cat).unwrap();

    let es_bundle = build_synthetic_locale_bundle(
        "es",
        &[
            ("locales/dialog.tsv", b"HOLA_VIAJERO_ES", 0xAAAA_0001),
            ("locales/strings.tsv", b"JUGAR_ES", 0xAAAA_0002),
        ],
    );
    let pt_bundle = build_synthetic_locale_bundle(
        "pt",
        &[
            ("locales/dialog.tsv", b"OLA_VIAJANTE_PT", 0xBBBB_0001),
            ("locales/strings.tsv", b"JOGAR_PT", 0xBBBB_0002),
        ],
    );

    // 1. Install Spanish (`es`)
    install_patch_from_bundle(&res_dir, &es_bundle).unwrap();
    assert_eq!(
        extract_archive_locale(&fs::read(res_dir.join("sworcery.dat")).unwrap()).unwrap(),
        Some("es".to_string())
    );

    // Spanish patcher sees `installed == true`
    let es_view = inspect_patch_status_with(&res_dir, Some(&es_bundle), Some("es")).unwrap();
    assert!(es_view.installed);
    assert_eq!(es_view.installed_locale.as_deref(), Some("es"));
    assert_eq!(es_view.target_locale.as_deref(), Some("es"));

    // Portuguese patcher cross-detects Spanish (`es != pt`) and reports `installed == false`
    // so the UI shows it as a fresh installation of Portuguese!
    let pt_view_before =
        inspect_patch_status_with(&res_dir, Some(&pt_bundle), Some("pt")).unwrap();
    assert!(!pt_view_before.installed);
    assert_eq!(pt_view_before.installed_locale.as_deref(), Some("es"));
    assert_eq!(pt_view_before.target_locale.as_deref(), Some("pt"));
    assert!(pt_view_before.has_any_patch);

    // 2. Install Portuguese (`pt`) directly over Spanish installation
    install_patch_from_bundle(&res_dir, &pt_bundle).unwrap();

    let pt_dat = fs::read(res_dir.join("sworcery.dat")).unwrap();
    assert_eq!(
        extract_archive_locale(&pt_dat).unwrap(),
        Some("pt".to_string())
    );
    assert!(pt_dat
        .windows(b"OLA_VIAJANTE_PT".len())
        .any(|w| w == b"OLA_VIAJANTE_PT"));
    assert!(!pt_dat
        .windows(b"HOLA_VIAJERO_ES".len())
        .any(|w| w == b"HOLA_VIAJERO_ES"));
    // Original English `.bak` MUST remain untouched!
    assert_eq!(
        fs::read(res_dir.join("sworcery.dat.bak")).unwrap(),
        vanilla_dat
    );

    // Now Portuguese patcher sees `installed == true`, while Spanish patcher sees `installed == false`!
    let pt_view_after =
        inspect_patch_status_with(&res_dir, Some(&pt_bundle), Some("pt")).unwrap();
    assert!(pt_view_after.installed);
    assert_eq!(pt_view_after.installed_locale.as_deref(), Some("pt"));

    let es_view_after =
        inspect_patch_status_with(&res_dir, Some(&es_bundle), Some("es")).unwrap();
    assert!(!es_view_after.installed);
    assert_eq!(es_view_after.installed_locale.as_deref(), Some("pt"));

    // 3. Removing the patch restores original English (not Spanish!) and leaves zero `.tmp` files
    remove_patch_at(&res_dir).unwrap();
    assert_eq!(fs::read(res_dir.join("sworcery.dat")).unwrap(), vanilla_dat);
    assert_eq!(
        fs::read(res_dir.join("sworcery.dat.cat")).unwrap(),
        vanilla_cat
    );

    let remaining_files: Vec<String> = fs::read_dir(&res_dir)
        .unwrap()
        .map(|e| e.unwrap().file_name().to_string_lossy().into_owned())
        .collect();
    assert!(!remaining_files.iter().any(|name| name.contains(".tmp.")));
}

#[test]
fn detects_steam_verify_integrity_or_game_update_even_when_stale_backup_exists() {
    let tmp = TempDir::new("steam_verify");
    let res_dir = tmp.path().join("Sworcery/res");
    fs::create_dir_all(&res_dir).unwrap();

    let vanilla_v1 = build_synthetic_pkzip(&[
        ("music/theme.ogg", b"VANILLA_MUSIC_V1", 0x1111_0001),
        ("locales/dialog.tsv", b"ENGLISH_DIALOG_V1", 0x2222_0001),
    ]);
    let vanilla_v1_cat = build_catalog_bytes(&vanilla_v1).unwrap();
    fs::write(res_dir.join("sworcery.dat"), &vanilla_v1).unwrap();
    fs::write(res_dir.join("sworcery.dat.cat"), &vanilla_v1_cat).unwrap();

    let es_bundle = build_synthetic_locale_bundle(
        "es",
        &[("locales/dialog.tsv", b"SPANISH_DIALOG", 0xAAAA_9999)],
    );

    install_patch_from_bundle(&res_dir, &es_bundle).unwrap();
    assert!(
        inspect_patch_status_with(&res_dir, Some(&es_bundle), Some("es"))
            .unwrap()
            .installed
    );

    // Simulate Steam "Verify integrity of game files": overwrites `.dat` & `.cat` back to vanilla
    // WITHOUT deleting `sworcery.dat.bak`!
    fs::write(res_dir.join("sworcery.dat"), &vanilla_v1).unwrap();
    fs::write(res_dir.join("sworcery.dat.cat"), &vanilla_v1_cat).unwrap();
    assert!(res_dir.join("sworcery.dat.bak").is_file());

    let after_verify = inspect_patch_status_with(&res_dir, Some(&es_bundle), Some("es")).unwrap();
    assert!(!after_verify.installed);
    assert!(!after_verify.has_any_patch);
    assert_eq!(after_verify.installed_locale, None);
    assert!(after_verify.has_backup);

    // Simulate a Steam game update (`vanilla_v2` updates `music/theme.ogg`) while old `.bak` lingers:
    // Re-installing Spanish must refresh `.bak` to `vanilla_v2` instead of reverting to stale v1!
    let vanilla_v2 = build_synthetic_pkzip(&[
        ("music/theme.ogg", b"VANILLA_MUSIC_V2_UPDATED", 0x1111_0002),
        ("locales/dialog.tsv", b"ENGLISH_DIALOG_V2", 0x2222_0002),
    ]);
    fs::write(res_dir.join("sworcery.dat"), &vanilla_v2).unwrap();

    install_patch_from_bundle(&res_dir, &es_bundle).unwrap();
    assert_eq!(
        fs::read(res_dir.join("sworcery.dat.bak")).unwrap(),
        vanilla_v2
    );
    let patched_v2 = fs::read(res_dir.join("sworcery.dat")).unwrap();
    assert!(patched_v2
        .windows(b"VANILLA_MUSIC_V2_UPDATED".len())
        .any(|w| w == b"VANILLA_MUSIC_V2_UPDATED"));
    assert!(patched_v2
        .windows(b"SPANISH_DIALOG".len())
        .any(|w| w == b"SPANISH_DIALOG"));
}

#[test]
fn tracks_patch_version_in_eocd_metadata_and_distinguishes_reinstall_from_update() {
    let tmp = TempDir::new("version_tracking");
    let res_dir = tmp.path().join("Sworcery/res");
    fs::create_dir_all(&res_dir).unwrap();

    let vanilla = build_synthetic_pkzip(&[("locales/dialog.tsv", b"ENGLISH_V1", 0x1111_0001)]);
    fs::write(res_dir.join("sworcery.dat"), &vanilla).unwrap();

    let es_v1 = build_synthetic_versioned_bundle(
        "es",
        Some("v1.0.0"),
        &[("locales/dialog.tsv", b"SPANISH_V1", 0xAAAA_0001)],
    );
    let es_v2 = build_synthetic_versioned_bundle(
        "es",
        Some("1.1.0"),
        &[("locales/dialog.tsv", b"SPANISH_V2", 0xAAAA_0002)],
    );

    // Install v1.0.0 and inspect with the SAME v1.0.0 bundle -> installed, update_available = false
    install_patch_from_bundle(&res_dir, &es_v1).unwrap();
    let same_ver = inspect_patch_status_with(&res_dir, Some(&es_v1), Some("es")).unwrap();
    assert!(same_ver.installed);
    assert!(!same_ver.update_available);
    assert_eq!(same_ver.installed_version.as_deref(), Some("1.0.0"));
    assert_eq!(same_ver.target_version.as_deref(), Some("1.0.0"));

    // Inspect the v1.0.0 installation with a newer v1.1.0 bundle -> installed, update_available = true
    let newer_ver = inspect_patch_status_with(&res_dir, Some(&es_v2), Some("es")).unwrap();
    assert!(newer_ver.installed);
    assert!(newer_ver.update_available);
    assert_eq!(newer_ver.installed_version.as_deref(), Some("1.0.0"));
    assert_eq!(newer_ver.target_version.as_deref(), Some("1.1.0"));

    // After applying v1.1.0, update_available clears back to false
    install_patch_from_bundle(&res_dir, &es_v2).unwrap();
    let after_update = inspect_patch_status_with(&res_dir, Some(&es_v2), Some("es")).unwrap();
    assert!(after_update.installed);
    assert!(!after_update.update_available);
    assert_eq!(after_update.installed_version.as_deref(), Some("1.1.0"));
}
