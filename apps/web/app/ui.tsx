"use client";

import { ArrowLeftRight, ArrowRight, ArrowUpRight, Check, CircleAlert, FileDown, FileText, GitCompareArrows, Layers3, LoaderCircle, ScanLine, ShieldCheck, Smartphone, UsersRound, X } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { statusLabels, type Row } from "./domain";

export function Brand() {
  return <div className="brand"><span className="brand-mark"><ScanLine size={20} strokeWidth={2.15}/></span><span>Receiptor<span className="brand-ai"> AI</span></span></div>;
}

export function ReceiptIllustration() {
  return <svg className="overview-illustration" aria-hidden="true" viewBox="0 0 190 116" fill="none">
    <rect x="14" y="22" width="128" height="80" rx="28" fill="#eaf2ff"/>
    <circle cx="129" cy="52" r="37" fill="#ddf8ea"/>
    <path d="M42 23h51v71l-6-4-7 4-6-4-7 4-6-4-7 4-6-4-6 4V23Z" fill="white" stroke="currentColor" strokeWidth="1.5"/>
    <path d="M53 37h24M53 46h29M53 55h22M53 74h27" stroke="#8eaede" strokeWidth="2.5" strokeLinecap="round"/>
    <path d="M99 65h15m-4-4 4 4-4 4" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round"/>
    <rect x="119" y="54" width="43" height="31" rx="6" fill="white" stroke="#67b69c" strokeWidth="1.5"/>
    <path d="m133 68 5 5 10-10" stroke="#087a51" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/>
    <path d="M157 17v10m-5-5h10M27 71v8m-4-4h8" stroke="#0768f0" strokeWidth="1.4" strokeLinecap="round"/>
  </svg>;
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
  const paymentReview = row.inclusion === "payment_held" && row.flags.includes("PAYMENT_PURPOSE_REVIEW");
  const paymentRecorded = !paymentReview && (row.payment_evidence === "supported" || row.payment_evidence === "reviewed");
  const label = row.inclusion === "excluded" || row.inclusion === "verified" ? statusLabels[row.inclusion] :
    state === "queued" ? "Queued" : state === "retryable" ? "Can retry" : state === "failed" ? "Processing failed" :
    paymentReview ? "Payment needs review" :
    paymentRecorded ? "Payment evidence · outside spending" : statusLabels[row.inclusion];
  const tone = label === "Verified" ? "good" : label.includes("failed") ? "red" : label === "Processing" || label === "Queued" ? "blue" :
    row.inclusion === "excluded" || row.inclusion === "outside_period" || paymentRecorded ? "neutral" : "warn";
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

export function Landing({onStart, waiting, error, hydrating = false, sharedInfo, account}: {
  onStart: (demo: boolean) => void; waiting: boolean; error: string; hydrating?: boolean; sharedInfo?: string; account?: {title: string; open: () => void};
}) {
  const [example, setExample] = useState("Verify");
  return <main className="landing">
    <div className="landing-nav"><Brand/><nav className="workflow-nav" aria-label="Product"><a href="#workflow">How it works</a><a href="#privacy">Privacy</a>
      <button className="button secondary" onClick={() => onStart(false)} disabled={waiting || hydrating}>Open workspace <ArrowUpRight size={15}/></button></nav></div>
    <div className="landing-hero">
      <section className="pitch">
        <h1>Spending with<br/><em>the receipts.</em></h1>
        <p className="intro">Turn a batch of receipts into a ledger you can trace. Review the original evidence, answer spending questions, and export figures that reconcile.</p>
        <div className="landing-actions">
          <button className="button primary" onClick={() => onStart(false)} disabled={waiting || hydrating}>Start workspace <ArrowRight size={17}/></button>
          <button className="button secondary" onClick={() => onStart(true)} disabled={waiting || hydrating}>Try the Chaos Pack</button>
          {account && <button className="button secondary" onClick={account.open}>{account.title}</button>}
        </div>
        {waiting && <Spinner label="Connecting to the receipt service. The first connection may take a minute."/>}
        {error && <Notice>{error}</Notice>}
        {sharedInfo && <Notice tone="note">{sharedInfo}</Notice>}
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
    <section id="workflow" className="landing-workflows"><h2>From receipt to report</h2>
      <div className="workflow-steps">
        <article><ScanLine size={25}/><h3>Capture a batch</h3><p>Upload receipt images and PDFs together, or use your phone camera to add a receipt.</p></article>
        <article><ShieldCheck size={25}/><h3>Review the evidence</h3><p>Inspect the matching source region, correct uncertain values and check the historical exchange rate.</p></article>
        <article><GitCompareArrows size={25}/><h3>Match payment evidence</h3><p>Compare receipts with posted debits from screenshots and mapped CSV imports. Confirm which records belong to the same expense.</p></article>
        <article><UsersRound size={25}/><h3>Share the cost</h3><p>Assign verified bills to a group, track multiple payers and record partial settlements.</p></article>
        <article><Smartphone size={25}/><h3>Capture on your phone</h3><p>Use the camera or share menu when supported. With a configured bot, send receipts from a paired private Telegram chat.</p></article>
        <article><FileDown size={25}/><h3>Ask and export</h3><p>Follow citations in spending answers and download a PDF or CSV from the same reporting snapshot.</p></article>
      </div>
    </section>
    <section className="landing-workflows" aria-label="Verification evidence"><h2>How we test extraction</h2>
      <p>In an 11-document synthetic benchmark, live Gemini matched 46 of 48 labeled fields. Source evidence, review decisions and call counts are documented in the <a href="https://github.com/ashutosh-tanguria/edvince-hackathon/tree/main/docs/evidence">public test evidence</a>.</p>
    </section>
    <section id="privacy" className="landing-final"><h2>Review your first expense</h2>
      <p>Workspace files and reports require your guest access token. Configured AI providers may process uploaded documents. Use synthetic or permitted samples.</p>
      <button className="button primary" onClick={() => onStart(true)} disabled={waiting || hydrating}>Open the sample workspace <ArrowRight size={17}/></button>
    </section>
    <div className="landing-foot">
      <span>JPG, PNG and PDF</span><span>Historical reference rates</span><span>Source-linked PDF and CSV reports</span>
    </div>
  </main>;
}
