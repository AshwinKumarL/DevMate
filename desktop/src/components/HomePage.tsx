import type { HealthResponse, TaskStatus } from "@shared/contracts/api_types";
import {
  TerminalBadge,
  TerminalButton,
  TerminalCursor,
  TerminalDivider,
  TerminalPanel,
  TerminalPrompt,
} from "./terminal/TerminalPrimitives";

interface HomePageProps {
  health: HealthResponse | null;
  connected: boolean | null;
  status: TaskStatus;
  activeTaskId: string | null;
  pendingApproval: boolean;
  assistantUpdate: string | null;
  onOpenDashboard: () => void;
  onStartConversation: () => void;
  onOpenSettings: () => void;
}

export function HomePage({
  health,
  connected,
  status,
  activeTaskId,
  pendingApproval,
  assistantUpdate,
  onOpenDashboard,
  onStartConversation,
  onOpenSettings,
}: HomePageProps) {
  const isLocalRuntime = health?.service === "devmate-local-agent";
  const connectionTone = connected === true ? "online" : connected === false ? "offline" : "unknown";
  const connectionText = connected === true ? "CONNECTED" : connected === false ? "OFFLINE" : "CHECKING";

  return (
    <main className="terminal-page home-layout">
      <TerminalPanel className="home-hero">
        <div className="home-kicker"><TerminalPrompt>devmate@local $</TerminalPrompt> initialize</div>
        <h1 className="home-title">DevMate<TerminalCursor /></h1>
        <p className="home-description">
          Your local-first Windows assistant for carefully planned tasks, explicit approvals,
          and verified results.
        </p>
        <p className="home-welcome">Welcome back. Local runtime: {connectionText.toLowerCase()}.</p>
        {assistantUpdate && <p className="home-welcome" role="status" aria-live="polite">DevMate: {assistantUpdate}</p>}
        <div className="home-actions">
          <TerminalButton onClick={onOpenDashboard}>
            <TerminalPrompt>&gt;</TerminalPrompt> Open Dashboard
          </TerminalButton>
          <TerminalButton variant="secondary" onClick={onStartConversation}>
            Start a conversation
          </TerminalButton>
          <TerminalButton variant="quiet" onClick={onOpenSettings}>Pet settings</TerminalButton>
        </div>
      </TerminalPanel>

      <div className="home-grid">
        <TerminalPanel title="Capabilities / current build">
          <div className="capability-grid">
            <Capability title="Task planning" state="Implemented">
              Deterministic local planning for the currently supported Python version request.
            </Capability>
            <Capability title="Verified results" state="Implemented">
              Read-only tool output is checked against a separate runtime observation.
            </Capability>
            <Capability title="Explicit approval" state="Implemented">
              Approval-gated requests wait for a user decision before execution.
            </Capability>
            <Capability title="Task control" state="Implemented">
              Live progress, task cancellation, and status recovery are available locally.
            </Capability>
            <Capability title="Broader app control" state="Planned" planned>
              More Windows applications and actions will be added after their safety adapters.
            </Capability>
            <Capability title="Voice interaction" state="Available">
              The desktop listen bar sends recognized speech through the same local task flow as typed requests. Microphone and speech recognition support depend on the host environment.
            </Capability>
          </div>
        </TerminalPanel>

        <TerminalPanel title="Agent / live status">
          <div className="runtime-details">
            <StatusRow label="Runtime" value={health?.service ?? (connected === false ? "Unavailable" : "Checking…")} />
            <StatusRow
              label="Connection"
              value={<TerminalBadge tone={connectionTone === "online" ? "green" : connectionTone === "offline" ? "amber" : "dim"}>{connectionText}</TerminalBadge>}
            />
            <StatusRow label="Session" value={health?.runtime_session_id ?? "Not reported by this API"} />
            <StatusRow label="Readiness" value={connected ? "Ready to accept a request" : "Waiting for local API"} />
            <StatusRow
              label="Active task"
              value={activeTaskId ? `${status}${pendingApproval ? " · decision needed" : ""} · ${activeTaskId}` : "None reported"}
            />
            {isLocalRuntime && pendingApproval && (
              <div className="dashboard-alert dashboard-alert--amber" role="status">
                An approval is waiting in the Dashboard.
              </div>
            )}
          </div>
        </TerminalPanel>
      </div>
      <TerminalDivider />
      <footer className="home-footer">
        DevMate local agent · {health?.version ? `API ${health.version}` : "build version unavailable"}
      </footer>
    </main>
  );
}

function Capability({
  title,
  state,
  planned = false,
  children,
}: {
  title: string;
  state: string;
  planned?: boolean;
  children: string;
}) {
  return (
    <div className="capability-card">
      <span className="capability-title">{title}</span>
      <p className="capability-description">{children}</p>
      <TerminalBadge tone={planned ? "dim" : "green"}>{state}</TerminalBadge>
    </div>
  );
}

function StatusRow({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="runtime-row">
      <span className="runtime-label">{label}</span>
      <span className="runtime-value">{value}</span>
    </div>
  );
}
