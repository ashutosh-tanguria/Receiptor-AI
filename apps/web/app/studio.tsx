"use client";

import { ArrowDownToLine, ArrowLeftRight, ArrowRight, ArrowUpRight, ChevronLeft, ChevronRight, FileScan, FileText, LocateFixed, RotateCcw, RotateCw, ZoomIn, ZoomOut } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { api, categories, currencyText, download, fieldLabels, formatFlag, needsReview, processingMessage, taxLabel, type Classification, type Field, type Receipt, type Row, type TaxEdit } from "./domain";
import { Empty, Notice, Spinner, Status } from "./ui";

type Props = {
  focusEvidence?: string;
  receipt: Receipt | null; selectedId: string; rows: Row[]; loading: boolean; error: string; token: string;
  open: (id: string) => void; save: (receipt: Receipt, changes: Record<string,string|null>, confirmations: string[], taxComponents: Record<string, TaxEdit>, classification: Record<string, string>) => Promise<boolean>;
  retry: (id: string) => void; reprocess: (receipt: Receipt) => void; retryFx: (id: string) => void; decide: (receipt: Receipt, candidate: string, action: string) => void; busy: boolean;
};
const classificationOptions = {
  document_kind: ["unknown", "receipt", "invoice", "refund", "payment", "history", "order_confirmation", "multiple"],
  total_kind: ["unknown", "total", "paid", "balance"],
  direction: ["unknown", "outgoing", "incoming"],
  status: ["unknown", "successful", "pending", "failed", "refunded", "partially_refunded", "reversed"],
  purpose: ["unknown", "merchant_expense", "personal_transfer", "refund"],
};
const classificationLabels = {
  document_kind: "Document type", total_kind: "Amount means", direction: "Payment direction",
  status: "Payment status", purpose: "Payment purpose", method: "Payment method", reference: "Transaction reference",
};
const optionLabels: Record<string, string> = {
  total: "Grand total", paid: "Amount paid", balance: "Balance due",
  payment: "Payment confirmation", history: "Transaction history", multiple: "Multiple documents",
};
const optionLabel = (value: string) => optionLabels[value] ?? value.replaceAll("_", " ").replace(/^./, ch => ch.toUpperCase());
const primaryFields = ["merchant", "date", "currency", "category"];
const taxStatus: Record<string, string> = {
  supported: "Source-backed", confirmed: "User confirmed", partial: "Incomplete",
  conflict: "Conflicting", unknown: "Unknown", weak: "Needs review", missing: "Unreadable amount",
};

