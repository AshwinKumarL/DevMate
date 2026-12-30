import type { ButtonHTMLAttributes, ReactNode } from "react";

export type TerminalPage = "home" | "dashboard" | "voice";
export type ConnectionTone = "online" | "offline" | "unknown" | "attention";

interface TerminalWindowProps {
  children: ReactNode;
  currentPage: TerminalPage;
  connectionTone: ConnectionTone;
  connectionLabel: string;
  onNavigate: (page: TerminalPage) => void;
  sidebar?: ReactNode;
}

export function TerminalWindow({
  children,
  currentPage,
  connectionTone,
  connectionLabel,
  onNavigate,
  sidebar,
}: TerminalWindowProps) {
  return (
    <div className="terminal-frame">
      <aside className="workspace-sidebar">
        <div className="workspace-sidebar-brand">DEVMATE</div>
        <nav className="workspace-navigation" aria-label="Main navigation">
          {(["home", "dashboard", "voice"] as const).map((page) => (
            <button key={page} type="button" aria-current={currentPage === page ? "page" : undefined}
              onClick={() => onNavigate(page)}>
              {page === "dashboard" ? "DASHBOARD" : page === "home" ? "HOME" : "Voice"}
            </button>
          ))}
        </nav>
        {sidebar}
      </aside>
      <div className="workspace-main">
      <header className="terminal-titlebar">
        <div className="terminal-window-controls" aria-hidden="true">
          <span className="window-light window-light--close" />
          <span className="window-light window-light--minimize" />
          <span className="window-light window-light--expand" />
        </div>
        <div className="terminal-window-path">devmate@local: ~/workspace</div>
        <div className="terminal-brand">DEVMATE<span className="terminal-cursor" aria-hidden="true">▋</span></div>
        <div className="workspace-page-title">
          {currentPage === "dashboard" ? "Conversation" : currentPage === "voice" ? "Voice conversation" : "Home"}
        </div>
        <TerminalStatus tone={connectionTone} label={connectionLabel} />
      </header>
      <div className="terminal-content">{children}</div>
      </div>
    </div>
  );
}

export function TerminalPanel({
  children,
  title,
  className = "",
}: {
  children: ReactNode;
  title?: string;
  className?: string;
}) {
  return (
    <section className={`terminal-panel ${className}`}>
      {title && <div className="terminal-panel-title">{title}</div>}
      {children}
    </section>
  );
}

export function TerminalStatus({
  tone,
  label,
}: {
  tone: ConnectionTone;
  label: string;
}) {
  return (
    <span className={`terminal-status terminal-status--${tone}`} role="status">
      <span className="terminal-status-dot" aria-hidden="true" />
      {label}
    </span>
  );
}

export function TerminalBadge({
  children,
  tone = "green",
}: {
  children: ReactNode;
  tone?: "green" | "amber" | "dim";
}) {
  return <span className={`terminal-badge terminal-badge--${tone}`}>{children}</span>;
}

export function TerminalButton({
  children,
  variant = "primary",
  className = "",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "danger" | "quiet";
}) {
  return (
    <button className={`terminal-button terminal-button--${variant} ${className}`} {...props}>
      {children}
    </button>
  );
}

export function TerminalPrompt({ children }: { children: ReactNode }) {
  return <span className="terminal-prompt">{children}</span>;
}

export function TerminalDivider() {
  return <div className="terminal-divider" aria-hidden="true" />;
}

export function TerminalCursor() {
  return <span className="terminal-cursor" aria-hidden="true">▋</span>;
}
