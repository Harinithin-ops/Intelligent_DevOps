import type { Metadata } from "next";
import { CopyCommand } from "@/components/CopyCommand";
import { PublicPage } from "@/components/PublicPage";

export const metadata: Metadata = {
  title: "Documentation | IntelliDeploy",
  description: "Set up IntelliDeploy, connect providers, and monitor project delivery and health.",
};

const contents = [
  ["start", "Getting started"], ["navigation", "Dashboard navigation"], ["github", "GitHub"],
  ["vercel", "Vercel"], ["docker-hub", "Docker Hub"], ["docker-desktop", "Docker Desktop"],
  ["monitoring", "Delivery and monitoring"], ["insights", "AI and insights"],
  ["security", "Permissions and security"], ["disconnect", "Disconnecting accounts"],
  ["troubleshooting", "Troubleshooting"], ["faq", "FAQ"], ["support", "Support"],
] as const;

export default function DocsPage() {
  return <PublicPage path="/docs" title="Documentation" contents={contents}
    intro="Import projects, follow changes from commit to deployment, and monitor websites and containers in IntelliDeploy.">
    <section><h2 id="start">Getting started · Available</h2>
      <ol>
        <li>Open the IntelliDeploy workspace and create an account or sign in. If GitHub sign-in is enabled, you can use it instead. Linking to an existing password account requires password confirmation.</li>
        <li>Open Settings → Connections and save the providers you use. You can start with just GitHub or Vercel.</li>
        <li>Go to Projects → Import, choose the projects to track, then select Import selected. Review your saved projects in the Connected tab.</li>
      </ol>
    </section>
    <section><h2 id="navigation">Dashboard navigation · Available</h2>
      <ul>
        <li><strong>Overview.</strong> Project health, recent changes, and items needing attention.</li>
        <li><strong>Projects.</strong> Connected projects, bulk import, and provider reports.</li>
        <li><strong>Delivery.</strong> Timeline, workflows, deployment history, and logs.</li>
        <li><strong>Monitoring.</strong> Websites, containers, alerts, incidents, and recovery.</li>
        <li><strong>Insights.</strong> Anomaly detection, trend forecasts, security reports, and cost estimates.</li>
        <li><strong>Settings.</strong> Connections, account, developer information, and audit log.</li>
      </ul>
      <p>Press Ctrl+K to search pages and tabs. The browser URL identifies the current tab.</p>
    </section>
    <section><h2 id="github">GitHub · Available</h2>
      <p>In Settings → Connections, choose Connect GitHub. Create a fine-grained personal access token, choose the repository owner and repositories, then paste the token into IntelliDeploy and save. The account must match your linked GitHub sign-in if you have linked one.</p>
      <p>Use read access for repository metadata, contents, Actions, pull requests, and issues as needed. IntelliDeploy checks repository membership before attaching a repository. Starting workflows is a separate action requiring an authorized credential with Actions write access and a workflow that supports manual dispatch.</p>
      <p><strong>Planned:</strong> Connect repositories by approving a GitHub App installation instead of pasting a personal access token.</p>
    </section>
    <section><h2 id="vercel">Vercel · Available</h2>
      <p>In Settings → Connections, choose Connect Vercel and paste a token for the workspace that owns your projects. Set the team slug or ID only if you need a different workspace. Import your projects from Projects → Import.</p>
      <p>A Vercel project can be imported before GitHub access is verified. Connect GitHub and return to the import screen to attach the repository. Logs depend on the deployment and your Vercel token’s access.</p>
      <p><strong>Planned:</strong> Provider approval through the IntelliDeploy connectable account integration.</p>
    </section>
    <section><h2 id="docker-hub">Docker Hub · Available</h2>
      <p>In Settings → Connections, choose Docker Hub and enter your Docker ID for public images. For private images, select the private option and paste a read-only personal access token. Set the organization namespace only if the images belong to an organization.</p>
      <p>Open Monitoring → Containers and select Docker Hub to view repositories and tags. Use the Docker image picker under project sources to associate an image with a project.</p>
    </section>
    <section><h2 id="docker-desktop">Docker Desktop · Available</h2>
      <ol>
        <li>Start Docker Desktop on Windows. In Settings → Connections, create a pairing key and download the collector.</li>
        <li>Open PowerShell in the download folder. Review the script and run the command shown on the pairing card.</li>
        <li>Paste the key when prompted. Leave PowerShell running for updates. Choose Test in the connection card to confirm the first upload.</li>
      </ol>
      <CopyCommand label="Preview the local Docker inventory without uploading" command={".\\intellideploy-docker.ps1 -Preview"} />
      <CopyCommand label="Send one snapshot to the hosted workspace" command={".\\intellideploy-docker.ps1 -Server https://intellideploy.vercel.app -Once"} />
      <p>Use the destination shown on your pairing card for a local workspace. The key expires after eight hours. Generating a replacement revokes the previous key.</p>
      <p><strong>Planned:</strong> Approve the computer in your browser without copying a pairing key.</p>
    </section>
    <section><h2 id="monitoring">Delivery and monitoring · Available</h2>
      <p>Choose a project in Delivery to follow commit, workflow, deployment, and health records when available. Use Workflows for runs and Deployments for Vercel deployment history. An accepted dispatch does not mean the workflow succeeded.</p>
      <p>For website monitoring, set the project’s health URL and make sure it is approved in the server configuration. Open Monitoring → Websites to run a check and see response time, HTTP status, TLS expiry when available, and 24-hour, 7-day, or 30-day history. Scheduled checks require the operator to configure the scheduled runner.</p>
    </section>
    <section><h2 id="insights">AI and insights · Available</h2>
      <p>IntelliDeploy detects anomalies from telemetry, estimates trends from measurements, and answers supported questions using keywords, rules, and available project records. It does not call an external language model. Forecasts and cost reports are estimates.</p>
      <p>Security reports can display health URL checks and findings from Trivy reports you import.</p>
    </section>
    <section><h2 id="security">Permissions and security · Available</h2>
      <p>Limit credentials to the repositories, workspaces, and images you intend to share. Do not paste provider passwords. Saved provider tokens are encrypted by the backend. Signed session cookies and request verification help protect account actions.</p>
      <p>The Docker Desktop collector uses a dedicated upload key and sends the inventory from the current Docker context. It does not send container logs, environment variables, or the Docker socket.</p>
    </section>
    <section><h2 id="disconnect">Disconnecting accounts · Available</h2>
      <p>Use Disconnect in Settings → Connections. GitHub or Vercel disconnect removes the saved credential. Docker disconnect clears that feed’s inventory and history. To invalidate a provider token itself, revoke it in the provider’s settings. Imported project and audit records are separate.</p>
    </section>
    <section><h2 id="troubleshooting">Troubleshooting</h2>
      <ul>
        <li><strong>No projects found.</strong> Test the connection and check the token’s repository or team access.</li>
        <li><strong>Repository verification required.</strong> Reconnect the correct GitHub account and verify the repository in project sources.</li>
        <li><strong>Container feed offline.</strong> Start Docker Desktop, confirm the collector reports the intended destination, then reconnect if its key expired.</li>
        <li><strong>Website check unavailable.</strong> Confirm the URL belongs to the project and ask the operator to approve it for checks.</li>
      </ul>
    </section>
    <section><h2 id="faq">FAQ</h2>
      <p><strong>Do I need all four providers?</strong> No. Connect the services you want to track.</p>
      <p><strong>Can GitHub sign-in see my repositories?</strong> Repository access is a separate connection.</p>
      <p><strong>Does my local workspace show my production projects?</strong> Only if it uses the same data and connections. A standard local setup uses its own database.</p>
    </section>
    <section><h2 id="support">Support</h2><p>Support email or contact link: <strong>To be completed</strong>.</p></section>
  </PublicPage>;
}
