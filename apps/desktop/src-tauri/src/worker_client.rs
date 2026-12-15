//! Client for the authenticated Python worker. One long-lived child keeps the open project;
//! closing its stdin is the graceful exit that releases the project lock.

use chehra_contracts::{read_frame, write_frame, MAX_FRAME, VERSION};
use serde_json::{json, Value};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, ChildStdout, Command, Stdio};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

pub struct Worker {
    child: Child,
    stdin: Option<ChildStdin>,
    stdout: ChildStdout,
    token: String,
}

fn random_hex(bytes: usize) -> Result<String, String> {
    let mut random = vec![0u8; bytes];
    getrandom::fill(&mut random).map_err(|_| "random source unavailable".to_string())?;
    Ok(random.iter().map(|byte| format!("{byte:02x}")).collect())
}

fn resolve_repo_file(rel: &str) -> Option<PathBuf> {
    if let Ok(exe) = std::env::current_exe() {
        for ancestor in exe.ancestors() {
            let candidate = ancestor.join(rel);
            if candidate.is_file() {
                return Some(candidate);
            }
        }
    }
    let manifest = Path::new(env!("CARGO_MANIFEST_DIR"));
    for ancestor in manifest.ancestors() {
        let candidate = ancestor.join(rel);
        if candidate.is_file() {
            return Some(candidate);
        }
    }
    None
}

pub fn resolve_default_python() -> String {
    if let Ok(val) = std::env::var("CHEHRA_PYTHON") {
        if !val.trim().is_empty() {
            return val;
        }
    }
    #[cfg(windows)]
    if let Some(venv_py) = resolve_repo_file(".venv/Scripts/python.exe") {
        return venv_py.to_string_lossy().into_owned();
    }
    #[cfg(not(windows))]
    if let Some(venv_py) = resolve_repo_file(".venv/bin/python") {
        return venv_py.to_string_lossy().into_owned();
    }
    "python".to_string()
}

pub fn resolve_default_worker() -> Option<PathBuf> {
    if let Some(path) = std::env::var_os("CHEHRA_WORKER") {
        let p = PathBuf::from(path);
        if p.is_file() {
            return Some(p);
        }
        return None;
    }
    resolve_repo_file("workers/python/worker.py")
}

impl Worker {
    pub fn spawn(python: &str, script: &Path, home: Option<&Path>) -> Result<Self, String> {
        let token = random_hex(32)?;
        let mut command = Command::new(python);
        command
            .arg("-B")
            .arg(script)
            .env("CHEHRA_SESSION_TOKEN", &token)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null());
        if let Some(home) = home {
            command.env("CHEHRA_HOME", home);
        }
        #[cfg(windows)]
        std::os::windows::process::CommandExt::creation_flags(&mut command, 0x0800_0000);
        let mut child = command
            .spawn()
            .map_err(|_| "could not start the project worker (is Python installed?)".to_string())?;
        let stdin = child.stdin.take().ok_or("worker stdin unavailable")?;
        let stdout = child.stdout.take().ok_or("worker stdout unavailable")?;
        let mut worker = Worker {
            child,
            stdin: Some(stdin),
            stdout,
            token,
        };
        worker.exchange("hello", json!({ "versions": [VERSION] }))?;
        Ok(worker)
    }

    /// Resolves local .venv Python and worker.py (or CHEHRA_PYTHON / CHEHRA_WORKER overrides).
    pub fn spawn_default() -> Result<Self, String> {
        let python = resolve_default_python();
        let script = resolve_default_worker()
            .ok_or_else(|| "project worker not found; set CHEHRA_WORKER".to_string())?;
        Self::spawn(&python, &script, None)
    }

    fn exchange(&mut self, kind: &str, payload: Value) -> Result<Value, String> {
        let id = random_hex(16)?;
        let body = serde_json::to_vec(&json!({
            "version": VERSION, "token": self.token, "id": id, "kind": kind, "payload": payload
        }))
        .map_err(|_| "encoding failed".to_string())?;
        if body.len() > MAX_FRAME {
            return Err("request too large".to_string());
        }
        let stdin = self.stdin.as_mut().ok_or("worker closed")?;
        write_frame(stdin, &body).map_err(|_| "worker connection lost".to_string())?;
        let frame = read_frame(&mut self.stdout)
            .map_err(|_| "worker connection lost".to_string())?
            .ok_or("worker connection lost")?;
        let reply: Value = serde_json::from_slice(&frame).map_err(|_| "malformed worker reply")?;
        if reply["id"] != id || reply["version"] != VERSION || reply["kind"] != kind {
            return Err("unexpected worker reply".to_string());
        }
        Ok(reply)
    }

    pub fn call(&mut self, op: &str, args: Value) -> Result<Value, String> {
        let reply = self.exchange("project", json!({ "op": op, "args": args }))?;
        reply
            .get("payload")
            .cloned()
            .ok_or_else(|| "worker reply had no payload".to_string())
    }
}

