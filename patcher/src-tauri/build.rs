use std::env;
use std::fs;
use std::path::PathBuf;

fn main() {
    let manifest_dir = PathBuf::from(env::var("CARGO_MANIFEST_DIR").unwrap());
    let assets_dir = manifest_dir.join("assets");
    let bundle_path = assets_dir.join("sworcery.patch.zip");

    // Re-run build script whenever the pre-encrypted patch bundle or target locale changes
    println!("cargo:rerun-if-changed=assets");
    println!("cargo:rerun-if-changed=assets/sworcery.patch.zip");
    println!("cargo:rerun-if-env-changed=VITE_APP_LOCALE");
    println!("cargo:rerun-if-env-changed=LOCALE");

    let bundle_expr = if bundle_path.is_file() {
        format!("Some(include_bytes!({:?}))", bundle_path.to_string_lossy())
    } else {
        "None".to_string()
    };

    let raw_locale = env::var("VITE_APP_LOCALE")
        .ok()
        .filter(|v| !v.trim().is_empty())
        .or_else(|| env::var("LOCALE").ok().filter(|v| !v.trim().is_empty()));
    let locale_expr = match raw_locale {
        Some(loc) => format!("Some({:?})", loc.trim().to_lowercase()),
        None => "None".to_string(),
    };

    let out_dir = PathBuf::from(env::var("OUT_DIR").unwrap());
    let generated = format!(
        "pub const EMBEDDED_PATCH_BUNDLE: Option<&[u8]> = {bundle_expr};\npub const EMBEDDED_BUILD_LOCALE: Option<&str> = {locale_expr};\n"
    );
    fs::write(out_dir.join("embedded_assets.rs"), generated)
        .expect("failed to write embedded_assets.rs");

    tauri_build::build();
}
