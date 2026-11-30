"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft, Bell, Check, CheckCheck, LoaderCircle, Mail, RefreshCw } from "lucide-react";
import { useAuth } from "@/components/auth-provider";

type NotificationItem = {
  id: string;
  event: string;
  title: string;
  message: string;
  email_status: string;
  read: boolean;
  created_at: string;
};

export default function NotificationsPage() {
  const { user, loading } = useAuth();
  const [items, setItems] = useState<NotificationItem[]>([]);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setBusy(true);
    setError("");
    try {
      const response = await fetch("/api/backend/api/v1/integrations/notifications", { cache: "no-store" });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Notifications could not be loaded.");
      setItems(data.items || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load notifications.");
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    if (!loading && user) void load();
  }, [loading, user, load]);

  async function markRead(id: string) {
    const response = await fetch("/api/backend/api/v1/integrations/notifications/" + id + "/read", {
      method: "PATCH",
      cache: "no-store",
    });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      setError(data.detail || "Could not update notification.");
      return;
    }
    setItems((current) => current.map((item) => item.id === id ? { ...item, read: true } : item));
  }

  if (loading) return <main className="min-h-screen p-8 text-slate-600">Loading your workspace…</main>;
  if (!user) return <main className="min-h-screen p-8"><h1 className="text-xl font-semibold">Sign in required</h1><Link href="/login">Go to sign in</Link></main>;

  return <main className="min-h-screen bg-[#f4f7fb] px-4 py-7 text-slate-900 md:px-8">
    <div className="mx-auto max-w-4xl space-y-5">
      <Link href="/portal" className="inline-flex items-center gap-2 text-sm text-slate-500 hover:text-slate-900"><ArrowLeft size={15}/> Back to SmartDoctor</Link>
      <header className="flex flex-wrap items-center justify-between gap-3 rounded-3xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex items-center gap-3"><span className="rounded-2xl bg-indigo-50 p-3 text-indigo-700"><Bell size={22}/></span><div><h1 className="text-2xl font-bold">Notifications</h1><p className="mt-1 text-sm text-slate-500">Your {user.role} workspace updates and email delivery status.</p></div></div>
        <button type="button" onClick={() => void load()} disabled={busy} className="inline-flex items-center gap-2 rounded-xl border border-slate-200 px-4 py-2.5 text-sm font-semibold hover:bg-slate-50 disabled:opacity-50"><RefreshCw size={14}/> Refresh</button>
      </header>
      {error && <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</div>}
      <section className="space-y-3">
        {busy && <div className="flex items-center gap-2 rounded-xl bg-white p-5 text-sm text-slate-500"><LoaderCircle className="animate-spin" size={16}/> Loading notifications…</div>}
        {!busy && items.length === 0 && <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center"><Bell className="mx-auto mb-3 text-slate-400" size={26}/><h2 className="font-semibold">You&apos;re all caught up</h2><p className="mt-1 text-sm text-slate-500">Role-relevant SmartDoctor updates will appear here.</p></div>}
        {!busy && items.map((item) => <article key={item.id} className={"rounded-2xl border bg-white p-5 shadow-sm " + (item.read ? "border-slate-200" : "border-indigo-200")}>
          <div className="flex items-start gap-3">
            <span className={"mt-0.5 rounded-xl p-2 " + (item.read ? "bg-slate-100 text-slate-500" : "bg-indigo-50 text-indigo-700")}><Bell size={17}/></span>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center justify-between gap-2"><h2 className="font-semibold">{item.title}</h2><time className="text-xs text-slate-400">{new Date(item.created_at).toLocaleString()}</time></div>
              <p className="mt-1 whitespace-pre-wrap text-sm leading-6 text-slate-600">{item.message}</p>
              <div className="mt-3 flex flex-wrap items-center gap-3 text-xs text-slate-500"><span className="inline-flex items-center gap-1.5"><Mail size={13}/> Email: {item.email_status.replaceAll("_", " ")}</span><span>Event: {item.event}</span></div>
            </div>
            {!item.read && <button type="button" onClick={() => void markRead(item.id)} aria-label="Mark as read" title="Mark as read" className="rounded-lg border border-slate-200 p-2 text-slate-500 hover:bg-slate-50 hover:text-indigo-700"><Check size={15}/></button>}
            {item.read && <span className="text-slate-400" title="Read"><CheckCheck size={17}/></span>}
          </div>
        </article>)}
      </section>
    </div>
  </main>;
}
