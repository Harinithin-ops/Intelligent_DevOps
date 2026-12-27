import type { Metadata } from "next";
import Link from "next/link";
import { LegalDraft, PublicPage } from "@/components/PublicPage";

export const metadata: Metadata = {
  title: "Terms of Service and EULA | IntelliDeploy",
  description: "Draft terms for use of the IntelliDeploy dashboard and software.",
};

export default function TermsPage() {
  return <PublicPage path="/terms" title="Terms of Service and EULA"
    intro="Proposed terms for using the IntelliDeploy dashboard and its companion software.">
    <LegalDraft terms />
    <section><h2>Acceptance and eligibility</h2>
      <p>These draft terms describe the proposed conditions for using IntelliDeploy. The operator will identify when final terms take effect and how users accept them. If you use the service for an organization, you must have its authority to do so. The minimum user age remains to be completed.</p>
      <p>Provide accurate account information, keep credentials private, and report suspected misuse when a support contact is available.</p>
    </section>
    <section><h2>Software licence and intellectual property</h2>
      <p>The proposed permission is to use the hosted service and its companion tools for authorized project management. The project repository does not contain a project-wide software licence. These draft terms do not grant rights to redistribute the source code or use the project’s branding. Third-party components remain subject to their own licences.</p>
      <p>You keep the rights you already have in your repositories and data. When you connect or upload data, you permit IntelliDeploy to process it as needed to provide the features you use. Only connect or submit material you have permission to share.</p>
    </section>
    <section><h2>Acceptable use</h2>
      <p>Use IntelliDeploy for lawful activity on systems and accounts you are authorized to manage. Do not misuse credentials, bypass access controls, interfere with service availability, submit malicious material, or attempt to access another user’s data. Do not upload passwords, private keys, or unrelated personal information in logs or reports.</p>
    </section>
    <section><h2>Third-party services and authorizations</h2>
      <p>GitHub, Vercel, Docker, and other services have their own terms and permissions. When you connect a provider, you authorize IntelliDeploy to access the resources covered by that connection. Actions such as triggering workflows require separate permissions and can change provider resources.</p>
      <p>You can disconnect the provider in IntelliDeploy and revoke its credentials through the provider. The <Link href="/privacy">Privacy Policy draft</Link> describes what can remain after disconnecting.</p>
    </section>
    <section><h2>Availability and warranties</h2>
      <p>Features depend on the deployment, provider availability, and your configuration. Reports may be delayed or incomplete. Verify important decisions against your own records. The proposed terms provide the service as available, without guarantees of uptime, accuracy, fitness for a particular purpose, or recovery success, to the extent permitted by applicable law.</p>
    </section>
    <section><h2>Limits of liability</h2>
      <p>To the extent the law allows, the proposed terms exclude liability for indirect losses and for losses arising from reliance on estimates or third-party outages. Any applicable liability cap and exceptions require legal review. These terms do not limit rights or remedies that applicable law protects from exclusion.</p>
    </section>
    <section><h2>Suspension and termination</h2>
      <p>The operator may restrict use for security, abuse, unauthorized activity, or legal obligations. You may stop using IntelliDeploy and disconnect providers. Ending use does not by itself erase saved project, log, or audit records.</p>
    </section>
    <section><h2>Governing law, changes, and contact</h2>
      <p>Governing country, support contact, and effective date are to be completed. The operator should publish the effective date and explain how changes will be communicated before these terms are adopted.</p>
    </section>
  </PublicPage>;
}
