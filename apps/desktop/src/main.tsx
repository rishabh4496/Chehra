import { useState } from "react";
import { createRoot } from "react-dom/client";
import { invoke } from "@tauri-apps/api/core";
import "./style.css";

function App() {
  const [status, setStatus] = useState("Ready to check the local connection.");
  const [busy, setBusy] = useState(false);

  async function checkConnection() {
    setBusy(true);
    setStatus("Checking local connection…");
    try {
      const version = await invoke<number>("check_protocol");
      setStatus(`Local protocol version ${version} verified.`);
    } catch {
      setStatus("Local protocol check failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main>
      <h1>Chehra</h1>
      <button type="button" disabled={busy} onClick={checkConnection}>Check local connection</button>
      <p role="status" aria-live="polite">{status}</p>
    </main>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
