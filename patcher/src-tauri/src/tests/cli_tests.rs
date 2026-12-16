use std::fs;
use std::path::PathBuf;

use crate::cli::{
    execute_cli_with, execute_cli_with_locale, parse_cli_args, CliCommand, TargetSelector,
};
use crate::discovery::DetectedInstallation;
use crate::pkzip_merge::build_catalog_bytes;
use crate::tests::support::{build_synthetic_locale_bundle, build_synthetic_pkzip, TempDir};

fn to_args(slice: &[&str]) -> Vec<String> {
    slice.iter().map(|s| (*s).to_string()).collect()
}

#[test]
fn launches_gui_when_no_args_or_macos_finder_flags_are_present() {
    assert_eq!(parse_cli_args(&to_args(&[])).unwrap(), CliCommand::LaunchGui);
    assert_eq!(
        parse_cli_args(&to_args(&["-psn_0_123456"])).unwrap(),
        CliCommand::LaunchGui
    );
    assert_eq!(
        parse_cli_args(&to_args(&["-NSDocumentRevisionsDebugMode", "YES"])).unwrap(),
        CliCommand::LaunchGui
    );
    assert_eq!(
        parse_cli_args(&to_args(&[
            "-psn_0_123456",
            "-NSDocumentRevisionsDebugMode",
            "YES"
        ]))
        .unwrap(),
        CliCommand::LaunchGui
    );
}

#[test]
fn parses_all_cli_subcommands_options_and_rejects_invalid_combinations() {
    assert_eq!(parse_cli_args(&to_args(&["--help"])).unwrap(), CliCommand::Help);
    assert_eq!(
        parse_cli_args(&to_args(&["install", "-h"])).unwrap(),
        CliCommand::Help
    );
    assert_eq!(
        parse_cli_args(&to_args(&["--version"])).unwrap(),
        CliCommand::Version
    );
    assert_eq!(
        parse_cli_args(&to_args(&["detect", "--json"])).unwrap(),
        CliCommand::Detect { json: true }
    );
    assert_eq!(
        parse_cli_args(&to_args(&["status", "/games/sworcery"])).unwrap(),
        CliCommand::Status {
            target: TargetSelector::Path(PathBuf::from("/games/sworcery")),
            json: false,
        }
    );
    assert_eq!(
        parse_cli_args(&to_args(&[
            "install",
            "--index",
            "1",
            "--bundle",
            "/tmp/es.patch.zip"
        ]))
        .unwrap(),
        CliCommand::Install {
            target: TargetSelector::Index(1),
            bundle_override: Some(PathBuf::from("/tmp/es.patch.zip")),
        }
    );
    assert_eq!(
        parse_cli_args(&to_args(&["uninstall", "--path", "/opt/sworcery"])).unwrap(),
        CliCommand::Remove {
            target: TargetSelector::Path(PathBuf::from("/opt/sworcery")),
        }
    );

    assert!(parse_cli_args(&to_args(&["unknown-cmd"])).is_err());
    assert!(parse_cli_args(&to_args(&["install", "--index", "abc"])).is_err());
    assert!(parse_cli_args(&to_args(&[
        "install",
        "--path",
        "/a",
        "--index",
        "0"
    ]))
    .is_err());
}

#[test]
fn executes_headless_status_install_and_remove_lifecycle() {
    let tmp = TempDir::new("cli_lifecycle");
    let res_dir = tmp.path().join("Sworcery/res");
    fs::create_dir_all(&res_dir).unwrap();

    let vanilla_dat = build_synthetic_pkzip(&[
        ("music/theme.ogg", b"VANILLA_MUSIC", 0x1111_1111),
        ("locales/dialog.tsv", b"ENGLISH_DIALOG", 0x2222_2222),
    ]);
    let vanilla_cat = build_catalog_bytes(&vanilla_dat).unwrap();
    fs::write(res_dir.join("sworcery.dat"), &vanilla_dat).unwrap();
    fs::write(res_dir.join("sworcery.dat.cat"), &vanilla_cat).unwrap();

    let external_bundle = build_synthetic_pkzip(&[(
        "locales/dialog.tsv",
        b"SPANISH_CLI_DIALOG",
        0x9999_9999,
    )]);
    let bundle_path = tmp.path().join("custom.patch.zip");
    fs::write(&bundle_path, &external_bundle).unwrap();

    let single_detected = || {
        vec![DetectedInstallation {
            path: res_dir.to_string_lossy().into_owned(),
            canonical_path: res_dir.to_string_lossy().into_owned(),
            store: "Steam".to_string(),
        }]
    };

    // 1. Status before install (auto-detected single install)
    let mut out = Vec::new();
    execute_cli_with(
        CliCommand::Status {
            target: TargetSelector::Auto,
            json: false,
        },
        single_detected,
        None,
        &mut out,
    )
    .unwrap();
    assert!(String::from_utf8(out).unwrap().contains("NOT INSTALLED"));

    // 2. Install using `--bundle` override (works even when `embedded_bundle` is `None`)
    let mut out = Vec::new();
    execute_cli_with(
        CliCommand::Install {
            target: TargetSelector::Auto,
            bundle_override: Some(bundle_path),
        },
        single_detected,
        None,
        &mut out,
    )
    .unwrap();
    assert!(String::from_utf8(out)
        .unwrap()
        .contains("Patch installed successfully"));

    // 3. Status JSON reports `"patched": true`
    let mut out = Vec::new();
    execute_cli_with(
        CliCommand::Status {
            target: TargetSelector::Auto,
            json: true,
        },
        single_detected,
        None,
        &mut out,
    )
    .unwrap();
    let status_json: serde_json::Value = serde_json::from_slice(&out).unwrap();
    assert_eq!(status_json["patched"], serde_json::Value::Bool(true));

    // 4. Remove restores original vanilla archive
    let mut out = Vec::new();
    execute_cli_with(
        CliCommand::Remove {
            target: TargetSelector::Auto,
        },
        single_detected,
        None,
        &mut out,
    )
    .unwrap();
    assert!(String::from_utf8(out).unwrap().contains("Patch removed"));
    assert_eq!(fs::read(res_dir.join("sworcery.dat")).unwrap(), vanilla_dat);
}

