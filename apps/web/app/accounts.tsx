"use client";

import { createClient, type Session } from "@supabase/supabase-js";
import { useEffect, useState, type FormEvent } from "react";
import { json, type Workspace } from "./domain";
import { Dialog, Notice } from "./ui";

const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
const key = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;
const supabase = url && key ? createClient(url, key, {auth: {flowType: "pkce"}}) : null;
export const accountsAvailable = !!supabase;

type SavedWorkspace = Omit<Workspace, "token">;
const selectedWorkspace = "receiptor.account.workspace";
export const accountToken = (workspaceId: string, session: Session) => `Receiptor ${workspaceId}:${session.access_token}`;
export const accountWorkspace = (workspace?: Workspace | null) => !!workspace?.token.startsWith("Receiptor ");
export const accountWorkspaces = (session: Session) => json<SavedWorkspace[]>("/api/accounts/workspaces", session.access_token);
export const restoreAccountWorkspace = async (session: Session) => {
  const id = localStorage.getItem(selectedWorkspace);
  if (!id) return null;
  const choices = await accountWorkspaces(session);
  const saved = choices.find(item => item.id === id);
  return saved ? {...saved, token: accountToken(saved.id, session)} : null;
};
export function rememberAccountWorkspace(id: string | null) {
  try {
    if (id) localStorage.setItem(selectedWorkspace, id);
    else localStorage.removeItem(selectedWorkspace);
  } catch { /* A storage restriction only disables workspace restoration. */ }
}

export function useAccount() {
  const [session, setSession] = useState<Session | null>(null);
  const [recovering, setRecovering] = useState(false);
  useEffect(() => {
    const subscription = supabase?.auth.onAuthStateChange((event, next) => {
      setSession(next);
      if (event === "PASSWORD_RECOVERY") setRecovering(true);
      if (event === "SIGNED_OUT") setRecovering(false);
    }).data.subscription;
    return () => subscription?.unsubscribe();
  }, []);
  return {session, recovering, setRecovering};
}

