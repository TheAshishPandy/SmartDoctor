"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { Bot, X, Send, LoaderCircle, Sparkles, MessageCircle, RefreshCw } from "lucide-react";
import { useAuth } from "@/components/auth-provider";

type ChatMessage = { id: string; role: "user" | "assistant"; content: string };
type ChatSession = { conversation_id: string; visitor_token: string };

export function SmartAgentFloatingChat() {
  const { user, loading } = useAuth();
  const [open, setOpen] = useState(false);
  const [session, setSession] = useState<ChatSession | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState("");
  const scrollRef = useRef<HTMLDivElement>(null);

  async function startConversation() {
    if (starting || busy) return;
    setStarting(true); setError(""); setSession(null); setMessages([]);
    try {
      const response = await fetch("/api/backend/api/v1/integrations/chatbot/conversations", { method: "POST", cache: "no-store" });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Unable to connect to SmartAgent.");
      setSession({ conversation_id: data.conversation_id, visitor_token: data.visitor_token });
      setMessages([{ id: "welcome-" + data.conversation_id, role: "assistant", content: data.welcome || (user?.role === "doctor"
        ? "Hello! I’m SmartAgent. I can help with approved clinic information and support knowledge. Please do not enter identifiable patient information."
        : "Hello! I’m SmartAgent. I can help with general clinic information and support knowledge. For personal medical decisions, please contact your care team.") }]);
    } catch (err) { setError(err instanceof Error ? err.message : "Unable to connect to SmartAgent."); }
    finally { setStarting(false); }
  }

  useEffect(() => {
    if (open && !session && !starting && !loading && user && ["patient", "doctor"].includes(user.role)) void startConversation();
  }, [open, session, starting, loading, user]);

  useEffect(() => { if (open) scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" }); }, [messages, busy, open]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const content = draft.trim();
    if (!content || !session || busy) return;
    setDraft(""); setError(""); setMessages(current => [...current, { id: "user-" + Date.now(), role: "user", content }]); setBusy(true);
    try {
      const response = await fetch("/api/backend/api/v1/integrations/chatbot/conversations/" + encodeURIComponent(session.conversation_id) + "/messages", {
        method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ visitor_token: session.visitor_token, content }), cache: "no-store",
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "SmartAgent could not answer.");
      setMessages(current => [...current, { id: "assistant-" + Date.now(), role: "assistant", content: data.reply }]);
    } catch (err) { setError(err instanceof Error ? err.message : "Unable to reach SmartAgent."); }
    finally { setBusy(false); }
  }

  if (loading || !user || !["patient", "doctor"].includes(user.role)) return null;

  return <>
    <button type="button" aria-label={open ? "Close SmartAgent chat" : "Open SmartAgent chat"} onClick={() => setOpen(value => !value)}
      className="fixed right-5 top-1/2 z-[80] flex h-14 w-14 -translate-y-1/2 items-center justify-center rounded-full bg-indigo-600 text-white shadow-[0_12px_36px_rgba(79,70,229,.4)] transition hover:scale-105 hover:bg-indigo-700 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-indigo-300">
      {open ? <X size={23}/> : <span className="relative"><MessageCircle size={24}/><span className="absolute -right-2 -top-2 h-3 w-3 rounded-full border-2 border-indigo-600 bg-emerald-400"/></span>}
    </button>
    {open && <section aria-label="SmartAgent chat panel" className="fixed bottom-5 right-[88px] z-[79] flex h-[min(640px,calc(100vh-40px))] w-[min(390px,calc(100vw-112px))] flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl">
      <header className="flex items-center justify-between bg-gradient-to-r from-indigo-700 to-blue-600 px-4 py-3 text-white">
        <div className="flex items-center gap-3"><span className="rounded-xl bg-white/15 p-2"><Bot size={20}/></span><div><div className="text-sm font-bold">SmartAgent</div><div className="flex items-center gap-1 text-[11px] text-indigo-100"><Sparkles size={11}/> SmartDoctor assistant</div></div></div>
        <div className="flex items-center gap-1"><button type="button" title="New conversation" onClick={() => void startConversation()} disabled={starting || busy} className="rounded-lg p-2 hover:bg-white/15 disabled:opacity-50"><RefreshCw size={16}/></button><button type="button" aria-label="Close chat" onClick={() => setOpen(false)} className="rounded-lg p-2 hover:bg-white/15"><X size={18}/></button></div>
      </header>
      <div ref={scrollRef} className="flex-1 space-y-3 overflow-y-auto bg-slate-50 p-3">
        {starting && <div className="flex items-center gap-2 text-xs text-slate-500"><LoaderCircle size={14} className="animate-spin"/> Connecting to SmartAgent…</div>}
        {messages.map(message => <div key={message.id} className={"flex " + (message.role === "user" ? "justify-end" : "justify-start")}><div className={"max-w-[88%] whitespace-pre-wrap break-words rounded-2xl px-3 py-2.5 text-sm leading-5 " + (message.role === "user" ? "bg-indigo-600 text-white" : "border border-slate-200 bg-white text-slate-800")}>{message.content}</div></div>)}
        {busy && <div className="flex items-center gap-2 text-xs text-slate-500"><LoaderCircle size={14} className="animate-spin"/> SmartAgent is typing…</div>}
        {error && <p role="alert" className="rounded-lg bg-rose-50 p-2 text-xs text-rose-700">{error}</p>}
      </div>
      <form onSubmit={submit} className="flex items-end gap-2 border-t border-slate-100 bg-white p-3">
        <label className="sr-only" htmlFor="smartagent-floating-input">Message SmartAgent</label>
        <textarea id="smartagent-floating-input" rows={2} maxLength={8000} value={draft} onChange={event => setDraft(event.target.value)} placeholder="Ask SmartAgent…" disabled={!session || busy || starting}
          className="min-h-11 min-w-0 flex-1 resize-none rounded-xl border border-slate-200 px-3 py-2.5 text-sm text-slate-900 outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100 disabled:bg-slate-100"/>
        <button type="submit" aria-label="Send message" disabled={!session || !draft.trim() || busy || starting} className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-indigo-600 text-white hover:bg-indigo-700 disabled:opacity-40"><Send size={17}/></button>
      </form>
      <p className="border-t border-slate-100 px-3 py-2 text-[10px] leading-4 text-slate-400">Not a diagnostic or prescribing system. Do not enter sensitive patient information.</p>
    </section>}
  </>;
}
