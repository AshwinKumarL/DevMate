"use client";

import { createClient } from "@supabase/supabase-js";
import { useEffect, useState } from "react";

const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
const key = process.env.NEXT_PUBLIC_SUPABASE_PUBLIC_KEY;
const auth = url && key?.startsWith("sb_publishable_")
  ? createClient(url, key, { auth: { persistSession: false, detectSessionInUrl: false } }).auth
  : null;
const initialProfile = { name: "DevMate", personality: "Helpful", tone: "Clear", mood: "neutral" };

export default function Page() {
  const [session, setSession] = useState(null);
  const [snapshot, setSnapshot] = useState(null);
  const [profile, setProfile] = useState(initialProfile);
  const [context, setContext] = useState(false);
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  useEffect(() => {
    const subscription = auth?.onAuthStateChange((_, value) => setSession(value));
    return () => subscription?.data.subscription.unsubscribe();
  }, []);

  function load(data) {
    setSnapshot(data);
    const pet = data.backup.records.find((item) => item.record?.category === "pet")?.record;
    setProfile(pet?.value || initialProfile);
    setContext(pet?.use_in_context || false);
  }

  async function api(resource, body) {
    const response = await fetch(`/cloud/${resource}`, {
      method: body ? "PUT" : "GET",
      headers: { Authorization: `Bearer ${session.access_token}`, "Content-Type": "application/json" },
      body: body && JSON.stringify(body),
      cache: "no-store",
    });
    if (response.status === 409) throw new Error("Cloud data changed. Refresh before saving again.");
    if (response.status === 401) throw new Error("Your session expired. Sign out and sign in again.");
    if (response.status === 422) throw new Error("The submitted profile or backup has an invalid format.");
    if (!response.ok) throw new Error("The backup service is unavailable.");
    return response.json();
  }

  async function act(operation) {
    setBusy(true);
    setMessage("");
    try {
      await operation();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "The request failed.");
    } finally {
      setBusy(false);
    }
  }

  function signIn(event) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const credentials = { email: fields.get("email"), password: fields.get("password") };
    const register = event.nativeEvent.submitter?.value === "register";
    return act(async () => {
      const result = register ? await auth.signUp(credentials) : await auth.signInWithPassword(credentials);
      if (result.error) throw result.error;
      if (!result.data.session) setMessage("Check your email to confirm your account, then sign in.");
    });
  }

  function download() {
    const url = URL.createObjectURL(new Blob([JSON.stringify(snapshot.backup, null, 2)], {
      type: "application/json",
    }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "devmate-backup.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return <main>
    <h1>DevMate Account</h1>
    {!auth ? <p>Configure Supabase to enable sign in.</p> : !session ?
      <form onSubmit={signIn}>
        <label>Email<input name="email" type="email" autoComplete="email" required /></label>
        <label>Password<input name="password" type="password" required /></label>
        <div className="actions">
          <button disabled={busy}>Sign in</button>
          <button value="register" disabled={busy}>Create account</button>
        </div>
      </form> :
      <>
        <div className="actions">
          <button disabled={busy} onClick={() => act(async () => load(await api("backup")))}>Refresh backup</button>
          <button disabled={busy} onClick={() => act(async () => {
            const { error } = await auth.signOut({ scope: "local" });
            if (error) throw error;
            setSnapshot(null);
            setProfile(initialProfile);
            setFile(null);
          })}>Sign out</button>
        </div>
        {snapshot && <>
          <p>{snapshot.revision ? `Backup revision ${snapshot.revision} · ${snapshot.backup.records.length} records`
            : "No cloud backup yet."}</p>
          <form onSubmit={(event) => {
            event.preventDefault();
            act(async () => {
              load(await api("profile", { expected_revision: snapshot.revision, profile, use_in_context: context }));
              setMessage("Pet profile saved to your backup.");
            });
          }}>
            <h2>Pet profile</h2>
            {Object.entries({ name: 60, personality: 160, tone: 100, mood: 100 }).map(([field, max]) =>
              <label key={field} className="capitalize">{field}
                <input value={profile[field]} required maxLength={max}
                  onChange={(event) => setProfile({ ...profile, [field]: event.target.value })} />
              </label>)}
            <label className="check"><input type="checkbox" checked={context}
              onChange={(event) => setContext(event.target.checked)} /> Use this profile in model context after restore</label>
            <button disabled={busy}>Save profile</button>
          </form>
          <section>
            <h2>Portable backup</h2>
            <button disabled={busy || !snapshot.revision} onClick={download}>Download for restore</button>
            <label>Choose a DevMate export<input type="file" accept=".json,application/json"
              onChange={(event) => setFile(event.target.files?.[0] || null)} /></label>
            <button disabled={busy || !file} onClick={() => {
              if (!window.confirm("Replace the current cloud backup with this export?")) return;
              act(async () => {
                if (file.size > 2000000) throw new Error("The export is too large.");
                const backup = JSON.parse(await file.text());
                load(await api("backup", { expected_revision: snapshot.revision, backup }));
                setMessage("Cloud backup saved.");
              });
            }}>Replace cloud backup</button>
          </section>
        </>}
      </>}
    <p role="status">{message}</p>
  </main>;
}
