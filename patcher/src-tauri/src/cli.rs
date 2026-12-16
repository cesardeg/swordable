//! Headless CLI mode for `sworcery-patcher`.
//!
//! When invoked without CLI arguments (e.g. double-clicking the executable or `.app` bundle),
//! the application launches the Tauri GUI window. When invoked with CLI arguments (`detect`,
//! `status`, `install`, `remove`, `--help`, `--version`), it executes directly in the terminal
//! in milliseconds without initializing a WebView window.

use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};

use crate::discovery::{self, DetectedInstallation};
use crate::patcher;

#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) enum TargetSelector {
    Auto,
    Path(PathBuf),
    Index(usize),
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) enum CliCommand {
    LaunchGui,
    Help,
    Version,
    Detect {
        json: bool,
    },
    Status {
        target: TargetSelector,
        json: bool,
    },
    Install {
        target: TargetSelector,
        bundle_override: Option<PathBuf>,
    },
    Remove {
        target: TargetSelector,
    },
}

pub(crate) const USAGE_TEXT: &str = "\
Sworcery Patcher — Hybrid GUI & Headless CLI

USAGE:
  sworcery-patcher                         Launch the graphical desktop window
  sworcery-patcher <COMMAND> [OPTIONS]     Run headlessly in the terminal (no GUI)

COMMANDS:
  detect [--json]                          List all auto-detected game installations
  status [PATH] [OPTIONS]                  Check whether the translation patch is installed
  install [PATH] [OPTIONS]                 Install or update the translation patch
  remove [PATH] [OPTIONS]                  Remove the patch and restore original .bak files
  help                                     Print this help message
  version                                  Print version information

OPTIONS:
  -p, --path <PATH>                        Target game folder, .app bundle, res/, or sworcery.dat
  -i, --index <N>                          Select the N-th auto-detected installation (0-based)
  -b, --bundle <FILE>                      Use an external sworcery.patch.zip instead of embedded data
      --json                               Format `detect` / `status` output as JSON
  -h, --help                               Print help
  -V, --version                            Print version

EXAMPLES:
  sworcery-patcher detect
  sworcery-patcher status
  sworcery-patcher install
  sworcery-patcher install --index 0
  sworcery-patcher install \"/path/to/Superbrothers Sword & Sworcery EP\"
  sworcery-patcher install --bundle ../build/patch-bundle/es/sworcery.patch.zip
  sworcery-patcher remove
";

enum ParsedTargetOptions {
    Help,
    Args {
        target: TargetSelector,
        json: bool,
        bundle: Option<PathBuf>,
    },
}

fn strip_macos_launch_args(args: &[String]) -> Vec<&str> {
    let mut out = Vec::with_capacity(args.len());
    let mut i = 0;

    while i < args.len() {
        let arg = args[i].as_str();
        if arg.starts_with("-psn_") {
            i += 1;
            continue;
        }
        if arg == "-NSDocumentRevisionsDebugMode" {
            i += 1;
            if matches!(args.get(i).map(String::as_str), Some("YES" | "NO")) {
                i += 1;
            }
            continue;
        }
        out.push(arg);
        i += 1;
    }

    out
}

/// Parses raw process arguments (excluding `argv[0]`) into a structured `CliCommand`.
pub(crate) fn parse_cli_args(args: &[String]) -> Result<CliCommand, String> {
    let filtered = strip_macos_launch_args(args);

    let Some(&subcommand) = filtered.first() else {
        return Ok(CliCommand::LaunchGui);
    };

    let rest = &filtered[1..];

    match subcommand {
        "help" | "-h" | "--help" => Ok(CliCommand::Help),
        "version" | "-V" | "--version" => Ok(CliCommand::Version),
        "detect" => {
            let mut json = false;
            for &arg in rest {
                match arg {
                    "--json" => json = true,
                    "-h" | "--help" => return Ok(CliCommand::Help),
                    other => {
                        return Err(format!(
                            "Unknown option '{other}' for `detect`. Run with `--help` for usage."
                        ));
                    }
                }
            }
            Ok(CliCommand::Detect { json })
        }
        "status" => match parse_target_options(rest, true, false)? {
            ParsedTargetOptions::Help => Ok(CliCommand::Help),
            ParsedTargetOptions::Args {
                target,
                json,
                bundle,
            } => {
                debug_assert!(bundle.is_none());
                Ok(CliCommand::Status { target, json })
            }
        },
        "install" => match parse_target_options(rest, false, true)? {
            ParsedTargetOptions::Help => Ok(CliCommand::Help),
            ParsedTargetOptions::Args {
                target,
                bundle: bundle_override,
                ..
            } => Ok(CliCommand::Install {
                target,
                bundle_override,
            }),
        },
        "remove" | "uninstall" => match parse_target_options(rest, false, false)? {
            ParsedTargetOptions::Help => Ok(CliCommand::Help),
            ParsedTargetOptions::Args { target, .. } => Ok(CliCommand::Remove { target }),
        },
        unknown => Err(format!(
            "Unknown command '{unknown}'. Expected one of: detect, status, install, remove, --help."
        )),
    }
}

