"use client";

import { ArrowDownToLine, ArrowRight, ArrowUpRight, CircleDollarSign, Users } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { currencies, currencyText, download, json, type Workspace } from "./domain";
import { Empty, Notice, Spinner } from "./ui";

type GroupItem = {id: string; name: string; currency: string; participants: number};
type Person = {id: string; name: string};
type Receipt = {id: string; merchant: string; total: string; date: string};
type Item = {description: string; amount: string; participants: string[]};
type Split = {receipt_id: string; amount: string; paid: Record<string,string>; shares: Record<string,string>; unfunded: string; method: string; items?: Item[]; item_adjustment?: string | null};
type Transfer = {id: string; sender: string | null; receiver: string | null; kind: string; amount: string; date: string; status: string; note: string; evidence_id?: string};
type Balance = Record<"net" | "paid" | "owes" | "contributed" | "sent" | "received" | "reimbursed" | "returned", string>;
type Group = Omit<GroupItem, "participants"> & {
  participants: Person[]; participant_id?: string | null; revision: number; fingerprint: string; allocated_total: string; unfunded: string; stale: string[];
  balances: Record<string, Balance>; fund: Record<"contributions" | "spent" | "returned" | "reimbursed" | "remaining", string>;
  suggestions: Pick<Transfer, "sender" | "receiver" | "amount">[]; transfers: Transfer[]; eligible_receipts: Receipt[];
  allocations: (Split & {merchant: string; date: string; stale: boolean; own_receipt?: boolean})[];
};

const readError = (error: unknown) => error instanceof Error ? error.message : "The operation could not be completed.";
const readable = (value: string) => value.replaceAll("_", " ");
const requestKey = () => crypto.randomUUID();

