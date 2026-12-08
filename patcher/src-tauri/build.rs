use std::env;
use std::fs;
use std::path::PathBuf;

fn main() {
    let manifest_dir = PathBuf::from(env::var("CARGO_MANIFEST_DIR").unwrap());
    let assets_dir = manifest_dir.join("assets");
    let bundle_path = assets_dir.join("sworcery.patch.zip");

    // Re-run build script whenever the pre-encrypted patch bundle changes
    println!("cargo:rerun-if-changed=assets");
    println!("cargo:rerun-if-changed=assets/sworcery.patch.zip");

    let bundle_expr = if bundle_path.is_file() {
        format!("Some(include_bytes!({:?}))", bundle_path.to_string_lossy())
    } else {
        "None".to_string()
    };

    let out_dir = PathBuf::from(env::var("OUT_DIR").unwrap());
    let generated = format!(
        "pub const EMBEDDED_PATCH_BUNDLE: Option<&[u8]> = {};\n",
        bundle_expr
    );
    fs::write(out_dir.join("embedded_assets.rs"), generated)
        .expect("failed to write embedded_assets.rs");

    tauri_build::build();
}
