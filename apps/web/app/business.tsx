"use client";

import { useEffect, useState, type FormEvent } from "react";
import { categories, currencyText, download, json, type Row, type Workspace } from "./domain";
import { Empty, Notice, Spinner } from "./ui";

type Policy = {category_limits?: Record<string, string>; restricted?: string[]; receipt_required?: boolean; finance_threshold?: string | null};
type Business = {id: string; name: string; role: string; currency: string; policy: Policy};
type Claim = {id: string; mine: boolean; state: string; purpose: string; revision: number; receipt_id?: string;
  financial: {amount?: string; merchant?: string; verification?: string; policy_issues?: string[]};
  history: {action: string; detail: string; created: string; actor: string}[]};
type Role = {user_id: string; role: string};
const label = (value: string) => value.replaceAll("_", " ").replace(/^./, letter => letter.toUpperCase());

export function Businesses({workspace, rows}: {workspace: Workspace; rows: Row[]}) {
  const [items, setItems] = useState<Business[]>();
  const [selected, setSelected] = useState("");
  const [error, setError] = useState("");
  const prefix = `/api/workspaces/${workspace.id}/businesses`;
  const token = workspace.token;
  useEffect(() => {
    const abort = new AbortController();
    void json<Business[]>(prefix, token, {signal:abort.signal}).then(setItems)
      .catch(err => {if (!abort.signal.aborted) setError(err.message);});
    return () => abort.abort();
  }, [prefix, token]);
  const business = items?.find(item => item.id === selected) ?? items?.[0];
  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const name = new FormData(event.currentTarget).get("name");
    setError("");
    try {
      const created = await json<Business>(prefix, token, {method:"POST", body:JSON.stringify({name})});
      setItems(previous => [...(previous ?? []).filter(item => item.id !== created.id), created]);
      setSelected(created.id);
    } catch (err) {setError(err instanceof Error ? err.message : "Could not create business.");}
  }
  return <div className="stack">
    {error && <Notice>{error}</Notice>}
    {!items ? <Spinner label="Loading business access…"/> : <section className="panel">
      <div className="panel-head"><div><h2>Business workspaces</h2><p>Submit expense claims and record approval decisions.</p></div></div>
      <div className="extension-body stack">
        {business && <label>Business<select value={business.id} onChange={event => setSelected(event.target.value)}>
          {items.map(item => <option key={item.id} value={item.id}>{item.name} · {label(item.role)}</option>)}
        </select></label>}
        {!items.some(item => item.role === "admin") && <form className="inline-actions" onSubmit={event => void create(event)}>
          <label>New business name<input name="name" maxLength={60} required/></label>
          <button className="button secondary">Create business</button>
        </form>}
      </div>
    </section>}
    {business && <BusinessDetail key={business.id} business={business} token={token} endpoint={`${prefix}/${business.id}`} rows={rows}/>}
  </div>;
}