impl Drop for Worker {
    fn drop(&mut self) {
        drop(self.stdin.take());
        let deadline = Instant::now() + Duration::from_secs(3);
        while Instant::now() < deadline {
            if matches!(self.child.try_wait(), Ok(Some(_))) {
                return;
            }
            std::thread::sleep(Duration::from_millis(20));
        }
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

#[derive(Clone, Default)]
pub struct WorkerState(pub Arc<Mutex<Option<Worker>>>);

impl WorkerState {
    pub fn request(&self, op: &str, args: Value) -> Result<Value, String> {
        let mut guard = self
            .0
            .lock()
            .map_err(|_| "worker state poisoned".to_string())?;
        if guard.is_none() {
            *guard = Some(Worker::spawn_default()?);
        }
        let result = guard.as_mut().map(|worker| worker.call(op, args));
        match result {
            Some(Ok(value)) => Ok(value),
            Some(Err(message)) => {
                *guard = None; // protocol failure: next request starts a fresh worker
                Err(message)
            }
            None => Err("worker unavailable".to_string()),
        }
    }

    pub fn shutdown(&self) {
        if let Ok(mut guard) = self.0.lock() {
            *guard = None;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn script() -> PathBuf {
        Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../workers/python/worker.py")
    }

    fn python() -> String {
        std::env::var("CHEHRA_PYTHON").unwrap_or_else(|_| "python".to_string())
    }

    fn temp_home() -> PathBuf {
        std::env::temp_dir().join(format!("chehra-rs-{}", random_hex(6).unwrap()))
    }

    #[test]
    fn round_trips_startup_and_errors_through_the_real_worker() {
        let home = temp_home();
        let mut worker = Worker::spawn(&python(), &script(), Some(&home)).unwrap();
        let startup = worker.call("startup", json!({})).unwrap();
        assert_eq!(startup["ok"], true);
        assert_eq!(startup["result"]["recent"], json!([]));
        assert_eq!(startup["result"]["auto_open"], Value::Null);
        let unknown = worker.call("nope", json!({})).unwrap();
        assert_eq!(
            (unknown["ok"].clone(), unknown["code"].clone()),
            (json!(false), json!("unknown_op"))
        );
        let traversal = worker
            .call("project.open", json!({ "path": "..\\..\\evil" }))
            .unwrap();
        assert_eq!(traversal["code"], "unsafe_path");
        drop(worker);
        let _ = std::fs::remove_dir_all(home);
    }

    #[test]
    fn rejects_oversized_requests_before_sending() {
        let home = temp_home();
        let mut worker = Worker::spawn(&python(), &script(), Some(&home)).unwrap();
        let huge = "x".repeat(MAX_FRAME);
        assert!(worker.call("startup", json!({ "pad": huge })).is_err());
        assert_eq!(worker.call("startup", json!({})).unwrap()["ok"], true);
        drop(worker);
        let _ = std::fs::remove_dir_all(home);
    }

    #[test]
    fn dead_worker_is_reported_as_an_error() {
        let home = temp_home();
        let mut worker = Worker::spawn(&python(), &script(), Some(&home)).unwrap();
        worker.child.kill().unwrap();
        worker.child.wait().unwrap();
        assert!(worker.call("startup", json!({})).is_err());
        let _ = std::fs::remove_dir_all(home);
    }

    #[test]
    fn missing_interpreter_is_a_clear_error() {
        let error = Worker::spawn("chehra-no-such-python", &script(), None)
            .err()
            .unwrap();
        assert!(error.contains("could not start"));
    }

    #[test]
    fn default_worker_and_python_resolve() {
        let py = resolve_default_python();
        assert!(!py.is_empty());
        let w = resolve_default_worker().expect("workers/python/worker.py must resolve");
        assert!(w.is_file());
    }
}
