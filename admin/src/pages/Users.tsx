import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BellOff, Pencil, Trash2 } from "lucide-react";
import { api, UserRec } from "../lib/api";
import { useAuth, useToast } from "../lib/app";
import { Button, Drawer, Empty, Field, Input, PageHead, Select, Sheet, Spinner, Table } from "../components/ui";

const ROLE_TEXT: Record<string, string> = { admin: "Uploads, generates, edits and publishes", dean: "Sees every teacher's free or busy status", faculty: "Sees the published timetable", student: "Sees the published timetable" };
const BLANK = { username: "", password: "", role: "faculty", email: "", faculty_name: "", division: "", notify: true };

/** names for the "whose timetable" pickers: faculty from the data, divisions from the cohorts */
function useNames() {
  const fac = useQuery({ queryKey: ["faculty"], queryFn: () => api<{ name: string }[]>("/api/faculty"), retry: false });
  const div = useQuery({ queryKey: ["divisions"], queryFn: () => api<{ cohort: string; divisions: number }[]>("/api/divisions"), retry: false });
  const divisions = (div.data || []).flatMap((c) => Array.from({ length: c.divisions }, (_, i) => `${c.cohort} Div ${String.fromCharCode(65 + i)}`));
  return { faculty: (fac.data || []).map((f) => f.name), divisions };
}

function Lists() {
  const n = useNames();
  return (
    <>
      <datalist id="faculty-names">{n.faculty.map((f) => <option key={f} value={f} />)}</datalist>
      <datalist id="division-names">{n.divisions.map((d) => <option key={d} value={d} />)}</datalist>
    </>
  );
}

function PersonFields({ f, set }: { f: typeof BLANK; set: (p: Partial<typeof BLANK>) => void }) {
  return (
    <>
      <Field label="Email" hint="They get an email with their own week whenever a timetable is published.">
        <Input type="email" value={f.email} onChange={(e) => set({ email: e.target.value })} autoComplete="off" placeholder="name@nmims.edu" />
      </Field>
      {f.role !== "student" ? (
        <Field label="Their name in the load sheet" hint="Optional. Puts their own timetable in the email.">
          <Input list="faculty-names" value={f.faculty_name} onChange={(e) => set({ faculty_name: e.target.value })} />
        </Field>
      ) : (
        <Field label="Their class" hint="Optional. Puts their class timetable in the email.">
          <Input list="division-names" value={f.division} onChange={(e) => set({ division: e.target.value })} placeholder="CSBS S5 Div A" />
        </Field>
      )}
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={f.notify} onChange={(e) => set({ notify: e.target.checked })} className="size-4 accent-[var(--acc)]" />
        Email them when a timetable is published
      </label>
    </>
  );
}