function BusinessDetail({business, token, endpoint, rows}: {
  business: Business; token: string; endpoint: string; rows: Row[];
}) {
  const [claims, setClaims] = useState<Claim[]>();
  const [members, setMembers] = useState<Role[]>([]);
  const [comments, setComments] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const admin = business.role === "admin";
  const receipts = rows.filter(row => row.currency === business.currency && Number(row.total) > 0 && row.job.state === "done");
  useEffect(() => {
    const abort = new AbortController();
    const get = <T,>(name: string) => json<T>(`${endpoint}/${name}`, token, {signal:abort.signal});
    void get<Claim[]>("claims").then(setClaims).catch(err => {if (!abort.signal.aborted) setError(err.message);});
    if (admin) void get<Role[]>("members").then(setMembers).catch(err => {if (!abort.signal.aborted) setError(err.message);});
    return () => abort.abort();
  }, [endpoint, token, admin]);
  async function run(operation: () => Promise<void>, confirmation: string) {
    setBusy(true); setError(""); setMessage("");
    try {await operation(); setMessage(confirmation);}
    catch (err) {setError(err instanceof Error ? err.message : "Could not save changes.");}
    finally {setBusy(false);}
  }
  const post = (path: string, body: object, method = "POST") => json(`${endpoint}/${path}`, token, {method, body:JSON.stringify(body)});
  const refresh = async () => setClaims(await json<Claim[]>(endpoint + "/claims", token));

  return <div className="stack">
    {error && <Notice>{error}</Notice>}{message && <Notice tone="note">{message}</Notice>}
    {admin && <section className="panel">
      <div className="panel-head"><div><h2>Expense policy and roles</h2><p>Limits are recorded in {business.currency}.</p></div></div>
      <div className="extension-body stack">
        <form className="stack" onSubmit={event => {
          event.preventDefault();
          const data = new FormData(event.currentTarget);
          const category_limits = Object.fromEntries(categories.flatMap(category => {
            const raw = String(data.get(category) ?? "").trim();
            return raw ? [[category, raw]] : [];
          }));
          void run(async () => {
            await post("policy", {category_limits, restricted:data.getAll("restricted"), receipt_required:data.has("receipt"),
              finance_threshold:String(data.get("finance") ?? "").trim() || null}, "PATCH");
          }, "Policy saved.");
        }}>
          <div className="extension-fields">
            {categories.map(category => <div className="stack" key={category}>
              <label>{label(category)} limit<input name={category} inputMode="decimal" defaultValue={business.policy.category_limits?.[category]}/></label>
              <label className="check-label"><input type="checkbox" name="restricted" value={category} defaultChecked={business.policy.restricted?.includes(category)}/> Restrict {category}</label>
            </div>)}
          </div>
          <label>Finance review at or above<input name="finance" inputMode="decimal" defaultValue={business.policy.finance_threshold ?? ""}/></label>
          <label className="check-label"><input type="checkbox" name="receipt" defaultChecked={business.policy.receipt_required ?? true}/> Require an uploaded receipt</label>
          <button className="button secondary" disabled={busy}>Save policy</button>
        </form>
        <form className="inline-actions" onSubmit={event => {
          event.preventDefault();
          const data = new FormData(event.currentTarget);
          void run(async () => {
            await post("members", {user_id:data.get("user_id"), role:data.get("role")});
            setMembers(await json<Role[]>(endpoint + "/members", token));
          }, "Role saved.");
        }}>
          <label>Colleague’s Receiptor account ID<input name="user_id" required minLength={36} maxLength={36}/></label>
          <label>Role<select name="role"><option value="employee">Employee</option><option value="manager">Manager</option><option value="finance">Finance reviewer</option></select></label>
          <button className="button secondary" disabled={busy}>Assign role</button>
        </form>
        {members.map(member => <p key={member.user_id}>{member.user_id} · {label(member.role)}</p>)}
      </div>
    </section>}
    <section className="panel">
      <div className="panel-head"><div><h2>Expense claims</h2><p>Attach a receipt from your workspace.</p></div></div>
      <div className="extension-body stack">
        {receipts.length > 0 && <form className="stack" onSubmit={event => {
          event.preventDefault();
          const data = new FormData(event.currentTarget);
          void run(async () => {await post("claims", Object.fromEntries(data)); await refresh();}, "Claim saved.");
        }}>
          <label>Receipt<select name="receipt_id" required><option value="">Select a receipt</option>
            {receipts.map(row => <option key={row.id} value={row.id}>{row.merchant || row.filename} · {currencyText(row.total,row.currency)}</option>)}
          </select></label>
          <label>Business purpose<input name="purpose" minLength={3} maxLength={400} required/></label>
          <button className="button secondary" disabled={busy}>Save draft or update rejected claim</button>
        </form>}
        {!claims ? <Spinner label="Loading claims…"/> : claims.length === 0 ? <Empty title="No claims yet" message="Drafts and decisions will appear here."/> : claims.map(claim => {
          const canReview = !claim.mine && claim.state === `${business.role}_review`;
          const actions = claim.mine ? (["draft","rejected"].includes(claim.state) ? ["submit"] : []) :
            canReview ? ["approve","reject"] : business.role === "finance" && claim.state === "approved" ? ["reimburse"] : [];
          return <article key={claim.id} className="panel extension-body stack">
            <div className="inline-actions"><strong>{claim.purpose}</strong><span>{label(claim.state)}</span></div>
            {claim.financial.amount && <p>{claim.financial.merchant} · {currencyText(claim.financial.amount, business.currency)} · {label(claim.financial.verification ?? "pending")}
              {" · "}{claim.financial.policy_issues?.length ? "Policy exception" : "Policy passed"}</p>}
            {!!claim.financial.policy_issues?.length && <ul>{claim.financial.policy_issues.map(problem => <li key={problem}>{problem}</li>)}</ul>}
            <button className="text-button" onClick={() => void run(
              () => download(`${endpoint}/claims/${claim.id}/evidence`, token, "claim-evidence"),
              "Evidence downloaded.",
            )}>Download supporting document</button>
            {!!claim.history.length && <details><summary>Approval history</summary>
              <ul>{claim.history.map((item, index) => <li key={index}>{label(item.action)} · {new Date(item.created).toLocaleString()} {item.detail}</li>)}</ul>
            </details>}
            {!!actions.length && <div className="stack">
              {actions[0] !== "submit" && <label>{actions[0] === "reimburse" ? "Reimbursement reference" : "Reviewer comment"}
                <input maxLength={400} value={comments[claim.id] ?? ""} onChange={event => setComments(value => ({...value, [claim.id]:event.target.value}))}/></label>}
              <div className="inline-actions">{actions.map(action => <button key={action} className="button secondary" disabled={busy} onClick={() => void run(async () => {
                await post(`claims/${claim.id}/decision`, {action, revision:claim.revision, comment:comments[claim.id] ?? ""});
                await refresh();
              }, "Claim decision saved.")}>{action === "reimburse" ? "Record reimbursement" : label(action)}</button>)}</div>
            </div>}
          </article>;
        })}
      </div>
    </section>
  </div>;
}
