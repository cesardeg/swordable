use std::collections::HashSet;
use std::fs;
use std::path::PathBuf;

use crate::discovery::{
    canonical_game_path, is_sworcery_name, parse_acf_installdir, parse_epic_manifest_item,
    parse_legendary_installed_json, parse_lutris_game_yml, parse_reg_matching_subkeys,
    parse_reg_query_value, parse_vdf_library_paths, register_candidate, resolve_game_folder,
};
use crate::tests::support::TempDir;

#[test]
fn identifies_sworcery_names_without_false_positives() {
    assert!(is_sworcery_name("Superbrothers: Sword & Sworcery EP"));
    assert!(is_sworcery_name("SuperbrothersSwordAndSworceryEP"));
    assert!(is_sworcery_name("swordandsworcery_pc.exe"));
    assert!(is_sworcery_name("sworcery"));
    assert!(is_sworcery_name("Superbrothers - Sword & Somethings"));

    // Similar unrelated titles must not match
    assert!(!is_sworcery_name("Sword Art Online"));
    assert!(!is_sworcery_name("Broken Sword: Director's Cut"));
    assert!(!is_sworcery_name("Celeste"));
}

#[test]
fn parses_modern_legacy_and_commented_vdf_libraries() {
    let modern = r#"
"libraryfolders"
{
	"0"
	{
		"path"		"C:\\Program Files (x86)\\Steam" // default install
		"label"		"Main \"SSD\""
	}
	"1"
	{
		"path"		"D:\\SteamLibrary"
	}
	"2"
	{
		"path"		"/run/media/mmcblk0p1"
	}
}
"#;
    assert_eq!(
        parse_vdf_library_paths(modern),
        vec![
            PathBuf::from(r"C:\Program Files (x86)\Steam"),
            PathBuf::from(r"D:\SteamLibrary"),
            PathBuf::from("/run/media/mmcblk0p1"),
        ]
    );

    let legacy = r#"
"LibraryFolders"
{
	"TimeNextStatsReport"		"1600000000"
	"1"		"E:\\Games\\Steam"
	"BaseInstallFolder_1"		"/mnt/games/Steam"
}
"#;
    assert_eq!(
        parse_vdf_library_paths(legacy),
        vec![
            PathBuf::from(r"E:\Games\Steam"),
            PathBuf::from("/mnt/games/Steam"),
        ]
    );
}

#[test]
fn parses_steam_acf_installdir() {
    let acf = r#"
"AppState"
{
	"appid"		"204060"
	"name"		"Superbrothers: Sword & Sworcery EP"
	"installdir"		"Superbrothers Sword & Sworcery EP"
}
"#;
    assert_eq!(
        parse_acf_installdir(acf).as_deref(),
        Some("Superbrothers Sword & Sworcery EP")
    );
    assert_eq!(parse_acf_installdir(""), None);
}

#[test]
fn parses_epic_manifest_item_and_handles_corrupt_json() {
    let matching = r#"{
        "DisplayName": "Superbrothers: Sword & Sworcery EP",
        "AppName": "SomeEpicAppCode",
        "LaunchExecutable": "swordandsworcery_pc.exe",
        "InstallLocation": "C:\\Program Files\\Epic Games\\SuperbrothersSwordAndSworceryEP"
    }"#;
    assert_eq!(
        parse_epic_manifest_item(matching),
        Some(PathBuf::from(
            r"C:\Program Files\Epic Games\SuperbrothersSwordAndSworceryEP"
        ))
    );

    let other_game = r#"{
        "DisplayName": "Hades",
        "AppName": "Hades",
        "InstallLocation": "C:\\Program Files\\Epic Games\\Hades"
    }"#;
    assert_eq!(parse_epic_manifest_item(other_game), None);
    assert_eq!(parse_epic_manifest_item("{corrupt json"), None);
}

#[test]
fn parses_legendary_installed_json_and_handles_invalid_shapes() {
    let json = r#"{
        "abc123": {
            "app_name": "abc123",
            "title": "Superbrothers: Sword & Sworcery EP",
            "executable": "swordandsworcery_pc.exe",
            "install_path": "/home/deck/Games/Heroic/SuperbrothersSwordAndSworceryEP"
        },
        "other": {
            "app_name": "other",
            "title": "Celeste",
            "install_path": "/home/deck/Games/Heroic/Celeste"
        }
    }"#;
    assert_eq!(
        parse_legendary_installed_json(json),
        vec![PathBuf::from(
            "/home/deck/Games/Heroic/SuperbrothersSwordAndSworceryEP"
        )]
    );
    assert!(parse_legendary_installed_json("[]").is_empty());
    assert!(parse_legendary_installed_json("not_json").is_empty());
}

#[test]
fn parses_lutris_game_yml() {
    let yml = r#"
game:
  exe: /home/user/Games/sworcery/swordandsworcery_pc.exe
  working_dir: /home/user/Games/sworcery
"#;
    let dirs = parse_lutris_game_yml("superbrothers-sword-and-sworcery-ep.yml", yml);
    assert!(dirs.contains(&PathBuf::from("/home/user/Games/sworcery")));
    assert!(parse_lutris_game_yml("celeste.yml", "game:\n  dir: /games/celeste\n").is_empty());
}

