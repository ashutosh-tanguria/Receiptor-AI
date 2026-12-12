"use client";

import { useState, type FormEvent } from "react";
import { api, categories, currencies, currencyText, json, type Snapshot, type Workspace } from "./domain";
import { Notice } from "./ui";

type Format = "generic" | "zoho" | "quickbooks" | "tally";
type Options = {format: Format; start: string | null; end: string | null; currency: string;
  include_refunds: boolean; offset_ledger: string; category_ledgers: Record<string, string>};
type Preview = {count: number; currency: string; total: string; fingerprint: string; errors: string[];
  sample: {date: string; merchant: string; ledger: string; converted: string; converted_tax: string | null}[]};
const accounts = [...categories, "uncategorized"];

export function Accounting({workspace, snapshot}: {workspace: Workspace; snapshot: Snapshot}) {
  const [format, setFormat] = useState<Format>("generic");
  const [review, setReview] = useState<{options: Options; result: Preview}>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const endpoint = `/api/workspaces/${workspace.id}/accounting-export`;
  const mapping = format === "zoho" || format === "tally";

  async function run(operation: () => Promise<void>) {
    setBusy(true); setError("");
    try {await operation();}
    catch (err) {setError(err instanceof Error ? err.message : "Accounting export failed.");}
    finally {setBusy(false);}
  }

  function preview(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const options = {
      format, start: String(data.get("start") ?? "") || null, end: String(data.get("end") ?? "") || null,
      currency: String(data.get("currency")), include_refunds: data.has("refunds"), offset_ledger: String(data.get("offset") ?? "").trim(),
      category_ledgers: Object.fromEntries(accounts.flatMap(category => {
        const ledger = String(data.get(category) ?? "").trim();
        return ledger ? [[category, ledger]] : [];
      })),
    };
    setReview(undefined);
    void run(async () => setReview({options, result: await json<Preview>(endpoint, workspace.token, {
      method:"POST", body:JSON.stringify(options),
    })}));
  }

  async function exportFile() {
    if (!review) return;
    const response = await api(endpoint, workspace.token, {method:"POST", body:JSON.stringify({
      ...review.options, fingerprint:review.result.fingerprint, preview:false,
    })});
    const href = URL.createObjectURL(await response.blob());
    const link = document.createElement("a");
    link.href = href;
    link.download = `receiptor-${review.options.format}.${review.options.format === "tally" ? "xml" : "csv"}`;
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(href), 2000);
  }

  return <section className="panel">
    <div className="panel-head"><div><h2>Accounting export</h2><p>Preview verified expenses and refunds in your ledger format.</p></div></div>
    <div className="extension-body stack">
      <form className="stack" onSubmit={preview} onChange={() => setReview(undefined)}>
        <div className="extension-fields">
          <label>File format<select value={format} onChange={event => setFormat(event.target.value as Format)}>
            <option value="generic">Generic accounting CSV</option><option value="zoho">Zoho Books expense mapping CSV</option>
            <option value="quickbooks">QuickBooks bank-upload CSV</option><option value="tally">TallyPrime journal XML</option>
          </select></label>
          <label>Export currency<select name="currency" defaultValue={snapshot.currency}>{currencies.map(code =>
            <option key={code} value={code}>{code}</option>)}</select></label>
          <label>From<input type="date" name="start" defaultValue={snapshot.period_start ?? ""}/></label>
          <label>To<input type="date" name="end" defaultValue={snapshot.period_end ?? ""}/></label>
        </div>
        <label className="check-label"><input name="refunds" type="checkbox" defaultChecked/> Include refunds</label>
        {format === "quickbooks" && <p>Use a matching-currency account and check imported transactions against its existing bank feed.</p>}
        {format === "zoho" && <p>Map the columns on Zoho’s Import Expenses screen. Export refunds separately in generic CSV.</p>}
        {format === "tally" && <p>Use a company with the same base currency and create the named ledgers before import.</p>}
        {(mapping || format === "generic") && <details open={mapping} className="extra-fields">
          <summary>Ledger mappings</summary>
          <div className="extension-fields">
            <label>{format === "zoho" ? "Paid Through account" : "Counterpart ledger"}<input name="offset" maxLength={80}/></label>
            {accounts.map(category => <label key={category} className="category">{category} ledger<input name={category} maxLength={80}/></label>)}
          </div>
        </details>}
        <button className="button secondary" disabled={busy}>Preview export</button>
      </form>
      {error && <Notice>{error}</Notice>}
      {review && <>
        <p>{review.result.count} {review.result.count === 1 ? "record" : "records"} · {currencyText(review.result.total,review.result.currency)}</p>
        {!!review.result.errors.length && <Notice><ul>{review.result.errors.map(issue => <li key={issue}>{issue}</li>)}</ul></Notice>}
        {!!review.result.sample.length && <div className="table-scroll"><table className="data-table">
          <thead><tr><th>Date</th><th>Merchant</th><th>Ledger</th><th>Amount</th><th>Known tax</th></tr></thead>
          <tbody>{review.result.sample.map((row, index) => <tr key={index}><td>{row.date}</td><td>{row.merchant}</td><td>{row.ledger || "—"}</td>
            <td>{currencyText(row.converted,review.result.currency)}</td><td>{row.converted_tax === null ? "Unknown" : currencyText(row.converted_tax,review.result.currency)}</td></tr>)}</tbody>
        </table></div>}
        <button className="button primary" disabled={busy || !!review.result.errors.length} onClick={() => void run(exportFile)}>Download accounting file</button>
      </>}
    </div>
  </section>;
}
