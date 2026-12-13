"use client";

import { Camera, Download, MessageCircle, RefreshCw, Smartphone, Upload } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { json, type Workspace } from "./domain";
import { Notice } from "./ui";

type InstallPrompt = Event & {prompt: () => Promise<void>; userChoice: Promise<{outcome: string}>};
type Preferences = {
  enabled: boolean; uploads: boolean; started: boolean; processing: boolean; financial: boolean;
  review: boolean; reconciliation: boolean; shared: boolean; usage: boolean;
  summary: "off" | "daily" | "weekly"; timezone: string; quiet_start: string | null; quiet_end: string | null;
};
type Connection = {available: boolean; connected: boolean; connected_at: string | null; mode: string | null; preferences?: Preferences};
type Pairing = {url: string; expires: number};
const notificationOptions = [
  ["processing", "Processing failures"],
  ["financial", "Verified expenses, refunds and duplicates"],
  ["review", "Review required"],
  ["reconciliation", "Payment reconciliation"],
  ["shared", "Shared expenses, contributions and settlements"],
  ["usage", "AI usage limits"],
] as const;
const errors: Record<string, string> = {
  oversized: "The shared file exceeds 10 MB.",
  unsupported: "This share target accepts JPG, PNG and PDF.",
  unavailable: "The shared file is unavailable. Use the file picker or try sharing again.",
};
const message = (err: unknown) => err instanceof Error ? err.message : "Capture settings are unavailable.";

export function useCapture() {
  const [offline, setOffline] = useState(() => typeof navigator !== "undefined" && !navigator.onLine);
  const [standalone, setStandalone] = useState(() => typeof window !== "undefined" && window.matchMedia("(display-mode: standalone)").matches);
  const [prompt, setPrompt] = useState<InstallPrompt | null>(null);
  const [shared, setShared] = useState<File | null>(null);
  const [shareError, setShareError] = useState("");
  useEffect(() => {
    function connection() {setOffline(!navigator.onLine);}
    function install(event: Event) { event.preventDefault(); setPrompt(event as InstallPrompt); }
    function installed() {setStandalone(true); setPrompt(null);}
    window.addEventListener("online", connection);
    window.addEventListener("offline", connection);
    window.addEventListener("beforeinstallprompt", install);
    window.addEventListener("appinstalled", installed);
    const worker = navigator.serviceWorker;
    if (worker) void worker.register("/receiptor-sw.js").catch(() => {});
    function receive() {
      const code = new URLSearchParams(window.location.hash.slice(1)).get("capture");
      if (!code) return;
      history.replaceState(history.state, "", window.location.pathname + window.location.search);
      if (errors[code] || !worker?.controller) {
        setShareError(errors[code] ?? errors.unavailable);
        return;
      }
      const channel = new MessageChannel();
      const timer = window.setTimeout(() => {channel.port1.close();setShareError(errors.unavailable);}, 3500);
      channel.port1.onmessage = event => {
        window.clearTimeout(timer);
        channel.port1.close();
        if (event.data instanceof File) {setShared(event.data); setShareError("");}
        else setShareError(errors.unavailable);
      };
      worker.controller.postMessage({kind:"receiptor-capture", token:code}, [channel.port2]);
    }
    const timer = window.setTimeout(receive, 0);
    window.addEventListener("hashchange", receive);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("hashchange", receive);
      window.removeEventListener("online", connection);
      window.removeEventListener("offline", connection);
      window.removeEventListener("beforeinstallprompt", install);
      window.removeEventListener("appinstalled", installed);
    };
  }, []);

  async function install() {
    if (!prompt) return;
    await prompt.prompt();
    await prompt.userChoice;
    setPrompt(null);
  }

  return {offline, standalone, install: prompt ? install : null, shared, shareError, dismissShared: () => {setShared(null);setShareError("");}};
}

