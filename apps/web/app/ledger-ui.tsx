"use client";

import { ArrowDownToLine, Camera, ArrowRight, ArrowUpRight, ChartNoAxesColumn, ChevronRight, FileSearch, FileText, Fingerprint, ReceiptText, Search, Share2, Upload } from "lucide-react";
import { useMemo, useRef, useState, type FormEvent } from "react";
import { categories, currencies, currencyText, needsReview, processingMessage, stages, statusLabels, type Inclusion, type Point, type Proof, type Row, type Snapshot, type UploadResult } from "./domain";
import { Dialog, Empty, Notice, Spinner, Status } from "./ui";
import { CategoryChart, DashboardMetrics, TrendChart } from "./analytics";

export function UploadBox({upload, demo, busy}: {upload: (files: File[]) => void; demo: boolean; busy: boolean}) {
  const input = useRef<HTMLInputElement>(null);
  const camera = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  if (demo) return <Notice tone="note">This workspace runs the supplied synthetic receipts through local OCR. Start a standard workspace to upload your own samples.</Notice>;
  return <div className={`dropzone ${over ? "drop-active" : ""}`}
    onDragOver={event => { event.preventDefault(); if (!busy) setOver(true); }}
    onDragLeave={() => setOver(false)}
    onDrop={event => { event.preventDefault(); setOver(false); if (!busy) upload(Array.from(event.dataTransfer.files)); }}>
    <div className="upload-icon"><Upload size={21} strokeWidth={1.7}/></div>
    <div><h3>Drop receipts here</h3><p>JPG, PNG and PDF · Up to 10 files, 10 MB each</p></div>
    <input id="receipt-input" ref={input} type="file" multiple accept=".jpg,.jpeg,.png,.pdf,image/jpeg,image/png,application/pdf"
      className="visually-hidden" onChange={event => { upload(Array.from(event.target.files ?? [])); event.target.value = ""; }}/>
    <input ref={camera} type="file" accept="image/*" capture="environment" className="visually-hidden"
      tabIndex={-1} aria-label="Capture a receipt photo" onChange={event => { upload(Array.from(event.target.files ?? [])); event.target.value = ""; }}/>
    <div className="inline-actions"><button className="button secondary" disabled={busy} onClick={() => input.current?.click()}>{busy ? "Uploading…" : "Choose files"}</button>
      <button className="button secondary capture-action" disabled={busy} onClick={() => camera.current?.click()}><Camera size={16}/> Take photo</button></div>
  </div>;
}

type ManualEntry = {request_key: string; merchant: string; date: string; currency: string; total: string; tax: string | null; category: string};

function ManualForm({currency, busy, save}: {currency: string; busy: boolean; save:(entry:ManualEntry) => Promise<boolean>}) {
  const [merchant, setMerchant] = useState("");
  const [date, setDate] = useState(() => new Date().toLocaleDateString("sv-SE"));
  const [code, setCode] = useState(currency);
  const [total, setTotal] = useState("");
  const [tax, setTax] = useState("");
  const [category, setCategory] = useState("other");
  const [key, setKey] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    const request_key = key || crypto.randomUUID();
    setKey(request_key);
    if (await save({request_key,merchant,date,currency:code,total,tax:tax || null,category})) {
      setMerchant("");setTotal("");setTax("");setKey("");
    }
  }

  return <details className="panel import-panel"><summary><ReceiptText size={19}/> Add a manual expense</summary>
    <form className="extension-body stack" onSubmit={event => void submit(event)} onChange={() => setKey("")}>
      <p>Enter an expense you can confirm. Leave tax blank if the amount is unknown.</p>
      <div className="extension-fields">
        <label>Merchant<input required maxLength={120} value={merchant} onChange={event => setMerchant(event.target.value)}/></label>
        <label>Expense date<input required type="date" value={date} onChange={event => setDate(event.target.value)}/></label>
        <label>Currency<select value={code} onChange={event => setCode(event.target.value)}>{currencies.map(value => <option key={value}>{value}</option>)}</select></label>
        <label>Total<input required inputMode="decimal" value={total} onChange={event => setTotal(event.target.value)}/></label>
        <label>Tax<input inputMode="decimal" value={tax} onChange={event => setTax(event.target.value)}/></label>
        <label>Category<select value={category} onChange={event => setCategory(event.target.value)}>{categories.map(value => <option key={value}>{value}</option>)}</select></label>
      </div><div><button className="button primary" disabled={busy}>Record expense</button></div>
    </form>
  </details>;
}

