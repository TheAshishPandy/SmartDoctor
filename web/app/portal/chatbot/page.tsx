"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import Link from "next/link";
import { ArrowLeft, Bot, CheckCircle2, LoaderCircle, MessageCircle, Send, ShieldCheck, Sparkles } from "lucide-react";
import { useAuth } from "@/components/auth-provider";

type ChatMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations?: { document_id?: string; score?: number }[];
};

type ChatSession = { conversation_id: string; visitor_token: string };

export default function SmartDoctorChatbotPage() {
  const { user, loading } = useAuth();
  const [session, setSession] = useState<ChatSession | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState("");
  const started = useRef(false);
  const scrollRef = useRef<HTMLDivElement>(null);

  const startConversation = useCallback(async () => {
    setStarting(true);
    setError("");
    try {
      const response = await fetch("/api/backend/api/v1/integrations/chatbot/conversations", {
        method: "POST",
        cache: "no-store",
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "The chatbot could not be started.");
      setSession({ conversation_id: data.conversation_id, visitor_token: data.visitor_token });
      setMessages([{
        id: "welcome-" + data.conversation_id,
        role: "assistant",
        content: data.welcome || (user?.role === "doctor"
          ? "Hello. I can help with general clinic information and approved support knowledge. Please avoid entering identifiable patient information."
          : "Hello. I can help with general clinic information and approved support knowledge. For personal medical decisions, please contact your care team."),
      }]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to connect to SmartAgent.");
    } finally {
      setStarting(false);
    }
  }, [user?.role]);

  useEffect(() => {
    if (loading || !user || !["patient", "doctor"].includes(user.role) || started.current) return;
    started.current = true;
    void startConversation();
  }, [loading, user, startConversation]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages, busy]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const content = draft.trim();
    if (!content || !session || busy) return;
    setDraft("");
    setError("");
    setMessages((current) => [...current, {
      id: "user-" + Date.now(),
      role: "user",
      content,
    }]);
    setBusy(true);
    try {
      const response = await fetch(
        "/api/backend/api/v1/integrations/chatbot/conversations/" +
          encodeURIComponent(session.conversation_id) + "/messages",
        {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ visitor_token: session.visitor_token, content }),
          cache: "no-store",
        },
      );
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "The chatbot could not answer.");
      setMessages((current) => [...current, {
        id: "assistant-" + Date.now(),
        role: "assistant",
        content: data.reply,
        citations: data.citations || [],
      }]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to reach the chatbot.");
    } finally {
      setBusy(false);
    }
  }

  if (loading) return <main className="min-h-screen p-8 text-slate-600">Loading your secure workspace…</main>;
  if (!user) return <main className="min-h-screen p-8"><h1 className="text-xl font-semibold">Sign in required</h1><Link href="/login">Go to sign in</Link></main>;
  if (user.role !== "patient" && user.role !== "doctor") {
    return <main className="min-h-screen bg-slate-50 p-8 text-slate-900">
      <section className="mx-auto max-w-xl rounded-2xl border border-slate-200 bg-white p-7 shadow-sm">
        <ShieldCheck className="mb-3 text-slate-500" size={26}/>
        <h1 className="text-xl font-semibold">Chatbot access is not enabled for this role</h1>
        <p className="mt-2 text-sm text-slate-600">The SmartDoctor chatbot is available to patients and doctors only.</p>
        <Link className="mt-5 inline-flex text-sm font-semibold text-indigo-700" href="/portal">Return to your workspace</Link>
      </section>
    </main>;
  }

  return <main className="min-h-screen bg-[#f4f7fb] px-4 py-6 text-slate-900 md:px-8">
    <div className="mx-auto flex max-w-5xl flex-col gap-5">
      <Link href="/portal" className="inline-flex w-fit items-center gap-2 text-sm text-slate-500 hover:text-slate-900">
        <ArrowLeft size={15}/> Back to SmartDoctor
      </Link>
      <header className="flex flex-wrap items-center justify-between gap-4 rounded-3xl bg-gradient-to-br from-indigo-700 to-blue-600 p-6 text-white shadow-lg">
        <div className="flex items-center gap-3">
          <span className="rounded-2xl bg-white/15 p-3"><Bot size={25}/></span>
          <div><p className="text-xs font-semibold uppercase tracking-widest text-blue-100">Connected through SmartAgent</p>
            <h1 className="text-2xl font-bold">SmartDoctor chatbot</h1>
            <p className="mt-1 text-sm text-blue-100">{user.role === "doctor" ? "Doctor workspace assistant" : "Patient support assistant"}</p>
          </div>
        </div>
        <button type="button" onClick={() => { setSession(null); setMessages([]); started.current = true; void startConversation(); }}
          disabled={starting || busy} className="inline-flex items-center gap-2 rounded-xl border border-white/30 bg-white/10 px-4 py-2.5 text-sm font-semibold hover:bg-white/20 disabled:opacity-50">
          <MessageCircle size={15}/> New conversation
        </button>
      </header>

      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
        <div className="flex items-center justify-between border-b border-slate-100 px-5 py-4">
          <div className="flex items-center gap-2 text-sm font-semibold"><span className="rounded-lg bg-indigo-50 p-2 text-indigo-700"><Sparkles size={16}/></span> Conversation</div>
          <span className="inline-flex items-center gap-1.5 text-xs text-emerald-700"><CheckCircle2 size={13}/> Role protected</span>
        </div>
        <div ref={scrollRef} className="h-[min(58vh,620px)] space-y-4 overflow-y-auto bg-slate-50/70 p-4 md:p-6">
          {starting && <div className="flex items-center gap-2 text-sm text-slate-500"><LoaderCircle className="animate-spin" size={16}/> Connecting to SmartAgent…</div>}
          {!starting && messages.length === 0 && !error && <p className="text-sm text-slate-500">Start a new conversation to begin.</p>}
          {messages.map((message) => <div key={message.id} className={"flex " + (message.role === "user" ? "justify-end" : "justify-start")}>
            <article className={"max-w-[88%] rounded-2xl px-4 py-3 shadow-sm " + (message.role === "user" ? "bg-indigo-600 text-white" : "border border-slate-200 bg-white text-slate-800")}>
              <div className="mb-1 flex items-center gap-2 text-[11px] font-semibold uppercase tracking-wide opacity-70">
                {message.role === "user" ? "You" : "SmartAgent"}
              </div>
              <p className="whitespace-pre-wrap text-sm leading-6">{message.content}</p>
              {!!message.citations?.length && <p className="mt-2 border-t border-slate-100 pt-2 text-[11px] text-slate-500">
                Knowledge references: {message.citations.length}
              </p>}
            </article>
          </div>)}
          {busy && <div className="flex items-center gap-2 text-xs text-slate-500"><LoaderCircle className="animate-spin" size={14}/> SmartAgent is preparing a reply…</div>}
        </div>
        {error && <div role="alert" className="border-t border-rose-100 bg-rose-50 px-5 py-3 text-sm text-rose-700">{error}</div>}
        <form onSubmit={submit} className="flex gap-3 border-t border-slate-100 p-4">
          <label className="sr-only" htmlFor="smartdoctor-chat-message">Message</label>
          <input id="smartdoctor-chat-message" value={draft} onChange={(event) => setDraft(event.target.value)}
            placeholder="Ask a general clinic or support question…" maxLength={8000} disabled={!session || busy || starting}
            className="min-w-0 flex-1 rounded-xl border border-slate-200 px-4 py-3 text-sm outline-none transition focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100 disabled:bg-slate-100"/>
          <button type="submit" disabled={!session || !draft.trim() || busy || starting}
            className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-5 py-3 text-sm font-semibold text-white transition hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-50">
            <Send size={15}/> Send
          </button>
        </form>
      </section>
      <p className="flex items-start gap-2 text-xs leading-5 text-slate-500"><ShieldCheck size={15} className="mt-0.5 shrink-0"/>
        This support chatbot is not a diagnostic or prescribing system. Do not enter sensitive patient details. Medical decisions and patient-specific records must remain in the authorized SmartDoctor clinical workspace.
      </p>
    </div>
  </main>;
}
