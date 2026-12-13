"use client";

import {
  ArrowDownToLine, ArrowRight, ArrowUpRight, CalendarDays, ChartNoAxesColumn, ChartPie, ChevronDown, CircleHelp, FileSearch, FolderOpen, GitCompareArrows, Inbox as InboxIcon,
  LayoutList, Menu, Smartphone, MessageSquareText, Plus, RefreshCw, Settings as SettingsIcon, ShieldCheck, Trash2, Upload, UsersRound, X,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore, type FormEvent } from "react";
import { api, ApiError, currencies, download, json, type Answer, type Inclusion, type Point, type Proof, type Ready, type Receipt, type Snapshot, type TaxEdit, type UploadResult, type Workspace } from "./domain";
import { Insights, ReceiptDrill } from "./analytics";
import { Inbox, Ledger, Overview, ProofDrawer, QueryForm, Reports } from "./ledger-ui";
import { Capture, SharedFile, useCapture } from "./capture";
import { Groups } from "./groups";
import { Reconciliation } from "./reconciliation";
import { Studio } from "./studio";
import { ReceiptIllustration, Brand, Dialog, Landing, Notice, Spinner } from "./ui";

const SESSION = "receiptor-workspace-v1";
import { Accounting } from "./accounting";
import { Businesses } from "./business";
import { AccountPanel, accountToken, accountWorkspace, accountsAvailable, rememberAccountWorkspace, restoreAccountWorkspace, useAccount } from "./accounts";

const sections = [
  {id: "overview", label: "Overview", icon: ChartPie, description: "Verified spending and receipts that need attention."},
  {id: "inbox", label: "Inbox", icon: InboxIcon, description: "Upload originals and track each document through processing."},
  {id: "studio", label: "Verification Studio", icon: FileSearch, description: "Compare extracted fields with their source and resolve open items."},
  {id: "reconciliation", label: "Reconciliation", icon: GitCompareArrows, description: "Match payment confirmations and bank rows to the expenses they support."},
  {id: "groups", label: "Shared expenses", icon: UsersRound, description: "Split verified bills, track who paid and record settlements."},
  {id: "business", label: "Business", icon: FileSearch, description: "Manage claims and review expense policy decisions."},
  {id: "ledger", label: "Expense ledger", icon: LayoutList, description: "Review original claims and amounts in your reporting currency."},
  {id: "insights", label: "Insights", icon: ChartNoAxesColumn, description: "Explore merchants, tax coverage, monthly spending and currencies."},
  {id: "assistant", label: "Assistant", icon: MessageSquareText, description: "Ask about spending and follow the answer back to receipts."},
  {id: "capture", label: "Capture", icon: Smartphone, description: "Bring receipts into your workspace from your phone or Telegram."},
  {id: "reports", label: "Reports", icon: ArrowDownToLine, description: "Export the current expense snapshot."},
] as const;
type Section = typeof sections[number]["id"];
const processingCount = (data?: Snapshot | null) => data?.rows.filter(row =>
  row.job.state === "queued" || row.job.state === "processing").length ?? 0;
type Theme = "light" | "dark";
const noopSubscribe = () => () => {};
const clientReady = () => true;
const serverReady = () => false;

function readWorkspace() {
  try { return JSON.parse(sessionStorage.getItem(SESSION) || "null") as Workspace | null; }
  catch { return null; }
}

function saveWorkspace(workspace: Workspace | null) {
  try {
    if (workspace && !accountWorkspace(workspace)) sessionStorage.setItem(SESSION, JSON.stringify(workspace));
    else sessionStorage.removeItem(SESSION);
  } catch { /* The current workspace is still usable if storage is disabled. */ }
}
const readableError = (error: unknown) => error instanceof Error ? error.message : "The operation could not be completed.";

function SettingsForm({workspace, busy, save, remove, theme, setTheme}: {
  workspace: Workspace; busy: boolean; save: (value: Workspace) => void; remove: () => void;
  theme: Theme; setTheme: (theme: Theme) => void;
}) {
  const [draft, setDraft] = useState(workspace);
  function submit(e: FormEvent) { e.preventDefault(); save(draft); }
  return <form className="stack settings" onSubmit={submit}>
    <label>Workspace name<input value={draft.name} onChange={e => setDraft({...draft, name: e.target.value})} maxLength={60} required/></label>
    <label>Reporting currency<input list="currencies" value={draft.reporting_currency} required minLength={3} maxLength={3}
      onChange={e => setDraft({...draft, reporting_currency: e.target.value.toUpperCase()})}/>
      <datalist id="currencies">{currencies.map(currency => <option key={currency} value={currency}/>)}</datalist></label>
    <div className="compact-grid">
      <label>Period start<input type="date" value={draft.period_start ?? ""} onChange={e => setDraft({...draft, period_start: e.target.value || null})}/></label>
      <label>Period end<input type="date" value={draft.period_end ?? ""} onChange={e => setDraft({...draft, period_end: e.target.value || null})}/></label>
    </div>
    <label>Appearance<select value={theme} onChange={event => setTheme(event.target.value as Theme)}>
      <option value="light">Light</option><option value="dark">Dark</option>
    </select></label>
    <button className="button primary" disabled={busy}>Save preferences</button>
    <div className="setting-danger"><p>Guest access stays in this browser tab. Workspaces are scheduled for deletion after 10 days.</p>
      <button className="button secondary danger-text" type="button" disabled={busy} onClick={remove}><Trash2 size={16}/> Delete workspace</button></div>
  </form>;
}