export function Inbox({rows, upload, busy, demo, outcomes, open, currency, manual}: {
  rows: Row[]; upload: (files: File[]) => void; busy: boolean; demo: boolean; outcomes: UploadResult[]; open: (id: string) => void; currency: string; manual: (entry: ManualEntry) => Promise<boolean>;
}) {
  return <div className="stack">
    <UploadBox upload={upload} busy={busy} demo={demo}/>
    {!demo && <ManualForm currency={currency} busy={busy} save={manual}/>}
    {!!outcomes.filter(file => file.error).length && <Notice>
      {outcomes.filter(file => file.error).map((file, index) => <div key={index}><strong>{file.name}</strong> — {file.error}</div>)}
    </Notice>}
    <section className="panel"><div className="panel-head"><div><h2>Incoming documents</h2><p>Processing progress and source review</p></div><span className="counter">{rows.length}</span></div>
      {rows.length ? <div className="table-scroll"><table className="data-table"><thead><tr>
        <th>Document</th><th>Progress</th><th>Status</th><th><span className="visually-hidden">Open</span></th>
      </tr></thead><tbody>{[...rows].reverse().map(row => <tr key={row.id}>
        <td><button className="file-link" onClick={() => open(row.id)}><FileText size={17}/><span>{row.filename}<small>{row.source_type === "manual" ? "User entry" : `${row.pages} ${row.pages === 1 ? "page" : "pages"}`}</small></span></button></td>
        <td><span className="table-quiet">{row.job.error ? processingMessage(row.job.error) : stages[row.job.progress] || row.job.progress}</span></td>
        <td><Status row={row}/></td><td><button className="icon-button" onClick={() => open(row.id)} aria-label={`Open ${row.filename}`}><ChevronRight size={17}/></button></td>
      </tr>)}</tbody></table></div> : <Empty title="Your inbox is empty" message="Once you upload documents, you can track each file here."/>}
    </section>
  </div>;
}