export function AccountPanel({session, workspace, recovering, finishRecovery, open, close, start, invitation, joined}: {
  session: Session | null; workspace: Workspace | null; recovering: boolean; finishRecovery: () => void;
  open: (workspace: Workspace) => void; close: () => void; start: () => void;
  invitation: string | null; joined: (groupId: string) => void;
}) {
  const [mode, setMode] = useState<"login" | "register" | "forgot">("login");
  const [workspaces, setWorkspaces] = useState<SavedWorkspace[]>([]);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const access = session?.access_token;
  useEffect(() => {
    if (!access) return;
    let active = true;
    void json<SavedWorkspace[]>("/api/accounts/workspaces", access).then(items => {
      if (active) setWorkspaces(items);
    }).catch(err => { if (active) setError(err.message); });
    return () => { active = false; };
  }, [access]);

  async function run(action: () => Promise<void>) {
    setError(""); setMessage(""); setBusy(true);
    try { await action(); }
    catch (err) { setError(err instanceof Error ? err.message : "Account request failed."); }
    finally { setBusy(false); }
  }
  function choose(selected: SavedWorkspace) {
    if (!session) return;
    rememberAccountWorkspace(selected.id);
    open({...selected, token: accountToken(selected.id, session)});
  }
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!supabase) return;
    const auth = supabase.auth;
    const data = new FormData(event.currentTarget);
    const email = String(data.get("email") ?? "");
    const password = String(data.get("password") ?? "");
    const redirectTo = window.location.origin + "/";
    await run(async () => {
      if (recovering) {
        const result = await auth.updateUser({password});
        if (result.error) throw result.error;
        finishRecovery();
        setMessage("Password updated.");
      } else if (mode === "forgot") {
        const result = await auth.resetPasswordForEmail(email, {redirectTo});
        if (result.error) throw result.error;
        setMessage("If this email has an account, check your inbox for a recovery link.");
      } else if (mode === "register") {
        const result = await auth.signUp({email, password, options: {emailRedirectTo: redirectTo}});
        if (result.error) throw result.error;
        if (!result.data.session) setMessage("Check your inbox to confirm your email.");
      } else {
        const result = await auth.signInWithPassword({email, password});
        if (result.error) throw result.error;
      }
    });
  }
  const title = recovering ? "Set a new password" : session ? "Account" : {login: "Sign in", register: "Create account", forgot: "Recover account"}[mode];
  return <Dialog title={title} onClose={close}>
    <div className="stack">
      {error && <Notice>{error}</Notice>}{message && <Notice tone="note">{message}</Notice>}
      {invitation && <Notice tone="note">{session && accountWorkspace(workspace)
        ? "You have a group invitation."
        : "Sign in and open a saved workspace to accept your group invitation."}</Notice>}
      {session && !recovering ? <>
        {invitation && accountWorkspace(workspace) && <button className="button primary" disabled={busy}
          onClick={() => void run(async () => {
            const group = await json<{id: string}>("/api/group-invitations/accept", session.access_token, {
              method: "POST", body: JSON.stringify({token: invitation}),
            });
            joined(group.id);
          })}>Accept group invitation</button>}
        <form className="stack" onSubmit={event => {
          event.preventDefault();
          const name = String(new FormData(event.currentTarget).get("name")).trim();
          void run(async () => {
            const result = await supabase!.auth.updateUser({data: {display_name: name}});
            if (result.error) throw result.error;
            setMessage("Profile saved.");
          });
        }}>
          <p>{session.user.email}</p>
          <label>Receiptor account ID<input readOnly value={session.user.id} onFocus={event => event.target.select()}/></label>
          <label>Display name<input name="name" maxLength={60} defaultValue={typeof session.user.user_metadata.display_name === "string" ? session.user.user_metadata.display_name : ""}/></label>
          <button className="button secondary" disabled={busy}>Save profile</button>
        </form>
        <h3>Saved workspaces</h3>
        {workspaces.length ? <div className="stack">{workspaces.map(item =>
          <button className="button secondary" key={item.id} onClick={() => choose(item)}>{item.name}</button>)}</div>
          : <p>Save a guest workspace to open it on other devices.</p>}
        {workspace && !workspace.demo && !accountWorkspace(workspace) &&
          <button className="button primary" disabled={busy} onClick={() => void run(async () => {
            const claimed = await json<SavedWorkspace>("/api/accounts/workspaces/claim", session.access_token, {
              method: "POST", body: JSON.stringify({workspace_id: workspace.id, guest_token: workspace.token}),
            });
            choose(claimed);
          })}>Save this guest workspace to my account</button>}
        {!workspace && <button className="button secondary" onClick={start}>Start a workspace</button>}
        <button className="button secondary" disabled={busy} onClick={() => void run(async () => {
          const result = await supabase!.auth.signOut();
          if (result.error) throw result.error;
          close();
        })}>Sign out</button>
      </> : <>
        <form className="stack" onSubmit={submit}>
          {!recovering && <label>Email<input name="email" type="email" autoComplete="email" required /></label>}
          {(recovering || mode !== "forgot") && <label>Password<input name="password" type="password" required
            minLength={recovering || mode === "register" ? 8 : undefined}
            autoComplete={mode === "login" && !recovering ? "current-password" : "new-password"}/></label>}
          <button className="button primary" disabled={busy}>{recovering ? "Update password" : mode === "forgot" ? "Send recovery link" : title}</button>
        </form>
        {!recovering && <div className="inline-actions">
          {mode !== "login" && <button className="text-button" onClick={() => {setMode("login"); setError(""); setMessage("");}}>Sign in</button>}
          {mode === "login" && <>
            <button className="text-button" onClick={() => {setMode("register"); setError(""); setMessage("");}}>Create account</button>
            <button className="text-button" onClick={() => {setMode("forgot"); setError(""); setMessage("");}}>Forgot password</button>
            {process.env.NEXT_PUBLIC_SUPABASE_GOOGLE === "true" &&
              <button className="button secondary" disabled={busy} onClick={() => void run(async () => {
                const result = await supabase!.auth.signInWithOAuth({provider: "google", options: {redirectTo: window.location.origin + "/"}});
                if (result.error) throw result.error;
              })}>Continue with Google</button>}
          </>}
        </div>}
      </>}
    </div>
  </Dialog>;
}
