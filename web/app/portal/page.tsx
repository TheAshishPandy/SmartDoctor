"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  Activity, ArrowUpRight, Bell, Bot, CalendarDays, CheckCircle2, ClipboardList,
  FileText, HeartPulse, LoaderCircle, RefreshCw, Search, ShieldCheck,
  Stethoscope, Users, UserRound, AlertCircle, Pill, Building2,
} from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { SessionControls } from "@/components/session-controls";

type Role = "patient" | "doctor" | "admin" | "receptionist";
type Entry = {
  id: string;
  resource_type: string;
  patient_id: string | null;
  data: Record<string, unknown>;
  status: string;
  created_at: string;
  updated_at: string;
};
type Patient = { id: string; display_label: string; email?: string | null; created_at: string };
type Dashboard = {
  role: Role;
  organization_id: string | null;
  generated_at: string;
  summary: {
    patients: number; appointments: number; upcoming_appointments: number;
    pending_appointments: number; records: number; active_medications: number;
    team_members: number; pending_reviews: number;
  };
  patients: Patient[];
  appointments: Entry[];
  records: Entry[];
  documents: { id: string; patient_id: string; filename: string; status: string; chunk_count: number; created_at: string; error?: string | null }[];
  front_desk: Entry[];
  team: { id: string; user_id: string; display_name: string; email?: string | null; role: string; status: string }[];
  audit: { id: string; action: string; actor: string; resource_type: string; resource_id: string; time: string; status: string }[];
};

const roleMeta: Record<Role, { label: string; subtitle: string; icon: typeof UserRound }> = {
  patient: { label: "Patient workspace", subtitle: "Your appointments, medical records and care information.", icon: HeartPulse },
  doctor: { label: "Doctor workspace", subtitle: "Your consent-authorized patients, schedule and clinical records.", icon: Stethoscope },
  admin: { label: "Clinic administration", subtitle: "Live clinic operations, team access and workspace activity.", icon: ShieldCheck },
  receptionist: { label: "Front desk workspace", subtitle: "Patient intake, appointment requests and check-in operations.", icon: Building2 },
};

function displayDate(value: unknown) {
  if (!value) return "Not scheduled";
  const date = new Date(String(value));
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString();
}
function text(value: unknown, fallback = "—") {
  return typeof value === "string" && value.trim() ? value : fallback;
}
function statusClass(value: string) {
  const normalized = value.toLowerCase();
  if (["confirmed", "completed", "active", "ready", "allowed"].includes(normalized)) return "border-emerald-200 bg-emerald-50 text-emerald-700";
  if (["pending", "requested", "processing", "review"].includes(normalized)) return "border-amber-200 bg-amber-50 text-amber-700";
  if (["cancelled", "archived", "failed", "denied", "revoked"].includes(normalized)) return "border-rose-200 bg-rose-50 text-rose-700";
  return "border-slate-200 bg-slate-50 text-slate-600";
}
function Status({ value }: { value: string }) {
  return <span className={"inline-flex rounded-full border px-2.5 py-1 text-xs font-medium " + statusClass(value)}>{value.replaceAll("_", " ")}</span>;
}
function Metric({ label, value, note, icon: Icon }: { label: string; value: number; note: string; icon: typeof Activity }) {
  return <article className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
    <div className="flex items-center justify-between gap-3 text-sm text-slate-500"><span>{label}</span><span className="rounded-xl bg-indigo-50 p-2 text-indigo-700"><Icon size={17}/></span></div>
    <div className="mt-3 text-3xl font-semibold tracking-tight text-slate-950">{value.toLocaleString()}</div>
    <p className="mt-1 text-xs text-slate-500">{note}</p>
  </article>;
}

