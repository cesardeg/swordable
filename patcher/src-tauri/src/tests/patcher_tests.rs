use std::fs;
use std::io::{self, ErrorKind};
use std::path::Path;

use crate::patcher::{
    backup_path_for, check_patch_status_at, format_io_error, install_patch_from_bundle,
    remove_patch_at,
};
use crate::pkzip_merge::build_catalog_bytes;
use crate::tests::support::{build_synthetic_pkzip, TempDir};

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
    assert!(empty_err.contains("Missing translation patch bundle"));
    assert!(!res_dir.join("sworcery.dat.bak").exists());

    // Malformed ZIP bundle fails in memory before creating any backup
    assert!(install_patch_from_bundle(&tmp.path().join("game"), b"CORRUPT_DATA").is_err());
    assert!(!res_dir.join("sworcery.dat.bak").exists());
    assert_eq!(fs::read(res_dir.join("sworcery.dat")).unwrap(), vanilla_dat);
}

#[test]
fn errors_cleanly_on_invalid_folder_or_unpatched_remove() {
    let tmp = TempDir::new("errors");
    let missing_dir = tmp.path().join("missing");
    assert!(check_patch_status_at(&missing_dir)
        .unwrap_err()
        .contains("Folder does not exist"));

    let not_game = tmp.path().join("not_game");
    fs::create_dir_all(&not_game).unwrap();
    assert!(check_patch_status_at(&not_game)
        .unwrap_err()
        .contains("sworcery.dat not found"));

    let unpatched_game = tmp.path().join("unpatched");
    fs::create_dir_all(&unpatched_game).unwrap();
    fs::write(unpatched_game.join("sworcery.dat"), b"vanilla").unwrap();
    assert!(remove_patch_at(&unpatched_game)
        .unwrap_err()
        .contains("No backup files found"));
}

#[test]
fn permission_denied_error_matches_frontend_contract() {
    // Frontend `classifyPatchOperationError` checks `permission denied` case-insensitively
    let err = io::Error::new(ErrorKind::PermissionDenied, "access denied");
    let msg = format_io_error(err, Path::new("/Applications/Sworcery.app"));
    assert!(msg.to_lowercase().contains("permission denied"));
    assert!(msg.contains("/Applications/Sworcery.app"));
}