function SplitEditor({group, source, endpoint, token, close, changed}: {
  group: Group; source?: Group["allocations"][number]; endpoint: string; token: string; close: () => void; changed: () => Promise<void>;
}) {
  const editor = useRef<HTMLElement>(null);
  useEffect(() => {
    editor.current?.scrollIntoView({block: "start"});
    editor.current?.focus({preventScroll: true});
  }, []);
  const [receipt, setReceipt] = useState(source?.receipt_id ?? "");
  const [amount, setAmount] = useState(source?.amount ?? "");
  const [method, setMethod] = useState(source?.method ?? "equal");
  const [included, setIncluded] = useState(new Set(source ? Object.keys(source.shares) : group.participants.map(person => person.id)));
  const [shares, setShares] = useState<Record<string,string>>(source?.method === "exact" ? source.shares : {});
  const [items, setItems] = useState<Item[]>(source?.items ?? []);
  const [paid, setPaid] = useState<Record<string,string>>(source?.paid ?? {});
  const [preview, setPreview] = useState<Split>();
  const [waiting, setWaiting] = useState(false);
  const [error, setError] = useState("");
  const [key, setKey] = useState("");
  const people = payingPeople(group);
  function changedForm() {setPreview(undefined); setKey(""); setError("");}

  async function submit(event: FormEvent, isPreview: boolean) {
    event.preventDefault();
    setWaiting(true); setError("");
    const mutation = key || requestKey();
    setKey(mutation);
    try {
      const result = await json<Split>(`${endpoint}/allocations`, token, {method: "POST", body: JSON.stringify({
        revision: group.revision, request_key: mutation, preview: isPreview, receipt_id: receipt, amount, method,
        shares: Object.fromEntries([...included].map(person => [person, method === "equal" ? "1" : shares[person] || "0"])),
        items: method === "items" ? items : [],
        paid: Object.fromEntries(Object.entries(paid).filter(([,value]) => value.trim() !== "")),
      })});
      if (isPreview) setPreview(result);
      else {await changed(); close();}
    } catch (err) {setError(readError(err));}
    finally {setWaiting(false);}
  }

  return <section className="panel split-editor" aria-label="Bill splitting editor" tabIndex={-1} ref={editor}>
    <div className="panel-head"><div><h2>Split a verified bill</h2><p>Allocate the full amount or only the portion shared by this group.</p></div><Users size={19}/></div>
    <form className="extension-body stack" onSubmit={event => void submit(event, true)} onChange={changedForm}>
      <div className="extension-fields">
        <label>Verified receipt<select required value={receipt} disabled={!!source} onChange={event => {
          setReceipt(event.target.value);
          setAmount(group.eligible_receipts.find(item => item.id === event.target.value)?.total ?? "");
        }}><option value="">Choose a receipt</option>{group.eligible_receipts.map(item =>
          <option key={item.id} value={item.id}>{item.merchant} · {currencyText(item.total, group.currency)} · {item.date}</option>)}
          {source && !group.eligible_receipts.some(item => item.id === source.receipt_id) && <option value={source.receipt_id}>{source.merchant}</option>}
        </select></label>
        <label>Amount to split ({group.currency})<input inputMode="decimal" required value={amount} onChange={event => setAmount(event.target.value)}/></label>
        <label>Split method<select value={method} onChange={event => setMethod(event.target.value)}>
          <option value="equal">Equal shares</option><option value="exact">Exact amounts</option><option value="percentage">Percentages</option><option value="weighted">Weighted shares</option><option value="items">Receipt items</option>
        </select></label>
      </div>
      {method === "items" && <div className="stack">
        <h3>Receipt items</h3><p>Assign each item. Taxes, fees or discounts included in the receipt total are reflected in the proportional adjustment.</p>
        {items.map((item, index) => {
          function edit(next: Item) {setItems(items.map((current, position) => position === index ? next : current));changedForm();}
          return <div className="extension-record" key={index}>
            <div className="extension-fields">
              <label>Item {index + 1} description<input required maxLength={120} value={item.description} onChange={event => edit({...item,description:event.target.value})}/></label>
              <label>Item {index + 1} amount<input required inputMode="decimal" value={item.amount} onChange={event => edit({...item,amount:event.target.value})}/></label>
            </div>
            <div className="inline-actions">{group.participants.map(person => <label key={person.id}>
              <input type="checkbox" checked={item.participants.includes(person.id)} onChange={event => edit({
                ...item, participants:event.target.checked ? [...item.participants,person.id] : item.participants.filter(id => id !== person.id),
              })}/> {person.name}</label>)}
              <button type="button" className="text-button" onClick={() => {setItems(items.filter((_,position) => position !== index));changedForm();}}>Remove item</button>
            </div>
          </div>;
        })}
        <div><button type="button" className="button secondary" disabled={items.length >= 30} onClick={() => {setItems([...items,{description:"",amount:"",participants:[]}]);changedForm();}}>Add receipt item</button></div>
      </div>}
      <div className="table-scroll"><table className="data-table allocation-table"><thead><tr><th>Participant</th><th>Include</th><th>{method === "percentage" ? "Share (%)" : method === "weighted" ? "Weight" : "Owed share"}</th><th>Paid ({group.currency})</th></tr></thead>
        <tbody>{people.map(person => {
          const isFund = person.id === "fund";
          return <tr key={person.id}><th scope="row">{person.name}</th>
            <td>{!isFund && method !== "items" && <input type="checkbox" aria-label={`Include ${person.name}`} checked={included.has(person.id)} onChange={event => {
              const next = new Set(included); if (event.target.checked) next.add(person.id); else next.delete(person.id); setIncluded(next);
            }}/>}</td>
            <td>{isFund || method === "items" ? "—" : method === "equal" ? "Equal" :
              <input inputMode="decimal" aria-label={`Share for ${person.name}`} disabled={!included.has(person.id)} value={shares[person.id] ?? ""} onChange={event => setShares({...shares,[person.id]:event.target.value})}/>}</td>
            <td><input inputMode="decimal" aria-label={`Paid by ${person.name}`} value={paid[person.id] ?? ""} placeholder="0" onChange={event => setPaid({...paid,[person.id]:event.target.value})}/></td>
          </tr>;
        })}</tbody></table></div>
      {error && <Notice>{error}</Notice>}
      {preview && <div className="split-preview">
        <h3>Allocation preview</h3>
        <div className="split-preview-grid">{group.participants.filter(person => person.id in preview.shares || person.id in preview.paid).map(person => <div key={person.id}>
          <strong>{person.name}</strong><span>Owes {currencyText(preview.shares[person.id] ?? null, group.currency)}</span>
          <span>Paid {currencyText(preview.paid[person.id] ?? null, group.currency)}</span>
        </div>)}</div>
        <p>Unfunded amount {currencyText(preview.unfunded, group.currency)}</p>
        {preview.item_adjustment && <p>Proportional invoice adjustment {currencyText(preview.item_adjustment, group.currency)}</p>}
      </div>}
      <div className="inline-actions">
        <button className="button secondary" disabled={waiting || !group.eligible_receipts.length || !receipt}>Preview split</button>
        <button type="button" className="button primary" disabled={waiting || !preview} onClick={event => void submit(event, false)}>Save allocation</button>
        <button type="button" className="text-button" onClick={close}>Close editor</button>
      </div>
    </form>
  </section>;
}