function DocumentPane({receipt, token, selected, page, setPage}: {
  receipt: Receipt; token: string; selected: string; page: number; setPage: (page: number) => void;
}) {
  const [source, setSource] = useState<{ url: string; key: string; width: number; height: number } | null>(null);
  const [failed, setFailed] = useState("");
  const [zoom, setZoom] = useState(1);
  const stage = useRef<HTMLDivElement>(null);
  const highlight = useRef<HTMLSpanElement>(null);
  const [rotation, setRotation] = useState(0);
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
  const part = receipt.result.tax_summary?.components.find(item => item.id === selected);
  const evidenceRef = field?.evidence_ref ?? part?.evidence_ref ?? part?.original_evidence_ref ?? selected;
  const hit = receipt.evidence.find(item => item.id === evidenceRef && item.page === page);
  const shown = source?.key === key ? source : null;
  const dimension = shown?.width && shown?.height ? [shown.width, shown.height] : null;
  const box = hit?.box;
  const quarterTurn = rotation % 180 !== 0;
  const aspect = dimension ? dimension[0] / dimension[1] : 1;
  useEffect(() => {
    if (!stage.current || !highlight.current) return;
    const frame = stage.current.getBoundingClientRect();
    const region = highlight.current.getBoundingClientRect();
    if (region.top < frame.top || region.bottom > frame.bottom || region.left < frame.left || region.right > frame.right) {
      stage.current.scrollBy({
        top: region.top + region.height / 2 - frame.top - frame.height / 2,
        left: region.left + region.width / 2 - frame.left - frame.width / 2,
      });
    }
  }, [hit, aspect, shown, rotation, zoom]);
  return <section id="receipt-original" className="panel original">
    <div className="panel-head"><div className="file-heading"><FileScan size={19}/><div><h2>Original source</h2><p>{receipt.filename}</p></div></div>
      <button className="icon-button" aria-label="Download original" title="Download original" onClick={() => void getOriginal()} disabled={downloading}>
        <ArrowDownToLine size={17}/></button>
    </div>
    {downloadError && <Notice>{downloadError}</Notice>}
    <div className="preview-tools">
      <div><button className="icon-button" aria-label="Previous page" disabled={page <= 1} onClick={() => setPage(page - 1)}><ChevronLeft size={16}/></button>
        <span>Page {page} of {receipt.pages}</span><button className="icon-button" aria-label="Next page" disabled={page >= receipt.pages} onClick={() => setPage(page + 1)}><ChevronRight size={16}/></button></div>
      <div><button className="icon-button" aria-label="Rotate page clockwise" onClick={() => setRotation((rotation + 90) % 360)}><RotateCw size={16}/></button><button className="icon-button" aria-label="Zoom out" disabled={zoom <= 1} onClick={() => setZoom(zoom - .25)}><ZoomOut size={17}/></button>
        <span>{Math.round(zoom * 100)}%</span><button className="icon-button" aria-label="Zoom in" disabled={zoom >= 2.5} onClick={() => setZoom(zoom + .25)}><ZoomIn size={17}/></button></div>
    </div>
    <div className="preview-stage" ref={stage}>
      {shown ? <div className="preview-paper" style={{
        width: `${zoom * 100}%`, aspectRatio: dimension ? (quarterTurn ? 1 / aspect : aspect) : undefined,
      }}><div className={dimension ? "preview-image" : undefined} style={dimension ? {
        width: quarterTurn ? `${aspect * 100}%` : "100%", transform: `translate(-50%, -50%) rotate(${rotation}deg)`,
      } : undefined}>
        {/* The authenticated blob URL exists only in this browser tab. */}
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={shown.url} alt={`Page ${page} of ${receipt.filename}`} onLoad={event => {
          const {naturalWidth, naturalHeight} = event.currentTarget;
          setSource(current => current?.key === key ? {...current, width: naturalWidth, height: naturalHeight} : current);
        }}/>
        {box && dimension && <span className="source-box" ref={highlight} aria-label="Matched OCR region"
          style={{left:`${box[0] / dimension[0] * 100}%`,top:`${box[1] / dimension[1] * 100}%`,
            width:`${box[2] / dimension[0] * 100}%`,height:`${box[3] / dimension[1] * 100}%`}}/>}
      </div></div> : failed === key ? <Empty title="Preview unavailable" message="The original can be reviewed when page rendering succeeds."/> :
        <Spinner label="Rendering document…"/>}
    </div>
    <div className="preview-caption">{hit ? <><LocateFixed size={15}/>{hit.kind === "ocr" ? "OCR match" : "PDF text match"} · Page {page}<q>{hit.text}</q></> :
      <><LocateFixed size={15}/> Select a field’s evidence to locate it in the source.</>}</div>
  </section>;
}