fn parse_target_options(
    args: &[&str],
    allow_json: bool,
    allow_bundle: bool,
) -> Result<ParsedTargetOptions, String> {
    let mut target: Option<TargetSelector> = None;
    let mut json = false;
    let mut bundle: Option<PathBuf> = None;
    let mut i = 0;

    while i < args.len() {
        match args[i] {
            "-h" | "--help" => {
                return Ok(ParsedTargetOptions::Help);
            }
            "--json" if allow_json => {
                json = true;
            }
            "-p" | "--path" => {
                i += 1;
                let Some(&val) = args.get(i) else {
                    return Err("Option `--path` requires a directory or file path.".into());
                };
                if target.is_some() {
                    return Err("Cannot specify multiple target paths or combine `--path` and `--index`.".into());
                }
                target = Some(TargetSelector::Path(PathBuf::from(val)));
            }
            "-i" | "--index" => {
                i += 1;
                let Some(&val) = args.get(i) else {
                    return Err("Option `--index` requires a 0-based integer.".into());
                };
                let parsed: usize = val
                    .parse()
                    .map_err(|_| format!("Invalid `--index` value '{val}': expected a non-negative integer."))?;
                if target.is_some() {
                    return Err("Cannot specify multiple targets or combine `--path` and `--index`.".into());
                }
                target = Some(TargetSelector::Index(parsed));
            }
            "-b" | "--bundle" if allow_bundle => {
                i += 1;
                let Some(&val) = args.get(i) else {
                    return Err("Option `--bundle` requires a path to `sworcery.patch.zip`.".into());
                };
                bundle = Some(PathBuf::from(val));
            }
            flag if flag.starts_with('-') => {
                return Err(format!(
                    "Unknown option '{flag}'. Run with `--help` for usage."
                ));
            }
            positional => {
                if target.is_some() {
                    return Err(format!(
                        "Unexpected extra positional argument '{positional}'."
                    ));
                }
                target = Some(TargetSelector::Path(PathBuf::from(positional)));
            }
        }
        i += 1;
    }

    Ok(ParsedTargetOptions::Args {
        target: target.unwrap_or(TargetSelector::Auto),
        json,
        bundle,
    })
}

fn format_detected_list_hint(detected: &[DetectedInstallation]) -> String {
    let mut lines = Vec::with_capacity(detected.len());
    for (idx, inst) in detected.iter().enumerate() {
        lines.push(format!("  [{idx}] {} — {}", inst.store, inst.path));
    }
    lines.join("\n")
}

/// Resolves a single target path for mutating commands (`install` / `remove`) or targeted `status`.
pub(crate) fn resolve_single_target_path(
    selector: &TargetSelector,
    detected: &[DetectedInstallation],
    command_name: &str,
) -> Result<PathBuf, String> {
    match selector {
        TargetSelector::Path(p) => Ok(p.clone()),
        TargetSelector::Index(idx) => detected
            .get(*idx)
            .map(|inst| PathBuf::from(&inst.path))
            .ok_or_else(|| {
                if detected.is_empty() {
                    format!(
                        "Requested `--index {idx}`, but no installations were auto-detected. Use `--path <PATH>` instead."
                    )
                } else {
                    format!(
                        "Installation index {idx} is out of range (detected 0..{}):\n{}",
                        detected.len() - 1,
                        format_detected_list_hint(detected)
                    )
                }
            }),
        TargetSelector::Auto => match detected.len() {
            0 => Err(format!(
                "No Sworcery installation auto-detected. Specify a folder explicitly:\n  sworcery-patcher {command_name} --path \"/path/to/game\""
            )),
            1 => Ok(PathBuf::from(&detected[0].path)),
            count => Err(format!(
                "Multiple ({count}) installations detected. Choose one with `--index <N>` or `--path <PATH>`:\n{}",
                format_detected_list_hint(detected)
            )),
        },
    }
}

