"use client";

import { ArrowUpRight, FileSpreadsheet, GitCompareArrows, Link2, RefreshCw, Unlink2 } from "lucide-react";
import { useEffect, useState } from "react";
import { currencies, currencyText, download, json, type Workspace } from "./domain";
import { Empty, Notice, Spinner } from "./ui";

type Source = { id: string; filename: string; receipt_id: string | null; csv_row: number | null; import_id?: string; page: number | null; evidence: Record<string, string[]>; reviewed_source_readings?: Record<string, string | null> };
type Payment = Source & {
  merchant: string | null; date: string | null; currency: string | null; amount: string | null; reference: string | null;
  status: string; direction: string; issues: string[]; state: string; linked_receipt_id: string | null;
  sources: Source[]; suggestions: {receipt_id: string; signals: string[]; rejected: boolean}[];
};
type Expense = {id: string; merchant: string; total: string; currency: string; date: string; due: string; paid: string; payment_state: string; expected_direction: string; inclusion: string};
type View = {revision: number; payments: Payment[]; expenses: Expense[]; audit: {revision: number; action: string; receipt_id: string; created: string}[]};
type Preview = {columns: string[]; mapping: Record<string,string>; rows: Payment[]; duplicate: boolean};
const fields = ["merchant", "date", "amount", "debit", "credit", "currency", "direction", "status", "reference"];
const readable = (value: string) => value.replaceAll("_", " ");
const paymentLabel = (payment: Payment) => payment.merchant || payment.filename;

function CSVImport({workspace, changed}: {workspace: Workspace; changed: () => void}) {
  const [file, setFile] = useState<{filename: string; content: string}>();
  const [preview, setPreview] = useState<Preview>();
  const [columns, setColumns] = useState<Record<string,string>>({});
  const [currency, setCurrency] = useState("");
  const [order, setOrder] = useState("unambiguous");
  const [signed, setSigned] = useState(false);
  const [checked, setChecked] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  async function submit(source: NonNullable<typeof file>, options: {columns: Record<string,string>; preview: boolean}) {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const response = await json<Preview>(`/api/workspaces/${workspace.id}/payments/import`, workspace.token, {
        method: "POST",
        body: JSON.stringify({...source, ...options, default_currency: currency || null, date_order: order, signed_amount: signed}),
      });
      setPreview(response);
      setColumns(response.mapping);
      setChecked(true);
      if (!options.preview) {
        setMessage(response.duplicate ? "This file was already imported." : `Imported ${response.rows.length} transaction rows.`);
        setFile(undefined);
        setPreview(undefined);
        changed();
      }
    } catch (err) {
      setChecked(false);
      setError(err instanceof Error ? err.message : "Import failed.");
    } finally {
      setBusy(false);
    }
  }

  return <details className="panel import-panel">
    <summary><FileSpreadsheet size={19}/> Import transaction CSV</summary>
    <div className="extension-body stack">
      <p>Choose a UTF-8 CSV with up to 50 transaction rows. Review the column mapping and any unresolved fields before saving.</p>
      <input aria-label="Transaction CSV" type="file" accept=".csv,text/csv" disabled={busy} onChange={async event => {
        const source = event.target.files?.[0];
        event.target.value = "";
        if (!source) return;
        setPreview(undefined); setChecked(false); setColumns({}); setFile(undefined); setMessage("");
        if (source.size > 28_000) { setError("Choose a CSV under 28 KB."); return; }
        try {
          const content = new TextDecoder("utf-8", {fatal: true, ignoreBOM: true}).decode(await source.arrayBuffer());
          const selected = {filename: source.name, content};
          setFile(selected);
          void submit(selected, {columns: {}, preview: true});
        } catch {
          setError("Choose a CSV encoded as UTF-8.");
        }
      }}/>
      {error && <Notice>{error}</Notice>}
      {message && <Notice tone="success">{message}</Notice>}
      {file && preview && <>
        <div className="extension-fields">{fields.map(field => <label key={field}>{field}
          <select value={columns[field] || ""} onChange={event => {
            const next = {...columns};
            if (event.target.value) next[field] = event.target.value;
            else delete next[field];
            setColumns(next); setChecked(false);
          }}><option value="">Unmapped</option>{preview.columns.map(column => <option key={column}>{column}</option>)}</select>
        </label>)}
        <label>Default currency<select value={currency} onChange={event => {setCurrency(event.target.value); setChecked(false);}}>
          <option value="">Keep unknown</option>{currencies.map(code => <option key={code}>{code}</option>)}
        </select></label>
        <label>Date order<select value={order} onChange={event => {setOrder(event.target.value); setChecked(false);}}>
          <option value="unambiguous">Unambiguous only</option><option value="day_first">Day first</option><option value="month_first">Month first</option>
        </select></label>
        <label className="extension-check"><input type="checkbox" checked={signed} onChange={event => {setSigned(event.target.checked); setChecked(false);}}/> Negative amounts are debits</label>
        </div>
        <div className="table-scroll"><table className="data-table"><thead><tr><th>Row</th><th>Payee</th><th>Date</th><th>Amount</th><th>Direction and status</th><th>Review</th></tr></thead>
          <tbody>{preview.rows.map(row => <tr key={row.id}><td>{row.csv_row}</td><td>{row.merchant || "—"}</td><td>{row.date || "—"}</td>
            <td>{currencyText(row.amount, row.currency)}</td><td>{row.direction} · {readable(row.status)}</td><td>{row.issues.map(readable).join(", ") || "Ready"}</td></tr>)}</tbody></table></div>
        <div className="inline-actions"><button className="button secondary" disabled={busy} onClick={() => void submit(file, {columns, preview: true})}>Refresh preview</button>
          <button className="button primary" disabled={busy || !checked || preview.duplicate} onClick={() => void submit(file, {columns, preview: false})}>Import {preview.rows.length} rows</button>
          {preview.duplicate && <span>This file was already imported.</span>}</div>
      </>}
    </div>
  </details>;
}

