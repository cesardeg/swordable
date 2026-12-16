mod cli;
mod discovery;
mod patcher;
mod pkzip_merge;

#[cfg(test)]
mod tests;

pub use cli::try_run_cli_from_env;

pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .invoke_handler(tauri::generate_handler![
            patcher::detect_all_paths,
            patcher::resolve_path,
            patcher::check_patch_status,
            patcher::install_patch,
            patcher::remove_patch
        ])
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