export function Ledger({snapshot, open, category, setCategory, goUpload}: {
  snapshot: Snapshot; open: (id: string) => void; category: string; setCategory: (value: string) => void; goUpload: () => void;
}) {
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [sort, setSort] = useState<"newest" | "oldest" | "merchant">("newest");
  const rows = useMemo(() => snapshot.rows.filter(row => (!category || row.category === category) &&
    (!status || row.inclusion === status) && (!search || `${row.merchant ?? ""} ${row.filename}`.toLowerCase().includes(search.toLowerCase())))
    .sort((a, b) => sort === "merchant" ? (a.merchant ?? a.filename).localeCompare(b.merchant ?? b.filename) :
      sort === "newest" ? (b.date ?? "").localeCompare(a.date ?? "") : (a.date ?? "9999").localeCompare(b.date ?? "9999")),
  [snapshot.rows, category, search, status, sort]);
  return <section className="panel"><div className="panel-head"><div><h2>Expense entries</h2><p>Original claims and reporting values</p></div><span className="counter">{rows.length}</span></div>
    <div className="table-tools">
      <label className="search"><Search size={16}/><input aria-label="Search receipts" placeholder="Search merchant or file" value={search} onChange={e => setSearch(e.target.value)}/></label>
      <select aria-label="Filter category" value={category} onChange={e => setCategory(e.target.value)}><option value="">All categories</option>{categories.map(c => <option key={c} value={c}>{c}</option>)}</select>
      <select aria-label="Filter status" value={status} onChange={e => setStatus(e.target.value)}><option value="">All statuses</option>{Object.entries(statusLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select>
      <select aria-label="Sort receipts" value={sort} onChange={e => setSort(e.target.value as typeof sort)}><option value="newest">Newest first</option><option value="oldest">Oldest first</option><option value="merchant">Merchant</option></select>
    </div>
    {rows.length ? <div className="table-scroll"><table className="data-table"><thead><tr>
      <th>Merchant</th><th>Date</th><th>Category</th><th className="numeric">Original amount</th><th className="numeric">{snapshot.currency} amount</th><th>Status</th>
    </tr></thead><tbody>{rows.map(row => <tr key={row.id}>
      <td><button className="file-link" onClick={() => open(row.id)}><ReceiptText size={16}/><span>{row.merchant || row.filename}<small>{row.merchant ? row.filename : "Merchant unresolved"}</small></span></button></td>
      <td className="tabular">{row.date ?? "—"}</td><td className="category">{row.category ?? "Uncategorized"}</td>
      <td className="numeric tabular">{currencyText(row.total, row.currency)}</td>
      <td className="numeric tabular">{currencyText(row.converted, snapshot.currency, false)}</td><td><Status row={row}/></td>
    </tr>)}</tbody></table></div> : <Empty title={snapshot.rows.length ? "No matching receipts" : "Your ledger is empty"}
      message={snapshot.rows.length ? "Change the search or filters to see more receipts." : "Upload a batch of receipts to begin tracking spending."}
      action={!snapshot.rows.length ? <button className="button secondary" onClick={goUpload}>Upload receipts <ArrowRight size={15}/></button> : undefined}/>}
  </section>;
}

const kpis: {kind: Inclusion; name: string; hint: string}[] = [
  {kind: "verified", name: "Verified spending", hint: "Included in final total"},
  {kind: "provisional", name: "Provisional", hint: "Converted, awaiting review"},
  {kind: "unknown", name: "Unknown inputs", hint: "Amounts, dates or currency missing"},
  {kind: "fx_pending", name: "FX pending", hint: "Waiting on historical rates"},
];

export function Totals({snapshot, proof}: {snapshot: Snapshot; proof: (id: Inclusion) => void}) {
  return <section className="totals" aria-label="Canonical totals">{kpis.map(({kind, name, hint}) => {
    const amount = kind === "verified" || kind === "provisional";
    return <button key={kind} className={`metric metric-${kind}`} onClick={() => proof(kind)} aria-label={`View ${name.toLowerCase()} proof`}>
      <span className="metric-label">{name}<ArrowUpRight size={15}/></span>
      <strong>{amount && <small>{snapshot.currency}</small>}{amount ? currencyText(snapshot.totals[kind], snapshot.currency, false) : snapshot.counts[kind]}</strong>
      <span className="metric-note">{hint}</span>
    </button>;
  })}</section>;
}

const demoCases = [
  {file: "cropped_total.png", title: "A total missing from the crop", detail: "See which fields are readable when the total is missing."},
  {file: "hotel_fr.pdf", title: "A hotel invoice in euros", detail: "Follow the printed total to its historical exchange rate."},
  {file: "duplicate_exact.png", title: "An exact repeat", detail: "See the copy and the original behind the exclusion."},
];

function DemoGuide({rows, open}: {rows: Row[]; open: (id: string) => void}) {
  return <section className="panel demo-guide" aria-label="Explore the Chaos Pack">
    <div className="panel-head"><div><h2>Explore the Chaos Pack</h2><p>Receiptor processes these synthetic documents using OCR and rules. Historical FX uses live reference rates.</p></div></div>
    <div className="demo-cases">{demoCases.map(({file, title, detail}) => {
      const row = rows.find(item => item.filename === file);
      return row && <button key={file} className="demo-case" onClick={() => open(row.id)}>
        <div><strong>{title}</strong><small>{detail}</small></div><ArrowUpRight size={16} aria-hidden="true"/>
      </button>;
    })}</div>
  </section>;
}

export function Overview({snapshot, proof, drill, open, goInbox, goInsights, goReconcile, demo}: {
  snapshot: Snapshot; proof: (id: Inclusion) => void; drill: (point: Point, context: string) => void; open: (id: string) => void; goInbox: () => void; goInsights: () => void; goReconcile: () => void;
  demo: boolean;
}) {
  const active = snapshot.rows.filter(needsReview);
  const recent = [...snapshot.rows].filter(row => row.inclusion === "verified").sort((a, b) => (b.date ?? "").localeCompare(a.date ?? "")).slice(0, 5);
  const calls = snapshot.usage;
  const timedCalls = calls.flatMap(call => call.ms == null ? [] : [call.ms]);
  return <div className="stack">
    <div className="overview-top">
      <DashboardMetrics snapshot={snapshot} proof={proof} drill={drill} goInbox={goInbox}/>
      <section className="panel"><div className="panel-head"><div><h2>Action centre</h2><p>{active.length ? `${active.length} open review items` : "Receipt review"}</p></div><FileSearch size={18}/></div>
        {active.length ? <div className="activity-list">{active.slice(-3).reverse().map(row => <button className="activity" key={row.id} onClick={() => open(row.id)}>
          <div><strong>{row.merchant || row.filename}</strong><small>{row.duplicates.length ? row.filename : row.date ?? row.filename}</small></div>{row.inclusion === "verified" ? <span className="status status-warn">Tax review</span> : <Status row={row}/>}<ChevronRight size={15}/></button>)}</div> :
          <Empty title={snapshot.rows.length ? "Review is up to date" : "No receipts to review"} message={snapshot.rows.length ? "No in-period receipts are waiting for review." : "Upload source documents to see review items."}/>}
        <div className="panel-foot"><button className="text-button" onClick={goInbox}>Open inbox <ArrowRight size={15}/></button></div>
      </section>
    </div>
    {demo && <DemoGuide rows={snapshot.rows} open={open}/>}
    <div className="analytics-overview"><TrendChart snapshot={snapshot} drill={drill}/><CategoryChart snapshot={snapshot} drill={drill}/></div>
    <div className="compact-grid">
      <section className="panel"><div className="panel-head"><div><h2>Recent transactions</h2><p>Latest verified source dates</p></div><ReceiptText size={18}/></div>
        {recent.length ? <div className="activity-list">{recent.map(row => <button key={row.id} className="activity" onClick={() => open(row.id)}>
          <div><strong>{row.merchant || row.filename}</strong><small>{row.date}</small></div><strong className="tabular">{currencyText(row.converted, snapshot.currency)}</strong><ChevronRight size={15}/>
        </button>)}</div> : <Empty title="No verified transactions yet" message="Review a source document to see it here."/>}
        <div className="panel-foot"><button className="text-button" onClick={() => proof("verified")}>View spending proof <ArrowRight size={15}/></button></div>
      </section>
      <section className="panel"><div className="panel-head"><div><h2>At a glance</h2><p>Processing and purchase metrics</p></div></div>
        <DashboardMetrics snapshot={snapshot} proof={proof} drill={drill} goInbox={goInbox} more/>
      </section>
    </div>
    <div className="dashboard-links"><button className="text-button" onClick={goReconcile}>Payments · {snapshot.reconciliation_summary?.reconciled ?? 0} reconciled · {snapshot.reconciliation_summary?.unmatched ?? 0} unmatched <ArrowRight size={14}/></button><span>Verified refunds <strong>{currencyText(snapshot.totals.refunds, snapshot.currency)}</strong></span>
      <button className="text-button" onClick={goInsights}>Explore insights <ArrowRight size={15}/></button></div>
    <section className="panel"><div className="panel-head"><div><h2>Trust Meter</h2><p>Recorded calls in this workspace</p></div><ChartNoAxesColumn size={18}/></div>
      <div className="kv">{snapshot.call_budget?.enabled && <>
        <p>Daily workspace AI calls <strong>{snapshot.call_budget.used} / {snapshot.call_budget.cap}</strong></p>
        <p>Budget status <strong>{snapshot.call_budget.service_limit_reached ? "Service cap reached" :
          snapshot.call_budget.used >= snapshot.call_budget.cap ? "Workspace cap reached" : "Calls available"}</strong></p>
        {snapshot.call_budget.reset_at && <p>Daily quota resets <strong>{new Date(snapshot.call_budget.reset_at).toLocaleString(undefined, {timeZoneName: "short"})}</strong></p>}
      </>}<p>Extraction attempts <strong>{calls.filter(call => call.purpose === "extract").length}</strong></p>
        <p>Targeted rereads <strong>{calls.filter(call => call.purpose === "verify").length}</strong></p>
        {!!calls.length && <p>Attempts after fallback or retry <strong>{calls.filter(call => call.fallback_reason).length}</strong></p>}
        {!!timedCalls.length && <p>Mean recorded call time <strong>{Math.round(timedCalls.reduce((sum, ms) => sum + ms, 0) / timedCalls.length).toLocaleString()} ms</strong></p>}
        <p>Source-backed critical fields <strong>{snapshot.evidence_counts.source_backed} / {snapshot.evidence_counts.evaluated}</strong></p>
        <p>Successful extraction providers <strong>{[...new Set(calls.filter(call => call.purpose === "extract" && call.status === "ok").map(call => call.provider))].join(", ") || "None recorded"}</strong></p>
        <p>OCR-only documents <strong>{snapshot.rows.filter(row => row.extraction_source === "ocr").length}</strong></p>
        <p>Unsuccessful AI attempts <strong>{calls.filter(call => !["ok", "reserved"].includes(call.status)).length}</strong></p></div>
    </section>
  </div>;
}

export function Reports({snapshot, proof, exportFile, loadShare, busy}: {
  snapshot: Snapshot; proof: (id: Inclusion) => void; exportFile: (format: "csv" | "pdf") => void; loadShare: () => Promise<Blob>; busy: boolean;
}) {
  const [prepared, setPrepared] = useState<{file: File; fingerprint: string}>();
  const [sharing, setSharing] = useState(false);
  const [shareError, setShareError] = useState("");
  const shareable = typeof navigator !== "undefined" && typeof navigator.share === "function" &&
    typeof navigator.canShare === "function" && navigator.canShare({files: [new File([""], "receiptor-ledger.pdf", {type:"application/pdf"})]});

  async function share() {
    setSharing(true); setShareError("");
    try {
      if (prepared?.fingerprint === snapshot.fingerprint) {
        await navigator.share({files:[prepared.file], title:"Receiptor expense report"});
        setPrepared(undefined);
      } else {
        const file = new File([await loadShare()], "receiptor-ledger.pdf", {type:"application/pdf"});
        if (!navigator.canShare({files:[file]})) throw new Error("This browser cannot share the PDF. Download the report instead.");
        setPrepared({file,fingerprint:snapshot.fingerprint});
      }
    } catch (err) {
      if (!(err instanceof DOMException && err.name === "AbortError")) setShareError(err instanceof Error ? err.message : "The PDF could not be shared.");
    } finally {setSharing(false);}
  }

  return <div className="stack"><Totals snapshot={snapshot} proof={proof}/>
    <section className="panel"><div className="panel-head"><div><h2>Expense reports</h2><p>Verified activity, FX observations and held records</p></div><ArrowDownToLine size={19}/></div>
      <div className="report-content"><p>The report shows original and converted claims, separate verified and provisional contributions, historical FX dates, tax contributions by type, and inclusion decisions.</p>
        <dl><div><dt>Currency</dt><dd>{snapshot.currency}</dd></div><div><dt>Period</dt><dd>{snapshot.period_start || snapshot.period_end ? `${snapshot.period_start || "Earliest"} – ${snapshot.period_end || "Latest"}` : "All dates"}</dd></div><div><dt>Rows</dt><dd>{snapshot.rows.length}</dd></div></dl>
        <div className="inline-actions">
          <button className="button primary" onClick={() => exportFile("pdf")} disabled={busy}><ArrowDownToLine size={16}/> Download PDF</button>
          <button className="button secondary" onClick={() => exportFile("csv")} disabled={busy}><ArrowDownToLine size={16}/> Download CSV</button>
          {shareable && <button className="button secondary" onClick={() => void share()} disabled={busy || sharing}><Share2 size={16}/>
            {prepared?.fingerprint === snapshot.fingerprint ? "Open share menu" : "Prepare PDF to share"}</button>}
        </div>
        {shareError && <Notice>{shareError}</Notice>}
      </div>
    </section><section className="panel fingerprint"><Fingerprint size={20}/><div><h2>Snapshot fingerprint</h2><code>{snapshot.fingerprint}</code><p>Compare this identifier across the ledger, proofs, assistant, and export to see whether they used the same data.</p></div></section>
  </div>;
}

export function ProofDrawer({data, kind, error, close, open, fingerprint, refresh}: {
  data: Proof | null; kind: Inclusion; error: string; close: () => void; open: (id: string) => void;
  fingerprint?: string; refresh: () => void;
}) {
  const isAmount = kind === "verified" || kind === "provisional";
  return <Dialog title={kpis.find(kpi => kpi.kind === kind)?.name || statusLabels[kind]} onClose={close} wide>
    {error ? <Notice>{error}</Notice> : !data ? <Spinner label="Loading financial proof…"/> : <div className="stack">
      {fingerprint && data.fingerprint !== fingerprint ? <Notice tone="note">
        The ledger has changed. <button className="text-button" onClick={refresh}>Refresh proof</button>
      </Notice> : data.stale && <Notice tone="note">The ledger changed while this proof was opening. Showing the latest snapshot.</Notice>}
      <div className="proof-hero"><strong>{isAmount ? currencyText(data.totals[kind], data.currency) : data.counts[kind]}</strong>
        <p>{isAmount ? data.method : "Receipts with this inclusion status in the selected period."}</p></div>
      <h3>{isAmount ? "Contributing receipts" : "Source receipts"}</h3>
      {data.included.length ? <ul className="proof-rows">{data.included.map(row => <li key={row.id}>
        <button className="text-button" onClick={() => open(row.id)}>{row.merchant || row.filename} <ArrowUpRight size={14}/></button>
        <strong className="tabular">{currencyText(row.converted, data.currency)}</strong>
        <small>{row.fx ? `${currencyText(row.total, row.currency)} × ${row.fx.rate} · ${row.fx.source} · Requested ${row.fx.requested_date} · Observed ${row.fx.observed_date}` : row.filename}</small>
      </li>)}</ul> : <p className="muted">No receipts in this group.</p>}
      {!!data.other.length && <details><summary>Other receipts ({data.other.length})</summary><ul className="proof-rows">{data.other.map(row =>
        <li key={row.id}><button className="text-button" onClick={() => open(row.id)}>{row.merchant || row.filename}</button><Status row={row}/></li>)}</ul></details>}
      <div className="subtle-block"><strong>Snapshot fingerprint</strong><code>{data.fingerprint}</code></div>
    </div>}
  </Dialog>;
}

export function QueryForm({send, busy}: {send: (question: string) => void; busy: boolean}) {
  const [text, setText] = useState("");
  function submit(e: FormEvent) {
    e.preventDefault();
    if (text.trim().length >= 3) { send(text.trim()); setText(""); }
  }
  return <form className="query-form" onSubmit={submit}>
    <input aria-label="Spending question" placeholder="Ask a question about your expenses" value={text} onChange={e => setText(e.target.value)} maxLength={400} required/>
    <button className="button primary" disabled={busy || text.trim().length < 3}>{busy ? "Checking…" : "Ask"} <ArrowRight size={15}/></button>
  </form>;
}