export function Reconciliation({workspace, fingerprint, open, updated}: {
  workspace: Workspace; fingerprint: string; open: (id: string, evidence?: string) => void; updated: () => void;
}) {
  const [version, setVersion] = useState(0);
  const [result, setResult] = useState<View>();
  const [error, setError] = useState("");
  const [waiting, setWaiting] = useState(false);
  const [notice, setNotice] = useState("");
  const [filter, setFilter] = useState("all");
  const [limit, setLimit] = useState(20);
  const [selection, setSelection] = useState<Record<string,string>>({});
  const endpoint = `/api/workspaces/${workspace.id}/reconciliation`;
  useEffect(() => {
    const controller = new AbortController();
    json<View>(endpoint, workspace.token, {signal: controller.signal}).then(setResult).catch(err => {
      if (!controller.signal.aborted) setError(err instanceof Error ? err.message : "Reconciliation is unavailable.");
    });
    return () => controller.abort();
  }, [endpoint, workspace.token, fingerprint, version]);

  function changed() {
    setVersion(value => value + 1);
    updated();
  }

  async function decide(payment: Payment, receipt: string, action: string) {
    setWaiting(true); setError(""); setNotice("");
    try {
      await json(endpoint, workspace.token, {method: "POST", body: JSON.stringify({
        revision: result?.revision, payment_id: payment.id, receipt_id: receipt, action,
      })});
      setResult(await json<View>(endpoint, workspace.token));
      updated();
      setNotice(action === "link" ? "Payment linked. Verified spending is unchanged." : "Reconciliation decision saved.");
    } catch (err) {setError(err instanceof Error ? err.message : "Unable to save this decision.");}
    finally {setWaiting(false);}
  }

  const listed = result?.payments.filter(payment => filter === "all" || payment.state === filter) ?? [];
  const expenses = result?.expenses ?? [];
  return <div className="stack">
    {!workspace.demo && <CSVImport workspace={workspace} changed={changed}/>}
    {error && <Notice>{error}</Notice>}{notice && <Notice tone="success">{notice}</Notice>}
    <section className="panel"><div className="panel-head"><div><h2>Payment records</h2><p>Link completed debits or received refunds to their verified source.</p></div>
      <button type="button" className="icon-button" aria-label="Refresh reconciliation" onClick={() => {setError(""); changed();}}><RefreshCw size={16}/></button></div>
      <div className="extension-body stack">
        <label className="extension-filter">Filter payments<select value={filter} onChange={event => {setFilter(event.target.value); setLimit(20);}}>
          <option value="all">All payments</option><option value="unmatched">Unmatched</option><option value="linked">Linked</option><option value="held">Held</option><option value="stale">Needs reconfirmation</option>
        </select></label>
        {!result && !error ? <Spinner label="Loading payments…"/> : result && !listed.length ? <Empty title="No payments in this view" message="Upload a payment confirmation or import a transaction history to get started."/> :
          listed.slice(0, limit).map(payment => {
            const linked = expenses.find(expense => expense.id === payment.linked_receipt_id);
            const canLink = payment.state === "unmatched";
            const candidates = expenses.filter(expense => expense.currency === payment.currency && expense.expected_direction === payment.direction && Number(expense.due) >= Number(payment.amount));
            const suggested = payment.suggestions.find(item => !item.rejected && candidates.some(expense => expense.id === item.receipt_id));
            const selected = selection[payment.id] ?? suggested?.receipt_id ?? "";
            const signals = payment.suggestions.find(item => item.receipt_id === selected);
            return <article className="extension-record" key={payment.id}>
              <header><div><h3>{paymentLabel(payment)}</h3><p>{payment.date || "Date unresolved"}{payment.reference ? ` · ${payment.reference}` : ""}</p></div>
                <div><strong className="tabular">{currencyText(payment.amount, payment.currency)}</strong><span className={`status status-${payment.state === "linked" ? "good" : payment.state === "unmatched" ? "blue" : "warn"}`}>{readable(payment.state)}</span></div></header>
              <p>{payment.direction} · {readable(payment.status)}{payment.reviewed_source_readings && " · User-reviewed fields"}{payment.issues.length ? ` · Review ${payment.issues.map(readable).join(", ")}` : ""}</p>
              <div className="source-list">{payment.sources.map(source => source.receipt_id ?
                <button key={source.id} className="text-button" onClick={() => open(source.receipt_id!, source.evidence.amount?.[0])}>{source.filename} · Page {source.page} <ArrowUpRight size={14}/></button> :
                source.import_id ? <button key={source.id} className="text-button" onClick={() => void download(
                  `/api/workspaces/${workspace.id}/payments/import/${source.import_id}/source`, workspace.token, `${source.filename}.txt`,
                ).catch(err => setError(err instanceof Error ? err.message : "The CSV original is unavailable."))}>{source.filename} · Row {source.csv_row} <ArrowUpRight size={14}/></button> :
                <span key={source.id}>{source.filename} · Row {source.csv_row}</span>)}</div>
              {payment.linked_receipt_id && <div className="inline-actions">
                <button className="button secondary" onClick={() => open(payment.linked_receipt_id!)}>{linked?.merchant || "Open linked receipt"} <ArrowUpRight size={14}/></button>
                <button className="button secondary" disabled={waiting} onClick={() => void decide(payment, payment.linked_receipt_id!, "unlink")}><Unlink2 size={15}/> Unlink</button>
              </div>}
              {canLink && candidates.length > 0 && <div className="stack link-editor">
                <label>Receipt to link<select value={selected} disabled={waiting} onChange={event => setSelection({...selection, [payment.id]:event.target.value})}>
                  <option value="">Select a verified receipt</option>{candidates.map(expense => <option key={expense.id} value={expense.id}>
                    {expense.merchant} · {expense.date} · {currencyText(expense.due, expense.currency)} due
                  </option>)}</select></label>
                {signals && <p>{signals.signals.join(" · ")}{signals.rejected ? " · Rejected" : ""}</p>}
                <div className="inline-actions">
                  <button className="button primary" disabled={!selected || waiting} onClick={() => void decide(payment, selected, "link")}><Link2 size={15}/> Confirm link</button>
                  {signals && <button className="button secondary" disabled={waiting} onClick={() => void decide(payment, selected, signals.rejected ? "restore" : "reject")}>
                    {signals.rejected ? "Restore suggestion" : "Reject suggestion"}</button>}
                  {selected && <button className="text-button" onClick={() => open(selected)}>Inspect receipt <ArrowUpRight size={14}/></button>}
                </div>
              </div>}
            </article>;
          })}
        {listed.length > limit && <button className="button secondary" onClick={() => setLimit(limit + 20)}>Show more payments</button>}
      </div>
    </section>
    <section className="panel"><div className="panel-head"><div><h2>Expense coverage</h2><p>Confirmed source links and original-currency balances.</p></div><GitCompareArrows size={18}/></div>
      {expenses.length ? <div className="table-scroll"><table className="data-table"><thead><tr><th>Receipt</th><th>Status</th><th>Total</th><th>Linked payments</th><th>Unlinked balance</th></tr></thead>
        <tbody>{expenses.map(expense => <tr key={expense.id}><td><button className="text-button" onClick={() => open(expense.id)}>{expense.merchant}</button><small>{expense.date}</small></td>
          <td>{readable(expense.payment_state)}{expense.inclusion === "outside_period" && " · Outside period"}</td>
          {[expense.total, expense.paid, expense.due].map((amount, index) => <td key={index} className="tabular">{currencyText(amount, expense.currency)}</td>)}</tr>)}</tbody></table></div> :
        <Empty title="No verified expenses yet" message="Review a receipt to make it available for matching."/>}
    </section>
    {!!result?.audit.length && <details className="panel import-panel"><summary>Reconciliation history</summary>
      <ul className="extension-body stack">{result.audit.map(event => <li key={event.revision}>{readable(event.action)} · {new Date(event.created).toLocaleString()} · <button className="text-button" onClick={() => open(event.receipt_id)}>Open receipt</button></li>)}</ul>
    </details>}
  </div>;
}
