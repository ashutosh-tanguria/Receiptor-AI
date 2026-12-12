"use client";

import { ArrowDownToLine, ArrowRight, ArrowUpRight, ChartNoAxesColumn, ChevronRight, FileSearch, FileText, Fingerprint, ReceiptText, Search, Upload } from "lucide-react";
import { useMemo, useRef, useState, type FormEvent } from "react";
import { categories, currencyText, stages, statusLabels, type Inclusion, type Proof, type Row, type Snapshot, type UploadResult } from "./domain";
import { Dialog, Empty, Notice, Spinner, Status } from "./ui";

export function UploadBox({upload, demo, busy}: {upload: (files: File[]) => void; demo: boolean; busy: boolean}) {
  const input = useRef<HTMLInputElement>(null);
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
    <button className="button secondary" disabled={busy} onClick={() => input.current?.click()}>{busy ? "Uploading…" : "Choose files"}</button>
  </div>;
}

export function Inbox({rows, upload, busy, demo, outcomes, open}: {
  rows: Row[]; upload: (files: File[]) => void; busy: boolean; demo: boolean; outcomes: UploadResult[]; open: (id: string) => void;
}) {
  return <div className="stack">
    <UploadBox upload={upload} busy={busy} demo={demo}/>
    {!!outcomes.filter(file => file.error).length && <Notice>
      {outcomes.filter(file => file.error).map((file, index) => <div key={index}><strong>{file.name}</strong> — {file.error}</div>)}
    </Notice>}
    <section className="panel"><div className="panel-head"><div><h2>Incoming documents</h2><p>Processing progress and source review</p></div><span className="counter">{rows.length}</span></div>
      {rows.length ? <div className="table-scroll"><table className="data-table"><thead><tr>
        <th>Document</th><th>Progress</th><th>Status</th><th><span className="visually-hidden">Open</span></th>
      </tr></thead><tbody>{[...rows].reverse().map(row => <tr key={row.id}>
        <td><button className="file-link" onClick={() => open(row.id)}><FileText size={17}/><span>{row.filename}<small>{row.pages} {row.pages === 1 ? "page" : "pages"}</small></span></button></td>
        <td><span className="table-quiet">{row.job.error ? row.job.error.replaceAll("_", " ") : stages[row.job.progress] || row.job.progress}</span></td>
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
      <td className="tabular">{row.date ?? "—"}</td><td className="category">{row.category ?? "—"}</td>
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

function SpendingChart({snapshot, filter}: {snapshot: Snapshot; filter: (category: string) => void}) {
  const [mode, setMode] = useState<"categories" | "dates">("categories");
  const [selected, setSelected] = useState("");
  const data = snapshot.series[mode];
  const max = Math.max(1, ...data.map(item => Math.abs(Number(item.amount))));
  return <section className="panel spending">
    <div className="panel-head"><div><h2>Spending breakdown</h2><p>Verified expenses · {snapshot.currency}</p></div>
      <div className="segment" aria-label="Group verified expenses">{(["categories", "dates"] as const).map(item =>
        <button key={item} aria-pressed={mode === item} onClick={() => { setMode(item); setSelected(""); }}>{item === "categories" ? "Category" : "Date"}</button>)}</div>
    </div>
    {data.length ? <div className="bars">{data.slice(mode === "dates" ? -12 : 0).map(item =>
      <div className="bar-group" key={item.label}>
        <button className="bar-row" aria-expanded={selected === item.label} onClick={() => setSelected(selected === item.label ? "" : item.label)}>
          <span className={mode === "categories" ? "category" : "tabular"}>{item.label}</span>
          <span className="bar-rail"><span className={Number(item.amount) < 0 ? "bar-refund" : ""} style={{width: `${Math.max(2, 100 * Math.abs(Number(item.amount)) / max)}%`}}/></span>
          <strong className="numeric tabular">{currencyText(item.amount, snapshot.currency, false)}</strong>
        </button>
        {selected === item.label && <div className="bar-detail">{currencyText(item.amount, snapshot.currency)} across verified sources
          {mode === "categories" && <button className="text-button" onClick={() => filter(item.label)}>See ledger <ArrowRight size={14}/></button>}
        </div>}
      </div>)}</div> : <Empty title="Spending will appear here" message="The breakdown uses receipts included in verified totals."/>}
  </section>;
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

export function Overview({snapshot, proof, filter, open, goInbox, demo}: {
  snapshot: Snapshot; proof: (id: Inclusion) => void; filter: (category: string) => void; open: (id: string) => void; goInbox: () => void;
  demo: boolean;
}) {
  const active = snapshot.rows.filter(row => row.inclusion !== "verified" && row.inclusion !== "outside_period");
  const calls = snapshot.usage;
  const timedCalls = calls.flatMap(call => call.ms == null ? [] : [call.ms]);
  return <div className="stack">
    <Totals snapshot={snapshot} proof={proof}/>
    {demo && <DemoGuide rows={snapshot.rows} open={open}/>}
    <div className="overview-grid">
      <SpendingChart snapshot={snapshot} filter={filter}/>
      <section className="panel"><div className="panel-head"><div><h2>Review activity</h2><p>Receipts with open items</p></div><FileSearch size={18}/></div>
        {active.length ? <div className="activity-list">{active.slice(-5).reverse().map(row => <button className="activity" key={row.id} onClick={() => open(row.id)}>
          <div><strong>{row.merchant || row.filename}</strong><small>{row.duplicates.length ? row.filename : row.date ?? row.filename}</small></div><Status row={row}/><ChevronRight size={15}/></button>)}</div> :
          <Empty title={snapshot.rows.length ? "Review is up to date" : "No receipts to review"} message={snapshot.rows.length ? "All in-period receipts are verified." : "Upload source documents to see review items."}/>}
        <div className="panel-foot"><button className="text-button" onClick={goInbox}>Open inbox <ArrowRight size={15}/></button></div>
      </section>
    </div>
    <div className="compact-grid"><section className="panel"><div className="panel-head"><div><h2>Held out of spending</h2><p>Source records stay in the ledger</p></div></div>
      <div className="kv"><button onClick={() => proof("excluded")}>Excluded duplicate records <strong>{snapshot.counts.excluded}</strong></button>
        <button onClick={() => proof("possible_duplicate")}>Possible duplicates <strong>{snapshot.counts.possible_duplicate}</strong></button>
        <button onClick={() => proof("payment_held")}>Payment or credit held <strong>{snapshot.counts.payment_held}</strong></button>
        <button onClick={() => proof("processing")}>Processing <strong>{snapshot.counts.processing}</strong></button></div>
    </section>
    <section className="panel"><div className="panel-head"><div><h2>Trust Meter</h2><p>Recorded calls in this workspace</p></div><ChartNoAxesColumn size={18}/></div>
      <div className="kv"><p>Extraction attempts <strong>{calls.filter(call => call.purpose === "extract").length}</strong></p>
        <p>Targeted rereads <strong>{calls.filter(call => call.purpose === "verify").length}</strong></p>
        {!!calls.length && <p>Attempts after fallback or retry <strong>{calls.filter(call => call.fallback_reason).length}</strong></p>}
        {!!timedCalls.length && <p>Mean recorded call time <strong>{Math.round(timedCalls.reduce((sum, ms) => sum + ms, 0) / timedCalls.length).toLocaleString()} ms</strong></p>}
        <p>Source-backed critical fields <strong>{snapshot.evidence_counts.source_backed} / {snapshot.evidence_counts.evaluated}</strong></p>
        <p>Model route <strong>{calls.length ? [...new Set(calls.map(call => call.provider))].join(", ") : "No model calls"}</strong></p></div>
    </section></div>
  </div>;
}

export function Reports({snapshot, proof, exportFile, busy}: {
  snapshot: Snapshot; proof: (id: Inclusion) => void; exportFile: () => void; busy: boolean;
}) {
  return <div className="stack"><Totals snapshot={snapshot} proof={proof}/>
    <section className="panel"><div className="panel-head"><div><h2>Expense ledger CSV</h2><p>One row per receipt, including held and unresolved records</p></div><ArrowDownToLine size={19}/></div>
      <div className="report-content"><p>The report shows original and converted claims, separate verified and provisional contributions, historical FX dates, and inclusion decisions.</p>
        <dl><div><dt>Currency</dt><dd>{snapshot.currency}</dd></div><div><dt>Period</dt><dd>{snapshot.period_start || snapshot.period_end ? `${snapshot.period_start || "Earliest"} – ${snapshot.period_end || "Latest"}` : "All dates"}</dd></div><div><dt>Rows</dt><dd>{snapshot.rows.length}</dd></div></dl>
        <button className="button primary" onClick={exportFile} disabled={busy}><ArrowDownToLine size={16}/>{busy ? "Preparing CSV…" : "Download CSV"}</button>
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