function FieldRow({name, label, field, draft, checked, selected, editable, onEdit, onConfirm, onEvidence}: {
  name: string; label: string; field?: Field; draft?: string; checked: boolean; selected: boolean; editable: boolean;
  onEdit: (value: string) => void; onConfirm: (checked: boolean) => void; onEvidence: () => void;
}) {
  const id = `field-${name}`;
  const val = draft ?? field?.value ?? "";
  return <div className={`field-row field-${name} ${selected ? "field-selected" : ""}`}>
    <div className="field-top"><label htmlFor={id}>{label}</label>
      <span className={`confidence confidence-${field?.confidence || "unknown"}`}>{field?.status === "confirmed" ? "User confirmed" :
        field?.status === "inferred" ? "Inferred" : field?.status === "supported" ? "High confidence" :
        field?.confidence === "medium" ? "Medium confidence" : field?.confidence === "low" ? "Low confidence" : "Unknown"}</span>
    </div>
    <div className="field-input">
      {name === "category" ?
        <select id={id} value={val} disabled={!editable} onChange={e => onEdit(e.target.value)}><option value="">Uncategorized</option>{categories.map(choice => <option key={choice}>{choice}</option>)}</select> :
        <input id={id} value={val} readOnly={!editable} onChange={e => onEdit(e.target.value)} maxLength={name === "currency" ? 3 : 180}
          placeholder={name === "date" ? "YYYY-MM-DD" : name === "currency" ? "ISO code" : "Unknown"}
          inputMode={["total", "tax", "subtotal", "discount", "tip", "service_charge", "shipping", "rounding"].includes(name) ? "decimal" : "text"}/>}
      {field?.evidence_ref && <button type="button" className="icon-button evidence-button" aria-label={`Show ${label} evidence`}
        aria-pressed={selected} onClick={onEvidence}><LocateFixed size={17}/></button>}
    </div>
    {field && <div className="field-meta">
      <span>{field.reasons[0] ?? ""}</span>
      {editable && val && draft === undefined && field.status !== "confirmed" && <label className="check-label"><input type="checkbox" checked={checked}
        onChange={e => onConfirm(e.target.checked)}/> Confirm</label>}
    </div>}
    {!!field?.alternatives.length && (field.status === "confirmed"
      ? <p className="field-alt">Previous readings {field.alternatives.join(", ")}</p>
      : <div className="field-alt">
        <p>{field.source_kind === "model" && field.status === "unsupported" ? "Unconfirmed AI suggestions" : "Unconfirmed readings"}</p>
        <div className="inline-actions">{field.alternatives.map(value => <button type="button"
          key={value} className="button secondary small candidate-reading" disabled={!editable} aria-pressed={draft === value || checked && field.value === value}
          onClick={() => value === field.value ? onConfirm(true) : onEdit(value)}>
          Use {value}{field.ai_candidates?.includes(value) ? " · AI suggestion" : ""}</button>)}</div>
      </div>)}
  </div>;
}