#[test]
fn guards_against_ambiguous_multi_store_auto_install_and_supports_index_selection() {
    let tmp = TempDir::new("cli_multi");
    let steam_dir = tmp.path().join("Steam/res");
    let epic_dir = tmp.path().join("Epic/res");
    fs::create_dir_all(&steam_dir).unwrap();
    fs::create_dir_all(&epic_dir).unwrap();

    let vanilla_dat = build_synthetic_pkzip(&[("locales/dialog.tsv", b"VANILLA", 0x1234_5678)]);
    fs::write(steam_dir.join("sworcery.dat"), &vanilla_dat).unwrap();
    fs::write(epic_dir.join("sworcery.dat"), &vanilla_dat).unwrap();

    let embedded_bundle =
        build_synthetic_pkzip(&[("locales/dialog.tsv", b"PATCHED_EPIC", 0x8765_4321)]);

    let multi_detected = || {
        vec![
            DetectedInstallation {
                path: steam_dir.to_string_lossy().into_owned(),
                canonical_path: steam_dir.to_string_lossy().into_owned(),
                store: "Steam".to_string(),
            },
            DetectedInstallation {
                path: epic_dir.to_string_lossy().into_owned(),
                canonical_path: epic_dir.to_string_lossy().into_owned(),
                store: "Epic Games".to_string(),
            },
        ]
    };

    // Ambiguous `install` with no `--index` or `--path` refuses to guess
    let mut out = Vec::new();
    let err = execute_cli_with(
        CliCommand::Install {
            target: TargetSelector::Auto,
            bundle_override: None,
        },
        multi_detected,
        Some(&embedded_bundle),
        &mut out,
    )
    .unwrap_err();
    assert!(err.contains("Multiple (2) installations detected"));
    assert!(!steam_dir.join("sworcery.dat.bak").exists());
    assert!(!epic_dir.join("sworcery.dat.bak").exists());

    // Explicit `--index 1` patches only Epic Games
    let mut out = Vec::new();
    execute_cli_with(
        CliCommand::Install {
            target: TargetSelector::Index(1),
            bundle_override: None,
        },
        multi_detected,
        Some(&embedded_bundle),
        &mut out,
    )
    .unwrap();
    assert!(!steam_dir.join("sworcery.dat.bak").exists());
    assert!(epic_dir.join("sworcery.dat.bak").exists());
}

#[test]
fn cli_status_reports_cross_locale_installation_as_unpatched_for_target_language() {
    let tmp = TempDir::new("cli_cross_locale");
    let res_dir = tmp.path().join("Sworcery/res");
    fs::create_dir_all(&res_dir).unwrap();

    let vanilla_dat = build_synthetic_pkzip(&[("locales/dialog.tsv", b"ENGLISH", 0x1111_1111)]);
    fs::write(res_dir.join("sworcery.dat"), &vanilla_dat).unwrap();

    let es_bundle =
        build_synthetic_locale_bundle("es", &[("locales/dialog.tsv", b"ESPANOL", 0x2222_2222)]);
    let pt_bundle =
        build_synthetic_locale_bundle("pt", &[("locales/dialog.tsv", b"PORTUGUES", 0x3333_3333)]);

    let single_detected = || {
        vec![DetectedInstallation {
            path: res_dir.to_string_lossy().into_owned(),
            canonical_path: res_dir.to_string_lossy().into_owned(),
            store: "Steam".to_string(),
        }]
    };

    // Install Spanish
    let mut out = Vec::new();
    execute_cli_with_locale(
        CliCommand::Install {
            target: TargetSelector::Auto,
            bundle_override: None,
        },
        single_detected,
        Some(&es_bundle),
        Some("es"),
        &mut out,
    )
    .unwrap();

    // Query status from Portuguese CLI binary (`pt` bundle): must report `patched: false`,
    // `installed_locale: "es"`, `target_locale: "pt"`!
    let mut json_out = Vec::new();
    execute_cli_with_locale(
        CliCommand::Status {
            target: TargetSelector::Auto,
            json: true,
        },
        single_detected,
        Some(&pt_bundle),
        Some("pt"),
        &mut json_out,
    )
    .unwrap();
    let parsed: serde_json::Value = serde_json::from_slice(&json_out).unwrap();
    assert_eq!(parsed["patched"], serde_json::Value::Bool(false));
    assert_eq!(
        parsed["installed_locale"],
        serde_json::Value::String("es".into())
    );
    assert_eq!(
        parsed["target_locale"],
        serde_json::Value::String("pt".into())
    );

    let mut text_out = Vec::new();
    execute_cli_with_locale(
        CliCommand::Status {
            target: TargetSelector::Auto,
            json: false,
        },
        single_detected,
        Some(&pt_bundle),
        Some("pt"),
        &mut text_out,
    )
    .unwrap();
    let rendered = String::from_utf8(text_out).unwrap();
    assert!(rendered.contains("NOT INSTALLED (other locale active: es)"));
}