function payingPeople(group: Group) {
  return [...group.participants, {id: "fund", name: "Group fund"}];
}

function GroupTransfers({group, endpoint, token, changed}: {
  group: Group; endpoint: string; token: string; changed: () => Promise<void>;
}) {
  const [kind, setKind] = useState("settlement");
  const [sender, setSender] = useState(group.participant_id ?? "");
  const [receiver, setReceiver] = useState("");
  const [amount, setAmount] = useState("");
  const [date, setDate] = useState(() => new Date().toLocaleDateString("sv-SE"));
  const [status, setStatus] = useState(group.participant_id ? "pending" : "confirmed");
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [waiting, setWaiting] = useState(false);
  const [key, setKey] = useState("");

  async function save(path: string, body: object) {
    setWaiting(true); setError("");
    try {
      await json(path, token, {method: "POST", body: JSON.stringify({revision: group.revision, request_key: requestKey(), ...body})});
      await changed();
      return true;
    } catch (err) {setError(readError(err)); return false;}
    finally {setWaiting(false);}
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    const mutation = key || requestKey();
    setKey(mutation);
    const done = await save(`${endpoint}/transfers`, {
      kind, sender: ["settlement", "contribution"].includes(kind) ? sender : null,
      receiver: kind === "contribution" ? null : receiver, amount, date, status, note, request_key: mutation,
    });
    if (done) {setAmount(""); setNote(""); setKey("");}
  }

  const personName = (id: string | null) => group.participants.find(person => person.id === id)?.name ?? "Group fund";
  return <section className="panel">
    <div className="panel-head"><div><h2>Settlements and shared funds</h2><p>Record payments you made outside Receiptor.</p></div><CircleDollarSign size={19}/></div>
    <div className="extension-body stack">
      {!!group.suggestions.length && <div className="source-list">Suggested settlements
        {group.suggestions.filter(item => !group.participant_id || group.participant_id === item.sender).map(item => <button key={`${item.sender}-${item.receiver}`} className="button secondary small" onClick={() => {
          setKind("settlement"); setSender(item.sender ?? ""); setReceiver(item.receiver ?? ""); setAmount(item.amount); setKey("");
        }}>{personName(item.sender)} <ArrowRight size={13}/> {personName(item.receiver)} · {currencyText(item.amount, group.currency)}</button>)}
      </div>}
      <form className="stack" onSubmit={event => void submit(event)} onChange={() => setKey("")}>
        <div className="extension-fields">
          <label>Transfer type<select value={kind} onChange={event => setKind(event.target.value)}>
            <option value="settlement">Settlement</option><option value="contribution">Advance contribution</option>
            {!group.participant_id && <><option value="fund_return">Return unused funds</option><option value="reimbursement">Fund reimbursement</option></>}
          </select></label>
          {["settlement","contribution"].includes(kind) && <label>Sender<select required disabled={!!group.participant_id} value={sender} onChange={event => setSender(event.target.value)}>
            <option value="">Select participant</option>{group.participants.map(person => <option key={person.id} value={person.id}>{person.name}</option>)}
          </select></label>}
          {kind !== "contribution" && <label>Receiver<select required value={receiver} onChange={event => setReceiver(event.target.value)}>
            <option value="">Select participant</option>{group.participants.map(person => <option key={person.id} value={person.id}>{person.name}</option>)}
          </select></label>}
          <label>Amount ({group.currency})<input required inputMode="decimal" value={amount} onChange={event => setAmount(event.target.value)}/></label>
          <label>Date<input type="date" required value={date} onChange={event => setDate(event.target.value)}/></label>
          <label>Status<select disabled={!!group.participant_id} value={status} onChange={event => setStatus(event.target.value)}><option value="confirmed">Confirmed</option><option value="pending">Pending</option></select></label>
          <label>Note<input maxLength={180} value={note} onChange={event => setNote(event.target.value)}/></label>
        </div>
        {error && <Notice>{error}</Notice>}
        <div><button className="button primary" disabled={waiting}>{group.participant_id ? "Propose transfer" : "Record transfer"}</button></div>
      </form>
      {!!group.transfers.length && <div className="table-scroll"><table className="data-table"><thead><tr><th>Date</th><th>Type</th><th>Transfer</th><th>Amount</th><th>Status</th><th>Actions</th></tr></thead>
        <tbody>{group.transfers.map(item => <tr key={item.id}><td>{item.date}</td><td>{readable(item.kind)}</td><td>{personName(item.sender)} → {personName(item.receiver)}{item.note && <small>{item.note}</small>}</td><td>{currencyText(item.amount, group.currency)}</td><td>{item.status}</td>
          <td>{!group.participant_id && item.status === "pending" && <button className="text-button" disabled={waiting} onClick={() => void save(`${endpoint}/transfers/${item.id}/decision`, {action:"confirm"})}>Confirm</button>}
            {!group.participant_id && item.status !== "reversed" && <button className="text-button" disabled={waiting} onClick={() => void save(`${endpoint}/transfers/${item.id}/decision`, {action:"reverse"})}>Reverse</button>}</td></tr>)}</tbody>
      </table></div>}
    </div>
  </section>;
}

