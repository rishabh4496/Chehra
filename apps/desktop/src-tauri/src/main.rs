#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use chehra_contracts::{Session, VERSION};

#[tauri::command]
fn check_protocol() -> Result<u32, String> {
    let mut random = [0u8; 48];
    getrandom::fill(&mut random).map_err(|_| "random source unavailable")?;
    let token: String = random[..32]
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect();
    let id: String = random[32..]
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect();
    let mut session = Session::new(&token)?;
    let hello = serde_json::json!({"version": VERSION, "token": token, "id": id,
        "kind": "hello", "payload": {"versions": [VERSION]}});
    session.handle(&serde_json::to_vec(&hello).map_err(|_| "encoding failed")?)?;
    let ping = serde_json::json!({"version": VERSION, "token": token, "id": id,
        "kind": "ping", "payload": {}});
    session.handle(&serde_json::to_vec(&ping).map_err(|_| "encoding failed")?)?;
    Ok(VERSION)
}

fn main() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![check_protocol])
        .run(tauri::generate_context!())
        .expect("desktop runtime failed");
}
