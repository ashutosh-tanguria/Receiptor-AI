"use client";

import { ArrowDownToLine, ArrowLeftRight, ArrowUpRight, ChevronLeft, ChevronRight, FileScan, FileText, LocateFixed, RotateCcw, ZoomIn, ZoomOut } from "lucide-react";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import { api, categories, currencyText, download, fieldLabels, formatFlag, stages, type Field, type Receipt, type Row } from "./domain";
import { Empty, Notice, Spinner, Status } from "./ui";

type Props = {
  receipt: Receipt | null; rows: Row[]; loading: boolean; error: string; token: string;
  open: (id: string) => void; save: (receipt: Receipt, changes: Record<string,string|null>, confirmations: string[]) => Promise<boolean>;
  retry: (id: string) => void; retryFx: (id: string) => void; decide: (receipt: Receipt, candidate: string, action: string) => void; busy: boolean;
};
const primaryFields = ["merchant", "date", "total", "currency", "tax", "category"];

function DocumentPane({receipt, token, selected, page, setPage}: {
  receipt: Receipt; token: string; selected: string; page: number; setPage: (page: number) => void;
}) {
  const [source, setSource] = useState<{ url: string; key: string; width: number; height: number } | null>(null);
  const [failed, setFailed] = useState("");
  const [zoom, setZoom] = useState(1);
  const [downloading, setDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState("");
  async function getOriginal() {
    setDownloading(true); setDownloadError("");
    try { await download(`/api/receipts/${receipt.id}/original`, token, receipt.filename); }
    catch (error) { setDownloadError(error instanceof Error ? error.message : "The original could not be downloaded."); }
    finally { setDownloading(false); }
  }
  const key = `${receipt.id}:${receipt.revision}:${page}`;
  useEffect(() => {
    const controller = new AbortController();
    let url: string | null = null;
    api(`/api/receipts/${receipt.id}/preview/${page}`, token, {signal: controller.signal})
      .then(res => res.blob())
      .then(blob => {
        if (controller.signal.aborted) return;
        url = URL.createObjectURL(blob);
        setSource({url, key, width: 0, height: 0});
      })
      .catch(() => { if (!controller.signal.aborted) setFailed(key); });
    return () => { controller.abort(); if (url) URL.revokeObjectURL(url); };
  }, [key, receipt.id, page, token]);
  const field = receipt.fields[selected];
  const hit = receipt.evidence.find(item => item.id === field?.evidence_ref && item.page === page);
  const shown = source?.key === key ? source : null;
  const dimension = shown?.width && shown?.height ? [shown.width, shown.height] : null;
  const box = hit?.box;
  return <section id="receipt-original" className="panel original">
    <div className="panel-head"><div className="file-heading"><FileScan size={19}/><div><h2>Original source</h2><p>{receipt.filename}</p></div></div>
      <button className="icon-button" aria-label="Download original" title="Download original" onClick={() => void getOriginal()} disabled={downloading}>
        <ArrowDownToLine size={17}/></button>
    </div>
    {downloadError && <Notice>{downloadError}</Notice>}
    <div className="preview-tools">
      <div><button className="icon-button" aria-label="Previous page" disabled={page <= 1} onClick={() => setPage(page - 1)}><ChevronLeft size={16}/></button>
        <span>Page {page} of {receipt.pages}</span><button className="icon-button" aria-label="Next page" disabled={page >= receipt.pages} onClick={() => setPage(page + 1)}><ChevronRight size={16}/></button></div>
      <div><button className="icon-button" aria-label="Zoom out" disabled={zoom <= 1} onClick={() => setZoom(zoom - .25)}><ZoomOut size={17}/></button>
        <span>{Math.round(zoom * 100)}%</span><button className="icon-button" aria-label="Zoom in" disabled={zoom >= 2.5} onClick={() => setZoom(zoom + .25)}><ZoomIn size={17}/></button></div>
    </div>
    <div className="preview-stage">
      {shown ? <div className="preview-paper" style={{width: `${zoom * 100}%`}}>
        {/* The authenticated blob URL exists only in this browser tab. */}
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={shown.url} alt={`Page ${page} of ${receipt.filename}`} onLoad={event => {
          const {naturalWidth, naturalHeight} = event.currentTarget;
          setSource(current => current?.key === key ? {...current, width: naturalWidth, height: naturalHeight} : current);
        }}/>
        {box && dimension && <span className="source-box" aria-label="Matched OCR region"
          style={{left:`${box[0] / dimension[0] * 100}%`,top:`${box[1] / dimension[1] * 100}%`,
            width:`${box[2] / dimension[0] * 100}%`,height:`${box[3] / dimension[1] * 100}%`}}/>}
      </div> : failed === key ? <Empty title="Preview unavailable" message="The original can be reviewed when page rendering succeeds."/> :
        <Spinner label="Rendering document…"/>}
    </div>
    <div className="preview-caption">{hit ? <><LocateFixed size={15}/>{hit.kind === "ocr" ? "OCR match" : "PDF text match"} · Page {page}<q>{hit.text}</q></> :
      <><LocateFixed size={15}/> Select a field’s evidence to locate it in the source.</>}</div>
  </section>;
}

function FieldRow({name, field, draft, checked, selected, onEdit, onConfirm, onEvidence}: {
  name: string; field?: Field; draft?: string; checked: boolean; selected: boolean;
  onEdit: (value: string) => void; onConfirm: (checked: boolean) => void; onEvidence: () => void;
}) {
  const id = `field-${name}`;
  const val = draft ?? field?.value ?? "";
  return <div className={`field-row field-${name} ${selected ? "field-selected" : ""}`}>
    <div className="field-top"><label htmlFor={id}>{fieldLabels[name] || name}</label>
      <span className={`confidence confidence-${field?.confidence || "unknown"}`}>{field?.status === "confirmed" ? "User confirmed" :
        field?.status === "inferred" ? "Inferred" : field?.status === "supported" ? "High confidence" :
        field?.confidence === "medium" ? "Medium confidence" : field?.confidence === "low" ? "Low confidence" : "Unknown"}</span>
    </div>
    <div className="field-input">
      {name === "category" ?
        <select id={id} value={val} onChange={e => onEdit(e.target.value)}><option value="">Unknown</option>{categories.map(choice => <option key={choice}>{choice}</option>)}</select> :
        <input id={id} value={val} onChange={e => onEdit(e.target.value)} maxLength={name === "currency" ? 3 : 180}
          placeholder={name === "date" ? "YYYY-MM-DD" : name === "currency" ? "ISO code" : "Unknown"}
          inputMode={["total", "tax", "subtotal", "discount", "tip", "service_charge", "shipping", "rounding"].includes(name) ? "decimal" : "text"}/>}
      {field?.evidence_ref && <button type="button" className="icon-button evidence-button" aria-label={`Show ${fieldLabels[name]} evidence`}
        aria-pressed={selected} onClick={onEvidence}><LocateFixed size={17}/></button>}
    </div>
    {field && <div className="field-meta">
      <span>{field.reasons[0] ?? ""}</span>
      {val && draft === undefined && field.status !== "confirmed" && <label className="check-label"><input type="checkbox" checked={checked}
        onChange={e => onConfirm(e.target.checked)}/> Confirm</label>}
    </div>}
    {!!field?.alternatives.length && <p className="field-alt">Other readings: {field.alternatives.join(", ")}</p>}
  </div>;
}

function FieldsPane({receipt, save, busy, choose, selected}: {
  receipt: Receipt; save: Props["save"]; busy: boolean; choose: (value: string) => void; selected: string;
}) {
  const [changes, setChanges] = useState<Record<string, string>>({});
  const [confirm, setConfirm] = useState<Record<string, boolean>>({});
  const checked = Object.keys(confirm).filter(key => confirm[key] && !(key in changes));
  const submitted = Object.keys(changes).filter(key => changes[key] !== (receipt.fields[key]?.value ?? ""));
  const pending = submitted.length + checked.length;
  async function submit(event: FormEvent) {
    event.preventDefault();
    const patch = Object.fromEntries(submitted.map(name => [name, changes[name].trim() || null]));
    if (pending && await save(receipt, patch, checked)) { setChanges({}); setConfirm({}); }
  }
  function row(name: string) { return <FieldRow key={name} name={name} field={receipt.fields[name]} draft={changes[name]}
    checked={confirm[name] || false} selected={selected === name}
    onEdit={value => setChanges(current => ({...current, [name]: value}))}
    onConfirm={value => setConfirm(current => ({...current, [name]: value}))} onEvidence={() => choose(name)}/>; }
  return <section className="panel fields">
    <div className="panel-head"><div><h2>Extracted fields</h2><p>Review values and record any corrections</p></div><span className="counter">v{receipt.revision}</span></div>
    <form onSubmit={submit}>
      <div className="field-grid">{primaryFields.map(row)}</div>
      <details className="extra-fields"><summary>Invoice and breakdown fields</summary>
        <div className="field-grid">{Object.keys(fieldLabels).filter(name => !primaryFields.includes(name)).map(row)}</div>
      </details>
      <div className="panel-foot edit-foot"><p>{pending ? `${pending} unsaved ${pending === 1 ? "change" : "changes"}` : "Edits are recorded in the receipt history."}</p>
        <button className="button primary" disabled={!pending || busy || receipt.job.state === "processing" || receipt.job.state === "queued"}>
          {busy ? "Saving…" : "Save changes"}</button></div>
    </form>
  </section>;
}

export function Studio({receipt, rows, loading, error, token, open, save, retry, retryFx, decide, busy}: Props) {
  const [selection, setSelection] = useState<{id:string; field:string; page:number} | null>(null);
  const defaultPage = receipt?.fields.total?.evidence_ref ? receipt.fields.total.page ?? 1 : 1;
  const page = selection?.id === receipt?.id ? selection?.page ?? defaultPage : defaultPage;
  const initial = receipt?.fields.total?.evidence_ref ? "total" : "";
  const selected = selection?.id === receipt?.id ? selection?.field ?? initial : initial;
  const activeRows = useMemo(() => [...rows].reverse(), [rows]);
  function choose(field: string) {
    if (!receipt) return;
    setSelection({id: receipt.id, field, page: receipt.fields[field]?.page ?? page});
    if (window.matchMedia("(max-width: 640px)").matches) {
      document.getElementById("receipt-original")?.scrollIntoView({block:"start"});
    }
  }
  return <div className="stack">
    {activeRows.length ? <div className="studio-select">
      <label htmlFor="select-receipt"><FileText size={17}/> Document</label>
      <select id="select-receipt" value={receipt?.id ?? ""} onChange={e => open(e.target.value)}>
        <option value="" disabled>Select a receipt</option>{activeRows.map(row => <option value={row.id} key={row.id}>{row.filename}</option>)}
      </select>
      {receipt && <Status row={receipt}/>}
    </div> : <Empty title="No receipts to verify" message="Upload a receipt in the inbox to review its fields and original source."/>}
    {error && <Notice>{error}</Notice>}
    {loading && !receipt && <Spinner label="Loading receipt…"/>}
    {receipt && <>
      {!!receipt.flags.length && <Notice tone="note"><strong>Needs review</strong><div className="flag-list">
        {receipt.flags.map(flag => <span key={flag}>{formatFlag(flag)}</span>)}</div></Notice>}
      {receipt.job.error && receipt.inclusion !== "excluded" && <Notice tone="note">
        <div className="inline-actions"><span>{receipt.job.error.replaceAll("_", " ")} · {stages[receipt.job.progress] || receipt.job.progress}</span>
          {receipt.job.state === "retryable" && <button className="button secondary small" disabled={busy} onClick={() => retry(receipt.id)}><RotateCcw size={14}/> Retry receipt</button>}</div>
      </Notice>}
      <div className="studio-grid">
        <DocumentPane key={receipt.id} receipt={receipt} token={token} selected={selected} page={page}
          setPage={newPage => setSelection({id: receipt.id, field: selected, page: newPage})}/>
        <FieldsPane key={`${receipt.id}:${receipt.revision}`} receipt={receipt} save={save} busy={busy} choose={choose} selected={selected}/>
      </div>
      <div className="compact-grid">
        <section className="panel"><div className="panel-head"><div><h2>Validation</h2><p>Printed total and breakdown</p></div></div>
          <div className="kv"><p>Arithmetic check <strong className="category">{receipt.result.arithmetic ?? "Unavailable"}</strong></p>
            <p>Calculated from breakdown <strong>{currencyText(receipt.result.expected ?? null, receipt.currency)}</strong></p>
            <p>Tax treatment <strong className="category">{receipt.result.metadata?.tax_inclusion ?? "Unknown"}</strong></p>
            <p>Extraction path <strong>{receipt.result.source === "ocr" ? "OCR · local rules" : receipt.result.source === "model" ? "AI + source checks" : "Processing"}</strong></p></div>
        </section>
        <section className="panel"><div className="panel-head"><div><h2>Historical FX</h2><p>Reference rate for reporting</p></div><ArrowLeftRight size={17}/></div>
          {receipt.fx ? <><div className="kv"><p>Original amount <strong>{currencyText(receipt.total, receipt.currency)}</strong></p>
            <p>Reference rate <strong className="tabular">{receipt.fx.rate}</strong></p><p>Observed <strong>{receipt.fx.observed_date}</strong></p>
            <p>Source <strong>{receipt.fx.source}</strong></p></div>
            {!!receipt.fx.providers.length && <details className="extra-fields"><summary>{receipt.fx.providers.length} contributing providers</summary>
              <ul className="provider-list">{receipt.fx.providers.map((provider, index) => <li key={index}>{provider.key} · {provider.date} · {provider.rate}</li>)}</ul></details>}</> :
            <div className="report-content"><p>Conversion requires an original amount, currency, source date, and a valid historical rate.</p>
              {receipt.inclusion === "fx_pending" && <button className="button secondary small" disabled={busy} onClick={() => retryFx(receipt.id)}><RotateCcw size={14}/> Retry FX</button>}</div>}
        </section>
      </div>
      {!!receipt.duplicates.length && <section className="panel"><div className="panel-head"><div><h2>Duplicate review</h2><p>Resolve matching records to control how they enter the total.</p></div></div>
        <div className="duplicates">{receipt.duplicates.map(candidate => <div key={candidate.receipt_id}>
          <button className="text-button" onClick={() => open(candidate.receipt_id)}>{candidate.filename} <ArrowUpRight size={14}/></button>
          <p>{candidate.reason === "exact" ? "Identical source file" : candidate.reason === "invoice" ? "Matching merchant and invoice reference" : "Similar merchant, date, currency and amount"}
            {candidate.decision ? ` · ${candidate.decision.replaceAll("_", " ")}` : ""}</p>
          <div className="inline-actions"><button className="button secondary small" disabled={busy} onClick={() => decide(receipt, candidate.receipt_id, "confirm")}>Exclude this copy</button>
            {candidate.reason !== "exact" && <button className="button secondary small" disabled={busy} onClick={() => decide(receipt, candidate.receipt_id, "keep_both")}>Keep both</button>}
            {candidate.decision && <button className="text-button" disabled={busy} onClick={() => decide(receipt, candidate.receipt_id, "restore")}>Undo decision</button>}</div>
        </div>)}</div>
      </section>}
      {!!receipt.audit.length && <section className="panel"><div className="panel-head"><div><h2>Receipt history</h2></div></div>
        <div className="kv">{receipt.audit.map((event, index) => <p key={index}><span className="category">{event.kind.replaceAll("_", " ")} · v{event.revision}</span><strong>{new Date(event.created).toLocaleString()}</strong></p>)}</div>
      </section>}
    </>}
  </div>;
}
