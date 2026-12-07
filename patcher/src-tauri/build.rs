use std::env;
use std::fs;
use std::path::PathBuf;

fn main() {
    let manifest_dir = PathBuf::from(env::var("CARGO_MANIFEST_DIR").unwrap());
    let assets_dir = manifest_dir.join("assets");
    let dat_path = assets_dir.join("sworcery.dat");
    let cat_path = assets_dir.join("sworcery.dat.cat");

    // Re-run build script whenever assets are added, removed, or regenerated
    println!("cargo:rerun-if-changed=assets");
    println!("cargo:rerun-if-changed=assets/sworcery.dat");
    println!("cargo:rerun-if-changed=assets/sworcery.dat.cat");

    let dat_expr = if dat_path.is_file() {
        format!("Some(include_bytes!({:?}))", dat_path.to_string_lossy())
    } else {
        "None".to_string()
    };

    let cat_expr = if cat_path.is_file() {
        format!("Some(include_bytes!({:?}))", cat_path.to_string_lossy())
    } else {
        "None".to_string()
    };

    let out_dir = PathBuf::from(env::var("OUT_DIR").unwrap());
    let generated = format!(
        "pub const EMBEDDED_SWORCERY_DAT: Option<&[u8]> = {};\npub const EMBEDDED_SWORCERY_CAT: Option<&[u8]> = {};\n",
        dat_expr, cat_expr
    );
    fs::write(out_dir.join("embedded_assets.rs"), generated)
        .expect("failed to write embedded_assets.rs");

    tauri_build::build();
}
