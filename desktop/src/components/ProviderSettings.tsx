import { useEffect, useState } from "react";

type Provider = "openai" | "groq";
interface Entry { id: string; provider: Provider; model: string }
const endpoint = "http://127.0.0.1:8000/api/settings/providers";

export function ProviderSettings({ onClose }: { onClose: () => void }) {
  const [entries, setEntries] = useState<Entry[]>([]);
  const [provider, setProvider] = useState<Provider>("groq");
  const [model, setModel] = useState("llama-3.3-70b-versatile");
  const [key, setKey] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function refresh() {
    const response = await fetch(endpoint);
    if (!response.ok) throw new Error("Provider settings are unavailable.");
    setEntries(await response.json() as Entry[]);
  }

  useEffect(() => {
    void refresh().catch(() => setError("Provider settings are unavailable."));
  }, []);

  async function add(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const response = await fetch(endpoint, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ provider, model: model.trim(), key: key.trim() }),
      });
      if (!response.ok) throw new Error("Could not save the key to Windows credential storage.");
      setKey("");
      await refresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not save provider.");
    } finally {
      setBusy(false);
    }
  }

  async function remove(id: string) {
    setBusy(true);
    setError("");
    try {
      const response = await fetch(`${endpoint}/${encodeURIComponent(id)}`, { method: "DELETE" });
      if (!response.ok) throw new Error("Could not remove provider.");
      await refresh();
    } catch {
      setError("Could not remove provider.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="provider-overlay">
      <section role="dialog" aria-modal="true" aria-label="LLM provider settings" className="provider-settings">
        <header><h2>LLM providers</h2><button type="button" onClick={onClose}>Close</button></header>
        <p>Providers are tried in the order added. Chat context is sent to the provider handling each turn.</p>
        <ol>
          {entries.map((entry) => (
            <li key={entry.id}>
              <span>{entry.provider} · {entry.model}</span>
              <button type="button" disabled={busy} onClick={() => void remove(entry.id)}>Remove</button>
            </li>
          ))}
        </ol>
        {!entries.length && <p>Using the configured local or environment provider.</p>}
        <form onSubmit={add}>
          <label>Provider
            <select value={provider} onChange={(event) => {
              const next = event.target.value as Provider;
              setProvider(next);
              setModel(next === "groq" ? "llama-3.3-70b-versatile" : "gpt-4.1-mini");
            }}>
              <option value="groq">Groq</option>
              <option value="openai">OpenAI</option>
            </select>
          </label>
          <label>Model<input value={model} onChange={(event) => setModel(event.target.value)} required /></label>
          <label>API key<input type="password" autoComplete="off" value={key}
            onChange={(event) => setKey(event.target.value)} minLength={8} required /></label>
          <button type="submit" disabled={busy}>Add provider</button>
        </form>
        {error && <p role="alert">{error}</p>}
      </section>
    </div>
  );
}
