"use client";

import { useState } from "react";

export function CopyCommand({ command, label }: { command: string; label: string }) {
  const [status, setStatus] = useState("");
  async function copy() {
    try {
      await navigator.clipboard.writeText(command);
      setStatus("Copied.");
    } catch {
      setStatus("Select the command text to copy it.");
    }
  }
  return <figure className="public-command">
    <figcaption><strong>{label}</strong>
      <button type="button" onClick={() => void copy()} aria-label={"Copy command: " + label}>Copy</button>
    </figcaption>
    <pre tabIndex={0} aria-label={label}><code>{command}</code></pre>
    <span role="status">{status}</span>
  </figure>;
}
