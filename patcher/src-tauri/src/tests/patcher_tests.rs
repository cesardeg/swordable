use std::fs;
use std::io::{self, ErrorKind};
use std::path::Path;

use crate::patcher::{
    backup_path_for, check_patch_status_at, format_io_error, install_patch_from_bytes,
    install_patch_from_dir, remove_patch_at,
};
use crate::tests::support::TempDir;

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
    let assets_dir = tmp.path().join("assets");
    fs::create_dir_all(&res_dir).unwrap();
    fs::create_dir_all(&assets_dir).unwrap();

    fs::write(res_dir.join("sworcery.dat"), b"vanilla_dat").unwrap();
    fs::write(res_dir.join("sworcery.dat.cat"), b"vanilla_cat").unwrap();
    fs::write(assets_dir.join("sworcery.dat"), b"spanish_dat").unwrap();
    fs::write(assets_dir.join("sworcery.dat.cat"), b"spanish_cat").unwrap();

    // 1. Initially unpatched (even when queried via parent `game_root`)
    assert!(!check_patch_status_at(&game_root).unwrap());

    // 2. Install via parent `game_root` — must resolve into `res/`
    install_patch_from_dir(&game_root, &assets_dir).unwrap();
    assert!(check_patch_status_at(&game_root).unwrap());
    assert!(!game_root.join("sworcery.dat").exists());
    assert_eq!(fs::read(res_dir.join("sworcery.dat")).unwrap(), b"spanish_dat");
    assert_eq!(
        fs::read(res_dir.join("sworcery.dat.cat")).unwrap(),
        b"spanish_cat"
    );
    assert_eq!(
        fs::read(res_dir.join("sworcery.dat.bak")).unwrap(),
        b"vanilla_dat"
    );
    assert_eq!(
        fs::read(res_dir.join("sworcery.dat.cat.bak")).unwrap(),
        b"vanilla_cat"
    );

    // 3. Remove patch — restores exact vanilla bytes and deletes `.bak` files
    remove_patch_at(&game_root).unwrap();
    assert!(!check_patch_status_at(&game_root).unwrap());
    assert_eq!(fs::read(res_dir.join("sworcery.dat")).unwrap(), b"vanilla_dat");
    assert_eq!(
        fs::read(res_dir.join("sworcery.dat.cat")).unwrap(),
        b"vanilla_cat"
    );
    assert!(!res_dir.join("sworcery.dat.bak").exists());
    assert!(!res_dir.join("sworcery.dat.cat.bak").exists());
}

#[test]
fn reinstalling_update_preserves_original_vanilla_backup() {
    let tmp = TempDir::new("reinstall");
    let game_dir = tmp.path().join("game");
    let assets_v1 = tmp.path().join("assets_v1");
    let assets_v2 = tmp.path().join("assets_v2");
    fs::create_dir_all(&game_dir).unwrap();
    fs::create_dir_all(&assets_v1).unwrap();
    fs::create_dir_all(&assets_v2).unwrap();

    fs::write(game_dir.join("sworcery.dat"), b"ORIGINAL_VANILLA").unwrap();
    fs::write(assets_v1.join("sworcery.dat"), b"PATCH_V1").unwrap();
    fs::write(assets_v2.join("sworcery.dat"), b"PATCH_V2").unwrap();

    install_patch_from_dir(&game_dir, &assets_v1).unwrap();
    install_patch_from_dir(&game_dir, &assets_v2).unwrap();

    // Active file must be v2, while `.bak` MUST still hold ORIGINAL_VANILLA (not v1!)
    assert_eq!(fs::read(game_dir.join("sworcery.dat")).unwrap(), b"PATCH_V2");
    assert_eq!(
        fs::read(game_dir.join("sworcery.dat.bak")).unwrap(),
        b"ORIGINAL_VANILLA"
    );

    // Removing after update restores ORIGINAL_VANILLA
    remove_patch_at(&game_dir).unwrap();
    assert_eq!(
        fs::read(game_dir.join("sworcery.dat")).unwrap(),
        b"ORIGINAL_VANILLA"
    );
}

#[test]
fn works_without_optional_cat_file_and_rejects_missing_required_dat() {
    let tmp = TempDir::new("optional_files");
    let game_dir = tmp.path().join("game");
    let assets_no_cat = tmp.path().join("assets_no_cat");
    let empty_assets = tmp.path().join("empty_assets");
    fs::create_dir_all(&game_dir).unwrap();
    fs::create_dir_all(&assets_no_cat).unwrap();
    fs::create_dir_all(&empty_assets).unwrap();

    fs::write(game_dir.join("sworcery.dat"), b"vanilla").unwrap();
    fs::write(assets_no_cat.join("sworcery.dat"), b"patched_only_dat").unwrap();

    // Missing required `sworcery.dat` in assets must error without creating a `.bak`
    let err = install_patch_from_dir(&game_dir, &empty_assets).unwrap_err();
    assert!(err.contains("Missing translation file: sworcery.dat"));
    assert!(!game_dir.join("sworcery.dat.bak").exists());
    assert_eq!(fs::read(game_dir.join("sworcery.dat")).unwrap(), b"vanilla");

    // Missing `src_dir` altogether returns clear error
    let missing_src = tmp.path().join("does_not_exist");
    assert!(install_patch_from_dir(&game_dir, &missing_src)
        .unwrap_err()
        .contains("Translation source not found"));

    // Installing with only `sworcery.dat` (no `.cat`) succeeds cleanly
    install_patch_from_dir(&game_dir, &assets_no_cat).unwrap();
    assert!(check_patch_status_at(&game_dir).unwrap());
    assert!(!game_dir.join("sworcery.dat.cat").exists());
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
    // Frontend `main.js` checks `String(err).toLowerCase().includes('permission denied')`
    let err = io::Error::new(ErrorKind::PermissionDenied, "access denied");
    let msg = format_io_error(err, Path::new("/Applications/Sworcery.app"));
    assert!(msg.to_lowercase().contains("permission denied"));
    assert!(msg.contains("/Applications/Sworcery.app"));
}

#[test]
fn installs_directly_from_embedded_bytes_without_external_assets_dir() {
    let tmp = TempDir::new("embedded_bytes");
    let res_dir = tmp.path().join("game/res");
    fs::create_dir_all(&res_dir).unwrap();
    fs::write(res_dir.join("sworcery.dat"), b"vanilla_bytes").unwrap();
    fs::write(res_dir.join("sworcery.dat.cat"), b"vanilla_cat").unwrap();

    // Empty dat payload must fail without touching game files
    assert!(install_patch_from_bytes(&tmp.path().join("game"), b"", None).is_err());
    assert!(!res_dir.join("sworcery.dat.bak").exists());

    // Valid embedded payload writes files directly and backs up originals
    install_patch_from_bytes(
        &tmp.path().join("game"),
        b"embedded_dat_payload",
        Some(b"embedded_cat_payload"),
    )
    .unwrap();
    assert_eq!(
        fs::read(res_dir.join("sworcery.dat")).unwrap(),
        b"embedded_dat_payload"
    );
    assert_eq!(
        fs::read(res_dir.join("sworcery.dat.cat")).unwrap(),
        b"embedded_cat_payload"
    );
    assert_eq!(
        fs::read(res_dir.join("sworcery.dat.bak")).unwrap(),
        b"vanilla_bytes"
    );
}