export function Groups({workspace, open, initialGroup}: {workspace: Workspace; open: (id: string) => void; initialGroup?: string}) {
  const [groups, setGroups] = useState<GroupItem[]>();
  const [selected, setSelected] = useState(initialGroup ?? "");
  const [detail, setDetail] = useState<Group>();
  const [revision, setRevision] = useState(0);
  const [creating, setCreating] = useState(false);
  const [name, setName] = useState("");
  const [members, setMembers] = useState("");
  const [currency, setCurrency] = useState(workspace.reporting_currency);
  const [editor, setEditor] = useState<string | null>(null);
  const [remove, setRemove] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const prefix = `/api/workspaces/${workspace.id}/groups`;
  const endpoint = `${prefix}/${selected}`;

  useEffect(() => {
    const controller = new AbortController();
    json<GroupItem[]>(prefix, workspace.token, {signal: controller.signal}).then(setGroups).catch(err => {
      if (!controller.signal.aborted) setError(readError(err));
    });
    return () => controller.abort();
  }, [prefix, workspace.token, revision]);
  useEffect(() => {
    if (!selected) return;
    const controller = new AbortController();
    json<Group>(endpoint, workspace.token, {signal: controller.signal}).then(setDetail).catch(err => {
      if (!controller.signal.aborted) setError(readError(err));
    });
    return () => controller.abort();
  }, [selected, endpoint, workspace.token]);

  const group = detail?.id === selected ? detail : undefined;
  const refresh = async () => setDetail(await json<Group>(endpoint, workspace.token));

  async function create(event: FormEvent) {
    event.preventDefault(); setBusy(true); setError("");
    try {
      const {id} = await json<{id:string}>(prefix, workspace.token, {method:"POST", body:JSON.stringify({
        name, currency, participants:members.split(/,|\n/).map(person => person.trim()).filter(Boolean),
      })});
      setGroups(await json<GroupItem[]>(prefix, workspace.token));
      setSelected(id); setCreating(false); setName(""); setMembers("");
    } catch (err) {setError(readError(err));}
    finally {setBusy(false);}
  }

  async function removeAllocation() {
    if (!group || !remove) return;
    setBusy(true); setError("");
    try {
      await json(`${endpoint}/allocations/${remove}`, workspace.token, {method:"DELETE", body:JSON.stringify({
        revision:group.revision, request_key:requestKey(),
      })});
      setRemove(null); setEditor(null);
      await refresh();
    } catch (err) {setError(readError(err));}
    finally {setBusy(false);}
  }

  async function exportGroup(format: "csv" | "pdf") {
    setError("");
    try {await download(`${endpoint}/export?format=${format}`, workspace.token, `receiptor-group.${format}`);}
    catch (err) {setError(readError(err));}
  }

  if (workspace.demo) return <Empty title="Start a workspace to split receipts" message="Groups use verified receipts from your own workspace."/>;
  return <div className="stack">
    {error && <Notice>{error}</Notice>}
    <section className="panel"><div className="panel-head"><div><h2>Your groups</h2><p>Split expenses and track what each participant owes.</p></div>
      <button className="button primary small" onClick={() => setCreating(!creating)}>{creating ? "Close form" : "New group"}</button></div>
      <div className="extension-body stack">
        {creating && <form className="stack" onSubmit={event => void create(event)}>
          <div className="extension-fields">
            <label>Group name<input required value={name} maxLength={60} onChange={event => setName(event.target.value)}/></label>
            <label>Participant names, separated by commas<input required value={members} onChange={event => setMembers(event.target.value)}/></label>
            <label>Group currency<select value={currency} onChange={event => setCurrency(event.target.value)}>{currencies.map(code => <option key={code}>{code}</option>)}</select></label>
          </div><div><button className="button primary" disabled={busy}>Create group</button></div>
        </form>}
        {!groups ? <Spinner label="Loading groups…"/> : groups.length ? <label className="extension-filter">Open group<select value={selected} onChange={event => {
          setSelected(event.target.value); setEditor(null); setRemove(null); setError("");
        }}><option value="">Select a group</option>{groups.map(item => <option key={item.id} value={item.id}>{item.name} · {item.currency}</option>)}</select></label> :
          !creating && <Empty title="No groups yet" message="Create a group to split verified expenses among participants."/>}
      </div>
    </section>
    {selected && !group && !error && <Spinner label="Loading group balances…"/>}
    {group && <>
      {workspace.token.startsWith("Receiptor ") && <GroupMembership key={group.id} group={group} endpoint={endpoint}
        token={workspace.token} changed={async () => {await refresh(); setRevision(current => current + 1);}}
        leave={() => {setRevision(current => current + 1); setSelected(""); setDetail(undefined);}}/>}
      {group.participant_id && <Notice tone="note">Your balance: {currencyText(group.balances[group.participant_id].net, group.currency)}</Notice>}
      {!!group.stale.length && <Notice tone="note">Review changed receipt allocations before confirming new settlements.</Notice>}
      <section className="panel">
        <div className="panel-head"><div><h2>{group.name}</h2><p>Recorded amounts in {group.currency}</p></div>
          <div className="inline-actions"><button className="button secondary small" onClick={() => void exportGroup("csv")}><ArrowDownToLine size={14}/> Group CSV</button>
            <button className="button secondary small" onClick={() => void exportGroup("pdf")}><ArrowDownToLine size={14}/> Group PDF</button></div></div>
        <div className="group-metrics">
          {[["Allocated expenses",group.allocated_total],["Unfunded",group.unfunded],["Funds remaining",group.fund.remaining]].map(([label, value]) =>
            <div key={label}><span>{label}</span><strong className="tabular">{currencyText(value, group.currency)}</strong></div>)}
        </div>
        <div className="table-scroll"><table className="data-table"><thead><tr><th>Participant</th><th>Paid to merchants</th><th>Owed share</th><th>Advanced to fund</th><th>Outstanding</th></tr></thead>
          <tbody>{group.participants.map(person => {
            const balance = group.balances[person.id];
            return <tr key={person.id}><td>{person.name}</td>{[balance.paid,balance.owes,balance.contributed].map((value, index) => <td className="tabular" key={index}>{currencyText(value, group.currency)}</td>)}
              <td className="tabular"><strong>{currencyText(balance.net, group.currency)}</strong><small>{Number(balance.net) > 0 ? "Receives" : Number(balance.net) < 0 ? "Owes" : "Settled"}</small></td></tr>;
          })}</tbody></table></div>
      </section>
      <section className="panel">
        <div className="panel-head"><div><h2>Receipt allocations</h2><p>Use verified receipts in {group.currency}.</p></div>
          <button className="button primary small" disabled={!group.eligible_receipts.length} onClick={() => setEditor("")}>Split a receipt</button></div>
        {group.allocations.length ? <div className="table-scroll"><table className="data-table"><thead><tr><th>Expense</th><th>Allocated</th><th>Unfunded</th><th>Method</th><th>Action</th></tr></thead>
          <tbody>{group.allocations.map(item => <tr key={item.receipt_id}><td>{item.own_receipt === false ? item.merchant : <button className="text-button" onClick={() => open(item.receipt_id)}>{item.merchant} <ArrowUpRight size={13}/></button>}<small>{item.date}</small></td>
            <td>{currencyText(item.amount, group.currency)}</td><td>{currencyText(item.unfunded, group.currency)}</td><td>{item.stale ? "Review required" : item.method}</td>
            <td><div className="inline-actions">{item.own_receipt !== false && <button className="text-button" onClick={() => setEditor(item.receipt_id)}>Edit split</button>}
              {(!group.participant_id || item.own_receipt !== false) && <button className="text-button" onClick={() => setRemove(item.receipt_id)}>Remove allocation</button>}</div></td></tr>)}</tbody></table></div> :
          <Empty title="No allocated receipts" message="Choose a verified receipt to work out each participant’s share."/>}
      </section>
      {remove && <Notice tone="note"><strong>Remove this shared allocation?</strong><p>The original receipt stays in your expense ledger. Recorded transfers stay in the group history.</p>
        <div className="inline-actions"><button className="button secondary" onClick={() => setRemove(null)}>Cancel</button>
          <button className="button destructive" disabled={busy} onClick={() => void removeAllocation()}>Confirm removal</button></div></Notice>}
      {editor !== null && <SplitEditor key={`${group.id}:${editor}`} group={group} endpoint={endpoint} token={workspace.token} source={group.allocations.find(item => item.receipt_id === editor)} changed={refresh} close={() => setEditor(null)}/>}
      <GroupTransfers key={group.id} group={group} endpoint={endpoint} token={workspace.token} changed={refresh}/>
    </>}
  </div>;
}