export function Capture({workspace, installed, install, openInbox}: {
  workspace: Workspace; installed: boolean; install: (() => Promise<void>) | null; openInbox: () => void;
}) {
  const [status, setStatus] = useState<Connection>();
  const [pairing, setPairing] = useState<Pairing>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const endpoint = `/api/workspaces/${workspace.id}/telegram`;

  useEffect(() => {
    const controller = new AbortController();
    json<Connection>(endpoint, workspace.token, {signal: controller.signal}).then(setStatus).catch(err => {
      if (!controller.signal.aborted) setError(message(err));
    });
    return () => controller.abort();
  }, [endpoint, workspace.token, refresh]);

  async function change(action: "pair" | "revoke") {
    setError(""); setBusy(true);
    try {
      if (action === "pair") setPairing(await json<Pairing>(`${endpoint}/pair`, workspace.token, {method:"POST"}));
      else {
        await json(endpoint, workspace.token, {method:"DELETE"});
        setPairing(undefined);
        setRefresh(value => value + 1);
      }
    } catch (err) {setError(message(err));}
    finally {setBusy(false);}
  }

  return <div className="stack">
    <section className="panel"><div className="panel-head"><div><h2>Mobile capture</h2><p>Use the camera, a file picker or a compatible share menu.</p></div><Smartphone size={19}/></div>
      <div className="extension-body stack">
        <div className="inline-actions"><button className="button primary" onClick={openInbox}><Camera size={16}/> Open capture inbox</button>
          {install && <button className="button secondary" onClick={() => void install()}><Download size={16}/> Install Receiptor</button>}</div>
        <p>{installed ? "Receiptor is running as a standalone app." : "Use your browser’s install or Add to Home Screen option when available."} Some installed browsers accept JPG, PNG and PDF from the system share menu.</p>
      </div>
    </section>
    <section className="panel"><div className="panel-head"><div><h2>Telegram</h2><p>Capture receipts and receive updates in one private chat.</p></div><MessageCircle size={19}/></div>
      <div className="extension-body stack">
        {error && <Notice>{error}</Notice>}
        {!status ? <p>Checking setup…</p> : !status.available ? <Notice tone="note">Telegram is disabled for this workspace or the server has no configured bot. Use the capture inbox to add receipts.</Notice> :
          status.connected ? <div className="inline-actions"><span className="status status-good">Connected · {status.mode}</span>
            <button className="button secondary" disabled={busy} onClick={() => void change("revoke")}>Revoke connection</button></div> : <>
            <ol className="capture-instructions"><li>Create a pairing link. It expires after 10 minutes.</li>
              <li>Open the link and press Start in the bot’s private chat.</li><li>Send a receipt photo or PDF, then check the receipt reference.</li></ol>
            <div className="inline-actions">
              <button className="button primary" disabled={busy} onClick={() => void change("pair")}>{pairing ? "Create a new link" : "Create pairing link"}</button>
              {pairing && <a className="button secondary" href={pairing.url} target="_blank" rel="noreferrer" referrerPolicy="no-referrer">Open Telegram</a>}
              <button className="button secondary" onClick={() => {setError("");setRefresh(value => value + 1);}}><RefreshCw size={15}/> Refresh connection</button>
            </div>
            {pairing && <p>Link expires at {new Date(pairing.expires * 1000).toLocaleTimeString([], {hour:"2-digit", minute:"2-digit"})}.</p>}
          </>}
      </div>
    </section>
    {status?.available && status.preferences && <NotificationSettings
      key={workspace.id} endpoint={endpoint} token={workspace.token} initial={status.preferences}/>}
  </div>;
}

function NotificationSettings({endpoint, token, initial}: {endpoint: string; token: string; initial: Preferences}) {
  const [preferences, setPreferences] = useState(initial);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  function set<K extends keyof Preferences>(key: K, value: Preferences[K]) {
    setPreferences(current => ({...current, [key]: value}));
    setStatus("");
    setError("");
  }
  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setStatus("");
    try {
      setPreferences(await json<Preferences>(`${endpoint}/notifications`, token, {
        method: "PATCH", body: JSON.stringify(preferences),
      }));
      setStatus("Notification preferences saved.");
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }
  return <section className="panel">
    <div className="panel-head"><div><h2>Telegram notifications</h2><p>Choose which events reach your paired chat.</p></div></div>
    <form className="extension-body stack" onSubmit={save}>
      <label className="check-label"><input type="checkbox" checked={preferences.enabled}
        onChange={event => set("enabled", event.target.checked)}/> Enable notifications</label>
      <fieldset className="notification-options" disabled={!preferences.enabled || busy}>
        <legend>Financial activity and alerts</legend>
        {notificationOptions.map(([key, label]) => <label key={key} className="check-label">
          <input type="checkbox" checked={preferences[key]} onChange={event => set(key, event.target.checked)}/><span>{label}</span>
        </label>)}
      </fieldset>
      <fieldset className="notification-options" disabled={!preferences.enabled || busy}>
        <legend>Summaries and quiet hours</legend>
        <label>Spending summary<select value={preferences.summary} onChange={event => set("summary", event.target.value as Preferences["summary"])}>
          <option value="off">Off</option><option value="daily">Daily at 09:00</option><option value="weekly">Mondays at 09:00</option>
        </select></label>
        <label>Time zone<input value={preferences.timezone} maxLength={64} required
          onChange={event => set("timezone", event.target.value)} placeholder="Asia/Kolkata"/></label>
        <label>Quiet hours start<input type="time" value={preferences.quiet_start ?? ""}
          onChange={event => set("quiet_start", event.target.value || null)}/></label>
        <label>Quiet hours end<input type="time" value={preferences.quiet_end ?? ""}
          onChange={event => set("quiet_end", event.target.value || null)}/></label>
      </fieldset>
      <p>Summaries use your workspace reporting period. Delivery may be delayed until the server wakes.</p>
      {error && <Notice>{error}</Notice>}
      {status && <p role="status">{status}</p>}
      <div><button className="button primary" type="submit" disabled={busy}>{busy ? "Saving…" : "Save preferences"}</button></div>
    </form>
  </section>;
}

export function SharedFile({file, dismiss, submit, offline, waiting}: {
  file: File; dismiss: () => void; submit: () => void; offline: boolean; waiting: boolean;
}) {
  return <Notice tone="note"><strong>Shared receipt ready</strong><p>{file.name} · {Math.ceil(file.size / 1024)} KB</p>
    <div className="inline-actions"><button className="button primary small" disabled={offline || waiting} onClick={submit}><Upload size={14}/> Upload shared receipt</button>
      <button className="button secondary small" onClick={dismiss}>Discard file</button></div></Notice>;
}