fn write_detected_installations<W: Write>(
    detected: &[DetectedInstallation],
    embedded_bundle: Option<&[u8]>,
    target_locale_hint: Option<&str>,
    json: bool,
    out: &mut W,
) -> Result<(), String> {
    if json {
        let items: Vec<serde_json::Value> = detected
            .iter()
            .enumerate()
            .map(|(idx, inst)| {
                let report = patcher::inspect_patch_status_with(
                    Path::new(&inst.path),
                    embedded_bundle,
                    target_locale_hint,
                )
                .ok();
                let patched = report.as_ref().map(|r| r.installed).unwrap_or(false);
                let installed_locale = report.as_ref().and_then(|r| r.installed_locale.clone());
                let target_locale = report.as_ref().and_then(|r| r.target_locale.clone());
                serde_json::json!({
                    "index": idx,
                    "store": inst.store,
                    "path": inst.path,
                    "canonical_path": inst.canonical_path,
                    "patched": patched,
                    "installed_locale": installed_locale,
                    "target_locale": target_locale,
                })
            })
            .collect();
        let serialized = serde_json::to_string_pretty(&items)
            .map_err(|e| format!("Failed to serialize JSON: {e}"))?;
        let _ = writeln!(out, "{serialized}");
    } else if detected.is_empty() {
        let _ = writeln!(out, "No Sworcery installations detected.");
    } else {
        let _ = writeln!(out, "Detected {} installation(s):", detected.len());
        for (idx, inst) in detected.iter().enumerate() {
            let status_label = match patcher::inspect_patch_status_with(
                Path::new(&inst.path),
                embedded_bundle,
                target_locale_hint,
            ) {
                Ok(report) if report.installed => match report.installed_locale {
                    Some(loc) => format!("patched: {loc}"),
                    None => "patched".to_string(),
                },
                Ok(report) => match report.installed_locale {
                    Some(loc) => format!("unpatched for target; installed: {loc}"),
                    None => "unpatched".to_string(),
                },
                Err(_) => "invalid".to_string(),
            };
            let _ = writeln!(out, "  [{idx}] {} ({status_label})", inst.store);
            let _ = writeln!(out, "      {}", inst.path);
        }
    }
    Ok(())
}

/// Executes a parsed `CliCommand` using injectable detection, bundle supplier, and output streams.
///
/// Returns `Ok(true)` when handled in CLI mode, `Ok(false)` when GUI should launch, or `Err(msg)`
/// on operational failure.
#[cfg(test)]
pub(crate) fn execute_cli_with<W: Write>(
    command: CliCommand,
    detect_fn: impl FnOnce() -> Vec<DetectedInstallation>,
    embedded_bundle: Option<&[u8]>,
    out: &mut W,
) -> Result<bool, String> {
    execute_cli_with_locale(command, detect_fn, embedded_bundle, None, out)
}