function FieldsPane({receipt, save, busy, choose, selected, editable, next}: {
  receipt: Receipt; save: Props["save"]; busy: boolean; choose: (value: string) => void; selected: string; editable: boolean; next?: () => void;
}) {
  const [changes, setChanges] = useState<Record<string, string>>({});
  const [confirm, setConfirm] = useState<Record<string, boolean>>({});
  const checked = Object.keys(confirm).filter(key => confirm[key] && !(key in changes));
  const submitted = Object.keys(changes).filter(key => changes[key] !== (receipt.fields[key]?.value ?? ""));
  const [taxEdits, setTaxEdits] = useState<Record<string, TaxEdit>>({});
  const tax = receipt.result.tax_summary;
  const componentPatch = Object.fromEntries((tax?.components ?? []).flatMap(part => {
    const edit = taxEdits[part.id];
    if (!edit) return [];
    const normalized = {rate: edit.rate?.trim() || null, amount: edit.amount?.trim() || null};
    return normalized.amount !== part.amount || normalized.rate !== part.rate ? [[part.id, normalized]] : [];
  }));
  const [classification, setClassification] = useState<Record<string, string>>({});
  const current = receipt.classification;
  const draftClass = {...current, ...classification};
  const payment = draftClass.document_kind === "payment";
  const conflicts = payment ? (["direction", "status"] as const).flatMap(key => {
    const source = current.source_payment?.[key];
    return source && draftClass[key] !== source && draftClass[key] !== "unknown"
      ? [`The original shows payment ${key} as ${optionLabel(source).toLowerCase()}.`] : [];
  }) : [];
  if (payment && draftClass.direction === "incoming" && draftClass.purpose === "merchant_expense") {
    conflicts.push("An incoming payment cannot be a merchant expense.");
  }
  const classificationPatch = Object.fromEntries(Object.entries(classification).filter(([key, value]) =>
    key === "reference" ? !!value.trim() : value !== current[key as keyof Classification]));
  const pending = Object.keys(classificationPatch).length + submitted.length + checked.length + Object.keys(componentPatch).length;
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy || conflicts.length || !editable && pending) return;
    const patch = Object.fromEntries(submitted.map(name => [name, changes[name].trim() || null]));
    const advance = (event.nativeEvent as SubmitEvent).submitter?.getAttribute("value") === "next";
    if ((!advance || pending) && !await save(receipt, patch, checked, componentPatch, classificationPatch)) return;
    setChanges({}); setConfirm({}); setTaxEdits({}); setClassification({});
    if (advance) next?.();
  }
  function row(name: string) { return <FieldRow key={name} name={name}
    label={payment && name === "total" ? "Transaction amount" : payment && name === "merchant"
      ? (draftClass.direction === "incoming" ? "Sender" : "Payee") : fieldLabels[name] || name}
    field={receipt.fields[name]} draft={changes[name]} editable={editable}
    checked={confirm[name] || false} selected={selected === name}
    onEdit={value => setChanges(current => ({...current, [name]: value}))}
    onConfirm={value => setConfirm(current => ({...current, [name]: value}))} onEvidence={() => choose(name)}/>; }
  return <section className="panel fields">
    <div className="panel-head"><div><h2>Extracted fields</h2><p>Review values and record any corrections</p></div><span className="counter">v{receipt.revision}</span></div>
    <form onSubmit={submit}>
      <div className="breakdown-heading"><h3>{payment ? "Payment classification" : "Document classification"}</h3></div>
      <div className="field-grid classification-grid">
        {(payment ? ["document_kind", "total_kind", "direction", "status", "purpose"] as const :
          ["document_kind", "total_kind"] as const).map(key =>
          <label key={key}><span id={`classification-${key}`}>{classificationLabels[key]}</span>
            <select aria-labelledby={`classification-${key}`} value={draftClass[key]} disabled={!editable || key === "document_kind" && !!current.locked_kind}
              onChange={event => setClassification(old => ({...old, [key]: event.target.value}))}>
              {classificationOptions[key].map(value => <option key={value} value={value}>{optionLabel(value)}</option>)}
            </select>
          </label>)}
        {payment && <>
          <label>Payment method<input readOnly={!editable} maxLength={40} value={draftClass.method} onChange={event => setClassification(old => ({...old, method: event.target.value}))}/></label>
          <label>Transaction reference or UTR<input readOnly={!editable} maxLength={80} value={classification.reference ?? ""} placeholder={current.masked_reference ?? "Optional"}
            onChange={event => setClassification(old => ({...old, reference: event.target.value}))}/></label>
        </>}
      </div>
      {conflicts.length > 0 && <Notice tone="note">{conflicts.join(" ")} Match the source before saving.</Notice>}
      {payment && receipt.flags.includes("PAYMENT_PURPOSE_REVIEW") &&
        <p className="tax-scope">Choose Merchant expense if this payment was a purchase. Review only the fields marked below.</p>}
      {payment ? <>
        <div className="breakdown-heading"><h3>Payment details</h3></div>
        <div className="field-grid">{["merchant", "total", "date", "currency", "category"].map(row)}</div>
        <details className="extra-fields"><summary>Printed tax, if shown</summary><div className="field-grid">{row("tax")}</div></details>
      </> : <>
      <div className="breakdown-heading"><h3>Financial breakdown</h3><span>{receipt.currency ?? "Currency unknown"}</span></div>
      <div className="field-grid">{["subtotal", "discount", "tax", "total"].map(row)}</div>
        <details className="extra-fields derivation"><summary>How the total was checked</summary>
          {receipt.result.equation?.length ? <div className="equation">
            {receipt.result.equation.map(term => <div key={term.key}><span>{term.key === "tax" ? ({
              printed: "Printed tax", derived: "Derived tax", reviewed: "Reviewed tax",
            })[receipt.result.tax_summary?.effective_source ?? "derived"] : fieldLabels[term.key] ?? term.key}</span>
              <strong>{term.key === "subtotal" || term.amount.startsWith("-") ? "" : "+"}{currencyText(term.amount, receipt.currency, false)}</strong></div>)}
            <div className="equation-result"><span>Calculated total</span><strong>{currencyText(receipt.result.expected ?? null, receipt.currency)}</strong></div>
            <div><span>Grand total</span><strong>{currencyText(receipt.total, receipt.currency)}</strong></div>
          </div> : <div className="report-content"><p>{receipt.result.arithmetic === "fail" ?
            "Resolve the conflicting tax amounts to reconcile this receipt." : "The source does not establish a complete equation."}</p></div>}
          <div className="kv">
            <p>Tax treatment <strong className="category">{receipt.result.tax_treatment ?? "Unknown"}{receipt.result.tax_treatment_source === "arithmetic" ? " · inferred from amounts" : ""}</strong></p>
            <p>Extraction path <strong>{receipt.result.source === "ocr" ? "OCR · local rules" : receipt.result.source === "model" ? "AI + source checks" : "Processing"}</strong></p>
          </div>
        </details>
      {tax && <div className="tax-section">
        <div className="tax-summary-line"><div><span>Printed tax total</span><strong>{currencyText(tax.printed, receipt.currency)}</strong></div>
          <div><span>Derived tax total</span><strong>{currencyText(tax.derived, receipt.currency)}</strong></div></div>
        {tax.reviewed !== null && <p className="tax-scope">User-confirmed tax total <strong>{currencyText(tax.reviewed, receipt.currency)}</strong></p>}
        {tax.printed && tax.printed_scope === "gst" && tax.components.some(part => !["cgst", "sgst", "utgst", "igst", "gst"].includes(part.label)) && <p className="tax-scope">Printed GST is shown separately from other levies.</p>}
        {tax.components.length > 0 && <details className="extra-fields tax-items" open>
          <summary>Tax components <span className="counter">{tax.components.length}</span></summary>
          {tax.components.map(part => <div key={part.id} className="tax-item">
            <div className="tax-item-head">
              <button type="button" className="text-button" aria-pressed={selected === part.id} onClick={() => choose(part.id)}>
                <LocateFixed size={15}/>{taxLabel(part.label)} <span>· p. {part.page}</span>
              </button>
              <span title={part.confidence + " confidence"}>{taxStatus[part.status] ?? part.status}</span>
            </div>
            <div className="tax-inputs">
              {(["rate", "amount"] as const).map(key => <label key={key}>
                {taxLabel(part.label)} {key === "rate" ? "rate (%)" : "amount"}
                <input inputMode="decimal" readOnly={!editable} value={(taxEdits[part.id] ?? part)[key] ?? ""} placeholder="Unknown"
                  onChange={event => {
                    const value = event.target.value;
                    setTaxEdits(current => ({...current, [part.id]: {...(current[part.id] ?? {amount: part.amount, rate: part.rate}), [key]: value}}));
                  }}/>
              </label>)}
            </div>
            {!!part.alternatives?.length && <p className="field-alt">Other readings: {part.alternatives.join(", ")}</p>}
          </div>)}
        </details>}
      </div>}
      <div className="breakdown-heading"><h3>Receipt details</h3></div>
      <div className="field-grid">{primaryFields.map(row)}</div>
      <details className="extra-fields"><summary>Additional charges, rounding and invoice reference</summary>
        <div className="field-grid">{["tip", "service_charge", "shipping", "rounding", "invoice_number"].map(row)}</div>
      </details>
      </>}
      <div className="panel-foot edit-foot"><p>{pending ? `${pending} unsaved ${pending === 1 ? "change" : "changes"}` : "Edits are recorded in the receipt history."}</p>
        <div className="inline-actions"><button className="button primary" disabled={!editable || conflicts.length > 0 || (!pending && !needsReview(receipt)) || busy}>
          {busy ? "Saving…" : "Save & Complete Verification"}</button>
          {next && <button className="button secondary" value="next" disabled={busy || conflicts.length > 0 ||
            (pending > 0 && ["queued", "processing"].includes(receipt.job.state))}>
            {pending ? "Save & next" : "Next receipt"} <ArrowRight size={15}/></button>}</div></div>
    </form>
  </section>;
}

