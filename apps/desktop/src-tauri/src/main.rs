#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod worker_client;

use chehra_contracts::{Session, VERSION};
use serde_json::Value;
use worker_client::WorkerState;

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

#[tauri::command]
async fn project_request(
    state: tauri::State<'_, WorkerState>,
    op: String,
    args: Value,
) -> Result<Value, String> {
    let state = state.inner().clone();
    tauri::async_runtime::spawn_blocking(move || state.request(&op, args))
        .await
        .map_err(|_| "project task failed".to_string())?
}

fn main() {
    tauri::Builder::default()
        .manage(WorkerState::default())
        .invoke_handler(tauri::generate_handler![check_protocol, project_request])
        .build(tauri::generate_context!())
        .expect("desktop runtime failed")
        .run(|handle, event| {
            if let tauri::RunEvent::Exit = event {
                tauri::Manager::state::<WorkerState>(handle).shutdown();
            }
        });
}