function ReportingScope({workspace, busy, save}: {workspace: Workspace; busy: boolean; save: (draft: Workspace) => void}) {
  const [draft, setDraft] = useState(workspace);
  const changed = draft.period_start !== workspace.period_start || draft.period_end !== workspace.period_end
    || draft.reporting_currency !== workspace.reporting_currency;
  return <form className="scope-bar" onSubmit={event => { event.preventDefault(); if (changed) save(draft); }}
    aria-label="Global reporting filters">
    <span className="scope-title"><CalendarDays size={17}/> Reporting scope</span>
    <label><span>From</span><input aria-label="Reporting period start" type="date" value={draft.period_start ?? ""}
      max={draft.period_end ?? undefined}
      onChange={event => setDraft({...draft, period_start: event.target.value || null})}/></label>
    <label><span>Through</span><input aria-label="Reporting period end" type="date" value={draft.period_end ?? ""}
      min={draft.period_start ?? undefined}
      onChange={event => setDraft({...draft, period_end: event.target.value || null})}/></label>
    <label><span>Currency</span><select aria-label="Reporting currency" value={draft.reporting_currency}
      onChange={event => setDraft({...draft, reporting_currency: event.target.value})}>
      {[...new Set([...currencies, workspace.reporting_currency])].map(code => <option key={code}>{code}</option>)}
    </select></label>
    <div className="scope-buttons">
      {(draft.period_start || draft.period_end) && <button type="button" className="text-button" disabled={busy} onClick={() => {
        const allDates = {...draft, period_start: null, period_end: null};
        if (workspace.period_start || workspace.period_end) save(allDates);
        else setDraft(allDates);
      }}>All dates</button>}
      <button className="button secondary small" disabled={!changed || busy}>Apply</button>
    </div>
  </form>;
}

function Conversation({send, history, busy, open, navigate}: {
  send: (question: string) => void; history: {question: string; answer: Answer}[]; busy: boolean; open: (id: string) => void; navigate: (section:"reconciliation"|"groups"|"business", group?:string) => void;
}) {
  return <section className="panel conversation">
    <div className="panel-head"><div className="file-heading"><span className="tool-icon"><MessageSquareText size={18}/></span>
      <div><h2>Spending assistant</h2><p>Answers use the current ledger snapshot.</p></div></div></div>
    <div className="messages" aria-live="polite">
      {!history.length && <div className="assistant-empty"><h3>What would you like to check?</h3><p>Start with a category, verified total, or receipts that need review.</p>
        <div className="suggestions">{["How much did I spend on food?", "How much did I spend on travel?", "Show receipts that need review", "Show historical FX", "Show unmatched payments", "Show group balances"].map(question =>
          <button className="button secondary small" disabled={busy} key={question} onClick={() => send(question)}>{question} <ArrowUpRight size={13}/></button>)}</div></div>}
      {history.map(({question, answer}, index) => <article key={index} className="chat-turn">
        <p className="chat-question">{question}</p>
        <div className="chat-answer">{answer.answer.split("\n").map((line, index) => <p key={index}>{line}</p>)}
          {!!answer.citations.length && <div className="citation-grid">{answer.citations.map(cite => <button key={cite.id} className="citation" onClick={() => open(cite.id)}>
            <span>{cite.merchant}</span><small>{cite.date || "Date unknown"}{cite.rate_date ? ` · FX ${cite.rate} on ${cite.rate_date}` : ""}</small><ArrowUpRight size={14}/></button>)}</div>}
          {answer.navigation && <button className="text-button" onClick={() => navigate(answer.navigation!, answer.group_id)}>{answer.navigation === "groups" ? "Open group balances" : answer.navigation === "business" ? "Open business claims" : "Open reconciliation"} <ArrowUpRight size={14}/></button>}
          <small className="answer-meta">{answer.interpretation === "provider" ? "AI-interpreted question" : "Local query interpreter"} · Snapshot {answer.fingerprint.slice(0,12)}</small>
        </div>
      </article>)}
      {busy && <Spinner label="Checking the ledger…"/>}
    </div>
    <QueryForm send={send} busy={busy}/>
  </section>;
}