const studioFilters = {
  All: () => true,
  "Needs Review": needsReview,
  Verified: (row: Row) => row.inclusion === "verified",
  Excluded: (row: Row) => row.inclusion === "excluded",
};

export function Studio({receipt, selectedId, rows, loading, error, token, open, save, retry, reprocess, retryFx, decide, busy, focusEvidence}: Props) {
  const [selection, setSelection] = useState<{id:string; field:string; page:number} | null>(null);
  const focus = receipt?.evidence.find(item => item.id === focusEvidence);
  const defaultPage = focus?.page ?? ( receipt?.fields.total?.evidence_ref ? receipt.fields.total.page ?? 1 : 1);
  const page = selection?.id === receipt?.id ? selection?.page ?? defaultPage : defaultPage;
  const initial = focus?.id ?? (receipt?.fields.total?.evidence_ref ? "total" : "");
  const selected = selection?.id === receipt?.id ? selection?.field ?? initial : initial;
  const [filter, setFilter] = useState<keyof typeof studioFilters>("All");
  const [reviewedRevision, setReviewedRevision] = useState<string>();
  const buckets = useMemo(() => Object.fromEntries(Object.entries(studioFilters).map(([name, include]) =>
    [name, rows.filter(include).reverse()])) as Record<keyof typeof studioFilters, Row[]>, [rows]);
  const activeRows = buckets[filter];
  const focusedRow = rows.find(row => row.id === selectedId);
  const selectedIndex = activeRows.findIndex(row => row.id === selectedId);
  const nextRow = selectedIndex >= 0 ? activeRows[selectedIndex + 1] : activeRows[0];
  const running = receipt && ["queued", "processing"].includes(receipt.job.state);
  const revisionKey = receipt && `${receipt.id}:${receipt.revision}`;
  const editable = !!receipt && !running && (receipt.inclusion !== "verified" || needsReview(receipt) ||
    reviewedRevision === revisionKey);
  function choose(field: string) {
    if (!receipt) return;
    const component = receipt.result.tax_summary?.components.find(part => part.id === field);
    setSelection({id: receipt.id, field, page: receipt.fields[field]?.page ?? component?.page ?? page});
    if (window.matchMedia("(max-width: 640px)").matches) {
      document.getElementById("receipt-original")?.scrollIntoView({block:"start"});
    }
  }
  return <div className="stack">
    {rows.length ? <div className="studio-select">
      <div className="studio-filters" role="group" aria-label="Filter documents">
        {(Object.keys(buckets) as (keyof typeof studioFilters)[]).map(name =>
          <button type="button" key={name} className="button secondary small" aria-pressed={filter === name}
            onClick={() => setFilter(name)}>{name} <span className="counter">{buckets[name].length}</span></button>)}
      </div>
      <label htmlFor="select-receipt"><FileText size={17}/> Document</label>
      <select id="select-receipt" value={selectedIndex >= 0 ? selectedId : ""} onChange={e => open(e.target.value)}>
        <option value="" disabled>{activeRows.length ? "Select a document" : "No matching documents"}</option>
        {activeRows.map(row => <option value={row.id} key={row.id}>{row.filename}</option>)}
      </select>
      <div className="studio-actions">
        {receipt?.inclusion === "verified" && !editable && <button type="button" className="button secondary small"
          disabled={!!running || busy} onClick={() => setReviewedRevision(revisionKey ?? undefined)}>
          <RotateCcw size={14}/> Review Again</button>}
        {receipt && receipt.source_type !== "manual" && <button type="button" className="button secondary small"
          disabled={!!running || busy} onClick={() => reprocess(receipt)}>
          <RotateCcw size={14}/> {running ? "Processing document…" : "Reprocess Document"}</button>}
      </div>
      {focusedRow && selectedIndex < 0 && <p className="studio-current">Open document {focusedRow.filename} falls outside this filter.</p>}
    </div> : <Empty title="No receipts to verify" message="Upload a receipt in the inbox to review its fields and original source."/>}
    {error && <Notice>{error}</Notice>}
    {loading && !receipt && <Spinner label="Loading receipt…"/>}
    {receipt && <>
      <div className="studio-indicators">
        <div><span>Spending status</span><Status row={receipt}/></div>
        <div><span>Category</span><strong className="category">{receipt.fields.category?.value ?? "Uncategorized"}{receipt.fields.category?.status === "inferred" ? " · inferred" : ""}</strong></div>
        <div><span>Tax evidence</span><strong>{taxStatus[receipt.result.tax_summary?.status ?? "unknown"]}</strong></div>
        <div><span>Arithmetic reconciliation</span><strong className={`math-${receipt.result.arithmetic}`}>{receipt.result.arithmetic === "not_applicable" ? "Not applicable" : receipt.result.arithmetic?.toUpperCase() ?? "UNAVAILABLE"}</strong></div>
      </div>
      {needsReview(receipt) && <Notice tone="note"><strong>Remaining verification requirements</strong><div className="flag-list">
        {receipt.inclusion === "possible_duplicate" && <span>Resolve the duplicate decision below.</span>}
        {receipt.inclusion === "fx_pending" && <span>Historical FX must be available for the chosen reporting currency.</span>}
        {!receipt.flags.length && ["conflict", "partial"].includes(receipt.tax_evidence) && <span>Review the incomplete or conflicting tax components.</span>}
        {!receipt.flags.length && receipt.inclusion === "payment_held" && <span>Review the payment readings in Reconciliation.</span>}
        {!receipt.flags.length && receipt.inclusion === "provisional" && <span>Confirm the extracted fields or reprocess the stored original.</span>}
        {receipt.flags.map(flag => <span key={flag}>{formatFlag(flag)}</span>)}</div></Notice>}
      {receipt.payment_reread_available && <Notice tone="note"><div className="inline-actions">
        <span>Reread the stored original to recover any unresolved payment fields.</span>
        <button className="button secondary small" disabled={busy} onClick={() => retry(receipt.id)}><RotateCcw size={14}/> Reread payment source</button>
      </div></Notice>}
      {receipt.job.error && receipt.inclusion !== "excluded" && <Notice tone="note">
        <div className="inline-actions"><span>{processingMessage(receipt.job.error)} {receipt.job.state === "failed" ? "Retry limit reached." : ""}</span>
          {receipt.job.state === "retryable" && <button className="button secondary small" disabled={busy} onClick={() => retry(receipt.id)}><RotateCcw size={14}/> Retry receipt</button>}</div>
      </Notice>}
      {receipt.result.verification_error && <Notice tone="note">Targeted reread paused. {processingMessage(receipt.result.verification_error)}</Notice>}
      <div className="studio-grid">
        {receipt.source_type === "manual" ? <section className="panel">
          <div className="panel-head"><div><h2>Manual expense</h2><p>Values entered and confirmed by the workspace user.</p></div><FileText size={18}/></div>
          <div className="extension-body"><button className="button secondary" onClick={() => void download(
            `/api/receipts/${receipt.id}/original`,token, receipt.filename,
          )}>Download entry record</button></div>
        </section> : <DocumentPane key={receipt.id} receipt={receipt} token={token} selected={selected} page={page}
          setPage={newPage => setSelection({id: receipt.id, field: selected, page: newPage})}/>}
        <FieldsPane key={revisionKey} receipt={receipt} save={save} busy={busy} editable={editable} choose={choose} selected={selected} next={nextRow ? () => open(nextRow.id) : undefined}/>
      </div>
      <div>
        <section className="panel"><div className="panel-head"><div><h2>Historical FX</h2><p>Reference rate for reporting</p></div><ArrowLeftRight size={17}/></div>
          {receipt.fx ? <><div className="kv"><p>Original amount <strong>{currencyText(receipt.total, receipt.currency)}</strong></p>
            <p>Reporting amount <strong>{currencyText(receipt.converted, receipt.fx.quote)}</strong></p>
            <p>Reference rate <strong className="tabular">{receipt.fx.rate} {receipt.fx.quote} / {receipt.fx.base}</strong></p><p>Requested <strong>{receipt.fx.requested_date}</strong></p><p>Observed <strong>{receipt.fx.observed_date}</strong></p>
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
          <p>{candidate.reason === "exact" ? "Identical source file" : candidate.reason === "payment_reference" ? "Matching transaction reference" : candidate.reason === "invoice" ? "Matching merchant and invoice reference" : "Similar merchant, date, currency and amount"}
            {candidate.decision ? ` · ${candidate.decision.replaceAll("_", " ")}` : ""}</p>
          <div className="inline-actions"><button className="button secondary small" disabled={busy} onClick={() => decide(receipt, candidate.receipt_id, "confirm")}>Exclude this copy</button>
            {!["exact", "payment_reference"].includes(candidate.reason) && <button className="button secondary small" disabled={busy} onClick={() => decide(receipt, candidate.receipt_id, "keep_both")}>Keep both</button>}
            {candidate.decision && <button className="text-button" disabled={busy} onClick={() => decide(receipt, candidate.receipt_id, "restore")}>Undo decision</button>}</div>
        </div>)}</div>
      </section>}
      {!!receipt.audit.length && <section className="panel"><div className="panel-head"><div><h2>Receipt history</h2></div></div>
        <div className="receipt-history">{[...receipt.audit].reverse().map(event => <div key={event.revision + event.kind}>
          <div><strong className="category">{event.kind.replaceAll("_", " ")} · v{event.revision}</strong><time>{new Date(event.created).toLocaleString()}</time></div>
          {event.kind === "automatic_verification" && Array.isArray(event.data.reasons) && <ul>
            {event.data.reasons.map(reason => <li key={String(reason)}>{String(reason)}</li>)}
          </ul>}
          {event.kind === "human_edit" && <ul>{Object.entries(event.data).map(([key, change]) => {
            const entry = change as {label?: string; before: string | TaxEdit | null; after: string | TaxEdit | null};
            const reading = (value: typeof entry.before) => value && typeof value === "object"
              ? `${value.amount ?? "—"}${value.rate ? ` at ${value.rate}%` : ""}` : value ?? "—";
            return <li key={key}><span>{entry.label ? taxLabel(entry.label) : fieldLabels[key] ?? classificationLabels[key.replace(/^payment_/, "") as keyof typeof classificationLabels] ?? key}</span>
              <span>{reading(entry.before)} → {reading(entry.after)}</span></li>;
          })}</ul>}
        </div>)}</div>
      </section>}
    </>}
  </div>;
}
