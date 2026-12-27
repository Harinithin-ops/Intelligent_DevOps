import { useState, type FormEvent } from "react";
import { apiRequest, getApiBaseUrl } from "@/services/api";

export function DeviceApproval({ onApproved }: { onApproved: () => Promise<void> }) {
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const server = getApiBaseUrl() || window.location.origin;
  const supported = ["http://localhost:8000", "http://127.0.0.1:8000", "https://intellideploy.vercel.app"].includes(server);
  async function approve(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const code = String(new FormData(event.currentTarget).get("code")).trim().toUpperCase();
    setBusy(true);
    setError("");
    setStatus("");
    try {
      await apiRequest("/api/docker/engine/device/approve", { method: "POST", body: JSON.stringify({ code }) });
      setStatus("Computer approved. Return to PowerShell and wait for its first upload.");
      await onApproved();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not approve this computer.");
    } finally {
      setBusy(false);
    }
  }
  return <div className="collector-key">
    <ol>
      <li>Start Docker Desktop and <a href="/intellideploy-docker.ps1" download>download the Windows collector</a>.</li>
      <li>Open PowerShell in the download folder and run {supported ? <code>{`.\\intellideploy-docker.ps1 -Server ${server}`}</code> : "the collector against the local API or production site"}.</li>
      <li>Check the code shown in PowerShell. Approve only a code from the computer you want to connect.</li>
    </ol>
    <form onSubmit={e => void approve(e)}>
      <label>Computer code<input name="code" placeholder="ABCD-2345" required maxLength={9} autoComplete="off" /></label>
      <small>This code lasts 10 minutes. A successful connection replaces the previous collector key.</small>
      <button className="refresh-button" disabled={busy}>Approve computer</button>
    </form>
    {status && <p role="status">{status}</p>}
    {error && <p role="alert">{error}</p>}
  </div>;
}