export default function Users() {
  const { authOn, me } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const users = useQuery({ queryKey: ["users"], queryFn: () => api<UserRec[]>("/api/users"), enabled: authOn });
  const [form, setForm] = useState(BLANK);
  const [edit, setEdit] = useState<(typeof BLANK & { username: string }) | null>(null);
  const add = useMutation({
    mutationFn: () => api("/api/users", { method: "POST", json: { ...form, email: form.email || null, faculty_name: form.faculty_name || null, division: form.division || null } }),
    onSuccess: () => { toast("ok", `${form.username} can now sign in.`); setForm(BLANK); qc.invalidateQueries({ queryKey: ["users"] }); },
    onError: (e: Error) => toast("bad", e.message),
  });
  const save = useMutation({
    mutationFn: () => api(`/api/users/${encodeURIComponent(edit!.username)}`, { method: "PATCH", json: {
      role: edit!.role, email: edit!.email, faculty_name: edit!.faculty_name, division: edit!.division, notify: edit!.notify } }),
    onSuccess: () => { toast("ok", "Saved."); setEdit(null); qc.invalidateQueries({ queryKey: ["users"] }); },
    onError: (e: Error) => toast("bad", e.message),
  });
  const del = useMutation({
    mutationFn: (u: string) => api(`/api/users/${encodeURIComponent(u)}`, { method: "DELETE" }),
    onSuccess: () => { toast("info", "User removed."); qc.invalidateQueries({ queryKey: ["users"] }); },
    onError: (e: Error) => toast("bad", e.message),
  });
  if (!authOn) return (
    <>
      <PageHead title="Users" />
      <Empty title="Sign-in is off">This copy runs offline on one computer, so there are no accounts. Start it with <b>--auth</b> (or run the server version) to share it with faculty and students.</Empty>
    </>
  );
  return (
    <>
      <Lists />
      <PageHead title="Users" lead="Admins change and publish timetables. The dean sees which teachers are free or in class. Faculty and students see only the published one, and get an email when it changes." />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <Sheet pad={false}>
          {users.isLoading ? <div className="p-5"><Spinner /></div> : (
            <Table>
              <thead><tr><th>Username</th><th>Role</th><th>Email</th><th>Own timetable</th><th /></tr></thead>
              <tbody>
                {users.data?.map((u) => (
                  <tr key={u.id}>
                    <td className="font-medium">{u.username}{u.username === me?.username && <span className="ml-2 text-xs text-ink-3">you</span>}</td>
                    <td className="capitalize" title={ROLE_TEXT[u.role]}>{u.role}</td>
                    <td className="max-w-[220px] truncate text-ink-2">
                      <span className="inline-flex items-center gap-1.5">{u.email || "—"}{u.email && !u.notify && <BellOff size={13} aria-label="no emails" />}</span>
                    </td>
                    <td className="max-w-[200px] truncate text-ink-2">{u.faculty_name || u.division || "—"}</td>
                    <td className="whitespace-nowrap text-right">
                      <Button size="sm" variant="ghost" aria-label={`Edit ${u.username}`}
                        onClick={() => setEdit({ ...BLANK, username: u.username, role: u.role, email: u.email || "", faculty_name: u.faculty_name || "", division: u.division || "", notify: u.notify })}>
                        <Pencil size={14} />
                      </Button>
                      {u.username !== me?.username && (
                        <Button size="sm" variant="ghost" aria-label={`Remove ${u.username}`} onClick={() => confirm(`Remove ${u.username}?`) && del.mutate(u.username)}><Trash2 size={14} /></Button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </Table>
          )}
        </Sheet>
        <Sheet title="Add someone">
          <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); add.mutate(); }}>
            <Field label="Username"><Input required value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} autoComplete="off" /></Field>
            <Field label="Password" hint="At least 6 characters. They can change it after signing in.">
              <Input required minLength={6} type="password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} autoComplete="new-password" />
            </Field>
            <Field label="Role"><Select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
              <option value="faculty">Faculty</option><option value="student">Student</option><option value="dean">Dean</option><option value="admin">Admin</option></Select></Field>
            <PersonFields f={form} set={(p) => setForm({ ...form, ...p })} />
            <Button type="submit" variant="primary" disabled={add.isPending}>Add user</Button>
          </form>
        </Sheet>
        <ImportAccounts />
      </div>
      <Drawer open={!!edit} onClose={() => setEdit(null)} title={edit ? `Edit ${edit.username}` : ""}>
        {edit && (
          <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
            <Field label="Role"><Select value={edit.role} onChange={(e) => setEdit({ ...edit, role: e.target.value })}>
              <option value="faculty">Faculty</option><option value="student">Student</option><option value="dean">Dean</option><option value="admin">Admin</option></Select></Field>
            <PersonFields f={edit} set={(p) => setEdit({ ...edit, ...p })} />
            <Button type="submit" variant="primary" disabled={save.isPending}>Save</Button>
          </form>
        )}
      </Drawer>
    </>
  );
}


/** many students / teachers at once for the RAIDEN app: one row per person in an Excel or CSV sheet */
function ImportAccounts() {
  const toast = useToast();
  const qc = useQueryClient();
  const imp = useMutation({
    mutationFn: (f: File) => { const fd = new FormData(); fd.append("file", f); return api<{ added: number; updated: number; errors: string[] }>("/api/m/accounts/import", { method: "POST", body: fd }); },
    onSuccess: (r) => {
      toast(r.errors.length ? "bad" : "ok", `${r.added} added, ${r.updated} updated` + (r.errors.length ? ` · ${r.errors.length} rows skipped: ${r.errors.slice(0, 3).join("; ")}` : "."));
      qc.invalidateQueries({ queryKey: ["users"] });
    },
    onError: (e: Error) => toast("bad", e.message),
  });
  return (
    <Sheet title="Import for the RAIDEN app" className="lg:col-start-2">
      <p className="text-sm text-ink-2">One row per person: role (student / teacher / dean), login (SAP ID or college email), password, name, class,
        batch, electives (separated by ;) and, for teachers, their name as it appears in the load sheet. Existing logins are updated.</p>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <label className="inline-flex cursor-pointer items-center rounded-full bg-ink px-4 py-2 text-sm font-semibold text-paper">
          {imp.isPending ? "Importing…" : "Choose Excel or CSV"}
          <input type="file" accept=".xlsx,.csv" className="hidden" onChange={(e) => { const f = e.target.files?.[0]; if (f) imp.mutate(f); e.target.value = ""; }} />
        </label>
        <a className="text-sm font-semibold underline" href="/static/Raiden_accounts_template.xlsx" download>Template</a>
      </div>
    </Sheet>
  );
}
