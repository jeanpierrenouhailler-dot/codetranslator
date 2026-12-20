//! CodeTranslator Desktop (Tauri 2) — Phase 0 skeleton.
//! No shell execution or unrestricted filesystem commands are exposed.

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use serde::Serialize;

#[derive(Serialize)]
struct DesktopContractInfo {
    app: &'static str,
    phase: &'static str,
    backend_url: &'static str,
    shell_execution_enabled: bool,
}

#[tauri::command]
fn get_desktop_contract() -> DesktopContractInfo {
    DesktopContractInfo {
        app: "CodeTranslator",
        phase: "3",
        backend_url: "http://127.0.0.1:3000/api/v1",
        shell_execution_enabled: false,
    }
}

fn main() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![get_desktop_contract])
        .run(tauri::generate_context!())
        .expect("error while running CodeTranslator desktop shell");
}