pub(crate) fn execute_cli_with_locale<W: Write>(
    command: CliCommand,
    detect_fn: impl FnOnce() -> Vec<DetectedInstallation>,
    embedded_bundle: Option<&[u8]>,
    target_locale_hint: Option<&str>,
    out: &mut W,
) -> Result<bool, String> {
    match command {
        CliCommand::LaunchGui => Ok(false),
        CliCommand::Help => {
            let _ = write!(out, "{USAGE_TEXT}");
            Ok(true)
        }
        CliCommand::Version => {
            let _ = writeln!(out, "sworcery-patcher {}", env!("CARGO_PKG_VERSION"));
            Ok(true)
        }
        CliCommand::Detect { json } => {
            let detected = detect_fn();
            write_detected_installations(
                &detected,
                embedded_bundle,
                target_locale_hint,
                json,
                out,
            )?;
            Ok(true)
        }
        CliCommand::Status { target, json } => {
            let detected = detect_fn();

            // When `status` is run with no target and multiple installs exist, report all of them
            if matches!(target, TargetSelector::Auto) && detected.len() > 1 {
                write_detected_installations(
                    &detected,
                    embedded_bundle,
                    target_locale_hint,
                    json,
                    out,
                )?;
                return Ok(true);
            }

            let raw_path = resolve_single_target_path(&target, &detected, "status")?;
            let resolved_dir = patcher::validate_game_path(&raw_path).map_err(|e| e.to_string())?;
            let report = patcher::inspect_patch_status_with(
                &resolved_dir,
                embedded_bundle,
                target_locale_hint,
            )
            .map_err(|e| e.to_string())?;

            if json {
                let payload = serde_json::json!({
                    "path": resolved_dir.to_string_lossy(),
                    "patched": report.installed,
                    "installed_locale": report.installed_locale,
                    "target_locale": report.target_locale,
                });
                let serialized = serde_json::to_string_pretty(&payload)
                    .map_err(|e| format!("Failed to serialize JSON: {e}"))?;
                let _ = writeln!(out, "{serialized}");
            } else {
                let state_str = match (report.installed, report.installed_locale.as_deref()) {
                    (true, Some(loc)) => format!("INSTALLED ({loc})"),
                    (true, None) => "INSTALLED".to_string(),
                    (false, Some(loc)) => format!("NOT INSTALLED (other locale active: {loc})"),
                    (false, None) => "NOT INSTALLED".to_string(),
                };
                let _ = writeln!(
                    out,
                    "Status: {state_str}\nFolder: {}",
                    resolved_dir.display()
                );
            }
            Ok(true)
        }
        CliCommand::Install {
            target,
            bundle_override,
        } => {
            let detected = detect_fn();
            let raw_path = resolve_single_target_path(&target, &detected, "install")?;
            let resolved_dir = patcher::validate_game_path(&raw_path).map_err(|e| e.to_string())?;

            let owned_bundle: Option<Vec<u8>> = match bundle_override {
                Some(ref bundle_file) => Some(
                    fs::read(bundle_file)
                        .map_err(|e| format!("Failed to read bundle '{}': {e}", bundle_file.display()))?,
                ),
                None => None,
            };

            let bundle_bytes: &[u8] = match owned_bundle.as_deref().or(embedded_bundle) {
                Some(bytes) => bytes,
                None => {
                    return Err(
                        "Embedded translation bundle not found — pass `--bundle <sworcery.patch.zip>` or run `npm run copy -- <locale>` before building.".into(),
                    );
                }
            };

            patcher::install_patch_from_bundle(&resolved_dir, bundle_bytes)
                .map_err(|e| e.to_string())?;
            let _ = writeln!(
                out,
                "Patch installed successfully in: {}",
                resolved_dir.display()
            );
            Ok(true)
        }
        CliCommand::Remove { target } => {
            let detected = detect_fn();
            let raw_path = resolve_single_target_path(&target, &detected, "remove")?;
            let resolved_dir = patcher::validate_game_path(&raw_path).map_err(|e| e.to_string())?;

            patcher::remove_patch_at(&resolved_dir).map_err(|e| e.to_string())?;
            let _ = writeln!(
                out,
                "Patch removed and original files restored in: {}",
                resolved_dir.display()
            );
            Ok(true)
        }
    }
}

#[cfg(all(target_os = "windows", not(debug_assertions)))]
fn attach_parent_console_on_windows() {
    const ATTACH_PARENT_PROCESS: u32 = 0xFFFF_FFFF;
    extern "system" {
        fn AttachConsole(dwProcessId: u32) -> i32;
    }
    // SAFETY: Attaches stdout/stderr to the parent terminal (PowerShell / cmd.exe) if launched
    // from a console; harmlessly returns 0 if none exists.
    unsafe {
        let _ = AttachConsole(ATTACH_PARENT_PROCESS);
    }
}

/// Checks process CLI arguments; if CLI arguments were provided, executes the CLI command and
/// returns `Some(exit_code)`. Returns `None` when no CLI arguments were provided so the GUI starts.
pub fn try_run_cli_from_env() -> Option<i32> {
    let raw_args: Vec<String> = std::env::args().skip(1).collect();

    let parsed = match parse_cli_args(&raw_args) {
        Ok(CliCommand::LaunchGui) => return None,
        Ok(cmd) => {
            #[cfg(all(target_os = "windows", not(debug_assertions)))]
            attach_parent_console_on_windows();
            Ok(cmd)
        }
        Err(err) => {
            #[cfg(all(target_os = "windows", not(debug_assertions)))]
            attach_parent_console_on_windows();
            Err(err)
        }
    };

    let cmd = match parsed {
        Ok(c) => c,
        Err(err) => {
            eprintln!("Error: {err}\n\nRun `sworcery-patcher --help` for usage.");
            return Some(2);
        }
    };

    let mut stdout = std::io::stdout();
    match execute_cli_with_locale(
        cmd,
        discovery::detect_all_installations,
        patcher::embedded_patch_bundle(),
        patcher::embedded_build_locale(),
        &mut stdout,
    ) {
        Ok(true) => Some(0),
        Ok(false) => None,
        Err(err) => {
            eprintln!("Error: {err}");
            Some(1)
        }
    }
}