export default function RoleDashboardPage() {
  const { user, loading } = useAuth();
  const router = useRouter();
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");

  const load = useCallback(async () => {
    setBusy(true);
    setError("");
    try {
      const response = await fetch("/api/backend/api/v1/workspace/dashboard", { cache: "no-store" });
      const data = await response.json().catch(() => null);
      if (!response.ok) throw new Error(data?.detail || "Unable to load your live workspace.");
      setDashboard(data as Dashboard);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to load your workspace.");
      setDashboard(null);
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    if (!loading && user?.role === "super_admin") router.replace("/portal/super-admin");
    else if (!loading && user) void load();
  }, [loading, user, load, router]);

  const role = (user?.role === "super_admin" ? "admin" : user?.role || "patient") as Role;
  const meta = roleMeta[role] || roleMeta.patient;
  const Icon = meta.icon;
  const patientsById = useMemo(() => new Map((dashboard?.patients || []).map(item => [item.id, item.display_label])), [dashboard]);
  const filteredPatients = useMemo(() => (dashboard?.patients || []).filter(patient =>
    (patient.display_label + " " + patient.id + " " + (patient.email || "")).toLowerCase().includes(query.toLowerCase())
  ), [dashboard, query]);
  const summary = dashboard?.summary;

  const metrics = role === "patient" ? [
    { label: "Upcoming appointments", value: summary?.upcoming_appointments || 0, note: "Based on your saved appointments", icon: CalendarDays },
    { label: "Medical records", value: summary?.records || 0, note: "Documents and care records", icon: FileText },
    { label: "Active medications", value: summary?.active_medications || 0, note: "From your medication records", icon: Pill },
    { label: "Appointments", value: summary?.appointments || 0, note: "All visible appointment entries", icon: Activity },
  ] : role === "doctor" ? [
    { label: "Assigned patients", value: summary?.patients || 0, note: "Active relationship and consent required", icon: Users },
    { label: "Appointments", value: summary?.appointments || 0, note: "Within your authorized patient panel", icon: CalendarDays },
    { label: "Records to review", value: summary?.pending_reviews || 0, note: "Pending clinical notes and results", icon: ClipboardList },
    { label: "Clinical records", value: summary?.records || 0, note: "Authorized patient records and documents", icon: FileText },
  ] : role === "admin" ? [
    { label: "Clinic patients", value: summary?.patients || 0, note: "Patients registered to your clinic", icon: Users },
    { label: "Team members", value: summary?.team_members || 0, note: "Clinic memberships", icon: Stethoscope },
    { label: "Appointments", value: summary?.appointments || 0, note: "Appointments and patient requests", icon: CalendarDays },
    { label: "Pending reviews", value: summary?.pending_reviews || 0, note: "Clinical records awaiting review", icon: ClipboardList },
  ] : [
    { label: "Patients", value: summary?.patients || 0, note: "Clinic patient directory", icon: Users },
    { label: "Appointments", value: summary?.appointments || 0, note: "Appointments and incoming requests", icon: CalendarDays },
    { label: "Awaiting action", value: summary?.pending_appointments || 0, note: "Requests and appointments pending", icon: AlertCircle },
    { label: "Check-ins / intake", value: dashboard?.front_desk.length || 0, note: "Front desk workflow records", icon: ClipboardList },
  ];

  const appointmentRows = dashboard?.appointments || [];
  const recordRows = dashboard?.records || [];
  const patientName = (id: string | null) => id ? patientsById.get(id) || "Authorized patient" : "Clinic-wide";

  if (loading || busy && !dashboard && !error) return <main className="min-h-screen bg-slate-50 p-8"><div className="mx-auto flex max-w-6xl items-center gap-3 text-sm text-slate-500"><LoaderCircle className="animate-spin" size={18}/> Loading your secure workspace…</div></main>;
  if (!user) return <main className="min-h-screen p-8"><h1 className="text-xl font-semibold">Sign in required</h1><Link href="/login" className="text-indigo-700">Go to sign in</Link></main>;

  return <main className="min-h-screen bg-[#f5f7fb] text-slate-900">
    <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur">
      <div className="mx-auto flex max-w-[1440px] items-center justify-between gap-4 px-5 py-3">
        <Link href="/portal" className="flex items-center gap-2.5 font-semibold tracking-tight"><span className="rounded-xl bg-indigo-600 p-2 text-white"><HeartPulse size={19}/></span>SmartDoctor</Link>
        <div className="flex items-center gap-4"><span className="hidden text-xs text-slate-500 sm:inline">{meta.label}</span><Link href="/portal/notifications" aria-label="Notifications" className="rounded-lg p-2 text-slate-500 hover:bg-slate-100"><Bell size={18}/></Link><Link href="/profile" aria-label="Profile" className="rounded-lg p-2 text-slate-500 hover:bg-slate-100"><UserRound size={18}/></Link><SessionControls/></div>
      </div>
    </header>
    <div className="mx-auto grid max-w-[1440px] gap-6 px-5 py-7 lg:grid-cols-[230px_minmax(0,1fr)]">
      <aside className="space-y-2">
        <div className="mb-4 rounded-2xl bg-gradient-to-br from-indigo-700 to-blue-600 p-4 text-white"><div className="mb-3 inline-flex rounded-xl bg-white/15 p-2"><Icon size={20}/></div><p className="text-xs uppercase tracking-wider text-indigo-100">{meta.label}</p><p className="mt-1 text-sm font-semibold">{user.display_name}</p></div>
        <p className="px-3 pb-1 text-[10px] font-semibold uppercase tracking-widest text-slate-400">Workspace</p>
        <Link href="/portal" className="flex items-center gap-3 rounded-xl bg-indigo-50 px-3 py-2.5 text-sm font-semibold text-indigo-700"><Activity size={16}/> Overview</Link>
        {role !== "patient" && <Link href="/portal/patients" className="flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm text-slate-600 hover:bg-white"><Users size={16}/> Patients</Link>}
        <Link href="/portal/appointments" className="flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm text-slate-600 hover:bg-white"><CalendarDays size={16}/> {role === "doctor" ? "My schedule" : "Appointments"}</Link>
        {(role === "patient" || role === "doctor") && <Link href="/portal/records" className="flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm text-slate-600 hover:bg-white"><FileText size={16}/> {role === "patient" ? "Medical records" : "Clinical records"}</Link>}
        {(role === "patient" || role === "doctor") && <Link href="/portal/chatbot" className="flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm text-slate-600 hover:bg-white"><Bot size={16}/> SmartAgent chatbot</Link>}
        {role === "admin" && <Link href="/portal/manage/team" className="flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm text-slate-600 hover:bg-white"><Building2 size={16}/> Team & access</Link>}
        {role === "admin" && <Link href="/portal/audit" className="flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm text-slate-600 hover:bg-white"><ShieldCheck size={16}/> Audit activity</Link>}
        {role === "admin" && <Link href="/portal/observability" className="flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm text-slate-600 hover:bg-white"><Activity size={16}/> Observability</Link>}
        <div className="my-3 border-t border-slate-200"/>
        {(role === "patient" || role === "doctor") && <Link href="/portal/knowledge" className="flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm text-slate-600 hover:bg-white"><ClipboardList size={16}/> Knowledge base</Link>}
        {(role === "patient" || role === "doctor" || role === "admin") && <Link href="/portal/reports" className="flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm text-slate-600 hover:bg-white"><Activity size={16}/> Reports</Link>}
        <Link href="/portal/settings" className="flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm text-slate-600 hover:bg-white"><ShieldCheck size={16}/> Settings</Link>
      </aside>

      <section className="min-w-0 space-y-6">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div><p className="text-xs font-semibold uppercase tracking-widest text-indigo-600">Your workspace</p><h1 className="mt-1 text-3xl font-semibold tracking-tight">Welcome, {user.display_name.split(" ")[0]}</h1><p className="mt-2 text-sm text-slate-500">{meta.subtitle}</p></div>
          <button type="button" onClick={() => void load()} disabled={busy} className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm font-semibold text-slate-700 shadow-sm hover:bg-slate-50 disabled:opacity-50"><RefreshCw size={15} className={busy ? "animate-spin" : ""}/> Refresh live data</button>
        </div>
        {error && <div role="alert" className="flex items-start gap-3 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800"><AlertCircle size={17} className="mt-0.5 shrink-0"/><div><b>Workspace data unavailable</b><p className="mt-1">{error}</p></div></div>}
        {!error && dashboard && <p className="text-xs text-slate-400">Live records · Updated {displayDate(dashboard.generated_at)}</p>}
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {metrics.map(item => <Metric key={item.label} {...item}/>)}
        </div>

        <div className="grid gap-5 xl:grid-cols-[minmax(0,1.5fr)_minmax(300px,1fr)]">
          <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
            <div className="flex items-center justify-between border-b border-slate-100 px-5 py-4"><div><h2 className="font-semibold">Appointments</h2><p className="mt-1 text-xs text-slate-500">Live appointment and request records</p></div><Link href="/portal/appointments" className="text-xs font-semibold text-indigo-700">Open schedule <ArrowUpRight size={13} className="inline"/></Link></div>
            {!appointmentRows.length ? <div className="p-8 text-center"><CalendarDays className="mx-auto mb-2 text-slate-300" size={26}/><p className="text-sm font-medium text-slate-700">No appointments yet</p><p className="mt-1 text-xs text-slate-500">New bookings will appear here when created.</p></div> : <div className="overflow-x-auto"><table className="w-full text-left text-sm"><thead className="bg-slate-50 text-[11px] uppercase tracking-wide text-slate-500"><tr><th className="px-5 py-3">Patient</th><th className="px-5 py-3">Visit</th><th className="px-5 py-3">Date</th><th className="px-5 py-3">Status</th></tr></thead><tbody>{appointmentRows.slice(0,7).map(item => <tr key={item.id} className="border-t border-slate-100"><td className="px-5 py-3 font-medium">{patientName(item.patient_id)}</td><td className="px-5 py-3 text-slate-600">{text(item.data.visit_type, item.resource_type.replaceAll("_", " "))}</td><td className="px-5 py-3 text-slate-600">{displayDate(item.data.scheduled_at || item.data.preferred_date)}</td><td className="px-5 py-3"><Status value={item.status}/></td></tr>)}</tbody></table></div>}
          </section>
          <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="flex items-center justify-between"><div><h2 className="font-semibold">Quick actions</h2><p className="mt-1 text-xs text-slate-500">Open a connected workspace module</p></div><CheckCircle2 size={18} className="text-emerald-600"/></div>
            <div className="mt-4 grid gap-2">
              {role === "patient" ? <><Link href="/portal/appointments" className="flex items-center justify-between rounded-xl border border-slate-200 p-3 text-sm hover:bg-slate-50"><span className="flex items-center gap-2"><CalendarDays size={16}/> Find a doctor / request visit</span><ArrowUpRight size={14}/></Link><Link href="/portal/records" className="flex items-center justify-between rounded-xl border border-slate-200 p-3 text-sm hover:bg-slate-50"><span className="flex items-center gap-2"><FileText size={16}/> View medical records</span><ArrowUpRight size={14}/></Link></> : role === "doctor" ? <><Link href="/portal/patients" className="flex items-center justify-between rounded-xl border border-slate-200 p-3 text-sm hover:bg-slate-50"><span className="flex items-center gap-2"><Users size={16}/> Assigned patient panel</span><ArrowUpRight size={14}/></Link><Link href="/portal/appointments" className="flex items-center justify-between rounded-xl border border-slate-200 p-3 text-sm hover:bg-slate-50"><span className="flex items-center gap-2"><CalendarDays size={16}/> Manage schedule</span><ArrowUpRight size={14}/></Link><Link href="/portal/records" className="flex items-center justify-between rounded-xl border border-slate-200 p-3 text-sm hover:bg-slate-50"><span className="flex items-center gap-2"><FileText size={16}/> Clinical documentation</span><ArrowUpRight size={14}/></Link></> : <><Link href="/portal/patients" className="flex items-center justify-between rounded-xl border border-slate-200 p-3 text-sm hover:bg-slate-50"><span className="flex items-center gap-2"><Users size={16}/> {role === "admin" ? "Clinic directory" : "Patient intake"}</span><ArrowUpRight size={14}/></Link><Link href="/portal/appointments" className="flex items-center justify-between rounded-xl border border-slate-200 p-3 text-sm hover:bg-slate-50"><span className="flex items-center gap-2"><CalendarDays size={16}/> {role === "admin" ? "Clinic operations" : "Front desk schedule"}</span><ArrowUpRight size={14}/></Link>{role === "admin" && <Link href="/portal/manage/team" className="flex items-center justify-between rounded-xl border border-slate-200 p-3 text-sm hover:bg-slate-50"><span className="flex items-center gap-2"><Building2 size={16}/> Manage clinic team</span><ArrowUpRight size={14}/></Link>}</>}
              {(role === "patient" || role === "doctor") && <Link href="/portal/chatbot" className="flex items-center justify-between rounded-xl border border-indigo-100 bg-indigo-50/60 p-3 text-sm text-indigo-800 hover:bg-indigo-50"><span className="flex items-center gap-2"><Bot size={16}/> Chat with SmartAgent</span><ArrowUpRight size={14}/></Link>}
            </div>
          </section>
        </div>

        <div className="grid gap-5 xl:grid-cols-2">
          <section className="rounded-2xl border border-slate-200 bg-white shadow-sm">
            <div className="flex items-center justify-between border-b border-slate-100 px-5 py-4"><div><h2 className="font-semibold">{role === "patient" ? "Your medical records" : "Recent clinical records"}</h2><p className="mt-1 text-xs text-slate-500">Records visible to your signed-in role</p></div><Link href="/portal/records" className="text-xs font-semibold text-indigo-700">View all</Link></div>
            {!recordRows.length && !(dashboard?.documents.length) ? <div className="p-7 text-center text-sm text-slate-500">No clinical records or documents are available yet.</div> : <div className="divide-y divide-slate-100">{recordRows.slice(0,5).map(item => <div key={item.id} className="flex items-center justify-between gap-3 px-5 py-3"><div className="min-w-0"><p className="truncate text-sm font-medium">{text(item.data.title || item.data.test_name || item.data.medication_name || item.data.name, item.resource_type.replaceAll("_", " "))}</p><p className="mt-1 text-xs text-slate-500">{patientName(item.patient_id)} · {displayDate(item.created_at)}</p></div><Status value={item.status}/></div>)}{(dashboard?.documents || []).slice(0,3).map(item => <div key={item.id} className="flex items-center justify-between gap-3 px-5 py-3"><div className="min-w-0"><p className="truncate text-sm font-medium">{item.filename}</p><p className="mt-1 text-xs text-slate-500">{patientName(item.patient_id)} · {item.chunk_count} indexed chunks</p></div><Status value={item.status}/></div>)}</div>}
          </section>

          <section className="rounded-2xl border border-slate-200 bg-white shadow-sm">
            <div className="flex items-center justify-between border-b border-slate-100 px-5 py-4"><div><h2 className="font-semibold">{role === "admin" ? "Clinic team" : role === "receptionist" ? "Front desk queue" : "Patient panel"}</h2><p className="mt-1 text-xs text-slate-500">{role === "admin" ? "Current organization memberships" : "Live data in your authorized scope"}</p></div>{role === "admin" && <Link href="/portal/manage/team" className="text-xs font-semibold text-indigo-700">Manage team</Link>}</div>
            {role === "admin" ? !dashboard?.team.length ? <div className="p-7 text-sm text-slate-500">No team memberships found.</div> : <div className="divide-y divide-slate-100">{dashboard.team.slice(0,6).map(member => <div key={member.id} className="flex items-center justify-between gap-3 px-5 py-3"><div><p className="text-sm font-medium">{member.display_name}</p><p className="text-xs text-slate-500">{member.email || member.user_id} · {member.role}</p></div><Status value={member.status}/></div>)}</div> : role === "receptionist" ? !dashboard?.front_desk.length ? <div className="p-7 text-sm text-slate-500">No intake or check-in activity.</div> : <div className="divide-y divide-slate-100">{dashboard.front_desk.slice(0,6).map(item => <div key={item.id} className="flex items-center justify-between gap-3 px-5 py-3"><div><p className="text-sm font-medium">{item.resource_type.replaceAll("_", " ")}</p><p className="text-xs text-slate-500">{patientName(item.patient_id)} · {displayDate(item.created_at)}</p></div><Status value={item.status}/></div>)}</div> : !dashboard?.patients.length ? <div className="p-7 text-sm text-slate-500">{role === "doctor" ? "No patients are currently assigned with active consent." : "Your patient profile has not been created yet."}</div> : <div className="divide-y divide-slate-100">{dashboard.patients.slice(0,6).map(patient => <div key={patient.id} className="flex items-center justify-between gap-3 px-5 py-3"><div><p className="text-sm font-medium">{patient.display_label}</p><p className="text-xs text-slate-500">{patient.email || patient.id}</p></div><span className="text-xs text-slate-400">{new Date(patient.created_at).toLocaleDateString()}</span></div>)}</div>}
          </section>
        </div>

        {role !== "patient" && <section className="rounded-2xl border border-slate-200 bg-white shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-5 py-4"><div><h2 className="font-semibold">Patient directory</h2><p className="mt-1 text-xs text-slate-500">Only patients returned by your authorization scope are shown.</p></div><label className="flex items-center gap-2 rounded-xl border border-slate-200 px-3 py-2 text-sm"><Search size={14} className="text-slate-400"/><input value={query} onChange={event => setQuery(event.target.value)} placeholder="Search patients" className="w-44 outline-none"/></label></div>
          {!filteredPatients.length ? <div className="p-7 text-center text-sm text-slate-500">No authorized patient records found.</div> : <div className="overflow-x-auto"><table className="w-full text-left text-sm"><thead className="bg-slate-50 text-[11px] uppercase tracking-wide text-slate-500"><tr><th className="px-5 py-3">Patient</th><th className="px-5 py-3">Patient ID</th><th className="px-5 py-3">Email</th><th className="px-5 py-3">Added</th></tr></thead><tbody>{filteredPatients.slice(0,100).map(patient => <tr key={patient.id} className="border-t border-slate-100"><td className="px-5 py-3 font-medium">{patient.display_label}</td><td className="px-5 py-3 font-mono text-xs text-slate-500">{patient.id}</td><td className="px-5 py-3 text-slate-600">{patient.email || "—"}</td><td className="px-5 py-3 text-slate-600">{displayDate(patient.created_at)}</td></tr>)}</tbody></table></div>}
        </section>}

        {!!dashboard?.audit.length && <section className="rounded-2xl border border-slate-200 bg-white shadow-sm"><div className="border-b border-slate-100 px-5 py-4"><h2 className="font-semibold">Recent audit activity</h2><p className="mt-1 text-xs text-slate-500">Events associated with records in your current workspace scope.</p></div><div className="divide-y divide-slate-100">{dashboard.audit.slice(0,8).map(event => <div key={event.id} className="flex flex-wrap items-center justify-between gap-2 px-5 py-3"><div><p className="text-sm font-medium">{event.action.replaceAll(".", " ")}</p><p className="text-xs text-slate-500">{event.actor} · {event.resource_type} · {displayDate(event.time)}</p></div><Status value={event.status}/></div>)}</div></section>}

        <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 py-4 text-xs text-slate-400"><span>SmartDoctor · Live role-scoped workspace</span><span>Patient access requires active relationships and consent.</span></footer>
      </section>
    </div>
  </main>;
}
