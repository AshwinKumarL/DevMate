import type { ButtonHTMLAttributes, ReactNode } from "react";

export type TerminalPage = "home" | "dashboard";
export type ConnectionTone = "online" | "offline" | "unknown" | "attention";

interface TerminalWindowProps {
  children: ReactNode;
  currentPage: TerminalPage;
  connectionTone: ConnectionTone;
  connectionLabel: string;
  onNavigate: (page: TerminalPage) => void;
}

export function TerminalWindow({
  children,
  currentPage,
  connectionTone,
  connectionLabel,
  onNavigate,
}: TerminalWindowProps) {
  return (
    <div className="terminal-frame">
      <header className="terminal-titlebar">
        <div className="terminal-window-controls" aria-hidden="true">
          <span className="window-light window-light--close" />
          <span className="window-light window-light--minimize" />
          <span className="window-light window-light--expand" />
        </div>
        <div className="terminal-window-path">devmate@local: ~/workspace</div>
        <div className="terminal-brand">DEVMATE<span className="terminal-cursor" aria-hidden="true">▋</span></div>
        <nav className="terminal-nav" aria-label="Main navigation">
          <button
            className={`terminal-nav-button ${currentPage === "home" ? "is-active" : ""}`}
            type="button"
            aria-current={currentPage === "home" ? "page" : undefined}
            onClick={() => onNavigate("home")}
          >
            HOME
          </button>
          <button
            className={`terminal-nav-button ${currentPage === "dashboard" ? "is-active" : ""}`}
            type="button"
            aria-current={currentPage === "dashboard" ? "page" : undefined}
            onClick={() => onNavigate("dashboard")}
          >
            DASHBOARD
          </button>
        </nav>
        <TerminalStatus tone={connectionTone} label={connectionLabel} />
      </header>
      <div className="terminal-content">{children}</div>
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