#[test]
fn parses_windows_reg_query_output_safely() {
    let out = r#"
HKEY_CURRENT_USER\Software\Valve\Steam
    SteamPath    REG_SZ    c:/program files (x86)/steam
    İnvalidPrefix    REG_SZ    should_not_panic_on_multibyte_utf8
    Language    REG_SZ    english
"#;
    assert_eq!(
        parse_reg_query_value(out, "SteamPath").as_deref(),
        Some("c:/program files (x86)/steam")
    );
    assert_eq!(parse_reg_query_value(out, "InvalidPrefix"), None);

    let search_out = r#"
HKEY_LOCAL_MACHINE\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Sworcery_is1
    DisplayName    REG_SZ    Superbrothers: Sword & Sworcery EP

End of search: 1 match(es) found.
"#;
    assert_eq!(
        parse_reg_matching_subkeys(search_out),
        vec![
            r"HKEY_LOCAL_MACHINE\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Sworcery_is1"
        ]
    );
}

#[test]
fn resolves_all_game_folder_layouts() {
    let tmp = TempDir::new("layouts");
    let root = tmp.path();

    // 1. Direct root layout (legacy)
    let legacy = root.join("legacy");
    fs::create_dir_all(&legacy).unwrap();
    fs::write(legacy.join("sworcery.dat"), b"test").unwrap();
    assert_eq!(resolve_game_folder(&legacy), Some(legacy.clone()));
    assert_eq!(
        resolve_game_folder(&legacy.join("sworcery.dat")),
        Some(legacy)
    );

    // 2. Windows / Linux Refresh (`res/sworcery.dat`)
    let refresh = root.join("refresh");
    fs::create_dir_all(refresh.join("res")).unwrap();
    fs::write(refresh.join("swordandsworcery_pc.exe"), b"exe").unwrap();
    fs::write(refresh.join("res/sworcery.dat"), b"test").unwrap();
    assert_eq!(resolve_game_folder(&refresh), Some(refresh.join("res")));
    assert_eq!(
        resolve_game_folder(&refresh.join("res")),
        Some(refresh.join("res"))
    );

    // 3. macOS Steam Refresh (nested `.app/Contents/Resources/Game`)
    let mac_steam = root.join("mac_steam");
    let mac_game_dir = mac_steam.join("swordandsworcery_pc.app/Contents/Resources/Game");
    fs::create_dir_all(&mac_game_dir).unwrap();
    fs::write(mac_game_dir.join("sworcery.dat"), b"test").unwrap();
    assert_eq!(resolve_game_folder(&mac_steam), Some(mac_game_dir.clone()));
    assert_eq!(
        resolve_game_folder(&mac_steam.join("swordandsworcery_pc.app")),
        Some(mac_game_dir)
    );

    // 4. macOS App Store / Humble (`Contents/Resources/res`)
    let mac_app = root.join("Superbrothers Sword & Sworcery EP.app");
    let mac_res = mac_app.join("Contents/Resources/res");
    fs::create_dir_all(&mac_res).unwrap();
    fs::write(mac_res.join("sworcery.dat"), b"test").unwrap();
    assert_eq!(resolve_game_folder(&mac_app), Some(mac_res));

    // 5. Rejects folder with only executable and no sworcery.dat
    let invalid = root.join("invalid");
    fs::create_dir_all(&invalid).unwrap();
    fs::write(invalid.join("swordandsworcery_pc.exe"), b"exe").unwrap();
    assert_eq!(resolve_game_folder(&invalid), None);
}

#[test]
fn deduplicates_candidates_and_preserves_first_store_priority() {
    let tmp = TempDir::new("dedup");
    let real_install = tmp.path().join("real_game/res");
    fs::create_dir_all(&real_install).unwrap();
    fs::write(real_install.join("sworcery.dat"), b"data").unwrap();

    let mut seen = HashSet::new();
    let mut results = Vec::new();

    // Register via parent folder first ("Steam"), then direct `res/` ("Fallback")
    register_candidate(
        "Steam",
        &tmp.path().join("real_game"),
        &mut seen,
        &mut results,
    );
    register_candidate("Fallback", &real_install, &mut seen, &mut results);

    #[cfg(unix)]
    {
        let symlink_path = tmp.path().join("steam_symlink");
        std::os::unix::fs::symlink(tmp.path().join("real_game"), &symlink_path).unwrap();
        register_candidate("Steam (Symlink)", &symlink_path, &mut seen, &mut results);
    }

    assert_eq!(results.len(), 1);
    assert_eq!(results[0].store, "Steam");
    assert_eq!(
        canonical_game_path(&tmp.path().join("real_game"))
            .unwrap()
            .to_string_lossy(),
        results[0].canonical_path
    );
}
