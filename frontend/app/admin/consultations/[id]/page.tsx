"use client";

import { use, useState } from "react";
import { Alert, Button, Card, PageHeader, Spinner } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { api } from "@/services/api";
import { END_REASON, fmtDate, inr, mmss } from "@/lib/format";
import { usd } from "@/lib/admin";
import type { CRow } from "../page";

interface Msg { id: string; seq: number; role: string; content: string; status: string; meta: { model?: string; tier?: string; cost_usd?: number; sources?: unknown[]; billable?: boolean } | null }

export default function AdminConsultation({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { data: c, loading, error, reload } = useApi<CRow>(`/admin/consultations/${id}`);
  const [msgs, setMsgs] = useState<Msg[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  if (loading && !c) return <Spinner />;
  if (error || !c) return <Alert>{error ?? "Not found"}</Alert>;
  const load = async () => { setErr(null); try { setMsgs((await api<{ messages: Msg[] }>(`/admin/consultations/${id}?include_transcript=true`)).messages); } catch (e) { setErr(e instanceof Error ? e.message : "Failed"); } };
  const end = async () => { if (!confirm("End this consultation now? The user is billed exactly for the time used so far.")) return; setErr(null);
    try { await api(`/admin/consultations/${id}/end`, { method: "POST" }); await reload(); } catch (e) { setErr(e instanceof Error ? e.message : "Failed"); } };
  return (
    <div className="space-y-6">
      <PageHeader title={`${c.astrologer} with ${c.user}`} subtitle={`${fmtDate(c.created_at)} · ${c.status}${c.end_reason ? ` (${END_REASON[c.end_reason] ?? c.end_reason})` : ""}`}
        action={c.status === "active" ? <Button variant="secondary" onClick={end}>End now</Button> : undefined} />
      {err && <Alert>{err}</Alert>}
      <Card><dl className="grid grid-cols-2 gap-4 text-sm sm:grid-cols-4">
        <div><dt className="text-gray-500">Time</dt><dd>{mmss(c.free_seconds_used + c.paid_seconds)} ({mmss(c.free_seconds_used)} free)</dd></div>
        <div><dt className="text-gray-500">Rate</dt><dd>{inr(c.rate_paise_per_min)}/min</dd></div>
        <div><dt className="text-gray-500">Charged</dt><dd>{inr(c.charged_paise)}</dd></div>
        <div><dt className="text-gray-500">AI cost</dt><dd>{usd(c.ai_cost_usd)}</dd></div>
        {c.shortfall_paise > 0 && <div><dt className="text-gray-500">Shortfall absorbed</dt><dd className="text-red-700">{inr(c.shortfall_paise)}</dd></div>}
      </dl></Card>
      <Card>
        <h2 className="mb-2 font-semibold">Transcript</h2>
        {!msgs ? (<><p className="mb-2 text-xs text-gray-500">Conversations may contain sensitive personal information. Opening the transcript is recorded in the audit log.</p><Button variant="secondary" onClick={load}>Open transcript</Button></>) : (
          <ul className="space-y-3">{msgs.map((m) => (
            <li key={m.id} className={`rounded-lg p-3 text-sm ${m.role === "user" ? "bg-gray-50" : m.status !== "ok" ? "bg-red-50" : "bg-indigo-50"}`}>
              <p className="mb-1 text-xs text-gray-500">{m.role}{m.status !== "ok" && ` · ${m.status}`}{m.meta?.model && ` · ${m.meta.model} (${m.meta.tier})`}{m.meta?.cost_usd != null && ` · ${usd(m.meta.cost_usd)}`}</p>
              <p className="whitespace-pre-wrap">{m.content}</p></li>))}</ul>)}
      </Card>
    </div>
  );
}
