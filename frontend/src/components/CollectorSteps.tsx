import { useState } from "react";
import { getApiBaseUrl } from "@/services/api";

export function CollectorSteps({token}: {token: string}) {
  const [feedback, setFeedback] = useState("");
  const destination = getApiBaseUrl() || window.location.origin;
  const supported = ["https://intellideploy.vercel.app", "http://localhost:8000", "http://127.0.0.1:8000"].includes(destination);
  const command = `.\\intellideploy-docker.ps1 -Server ${destination} -ManualKey`;
  async function copy(value: string, label: string) {
    try {
      await navigator.clipboard.writeText(value);
      setFeedback(label + " copied.");
    } catch {
      setFeedback("Select the field and press Ctrl+C to copy it.");
    }
  }
  return <div className="collector-key">
    <ol>
      <li>Start Docker Desktop and <a href="/intellideploy-docker.ps1" download>download the Windows collector</a>.</li>
      <li>Open PowerShell in the download folder.
        {supported ? <><label>Run this command<input readOnly value={command} onFocus={e => e.target.select()}/></label>
          <button className="refresh-button" onClick={() => void copy(command, "Command")}>Copy command</button></> :
          <p>This collector supports the production IntelliDeploy site and the local API on port 8000. Open one of those workspaces to pair.</p>}
      </li>
      <li>Paste the pairing key when PowerShell asks. Keep PowerShell open for updates every minute.
        <label>Pairing key<input type="password" readOnly value={token} onFocus={e => e.target.select()}/></label>
        <button className="refresh-button" onClick={() => void copy(token, "Pairing key")}>Copy pairing key</button>
      </li>
    </ol>
    <small role="status">{feedback}</small>
  </div>;
}
