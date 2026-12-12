"use client";

import { ArrowLeftRight, ArrowRight, ArrowUpRight, Check, CircleAlert, FileText, Layers3, LoaderCircle, ScanLine, X } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { statusLabels, type Row } from "./domain";

export function Brand() {
  return <div className="brand"><span className="brand-mark"><ScanLine size={20} strokeWidth={2.15}/></span><span>Receiptor<span className="brand-ai"> AI</span></span></div>;
}

export function Spinner({label}: {label: string}) {
  return <div className="spinner" role="status"><LoaderCircle size={16} aria-hidden="true"/>{label}</div>;
}

export function Notice({children, tone = "error"}: {children: ReactNode; tone?: "note" | "error" | "success"}) {
  return <div className={`notice notice-${tone}`} role={tone === "error" ? "alert" : "status"}>
    {tone === "success" ? <Check size={17} aria-hidden="true"/> : <CircleAlert size={17} aria-hidden="true"/>}<div>{children}</div>
  </div>;
}

export function Empty({title, message, action}: {title: string; message: string; action?: ReactNode}) {
  return <div className="empty"><span className="empty-icon"><Layers3 size={22} strokeWidth={1.6}/></span>
    <h3>{title}</h3><p>{message}</p>{action}</div>;
}

export function Status({row}: {row: Row}) {
  const state = row.job.state;
  const label = row.inclusion === "excluded" || row.inclusion === "verified" ? statusLabels[row.inclusion] :
    state === "queued" ? "Queued" : state === "retryable" ? "Can retry" : state === "failed" ? "Processing failed" : statusLabels[row.inclusion];
  const tone = label === "Verified" ? "good" : label.includes("failed") ? "red" : label === "Processing" || label === "Queued" ? "blue" :
    row.inclusion === "excluded" || row.inclusion === "outside_period" ? "neutral" : "warn";
  return <span className={`status status-${tone}`}><i aria-hidden="true"/>{label}</span>;
}

export function Dialog({title, children, onClose, wide = false}: {
  title: string; children: ReactNode; onClose: () => void; wide?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);
  return <dialog ref={ref} className={wide ? "drawer" : "dialog"} aria-label={title}
    onCancel={event => { event.preventDefault(); onClose(); }}>
    <div className="dialog-head"><h2>{title}</h2>
      <button className="icon-button" aria-label="Close" onClick={onClose}><X size={19}/></button></div>
    <div className="dialog-body">{children}</div>
  </dialog>;
}

export function Landing({onStart, waiting, error, hydrating = false}: {
  onStart: (demo: boolean) => void; waiting: boolean; error: string; hydrating?: boolean;
}) {
  const [example, setExample] = useState("Verify");
  return <main className="landing">
    <div className="landing-nav"><Brand/><button className="button secondary" onClick={() => onStart(false)} disabled={waiting || hydrating}>Open workspace <ArrowUpRight size={15}/></button></div>
    <div className="landing-hero">
      <section className="pitch">
        <h1>Spending with<br/><em>the receipts.</em></h1>
        <p className="intro">Turn a batch of receipts into a ledger you can trace. Review the original evidence, answer spending questions, and export figures that reconcile.</p>
        <div className="landing-actions">
          <button className="button primary" onClick={() => onStart(false)} disabled={waiting || hydrating}>Start workspace <ArrowRight size={17}/></button>
          <button className="button secondary" onClick={() => onStart(true)} disabled={waiting || hydrating}>Try the Chaos Pack</button>
        </div>
        {waiting && <Spinner label="Connecting to the receipt service. The first connection may take a minute."/>}
        {error && <Notice>{error}</Notice>}
        <p className="privacy-copy">Use synthetic or permitted sample documents. Configured AI providers may process workspace uploads.</p>
      </section>
      <section className="hero-board" aria-label="Interactive expense example">
        <div className="board-top"><span><ScanLine size={17}/> Follow an expense</span><span className="board-mode">Synthetic example</span></div>
        <div className="example-controls" role="group" aria-label="Example step">
          {["Verify", "Convert", "Reconcile"].map(step => <button key={step} type="button" aria-pressed={example === step}
            onClick={() => setExample(step)}>{step}</button>)}
        </div>
        <div className="board-content" aria-live="polite">
          <div className="sample-paper">
            <div className="sample-paper-top"><FileText size={16}/> Receipt · Brooklyn, NY</div>
            <div className="sample-merchant">Linden Print Shop</div>
            <div className="sample-id">SYN-0841 · 04 DEC 2026</div>
            <div className="paper-line"><span>Print services</span><span>40.00</span></div>
            <div className={example === "Verify" ? "paper-line evidence-line" : "paper-line"}><span>Sales tax</span><span>2.80</span></div>
            <div className="paper-line proof-line"><span>Printed total · USD</span><span>42.80</span></div>
          </div>
          <div className="board-link" aria-hidden="true"><svg width="22" height="28" viewBox="0 0 22 28"><path d="M11 0v22m-4-4 4 4 4-4" fill="none" stroke="currentColor" strokeDasharray="2 2"/></svg></div>
          {example === "Verify" ? <div className="sample-result"><div><span className="sample-result-label">Printed total supported by source</span><strong>USD 42.80</strong></div><Check size={18}/></div> :
            example === "Convert" ? <div className="sample-result"><div><span className="sample-result-label">Illustrative rate · 83.25 INR per USD</span><strong>INR 3,563.10</strong></div><ArrowLeftRight size={18}/></div> :
            <div className="sample-result"><div><span className="sample-result-label">USD 40.00 + USD 2.80 tax</span><strong>USD 42.80 reconciled</strong></div><Check size={18}/></div>}
        </div>
      </section>
    </div>
    <div className="landing-foot">
      <span>JPG, PNG and PDF</span><span>Historical reference rates</span><span>Source-linked PDF and CSV reports</span>
    </div>
  </main>;
}