function App() {
  const capture = useCapture();
  const [work, setWork] = useState<Workspace | null>(readWorkspace);
  const {session, recovering, setRecovering} = useAccount();
  const attemptedRestore = useRef("");
  const [invitation, setInvitation] = useState<string | null>(null);
  const [theme, setTheme] = useState<Theme>(() => {
    try { return localStorage.getItem("receiptor-theme") === "dark" ? "dark" : "light"; }
    catch { return "light"; }
  });
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem("receiptor-theme", theme); } catch {}
  }, [theme]);
  const [section, setSection] = useState<Section>("overview");
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [backend, setBackend] = useState<Ready | null>(null);
  const [notice, setNotice] = useState("");
  const [success, setSuccess] = useState("");
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [outcomes, setOutcomes] = useState<UploadResult[]>([]);
  const [drilldown, setDrilldown] = useState<{point: Point; context: string; fingerprint: string} | null>(null);
  const [proof, setProof] = useState<{kind: Inclusion; data: Proof | null; error: string} | null>(null);
  const [modal, setModal] = useState<"settings" | "delete" | "new" | "account" | null>(null);
  const [menu, setMenu] = useState(false);
  const [receipt, setReceipt] = useState<Receipt | null>(null);
  const [selectedReceiptId, setSelectedReceiptId] = useState("");
  const [focusEvidence, setFocusEvidence] = useState<string>();
  const [receiptLoading, setReceiptLoading] = useState(false);
  const [receiptError, setReceiptError] = useState("");
  const [category, setCategory] = useState("");
  const [answerGroup, setAnswerGroup] = useState<string>();
  const [history, setHistory] = useState<{question:string; answer:Answer; ledgerFingerprint?: string}[]>([]);
  const activeReceipt = useRef("");
  const receiptRequest = useRef(0);
  const refreshSequence = useRef(0);
  const sessionGeneration = useRef(0);
  const current = sections.find(item => item.id === section) ?? sections[0];

  const refresh = useCallback(async (workspace: Workspace) => {
    const sequence = ++refreshSequence.current;
    const generation = sessionGeneration.current;
    try {
      const data = await json<Snapshot>(`/api/workspaces/${workspace.id}/analytics`, workspace.token);
      if (generation !== sessionGeneration.current || sequence !== refreshSequence.current) return;
      setSnapshot(data);
      return data;
    } catch (err) {
      if (generation !== sessionGeneration.current || sequence !== refreshSequence.current) return;
      if (err instanceof ApiError && err.status === 401) {
        setWork(null); setSnapshot(null); saveWorkspace(null);
      }
      setNotice(readableError(err));
    }
  }, []);

  const workId = work?.id;
  const token = work?.token;
  useEffect(() => {
    if (!accountsAvailable) return;
    const timer = window.setTimeout(() => {
      const match = window.location.hash.match(/^#group-invite=([A-Za-z0-9_-]{43})$/);
      if (match) {setInvitation(match[1]); setModal("account");}
    }, 0);
    return () => window.clearTimeout(timer);
  }, []);
  useEffect(() => {
    if (recovering) return;
    let active = true;
    const timer = window.setTimeout(() => {
      if (workId && token?.startsWith("Receiptor ")) {
        if (session) {
          const refreshed = accountToken(workId, session);
          if (refreshed !== token) setWork(current => current && current.id === workId ? {...current, token: refreshed} : current);
        } else {
          sessionGeneration.current++;
          activeReceipt.current = "";
          setWork(null); setSnapshot(null); setReceipt(null); setHistory([]); setProof(null);
          setSection("overview");
        }
      } else if (!workId && session && attemptedRestore.current !== session.access_token) {
        attemptedRestore.current = session.access_token;
        const generation = sessionGeneration.current;
        void restoreAccountWorkspace(session).then(next => {
          if (active && next && sessionGeneration.current === generation) setWork(current => current ?? next);
        }).catch(() => {});
      }
    }, 0);
    return () => {active = false; window.clearTimeout(timer);};
  }, [workId, token, session, recovering]);

  useEffect(() => {
    if (!workId || !token) return;
    let mounted = true;
    const stored = {id: workId, token} as Workspace;
    const timer = window.setTimeout(() => {
      void refresh(stored);
      void json<Ready>("/ready").then(data => { if (mounted) setBackend(data); }).catch(() => {});
      void json<Omit<Workspace, "token">>(`/api/workspaces/${workId}`, token).then(data => {
        if (mounted) { const next = {...data, token}; setWork(next); saveWorkspace(next); }
      }).catch(() => {});
    }, 0);
    return () => { mounted = false; window.clearTimeout(timer); };
  }, [workId, token, refresh]);

  const processing = Boolean(processingCount(snapshot));
  const waitingForFx = Boolean(snapshot?.counts.fx_pending);
  useEffect(() => {
    if (!workId || !token) return;
    const stored = {id: workId, token} as Workspace;
    let timer: number;
    let active = true;
    let inFlight = false;
    let failures = 0;
    function schedule(delay: number) {
      window.clearTimeout(timer);
      if (active && !document.hidden) timer = window.setTimeout(poll, delay);
    }
    async function poll() {
      if (!active || document.hidden || inFlight) return;
      inFlight = true;
      const data = await refresh(stored);
      inFlight = false;
      failures = data ? 0 : failures + 1;
      schedule(failures ? Math.min(60_000, 3000 * 2 ** Math.min(failures, 5)) :
        processingCount(data) ? 2300 : data?.counts.fx_pending ? 10_000 : 45_000);
    }
    function visibility() {
      if (document.hidden) window.clearTimeout(timer);
      else void poll();
    }
    schedule(processing ? 1800 : waitingForFx ? 10_000 : 45_000);
    document.addEventListener("visibilitychange", visibility);
    return () => {
      active = false;
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", visibility);
    };
  }, [workId, token, processing, waitingForFx, refresh]);

  async function start(demo: boolean) {
    setLoading(true); setNotice(""); setSuccess("");
    try {
      const account = demo ? null : session;
      const next = await json<Workspace>("/api/workspaces", account?.access_token, {
        method: "POST", body: JSON.stringify({name: demo ? "Chaos Pack" : "My workspace", demo}),
      });
      if (account) {
        next.token = accountToken(next.id, account);
        rememberAccountWorkspace(next.id);
      }
      sessionGeneration.current++; activeReceipt.current = ""; setWork(next); saveWorkspace(next);
      setSnapshot(null); setSection("overview"); setModal(invitation ? "account" : null); setOutcomes([]); setReceipt(null);
      setHistory([]); setAnswerGroup(undefined); setCategory(""); setProof(null);
    } catch (err) { setNotice(readableError(err)); }
    finally { setLoading(false); }
  }
  function go(next: Section) {
    if (section !== next) window.scrollTo(0, 0);
    setSection(next); setMenu(false); setNotice(""); setSuccess("");
    if (next === "studio" && !receipt && !receiptLoading && snapshot?.rows.length) {
      const row = snapshot.rows.find(item => item.inclusion !== "verified") ?? snapshot.rows[0];
      void loadReceipt(row.id, false);
    }
  }
  async function loadReceipt(id: string, navigate = true) {
    if (!work || !id) return;
    const sequence = ++receiptRequest.current;
    const generation = sessionGeneration.current;
    const isCurrent = () => sequence === receiptRequest.current && generation === sessionGeneration.current;
    activeReceipt.current = id; setSelectedReceiptId(id); setProof(null);
    if (navigate) { if (section !== "studio") window.scrollTo(0, 0); setSection("studio"); setMenu(false); setSuccess(""); }
    if (receipt?.id !== id) setReceipt(null);
    setReceiptLoading(true); setReceiptError("");
    try {
      const data = await json<Receipt>(`/api/receipts/${id}`, work.token);
      if (isCurrent()) setReceipt(data);
      return data;
    } catch (err) { if (isCurrent()) setReceiptError(readableError(err)); }
    finally { if (isCurrent()) setReceiptLoading(false); }
  }
  useEffect(() => {
    if (!token) return;
    const url = new URL(window.location.href);
    const receiptId = url.searchParams.get("receipt");
    const target = url.searchParams.get("section")?.toLowerCase().replace(/^verify$/, "studio");
    if (!receiptId && !target) return;
    let active = true;
    const timer = window.setTimeout(() => {
      url.searchParams.delete("receipt");
      url.searchParams.delete("section");
      window.history.replaceState(window.history.state, "", url);
      if (receiptId && /^[a-f0-9-]{36}$/i.test(receiptId)) {
        activeReceipt.current = receiptId;
        setSelectedReceiptId(receiptId);
        const sequence = ++receiptRequest.current;
        setSection("studio");
        setReceiptLoading(true);
        json<Receipt>(`/api/receipts/${receiptId}`, token).then(data => {
          if (active && receiptRequest.current === sequence) setReceipt(data);
        }).catch(err => {
          if (active && receiptRequest.current === sequence) setReceiptError(readableError(err));
        }).finally(() => {
          if (active && receiptRequest.current === sequence) setReceiptLoading(false);
        });
      } else {
        const destination = sections.find(item => item.id === target);
        if (destination) setSection(destination.id);
      }
    }, 0);
    return () => {active = false; window.clearTimeout(timer);};
  }, [token]);
  useEffect(() => {
    if (!receipt || !snapshot || !token || section !== "studio") return;
    const latest = snapshot.rows.find(row => row.id === receipt.id);
    if (!latest || latest.revision === receipt.revision && latest.job.state === receipt.job.state &&
        latest.fx?.id === receipt.fx?.id) return;
    let live = true;
    const id = receipt.id;
    const sequence = receiptRequest.current;
    json<Receipt>(`/api/receipts/${id}`, token).then(data => {
      if (live && activeReceipt.current === id && sequence === receiptRequest.current) setReceipt(data);
    }).catch(() => {});
    return () => { live = false; };
  }, [receipt, snapshot, token, section]);

  const latestAnswer = history.at(-1);
  const fingerprint = snapshot?.fingerprint;
  useEffect(() => {
    if (section !== "assistant" || !token || !workId || !fingerprint || !latestAnswer ||
        latestAnswer.ledgerFingerprint === fingerprint) return;
    const controller = new AbortController();
    json<Answer>(`/api/workspaces/${workId}/assistant/query`, token, {
      method:"POST", signal:controller.signal,
      body:JSON.stringify({question:latestAnswer.question, local_only:true, refresh_plan:latestAnswer.answer.query_plan}),
    }).then(answer => {
      if (controller.signal.aborted) return;
      setHistory(current => current.at(-1) === latestAnswer
        ? [...current.slice(0,-1), {...latestAnswer,answer,ledgerFingerprint:fingerprint}] : current);
    }).catch(() => {});
    return () => controller.abort();
  }, [section, token, workId, fingerprint, latestAnswer]);

  async function upload(files: File[]) {
    if (!work || !files.length || busy) return;
    setNotice(""); setSuccess(""); setBusy(true); setOutcomes([]);
    const data = new FormData();
    const tooMany = files.slice(10);
    files.slice(0,10).forEach(file => data.append("files", file));
    try {
      const result = await json<{files:UploadResult[]}>(`/api/workspaces/${work.id}/documents`, work.token,
        {method:"POST", body:data, headers:{"Idempotency-Key": crypto.randomUUID()}});
      setOutcomes([...result.files, ...tooMany.map(file => ({name:file.name,error:"Choose up to 10 files at a time"}))]);
      const accepted = result.files.filter(file => file.receipt_id).length;
      if (accepted) setSuccess(`${accepted} ${accepted === 1 ? "receipt queued" : "receipts queued"}.`);
      await refresh(work);
      return accepted > 0;
    } catch (err) { setNotice(readableError(err)); return false; }
    finally { setBusy(false); }
  }

  async function mutate(action: () => Promise<unknown>, message?: string) {
    if (!work) return false;
    setBusy(true); setNotice(""); setSuccess("");
    try {
      await action();
      if (message) setSuccess(message);
      return true;
    } catch (err) { setNotice(readableError(err)); return false; }
    finally { setBusy(false); }
  }
  function saveReceipt(target: Receipt, changes: Record<string,string|null>, confirmations: string[], taxComponents: Record<string, TaxEdit>, classification: Record<string, string>) {
    return mutate(async () => {
      await json(`/api/receipts/${target.id}`, work?.token, {
        method:"PATCH",body:JSON.stringify({revision:target.revision, changes, confirmations, tax_components: taxComponents, classification, complete:true}),
      });
      if (work) {
        const [updated] = await Promise.all([
          activeReceipt.current === target.id ? loadReceipt(target.id, false) : undefined, refresh(work),
        ]);
        setSuccess(updated?.classification.document_kind === "payment"
          ? updated.inclusion === "verified" ? "Payment confirmed and included in verified spending."
            : updated.needs_review ? "Payment saved. Resolve the remaining review items to include it in spending."
            : "Payment saved outside verified spending."
          : updated?.needs_review ? "Corrections saved. Resolve the remaining verification requirements."
            : updated?.inclusion === "verified" ? "Verification complete. Corrections saved."
            : "Corrections saved.");
      }
    });
  }
  function decide(target: Receipt, candidate: string, action: string) {
    void mutate(async () => {
      await json(`/api/receipts/${target.id}/duplicate-decision`, work?.token, {
        method:"POST",body:JSON.stringify({revision:target.revision, candidate_id:candidate, action}),
      });
      if (work) await Promise.all([
        activeReceipt.current === target.id ? loadReceipt(target.id, false) : undefined, refresh(work),
      ]);
    }, "Duplicate decision saved.");
  }
  function retry(target: string) {
    void mutate(async () => {
      await json(`/api/receipts/${target}/retry`, work?.token, {method:"POST"});
      if (work) await Promise.all([activeReceipt.current === target ? loadReceipt(target, false) : undefined, refresh(work)]);
    }, "Receipt requeued.");
  }
  function reprocess(target: Receipt) {
    void mutate(async () => {
      await json(`/api/receipts/${target.id}/reprocess`, work?.token, {
        method:"POST",body:JSON.stringify({revision:target.revision}),
      });
      if (work) await Promise.all([
        activeReceipt.current === target.id ? loadReceipt(target.id, false) : undefined, refresh(work),
      ]);
    }, "Reprocessing requested for the stored original.");
  }
  async function showProof(kind: Inclusion) {
    if (!work || !snapshot) return;
    setProof({kind, data:null, error:""});
    try {
      const data = await json<Proof>(`/api/proofs/${kind}?fingerprint=${snapshot.fingerprint}`, work.token);
      setProof(value => value?.kind === kind ? {kind, data, error:""} : value);
    } catch (err) {
      setProof(value => value?.kind === kind ? {kind, data:null, error:readableError(err)} : value);
    }
  }
  function send(question: string) {
    if (!work || busy) return;
    void mutate(async () => {
      const answer = await json<Answer>(`/api/workspaces/${work.id}/assistant/query`, work.token,
        {method:"POST",body:JSON.stringify({question})});
      setHistory(current => [...current,{question,answer,ledgerFingerprint:snapshot?.fingerprint}]);
    });
  }
  function savePreferences(draft: Workspace) {
    if (!work) return;
    void mutate(async () => {
      const {name, reporting_currency, period_start, period_end, revision, demo} = draft;
      const next = await json<Omit<Workspace,"token">>(`/api/workspaces/${work.id}`, work.token,
        {method:"PATCH",body:JSON.stringify({name, reporting_currency, period_start, period_end, revision, demo})});
      const joined = {...next,token:work.token};
      setWork(joined); saveWorkspace(joined); setModal(null); setDrilldown(null); setSnapshot(null); await refresh(joined);
    }, "Workspace preferences saved.");
  }
  function deleteWorkspace() {
    if (!work) return;
    void mutate(async () => {
      await json(`/api/workspaces/${work.id}`, work.token, {method:"DELETE"});
      sessionGeneration.current++; activeReceipt.current = "";
      if (accountWorkspace(work)) rememberAccountWorkspace(null);
      setWork(null); setModal(null); setSnapshot(null); setHistory([]); setReceipt(null); setProof(null); saveWorkspace(null);
    });
  }

  const accountPanel = (modal === "account" || recovering) && <AccountPanel
    session={session} workspace={work} invitation={invitation} joined={groupId => {
      setInvitation(null);
      window.history.replaceState(null, "", window.location.pathname + window.location.search);
      setModal(null); setAnswerGroup(groupId); setSection("groups");
    }} recovering={recovering} finishRecovery={() => {setRecovering(false); setModal("account");}}
    open={next => {
      sessionGeneration.current++; activeReceipt.current = ""; setWork(next); saveWorkspace(null);
      setSnapshot(null); setSection("overview"); setModal(invitation ? "account" : null); setOutcomes([]); setReceipt(null);
      setHistory([]); setAnswerGroup(undefined); setCategory(""); setProof(null); setNotice(""); setSuccess("");
    }}
    close={() => {setModal(null); setRecovering(false);}} start={() => void start(false)}/>;
  if (!work) return <><Landing account={accountsAvailable ? {title: session ? "Account" : "Sign in", open: () => setModal("account")} : undefined} sharedInfo={capture.shared ? "A shared receipt is ready. Start a workspace to review and upload it." : capture.shareError || (capture.offline ? "You’re offline. Reconnect to open a workspace." : "")} onStart={demo => void start(demo)} waiting={loading} error={notice}/>{accountPanel}</>;
  const providers = snapshot?.ai_providers ?? backend?.ai_providers ?? [];
  const lastExtract = snapshot?.usage.slice().reverse().find(call => call.purpose === "extract" && call.status === "ok");
  const fallback = snapshot?.rows.some(row => row.extraction_source === "ocr" && !!row.job.error);
  const mode = work.demo ? "Synthetic demo · OCR" :
    providers.length ? `AI configured · ${providers.join(", ")}` :
    lastExtract ? `Recorded AI · ${lastExtract.provider}` :
    backend?.ai_configured ? "AI configured" : backend || snapshot ? "OCR available" : "Connecting";
  const budget = snapshot?.call_budget;
  const aiDetail = budget?.enabled && (budget.service_limit_reached || budget.used >= budget.cap) ? "Daily AI quota reached" :
    lastExtract ? `Used ${lastExtract.provider}${fallback ? " · OCR fallback also recorded" : ""}` :
    fallback ? "OCR fallback recorded" : undefined;
  const pending = processingCount(snapshot);
  const open = (id: string, evidence?: string) => {setFocusEvidence(evidence); void loadReceipt(id);};
  const drill = (point: Point, context: string) => {
    if (snapshot && point.receipt_ids.length) setDrilldown({point, context, fingerprint: snapshot.fingerprint});
  };
  const refreshPage = () => {setNotice(""); void refresh(work); if (receipt && section === "studio") void loadReceipt(receipt.id,false);};
  return <div className="app-shell">
    {menu && <button className="nav-overlay" aria-label="Close workspace navigation" onClick={() => setMenu(false)}/>}
    <aside className={`sidebar ${menu ? "sidebar-open" : ""}`} aria-label="Workspace navigation">
      <div className="sidebar-brand"><Brand/><button className="icon-button mobile-only" aria-label="Close menu" onClick={() => setMenu(false)}><X size={18}/></button></div>
      <button className="workspace-switch" onClick={() => setModal("settings")}><span className="workspace-icon"><FolderOpen size={17}/></span>
        <span><strong>{work.name}</strong><small>{work.demo ? "Synthetic workspace" : accountWorkspace(work) ? "Account workspace" : "Guest workspace"}</small></span><ChevronDown size={14}/></button>
      <nav className="nav-items">{sections.filter(item => item.id !== "business" || accountWorkspace(work)).map(({id,label,icon:Icon}) => <button key={id} onClick={() => go(id)}
        aria-current={section === id ? "page" : undefined} className={section === id ? "nav-current" : ""}>
        <Icon size={17} strokeWidth={1.8}/><span>{label}</span>{id === "inbox" && pending > 0 && <small>{pending}</small>}</button>)}</nav>
      <div className="sidebar-bottom">
        {accountsAvailable && <button onClick={() => {setMenu(false);setModal("account");}}><UsersRound size={17}/> {session ? "Account" : "Sign in"}</button>}
        <button onClick={() => {setMenu(false);setModal("settings");}}><SettingsIcon size={17}/> Settings</button>
        <button onClick={() => {setMenu(false);setModal("new");}}><Plus size={17}/> {work.demo ? "Start your own workspace" : "Open another workspace"}</button>
        <div className="sidebar-mode"><span className="signal-dot"/><div>{mode}{aiDetail && <div>{aiDetail}</div>}</div></div>
      </div>
    </aside>
    <main className="app-main">
      <header className="app-top"><div><button className="icon-button mobile-only" aria-label="Open menu" onClick={() => setMenu(true)}><Menu size={21}/></button>
        <span className="crumb"><span>Workspace</span><ChevronDown size={13}/><strong>{current.label}</strong></span></div>
        <div className="top-actions"><button className="button secondary small currency-button" onClick={() => setModal("settings")}>{work.reporting_currency} <ChevronDown size={13}/></button>
          <button className="icon-button" aria-label="Refresh workspace" onClick={refreshPage}><RefreshCw size={17}/></button></div>
      </header>
      <div className="app-content">
        <div className={section === "overview" ? "page-head overview-welcome" : "page-head"}>{section === "overview" && <ReceiptIllustration/>}<div><h1>{section === "overview" ? "Spending overview" : current.label}</h1><p>{current.description}</p></div>
          {section === "overview" && (work.demo ? <button className="button secondary" onClick={() => go("inbox")}>View inbox <ArrowRight size={16}/></button> :
            <button className="button primary" onClick={() => go("inbox")}><Upload size={16}/> Upload receipts</button>)}</div>
        {["overview", "ledger", "insights", "reports", "assistant"].includes(section) &&
          <ReportingScope key={`${work.id}:${work.revision}`} workspace={work} busy={busy} save={savePreferences}/>}
        {capture.offline && <Notice tone="note">You’re offline. Reconnect to upload, review or export.</Notice>}
        {capture.shareError && <Notice>{capture.shareError} <button className="text-button" onClick={capture.dismissShared}>Dismiss</button></Notice>}
        {capture.shared && !work.demo && <SharedFile file={capture.shared} dismiss={capture.dismissShared} offline={capture.offline} waiting={busy}
          submit={() => {const file = capture.shared; if (file) {go("inbox"); void upload([file]).then(ok => {if (ok) capture.dismissShared();});}}}/>}
        {notice && <Notice>{notice} <button className="text-button" onClick={refreshPage}>Refresh workspace</button></Notice>}
        {success && <Notice tone="success">{success}</Notice>}
        {pending > 0 && <div className="live-strip"><Spinner label={`${pending} ${pending === 1 ? "receipt" : "receipts"} processing`}/></div>}
        {!snapshot ? <Spinner label="Connecting to the receipt service…"/> :
          section === "overview" ? <Overview snapshot={snapshot} demo={work.demo} proof={id => void showProof(id)} drill={drill} open={open} goInbox={() => go("inbox")} goInsights={() => go("insights")} goReconcile={() => go("reconciliation")}/> :
          section === "inbox" ? <Inbox currency={work.reporting_currency} manual={entry => mutate(async () => {
            await json(`/api/workspaces/${work.id}/expenses/manual`, work.token, {method:"POST", body:JSON.stringify(entry)});
            await refresh(work);
          }, "Manual expense saved.")} rows={snapshot.rows} upload={files => void upload(files)} busy={busy} demo={work.demo} outcomes={outcomes} open={open}/> :
          section === "business" && accountWorkspace(work) ? <Businesses key={work.id} workspace={work} rows={snapshot.rows}/> :
          section === "studio" ? <Studio focusEvidence={focusEvidence} receipt={receipt} selectedId={selectedReceiptId} rows={snapshot.rows} loading={receiptLoading} error={receiptError} token={work.token}
            open={open} save={saveReceipt} retry={retry} reprocess={reprocess}
            retryFx={id => void mutate(() => json(`/api/receipts/${id}/retry-fx`, work.token, {method:"POST"}), "Historical FX retry scheduled.")}
            decide={decide} busy={busy}/> :
          section === "reconciliation" ? <Reconciliation key={work.id} workspace={work} fingerprint={`${snapshot.fingerprint}:${snapshot.reconciliation_summary?.unmatched}:${snapshot.reconciliation_summary?.held}`} open={open} updated={() => void refresh(work)}/> :
          section === "groups" ? <Groups key={`${work.id}:${answerGroup || ""}`} workspace={work} open={open} initialGroup={answerGroup}/> :
          section === "ledger" ? <Ledger snapshot={snapshot} open={open} category={category} setCategory={setCategory} goUpload={() => go("inbox")}/> :
          section === "insights" ? <Insights snapshot={snapshot} drill={drill}/> :
          section === "capture" ? <Capture key={work.id} workspace={work} installed={capture.standalone} install={capture.install} openInbox={() => go("inbox")}/> :
          section === "assistant" ? <Conversation history={history} busy={busy} send={send} open={open} navigate={(next, group) => {setAnswerGroup(group);go(next);}}/> :
          <><Reports snapshot={snapshot} loadShare={async () => {
            const response = await api(`/api/workspaces/${work.id}/export?format=pdf`, work.token);
            if (response.headers.get("X-Receipt-Fingerprint") !== snapshot.fingerprint) {
              void refresh(work);
              throw new Error("The report changed. Prepare the updated PDF again.");
            }
            return response.blob();
          }} proof={id => void showProof(id)} busy={busy} exportFile={format => void mutate(() =>
            download(`/api/workspaces/${work.id}/export?format=${format}`, work.token, `receiptor-ledger.${format}`),
            `${format.toUpperCase()} downloaded.`)}/><Accounting workspace={work} snapshot={snapshot}/></>}
        <div className="app-foot"><span><ShieldCheck size={14}/> Private workspace</span><span>Reference FX for expense reporting</span></div>
      </div>
    </main>
    {snapshot && drilldown?.fingerprint === snapshot.fingerprint && <ReceiptDrill selection={drilldown} snapshot={snapshot} close={() => setDrilldown(null)} open={open}/>}
    {proof && <ProofDrawer kind={proof.kind} data={proof.data} error={proof.error} close={() => setProof(null)} open={open}
      fingerprint={snapshot?.fingerprint} refresh={() => void showProof(proof.kind)}/>}
    {accountPanel}
    {modal === "settings" && <Dialog title="Workspace settings" onClose={() => setModal(null)}>
      {notice && <Notice>{notice}</Notice>}<SettingsForm workspace={work} busy={busy} save={savePreferences} remove={() => setModal("delete")} theme={theme} setTheme={setTheme}/>
    </Dialog>}
    {modal === "delete" && <Dialog title="Delete workspace?" onClose={() => setModal(null)}>
      <div className="stack"><p>Access will be revoked immediately and the service will remove the receipts and reports from this workspace.</p>
        {notice && <Notice>{notice}</Notice>}<div className="inline-actions"><button className="button secondary" onClick={() => setModal("settings")}>Cancel</button>
        <button className="button destructive" disabled={busy} onClick={deleteWorkspace}>Delete workspace</button></div></div>
    </Dialog>}
    {modal === "new" && <Dialog title="Open a different workspace" onClose={() => setModal(null)}>
      <div className="stack"><p><CircleHelp size={16} className="inline-icon"/> This tab stores one guest access token. Opening another workspace replaces it.</p>
      {notice && <Notice>{notice}</Notice>}<div className="inline-actions"><button className="button primary" onClick={() => void start(false)} disabled={loading}>Start workspace</button>
        {!work.demo && <button className="button secondary" onClick={() => void start(true)} disabled={loading}>Try the Chaos Pack</button>}</div></div>
    </Dialog>}
  </div>;
}

export default function Home() {
  const ready = useSyncExternalStore(noopSubscribe, clientReady, serverReady);
  return ready ? <App/> : <Landing onStart={() => {}} waiting={false} error="" hydrating/>;
}
