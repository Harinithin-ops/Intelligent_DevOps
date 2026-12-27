import Image from "next/image";
import Link from "next/link";
import type { ReactNode } from "react";
import "./public-pages.css";

const pages = [
  { href: "/docs", label: "Documentation" },
  { href: "/terms", label: "Terms" },
  { href: "/privacy", label: "Privacy" },
];

export function PublicLinks({ current }: { current?: string }) {
  return <nav className="public-links" aria-label="Documentation and policies">
    {pages.map(({ href, label }) => (
      <Link key={href} href={href} aria-current={current === href ? "page" : undefined}>{label}</Link>
    ))}
  </nav>;
}

export function PublicPage({ path, title, intro, contents, children }: {
  path: string;
  title: string;
  intro: string;
  contents?: ReadonlyArray<readonly [string, string]>;
  children: ReactNode;
}) {
  return <div className="public-site">
    <a className="public-skip" href="#main-content">Skip to content</a>
    <header className="public-header">
      <Link className="public-brand" href="/" aria-label="IntelliDeploy home">
        <Image src="/intellideploy-logo.png" alt="" width={36} height={36} unoptimized />
        IntelliDeploy
      </Link>
      <Link href="/">Back to workspace</Link>
    </header>
    <main className={contents ? "public-main with-contents" : "public-main"} id="main-content" tabIndex={-1}>
      <div className="public-heading"><h1>{title}</h1><p>{intro}</p></div>
      {contents && <aside className="public-sidebar" aria-label="On this page">
        <div className="public-desktop-contents">
          <strong>On this page</strong>
          <ContentLinks contents={contents} />
        </div>
        <details className="public-mobile-contents"><summary>On this page</summary>
          <ContentLinks contents={contents} />
        </details>
      </aside>}
      <article className="public-prose">{children}</article>
    </main>
    <footer className="public-footer"><PublicLinks current={path} /></footer>
  </div>;
}

function ContentLinks({ contents }: { contents: ReadonlyArray<readonly [string, string]> }) {
  return <nav aria-label="Documentation contents">
    <ul>{contents.map(([id, label]) => <li key={id}><a href={"#" + id}>{label}</a></li>)}</ul>
  </nav>;
}

export function LegalDraft({ terms = false }: { terms?: boolean }) {
  return <aside className="public-note" aria-label="Draft status">
    <strong>Draft for review</strong>
    <dl>
      <div><dt>Owner / operator</dt><dd>To be completed</dd></div>
      <div><dt>Support contact</dt><dd>To be completed</dd></div>
      {terms && <>
        <div><dt>Governing country</dt><dd>To be completed</dd></div>
        <div><dt>Minimum user age</dt><dd>To be completed</dd></div>
      </>}
      <div><dt>Effective date</dt><dd>To be completed</dd></div>
    </dl>
  </aside>;
}
