import clsx from "clsx";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArchiveRestore, Download, Plus, Trash2, Upload } from "lucide-react";
import { api, Backup, download, Mail, Notice } from "../lib/api";
import { useAuth, useToast } from "../lib/app";
import { Accent, Mode, theme } from "../lib/theme";
import { Button, Field, Input, Select, Sheet, Spinner } from "./ui";

type Cur = Record<string, Record<string, [string, number][]>>;

/** course structure per programme: semester -> [course, credits]; the programme's course list comes from here */
export function Curricula({ value, admin }: { value: Cur; admin: boolean }) {
  const toast = useToast();
  const qc = useQueryClient();
  const [cur, setCur] = useState<Cur>(value);
  const [prog, setProg] = useState(Object.keys(value)[0] || "");
  const [newProg, setNewProg] = useState("");
  const [dirty, setDirty] = useState(false);
  useEffect(() => { setCur(value); setDirty(false); if (!value[prog]) setProg(Object.keys(value)[0] || ""); }, [value]); // eslint-disable-line
  const save = useMutation({
    mutationFn: () => api("/api/settings", { method: "PUT", json: { curricula: clean(cur) } }),
    onSuccess: () => { toast("ok", "Course structure saved. Check the Courses tab to see what each course gets."); setDirty(false); qc.invalidateQueries(); },
    onError: (e: Error) => toast("bad", e.message),
  });
  const edit = (fn: (c: Cur) => void) => { const c: Cur = JSON.parse(JSON.stringify(cur)); fn(c); setCur(c); setDirty(true); };
  const sems = prog && cur[prog] ? Object.keys(cur[prog]).sort((a, b) => +a - +b) : [];
  return (
    <Sheet title="Course structure" className="xl:col-span-2" aside={admin && dirty &&
      <div className="flex gap-2"><Button size="sm" onClick={() => { setCur(value); setDirty(false); }}>Discard</Button>
        <Button size="sm" variant="primary" onClick={() => save.mutate()} disabled={save.isPending}>Save course structure</Button></div>}>
      <p className="mb-4 max-w-[90ch] text-sm text-ink-2">
        Programmes listed here take their course list from this structure instead of the load sheet; hours and faculty still come from the
        load sheet when a course matches, and credits fill any gap (4 or 3 credits: 3 lectures and a lab; 2: a lecture and a lab; 1: a lab;
        0: not on the grid). Name electives "Department Elective-I", "Department Elective-II" and so on.
      </p>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        {Object.keys(cur).map((p) => (
          <button key={p} onClick={() => setProg(p)} aria-pressed={p === prog}
            className={clsx("h-8 rounded-md border px-3 text-[13px] font-medium", p === prog ? "shine border-transparent font-semibold" : "border-grid-strong text-ink-2")}>{p}</button>
        ))}
        {admin && (
          <form className="flex gap-1.5" onSubmit={(e) => { e.preventDefault(); const n = newProg.trim(); if (!n || cur[n]) return;
            edit((c) => { c[n] = { "1": [] }; }); setProg(n); setNewProg(""); }}>
            <Input value={newProg} onChange={(e) => setNewProg(e.target.value)} placeholder="Programme name as in the load sheet" className="h-8 w-64" />
            <Button size="sm" type="submit"><Plus size={14} />Add programme</Button>
          </form>
        )}
      </div>
      {!prog ? <p className="text-sm text-ink-3">No programme uses a course structure. Every course comes from the load sheet.</p> : (
        <>
          <div className="grid gap-4 md:grid-cols-2 2xl:grid-cols-3">
            {sems.map((sem) => (
              <div key={sem} className="rounded-md border border-grid">
                <div className="flex items-center justify-between border-b border-grid px-3 py-2">
                  <span className="wide text-[14px] font-semibold">Semester {sem}</span>
                  <span className="text-xs text-ink-3">{cur[prog][sem].reduce((a, c) => a + Number(c[1] || 0), 0)} credits</span>
                </div>
                <ul className="divide-y divide-grid">
                  {cur[prog][sem].map(([name, cr], i) => (
                    <li key={i} className="flex items-center gap-2 px-3 py-1.5">
                      <Input aria-label="Course" disabled={!admin} value={name} className="h-8 min-w-0 flex-1"
                        onChange={(e) => edit((c) => { c[prog][sem][i][0] = e.target.value; })} />
                      <Input aria-label="Credits" disabled={!admin} type="number" min={0} max={20} value={cr} className="h-8 w-16 shrink-0"
                        onChange={(e) => edit((c) => { c[prog][sem][i][1] = Number(e.target.value); })} />
                      {admin && <Button size="sm" variant="ghost" aria-label={`Remove ${name}`} onClick={() => edit((c) => { c[prog][sem].splice(i, 1); })}><Trash2 size={13} /></Button>}
                    </li>
                  ))}
                </ul>
                {admin && (
                  <div className="flex justify-between px-3 py-2">
                    <Button size="sm" variant="ghost" onClick={() => edit((c) => { c[prog][sem].push(["", 3]); })}><Plus size={13} />Course</Button>
                    {!cur[prog][sem].length && <Button size="sm" variant="ghost" onClick={() => edit((c) => { delete c[prog][sem]; })}>Remove semester</Button>}
                  </div>
                )}
              </div>
            ))}
          </div>
          {admin && (
            <div className="mt-4 flex flex-wrap gap-2">
              <Button size="sm" onClick={() => edit((c) => { const n = String(Math.max(0, ...Object.keys(c[prog]).map(Number)) + 1); c[prog][n] = []; })}><Plus size={14} />Semester</Button>
              <Button size="sm" variant="danger" onClick={() => { if (confirm(`Stop using a course structure for ${prog}? Its courses then come from the load sheet.`)) {
                edit((c) => { delete c[prog]; }); setProg(Object.keys(cur).find((p) => p !== prog) || ""); } }}>Remove {prog}</Button>
            </div>
          )}
        </>
      )}
    </Sheet>
  );
}

