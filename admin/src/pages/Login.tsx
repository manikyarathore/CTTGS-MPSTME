import { useState } from "react";
import { api } from "../lib/api";
import { useAuth } from "../lib/app";
import { Mark } from "../components/Shell";
import { Button, Field, Input } from "../components/ui";
import { DotField } from "../components/Dots";

export function Login() {
  const { login } = useAuth();
  const [u, setU] = useState("admin");
  const [p, setP] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <div className="grid min-h-full lg:grid-cols-[minmax(0,1.25fr)_minmax(380px,0.75fr)]">
      <section className="flex flex-col justify-between gap-6 p-6 md:p-10">
        <div className="label flex items-center gap-2"><Mark size={22} />MPSTME · timetable studio</div>
        <div className="grid items-center gap-6 xl:grid-cols-2">
          <div>
            <h1 className="display max-w-[12ch] text-[clamp(44px,5.6vw,92px)] leading-[0.92]">Scattered sessions, <em>one clean week.</em></h1>
            <p className="mt-4 max-w-[44ch] text-ink-2">Every class, faculty member, lab and classroom: clash-free, checked rule by rule, in minutes.</p>
          </div>
          <div className="h-[300px] overflow-hidden rounded-[24px] border border-grid bg-sheet xl:h-[460px]"><DotField caption /></div>
        </div>
        <span className="label">Odd and even term · offline or online</span>
      </section>
      <div className="flex items-center justify-center p-4 md:p-10">
      <form onSubmit={async (e) => { e.preventDefault(); setBusy(true); setErr(""); try { await login(u, p); } catch (x: any) { setErr(x.message); } finally { setBusy(false); } }}
        className="lit w-full max-w-[400px] border border-grid bg-sheet p-8">
        <span className="label">01 / Sign in</span>
        <h2 className="display mt-3 text-[34px] leading-none">Welcome back<span className="text-signal">.</span></h2>
        <p className="mt-2 text-sm text-ink-2">Sign in to plan the week for every class, lab and faculty member.</p>
        <div className="mt-7 space-y-4">
          <Field label="Username"><Input value={u} onChange={(e) => setU(e.target.value)} autoComplete="username" required /></Field>
          <Field label="Password"><Input type="password" value={p} onChange={(e) => setP(e.target.value)} autoComplete="current-password" required autoFocus /></Field>
          {err && <p role="alert" className="text-sm text-bad">{err}</p>}
          <Button type="submit" variant="primary" className="w-full" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</Button>
        </div>
      </form>
      </div>
    </div>
  );
}

export function ChangePassword() {
  const { me, refreshMe } = useAuth();
  const [p, setP] = useState("");
  const [err, setErr] = useState("");
  return (
    <div className="flex min-h-full items-center justify-center p-4">
      <form onSubmit={async (e) => { e.preventDefault(); try { await api(`/api/users/${encodeURIComponent(me!.username)}/password`, { method: "PUT", json: { password: p } }); await refreshMe(); } catch (x: any) { setErr(x.message); } }}
        className="lit w-full max-w-[400px] border border-grid bg-sheet p-8">
        <Mark size={32} />
        <h1 className="display mt-6 text-[26px] leading-tight">Choose a new password</h1>
        <p className="mt-2 text-sm text-ink-2">This account still uses the default password. Anyone on the network could sign in with it.</p>
        <div className="mt-6 space-y-4">
          <Field label="New password" hint="At least 6 characters."><Input type="password" minLength={6} value={p} onChange={(e) => setP(e.target.value)} autoComplete="new-password" required autoFocus /></Field>
          {err && <p role="alert" className="text-sm text-bad">{err}</p>}
          <Button type="submit" variant="primary" className="w-full">Save and continue</Button>
        </div>
      </form>
    </div>
  );
}
