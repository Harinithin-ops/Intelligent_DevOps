import type { Metadata } from "next";
import { LegalDraft, PublicPage } from "@/components/PublicPage";

export const metadata: Metadata = {
  title: "Privacy Policy | IntelliDeploy",
  description: "Draft privacy policy describing how IntelliDeploy handles account, provider, and project data.",
};

export default function PrivacyPage() {
  return <PublicPage path="/privacy" title="Privacy Policy"
    intro="How the current IntelliDeploy app processes account details, provider connections, and project records.">
    <LegalDraft />
    <section><h2>Account and authentication</h2>
      <p>IntelliDeploy stores your email address, role, account state, and session records. For password accounts, the database stores a salted password hash. If you sign in with GitHub, the backend requests your GitHub identity and verified email and records the linked GitHub user ID. Account and security audit events may include timestamps, the IP address recorded by the server, and action details.</p>
    </section>
    <section><h2>Connected accounts and project records</h2>
      <ul>
        <li><strong>GitHub.</strong> The service can read repository identifiers, names, branches, commit details, workflow runs, issues, and pull requests within authorized access. When configured to receive webhooks, it stores delivery metadata and received payloads, which may include contributor names and repository activity.</li>
        <li><strong>Vercel.</strong> The service looks up projects, team or workspace information, deployments, and logs. It saves project mappings and delivery records. Provider log views fetch data on request; recorded workflow logs and delivery metadata can be stored separately.</li>
        <li><strong>Docker Hub.</strong> The service stores the connected account or namespace and an inventory of image repositories. Tag and digest details can be retrieved when viewed.</li>
        <li><strong>Docker Desktop.</strong> The collector uploads container and image identifiers, names, tags and digests, engine version, and available resource measurements, state, health, and restart counts. The service stores the latest inventory and recent changes. The collector does not send environment variables, container logs, or the Docker socket.</li>
        <li><strong>Project operations.</strong> The service stores project names, descriptions, URLs, environment and provider mappings, delivery and monitoring data, alerts, incidents, scan findings, recovery records, and cost estimates.</li>
      </ul>
    </section>
    <section><h2>How data is used</h2>
      <p>The app uses these records to authenticate you, enforce access controls, show project and provider reports, check websites, track changes and incidents, generate estimates, and record security activity. Configured website checks send requests to the approved monitored endpoints and record status, response time, and TLS expiry where available.</p>
    </section>
    <section><h2>Tokens, storage, and security</h2>
      <p>Application records are stored in PostgreSQL. Saved GitHub and Docker Hub tokens, GitHub refresh tokens, and manually saved Vercel tokens are encrypted on the backend. Vercel integration connections store installation and workspace identifiers and request short-lived credentials when needed. The server stores a digest of the Docker Desktop upload key, which expires after eight hours. Browser pairing codes last 10 minutes; the Windows collector protects its local upload key with Windows account encryption. Project, audit, and inventory records are stored as application data.</p>
    </section>
    <section><h2>Cookies and sessions</h2>
      <p>A signed, HTTP-only cookie maintains your session. The app also uses a request verification cookie to protect changes and temporary cookies when using GitHub sign-in and account linking. Secure cookies are used in production. Sign-out revokes the session and clears the session and request verification cookies. That does not delete past audit records.</p>
    </section>
    <section><h2>Service providers and sharing</h2>
      <p>The hosted app runs on Vercel and uses a configured PostgreSQL database service. GitHub, Vercel, and Docker Hub receive the credentials and request details needed to perform the provider actions you authorize. A monitored website receives the requests needed for its checks. Those providers operate under their own terms and privacy policies.</p>
    </section>
    <section><h2>AI processing</h2>
      <p>The backend uses project measurements to find anomalies and estimate trends. The assistant matches questions against supported rules and reads authorized project data to answer them. The current implementation does not send those questions or records to an external language model. Generated anomaly and forecast records may be stored with the project.</p>
    </section>
    <section><h2>Retention, disconnecting, and deletion</h2>
      <p>Website check history has a 30-day retention period enforced by scheduled cleanup when it runs. This setting does not apply to other telemetry, audit data, or webhook payloads. The application does not define a general deletion schedule for those other records.</p>
      <p>Disconnecting GitHub or Vercel removes its saved credential from IntelliDeploy. Disconnecting Docker removes that feed and its history. Revoke a provider token at the provider if you want it invalidated there. Deleting a project removes its associated project records where linked by cascade; some webhook and audit records may remain. The current service does not provide self-service account deletion.</p>
    </section>
    <section><h2>Requests, rights, and changes</h2>
      <p>The operator needs to publish a contact for requests to access, correct, or delete data. Applicable rights and exceptions depend on your location and the applicable law. A request is separate from disconnecting a provider or signing out.</p>
      <p>Support contact and effective date: <strong>To be completed</strong>. Before publishing an updated policy, the operator should describe what changed and the effective date.</p>
    </section>
  </PublicPage>;
}