function clean(c: Cur): Cur {
  const out: Cur = {};
  for (const [p, sems] of Object.entries(c)) {
    out[p] = {};
    for (const [s, list] of Object.entries(sems)) out[p][s] = list.filter(([n]) => n.trim()).map(([n, cr]) => [n.trim(), Number(cr) || 0]);
  }
  return out;
}

// ---------------------------------------------------------------- email
export function Email() {
  const toast = useToast();
  const qc = useQueryClient();
  const m = useQuery({ queryKey: ["mail"], queryFn: () => api<Mail>("/api/mail") });
  const out = useQuery({ queryKey: ["notifications"], queryFn: () => api<Notice[]>("/api/notifications?limit=12"), refetchInterval: 8000 });
  const [f, setF] = useState<Record<string, any> | null>(null);
  const [to, setTo] = useState("");
  useEffect(() => { if (m.data && !f) setF({ ...m.data, password: "", also: (m.data.also_notify || []).join(", ") }); }, [m.data]); // eslint-disable-line
  const save = useMutation({
    mutationFn: () => api("/api/mail", { method: "PUT", json: { host: f!.host, port: Number(f!.port), user: f!.user, password: f!.password, sender: f!.sender,
      security: f!.security, also_notify: String(f!.also).split(/[,\s]+/).filter(Boolean) } }),
    onSuccess: () => { toast("ok", "Email settings saved."); qc.invalidateQueries({ queryKey: ["mail"] }); setF((x) => ({ ...x!, password: "" })); },
    onError: (e: Error) => toast("bad", e.message),
  });
  const test = useMutation({
    mutationFn: () => api<{ message: string }>("/api/mail/test", { method: "POST", json: { to } }),
    onSuccess: (r) => { toast("ok", r.message); qc.invalidateQueries({ queryKey: ["notifications"] }); },
    onError: (e: Error) => { toast("bad", e.message); qc.invalidateQueries({ queryKey: ["notifications"] }); },
  });
  if (!f || !m.data) return <Sheet title="Email"><Spinner /></Sheet>;
  const env = new Set(m.data.from_environment);
  const set = (k: string, v: any) => setF({ ...f, [k]: v });
  return (
    <Sheet title="Email" aside={<span className={clsx("text-sm", m.data.configured ? "text-ok" : "text-ink-3")}>{m.data.configured ? "Ready" : "Not set up"}</span>}>
      <p className="mb-4 text-sm text-ink-2">When you publish a timetable, everyone with an email address gets a message with their own week and a calendar file.
        Use the college's SMTP server, or a Gmail account with an app password (smtp.gmail.com, port 587).</p>
      <form className="grid gap-4 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
        <Field label="SMTP server"><Input value={f.host} disabled={env.has("host")} onChange={(e) => set("host", e.target.value)} placeholder="smtp.gmail.com" /></Field>
        <div className="grid grid-cols-[1fr_1.4fr] gap-3">
          <Field label="Port"><Input type="number" value={f.port} disabled={env.has("port")} onChange={(e) => set("port", e.target.value)} /></Field>
          <Field label="Security"><Select value={f.security} disabled={env.has("security")} onChange={(e) => set("security", e.target.value)}>
            <option value="starttls">STARTTLS (587)</option><option value="ssl">SSL (465)</option><option value="none">None</option></Select></Field>
        </div>
        <Field label="Username"><Input value={f.user} disabled={env.has("user")} onChange={(e) => set("user", e.target.value)} autoComplete="off" /></Field>
        <Field label="Password" hint={m.data.password_set ? "Saved. Leave empty to keep it." : undefined}>
          <Input type="password" value={f.password} disabled={env.has("password")} onChange={(e) => set("password", e.target.value)} autoComplete="new-password" placeholder={m.data.password_set ? "••••••••" : ""} />
        </Field>
        <Field label="Sender address"><Input value={f.sender} disabled={env.has("sender")} onChange={(e) => set("sender", e.target.value)} placeholder="timetable@college.edu" /></Field>
        <Field label="Also tell" hint="Addresses without an account, e.g. the HoDs. Separate with commas.">
          <Input value={f.also} onChange={(e) => set("also", e.target.value)} />
        </Field>
        {env.size > 0 && <p className="text-xs text-ink-3 sm:col-span-2">Greyed fields are set on the server (TT_SMTP_*) and can't be changed here.</p>}
        <div className="flex flex-wrap items-end gap-2 sm:col-span-2">
          <Button type="submit" variant="primary" disabled={save.isPending}>Save email settings</Button>
          <Input type="email" value={to} onChange={(e) => setTo(e.target.value)} placeholder="send a test to…" className="w-56" />
          <Button type="button" disabled={!to || test.isPending || !m.data.configured} onClick={() => test.mutate()}>Send test</Button>
        </div>
      </form>
      {!!out.data?.length && (
        <div className="mt-5">
          <div className="mb-2 text-[13px] font-medium text-ink-2">Recent emails</div>
          <ul className="divide-y divide-grid text-sm">
            {out.data.map((n) => (
              <li key={n.id} className="flex flex-wrap items-baseline justify-between gap-2 py-1.5">
                <span className="min-w-0 truncate">{n.to}</span>
                <span className={clsx("text-xs", n.status === "sent" ? "text-ok" : n.status === "failed" ? "text-bad" : "text-ink-3")} title={n.error}>
                  {n.status}{n.error && n.status !== "sent" ? `: ${n.error.slice(0, 60)}` : ""}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Sheet>
  );
}

// ---------------------------------------------------------------- backups
export function Backups() {
  const toast = useToast();
  const qc = useQueryClient();
  const { authOn } = useAuth();
  const file = useRef<HTMLInputElement>(null);
  const b = useQuery({ queryKey: ["backups"], queryFn: () => api<{ backups: Backup[]; every_hours: number; keep: number; folder: string | null }>("/api/backups") });
  const refresh = () => qc.invalidateQueries({ queryKey: ["backups"] });
  const make = useMutation({
    mutationFn: () => api<Backup>("/api/backups", { method: "POST", json: { reason: "manual" } }),
    onSuccess: () => { toast("ok", "Backup made."); refresh(); }, onError: (e: Error) => toast("bad", e.message),
  });
  const restored = (r: { restored: string; safety_backup: string }) => {
    toast("ok", `Restored. The state just before was saved as ${r.safety_backup}.`);
    qc.invalidateQueries();
  };
  const restore = useMutation({
    mutationFn: (name: string) => api<{ restored: string; safety_backup: string }>(`/api/backups/${name}/restore`, { method: "POST" }),
    onSuccess: restored, onError: (e: Error) => toast("bad", e.message),
  });
  const upload = useMutation({
    mutationFn: (f: File) => { const fd = new FormData(); fd.append("file", f); return api<{ restored: string; safety_backup: string }>("/api/backups/restore-upload", { method: "POST", body: fd }); },
    onSuccess: restored, onError: (e: Error) => toast("bad", e.message),
  });
  const del = useMutation({
    mutationFn: (name: string) => api(`/api/backups/${name}`, { method: "DELETE" }),
    onSuccess: refresh, onError: (e: Error) => toast("bad", e.message),
  });
  const d = b.data;
  return (
    <Sheet title="Backups" aside={
      <div className="flex gap-2">
        <Button size="sm" onClick={() => file.current?.click()} disabled={upload.isPending}><Upload size={14} />Restore from a file</Button>
        <Button size="sm" variant="primary" onClick={() => make.mutate()} disabled={make.isPending}>Back up now</Button>
        <input ref={file} type="file" accept=".zip" className="hidden" onChange={(e) => {
          const f = e.target.files?.[0]; e.target.value = "";
          if (f && confirm(`Replace everything with ${f.name}? The current state is backed up first.`)) upload.mutate(f); }} />
      </div>}>
      <p className="mb-3 text-sm text-ink-2">
        A backup holds every run, fix, setting, user and uploaded file. {d && (d.every_hours > 0 ? `One is made automatically every ${d.every_hours} hours` : "Automatic backups are off")}
        {d ? `, and the newest ${d.keep} are kept. ` : ". "}Download one to move everything to another computer.
        {d?.folder && <span className="block text-xs text-ink-3">Stored in {d.folder}</span>}
      </p>
      {!d ? <Spinner /> : !d.backups.length ? <p className="text-sm text-ink-3">No backups yet.</p> : (
        <ul className="max-h-[320px] divide-y divide-grid overflow-y-auto">
          {d.backups.map((x) => (
            <li key={x.name} className="flex flex-wrap items-center justify-between gap-2 py-2">
              <div className="min-w-0">
                <div className="text-sm font-medium">{x.created ? new Date(x.created).toLocaleString() : x.name}</div>
                <div className="text-xs text-ink-3">{x.reason.replace(/-/g, " ")} · {x.runs ?? "?"} runs · {(x.size / 1048576).toFixed(1)} MB</div>
              </div>
              <div className="flex gap-1">
                <Button size="sm" variant="ghost" aria-label="Download" onClick={() => download(`/api/backups/${x.name}/download`, authOn).catch((e) => toast("bad", e.message))}><Download size={14} /></Button>
                <Button size="sm" variant="ghost" aria-label="Restore" onClick={() => confirm(`Go back to ${x.created ? new Date(x.created).toLocaleString() : x.name}? The current state is backed up first.`) && restore.mutate(x.name)}><ArchiveRestore size={14} /></Button>
                <Button size="sm" variant="ghost" aria-label="Delete" onClick={() => confirm("Delete this backup?") && del.mutate(x.name)}><Trash2 size={14} /></Button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Sheet>
  );
}

// ---------------------------------------------------------------- appearance
export function Appearance() {
  const [mode, setMode] = useState<Mode>(theme.mode());
  const [acc, setAcc] = useState<Accent>(theme.accent());
  const modes: [Mode, string][] = [["light", "Light"], ["dark", "Dark"], ["system", "Same as this device"]];
  const accents: [Accent, string, string][] = [["orange", "Orange", "#ff4d1a"], ["blue", "Blue", "#2b59ff"]];
  return (
    <Sheet title="Appearance" className="xl:col-span-2">
      <div className="flex flex-wrap items-start gap-10">
        <div>
          <div className="label mb-3">Mode</div>
          <div className="flex flex-wrap gap-2">
            {modes.map(([m, l]) => (
              <button key={m} onClick={() => { theme.setMode(m); setMode(m); }} aria-pressed={mode === m}
                className={clsx("flex items-center gap-3 rounded-2xl border p-2 pr-4 text-sm font-medium transition-colors", mode === m ? "border-ink" : "border-grid hover:border-grid-strong")}>
                <span className={clsx("grid h-10 w-14 grid-cols-2 gap-0.5 overflow-hidden rounded-lg border border-grid p-1",
                  m === "dark" ? "bg-[#0b0c10]" : m === "light" ? "bg-[#f2f3f7]" : "bg-[linear-gradient(90deg,#f2f3f7_50%,#0b0c10_50%)]")}>
                  <i className="rounded-sm bg-signal/80" /><i className={clsx("rounded-sm", m === "dark" ? "bg-white/20" : "bg-black/10")} />
                </span>
                {l}
              </button>
            ))}
          </div>
        </div>
        <div>
          <div className="label mb-3">Theme colour</div>
          <div className="flex gap-2">
            {accents.map(([a, l, c]) => (
              <button key={a} onClick={() => { theme.setAccent(a); setAcc(a); }} aria-pressed={acc === a}
                className={clsx("flex items-center gap-2.5 rounded-full border py-2 pl-2 pr-4 text-sm font-medium", acc === a ? "border-ink" : "border-grid hover:border-grid-strong")}>
                <span className="size-6 rounded-full" style={{ background: c }} />{l}
              </button>
            ))}
          </div>
        </div>
        <p className="max-w-[34ch] self-end text-xs text-ink-3">Saved in this browser. Everyone can pick their own.</p>
      </div>
    </Sheet>
  );
}