type Membership = {linked: string[]; invitations: {id: string; participant_id: string; expires: number}[]};

function GroupMembership({group, token, endpoint, changed, leave}: {
  group: Group; token: string; endpoint: string; changed: () => Promise<void>; leave: () => void;
}) {
  const [info, setInfo] = useState<Membership>();
  const [name, setName] = useState(group.name);
  const [participant, setParticipant] = useState("");
  const [inviteUrl, setInviteUrl] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirmLeave, setConfirmLeave] = useState(false);
  const member = !!group.participant_id;
  useEffect(() => {
    if (member) return;
    const controller = new AbortController();
    void json<Membership>(endpoint + "/members", token, {signal:controller.signal}).then(setInfo)
      .catch(err => { if (!controller.signal.aborted) setError(readError(err)); });
    return () => controller.abort();
  }, [endpoint, token, member]);
  async function run(action: () => Promise<void>) {
    setBusy(true); setError("");
    try { await action(); }
    catch (err) { setError(readError(err)); }
    finally { setBusy(false); }
  }
  const update = async () => setInfo(await json<Membership>(endpoint + "/members", token));
  return <section className="panel">
    <div className="panel-head"><div><h2>Group access</h2><p>{member ? "You joined as a participant." : "Give a participant access to this group."}</p></div></div>
    <div className="extension-body stack">
      {error && <Notice>{error}</Notice>}
      {member ? <div className="inline-actions">
        {confirmLeave && <span>Your recorded allocations and balances stay in the group.</span>}
        <button className="button secondary" disabled={busy} onClick={() => {
          if (!confirmLeave) {setConfirmLeave(true); return;}
          void run(async () => {await json(`/api/group-memberships/${group.id}`, token, {method:"DELETE"}); leave();});
        }}>{confirmLeave ? "Confirm leaving group" : "Leave group"}</button>
      </div> : <>
        <form className="inline-actions" onSubmit={event => {
          event.preventDefault();
          void run(async () => {await json(endpoint, token, {method:"PATCH", body:JSON.stringify({name})}); await changed();});
        }}>
          <label>Group name<input required maxLength={60} value={name} onChange={event => setName(event.target.value)}/></label>
          <button className="button secondary" disabled={busy || name.trim() === group.name}>Save name</button>
        </form>
        {info && <>
          <form className="inline-actions" onSubmit={event => {
            event.preventDefault();
            void run(async () => {
              const invite = await json<{token: string}>(endpoint + "/invitations", token, {method:"POST", body:JSON.stringify({participant_id: participant})});
              setInviteUrl(`${window.location.origin}/#group-invite=${invite.token}`);
              await update();
            });
          }}>
            <label>Participant to invite<select required value={participant} onChange={event => setParticipant(event.target.value)}>
              <option value="">Select a participant</option>
              {group.participants.filter(person => !info.linked.includes(person.id)).map(person => <option key={person.id} value={person.id}>{person.name}</option>)}
            </select></label>
            <button className="button secondary" disabled={busy || !participant}>Create invitation</button>
          </form>
          {inviteUrl && <label>Invitation link · expires in 24 hours<input readOnly value={inviteUrl} onFocus={event => event.target.select()}/></label>}
          {group.participants.map(person => {
            const invitation = info.invitations.find(item => item.participant_id === person.id);
            const joined = info.linked.includes(person.id);
            if (!joined && !invitation) return null;
            return <div key={person.id} className="inline-actions"><span>{person.name} · {joined ? "Joined" : "Invited"}</span>
              <button className="text-button" disabled={busy} onClick={() => void run(async () => {
                await json(endpoint + (invitation ? `/invitations/${invitation.id}` : `/members/${person.id}`), token, {method:"DELETE"});
                setInviteUrl(""); await update();
              })}>{invitation ? "Revoke invitation" : "Remove access"}</button></div>;
          })}
        </>}
      </>}
    </div>
  </section>;
}
