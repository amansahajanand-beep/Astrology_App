"use client";

import Link from "next/link";
import { use, useCallback, useEffect, useRef, useState } from "react";
import RatingForm from "@/components/RatingForm";
import { Alert, Button, Card, Spinner } from "@/components/ui";
import { useRequireAuth } from "@/hooks/useRequireAuth";
import { END_REASON, inr, mmss } from "@/lib/format";
import { api, getAccessToken, wsUrl } from "@/services/api";
import type { ConsultationDetail } from "@/types/api";

interface Bubble { key: string; role: "user" | "astrologer"; text: string; streaming?: boolean; failed?: boolean }
interface Money { seconds_left: number; charged_paise: number; balance_paise: number; free_seconds: number }
type Conn = "connecting" | "open" | "reconnecting" | "closed";

export default function ChatPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { ready } = useRequireAuth();
  const [detail, setDetail] = useState<ConsultationDetail | null>(null);
  const [bubbles, setBubbles] = useState<Bubble[]>([]);
  const [money, setMoney] = useState<Money | null>(null);
  const [conn, setConn] = useState<Conn>("connecting");
  const [thinking, setThinking] = useState(false);
  const [lowBalance, setLowBalance] = useState(false);
  const [ended, setEnded] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [display, setDisplay] = useState<number | null>(null);
  const [billingOn, setBillingOn] = useState(false);

  const ws = useRef<WebSocket | null>(null);
  const attempts = useRef(0);
  const finished = useRef(false);
  const bottom = useRef<HTMLDivElement>(null);
  const turnOpen = useRef(false);

  // Initial history
  useEffect(() => {
    if (!ready) return;
    api<ConsultationDetail>(`/consultations/${id}`).then((d) => {
      setDetail(d);
      setBubbles(d.messages.map((m) => ({ key: `h${m.seq}`, role: m.role, text: m.content, failed: m.role === "astrologer" && m.status !== "ok" })));
      setBillingOn(d.messages.some((m) => m.role === "astrologer" && m.status === "ok"));
      if (d.status === "ended") { setEnded(d.end_reason ?? "user"); finished.current = true; }
    }).catch((e) => setError(e instanceof Error ? e.message : "Could not load the consultation"));
  }, [ready, id]);

  const onEvent = useCallback((ev: Record<string, unknown>) => {
    const t = ev.type as string;
    if (["ready", "tick", "turn_done", "ended"].includes(t) && typeof ev.seconds_left === "number") {
      setMoney({ seconds_left: ev.seconds_left, charged_paise: ev.charged_paise as number, balance_paise: ev.balance_paise as number, free_seconds: ev.free_seconds as number });
      setDisplay(ev.seconds_left);
    }
    if (t === "delta") {
      turnOpen.current = true; setThinking(false);
      setBubbles((b) => {
        const last = b[b.length - 1];
        if (last?.streaming) return [...b.slice(0, -1), { ...last, text: last.text + String(ev.text ?? "") }];
        return [...b, { key: `a${Date.now()}`, role: "astrologer", text: String(ev.text ?? ""), streaming: true }];
      });
    } else if (t === "turn_done") {
      setThinking(false); turnOpen.current = false;
      setBubbles((b) => b.map((x) => (x.streaming ? { ...x, streaming: false } : x)));
      if (ev.billable) setBillingOn(true);
    } else if (t === "low_balance") setLowBalance(true);
    else if (t === "ended") { finished.current = true; setEnded(String(ev.reason ?? "user")); setConn("closed"); setThinking(false); }
    else if (t === "error") { setThinking(false); setError(String(ev.message ?? "Something went wrong")); }
  }, []);

  // WebSocket with auth-in-first-frame and capped exponential backoff.
  useEffect(() => {
    if (!ready || finished.current) return;
    let stop = false;
    let timer: ReturnType<typeof setTimeout>;
    const open = async () => {
      const token = await getAccessToken();
      if (stop || !token) return;
      const s = new WebSocket(wsUrl(`/chat/ws/${id}`));
      ws.current = s;
      s.onopen = () => s.send(JSON.stringify({ type: "auth", token }));
      s.onmessage = (m) => {
        const ev = JSON.parse(m.data);
        if (ev.type === "ready") { attempts.current = 0; setConn("open"); }
        onEvent(ev);
      };
      s.onclose = (e) => {
        if (stop || finished.current) return;
        if (e.code === 4401 && attempts.current > 2) { setError("Your session expired. Please sign in again."); setConn("closed"); return; }
        setConn("reconnecting"); setThinking(false);
        attempts.current += 1;
        timer = setTimeout(open, Math.min(8000, 500 * 2 ** attempts.current));
      };
    };
    void open();
    return () => { stop = true; clearTimeout(timer); ws.current?.close(); };
  }, [ready, id, onEvent]);

  // Local countdown is cosmetic only; every server tick overwrites it. Runs only while billing is live and no AI turn is in flight.
  useEffect(() => {
    if (!billingOn || thinking || ended || conn !== "open") return;
    const t = setInterval(() => setDisplay((d) => (d === null ? d : Math.max(0, d - 1))), 1000);
    return () => clearInterval(t);
  }, [billingOn, thinking, ended, conn]);

  useEffect(() => { bottom.current?.scrollIntoView({ behavior: "smooth" }); }, [bubbles, thinking]);

  function send(e: React.FormEvent) {
    e.preventDefault();
    const q = text.trim();
    if (!q || thinking || conn !== "open" || ended) return;
    setError(null);
    setBubbles((b) => [...b, { key: `u${Date.now()}`, role: "user", text: q }]);
    ws.current?.send(JSON.stringify({ type: "message", text: q, client_msg_id: crypto.randomUUID() }));
    setText(""); setThinking(true);
  }

  function endChat() {
    if (!confirm("End this consultation? You are billed only for the time used.")) return;
    ws.current?.send(JSON.stringify({ type: "end" }));
  }

  if (!ready) return <Spinner />;
  if (error && !detail) return <main className="mx-auto max-w-3xl px-4 py-8"><Alert>{error}</Alert></main>;
  if (!detail) return <Spinner />;
  const lowTime = display !== null && display <= 120;

  return (
    <main className="mx-auto flex h-[calc(100dvh-8rem)] max-w-3xl flex-col px-4 py-4">
      <header className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border bg-white p-3">
        <div>
          <p className="font-semibold">{detail.astrologer.name} <span className="ml-1 rounded bg-indigo-50 px-1.5 py-0.5 text-xs font-medium text-indigo-700">AI</span></p>
          <p className="text-xs text-gray-500">{inr(detail.rate_paise_per_min)}/min · billed per second</p>
        </div>
        <div className="flex items-center gap-4 text-right text-sm">
          <div aria-live="off"><p className="text-xs text-gray-500">{billingOn ? "Time left" : "Billing starts at first reply"}</p>
            <p className={`font-mono text-base ${lowTime ? "text-red-600" : ""}`}>{display === null ? "—" : mmss(display)}</p></div>
          <div><p className="text-xs text-gray-500">Charged</p><p className="font-medium">{money ? inr(money.charged_paise) : "—"}</p></div>
          {!ended && <Button variant="secondary" onClick={endChat} disabled={conn !== "open"}>End</Button>}
        </div>
      </header>

      {conn === "reconnecting" && <div className="mb-2"><Alert kind="warn">Connection lost — reconnecting. Billing continues on our server until you end the chat.</Alert></div>}
      {lowBalance && !ended && (
        <div className="mb-2"><Alert kind="warn">Your balance is running low. <Link href="/wallet" target="_blank" className="underline">Recharge in a new tab</Link> to keep chatting; the chat ends automatically when time runs out.</Alert></div>
      )}

      <section className="flex-1 space-y-3 overflow-y-auto rounded-xl border bg-gray-50 p-4" aria-label="Conversation" aria-live="polite">
        {bubbles.length === 0 && (
          <p className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">{detail.astrologer.name} is an AI astrologer, not a human. Say hello and ask your question — for example about career, marriage or your current Dasha.</p>
        )}
        {bubbles.map((b) => (
          <div key={b.key} className={b.role === "user" ? "text-right" : ""}>
            <p className={`inline-block max-w-[85%] whitespace-pre-wrap rounded-2xl px-3 py-2 text-left text-sm ${
              b.role === "user" ? "bg-indigo-600 text-white" : b.failed ? "bg-red-50 text-red-900" : "bg-white shadow-sm"}`}>
              {b.text}{b.streaming && <span className="ml-0.5 animate-pulse">▍</span>}
            </p>
            {b.failed && <p className="mt-1 text-xs text-gray-500">This reply failed and was not billed.</p>}
          </div>
        ))}
        {thinking && <p className="text-sm text-gray-500">{detail.astrologer.name} is reading your chart… <span className="text-xs">(this time is not billed)</span></p>}
        <div ref={bottom} />
      </section>

      {error && <div className="mt-2"><Alert>{error}</Alert></div>}

      {ended ? (
        <Card className="mt-3">
          <p className="mb-3 text-sm">Consultation ended — {END_REASON[ended] ?? ended}. {money && <>Total charged: <strong>{inr(money.charged_paise)}</strong>.</>}</p>
          <RatingForm consultationId={id} />
          <div className="mt-3 flex gap-3 text-sm"><Link className="text-indigo-700 underline" href={`/consultations/${id}`}>View summary</Link>
            <Link className="text-indigo-700 underline" href="/astrologers">Consult another astrologer</Link></div>
        </Card>
      ) : (
        <form onSubmit={send} className="mt-3 flex gap-2">
          <textarea value={text} onChange={(e) => setText(e.target.value)} rows={1} maxLength={2000} placeholder="Type your question…"
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(e); } }}
            className="flex-1 resize-none rounded-lg border px-3 py-2 text-sm" aria-label="Your message" />
          <Button type="submit" disabled={!text.trim() || thinking || conn !== "open"}>Send</Button>
        </form>
      )}
      <p className="mt-2 text-center text-xs text-gray-500">AI-generated guidance for reflection, not a guarantee. Not medical, legal or financial advice.</p>
    </main>
  );
}
