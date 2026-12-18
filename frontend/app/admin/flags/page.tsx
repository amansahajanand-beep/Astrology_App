"use client";

import Link from "next/link";
import { useState } from "react";
import { Alert, Button, Card, Input, PageHeader, Select, Spinner } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { api } from "@/services/api";
import { fmtDate } from "@/lib/format";

interface Flag { id: string; consultation_id: string; reason: string; comment: string | null; status: string; created_at: string; reply: string; model: string | null; review_note: string | null }

function FlagCard({ f, onDone }: { f: Flag; onDone: () => void }) {
  const [note, setNote] = useState(""); const [err, setErr] = useState<string | null>(null);
  const act = async (status: "actioned" | "dismissed") => { setErr(null);
    try { await api(`/admin/flags/${f.id}/review`, { method: "POST", body: { status, note } }); onDone(); } catch (e) { setErr(e instanceof Error ? e.message : "Failed"); } };
  return (
    <Card>
      <p className="text-xs text-gray-500">{fmtDate(f.created_at)} · <strong className="text-gray-800">{f.reason}</strong>{f.model && ` · ${f.model}`} · <Link className="underline" href={`/admin/consultations/${f.consultation_id}`}>consultation</Link></p>
      {f.comment && <p className="mt-1 text-sm">User says: “{f.comment}”</p>}
      <p className="mt-2 whitespace-pre-wrap rounded bg-gray-50 p-3 text-sm">{f.reply}</p>
      {f.status === "open" ? (
        <div className="mt-3 space-y-2">{err && <Alert>{err}</Alert>}
          <Input placeholder="Review note (required)" value={note} onChange={(e) => setNote(e.target.value)} />
          <div className="flex gap-2"><Button disabled={note.length < 3} onClick={() => act("actioned")}>Confirm problem</Button><Button variant="secondary" disabled={note.length < 3} onClick={() => act("dismissed")}>Dismiss</Button></div></div>
      ) : <p className="mt-2 text-sm text-gray-600">{f.status}: {f.review_note}</p>}
    </Card>
  );
}

export default function FlagsPage() {
  const [status, setStatus] = useState("open");
  const { data, loading, error, reload } = useApi<Flag[]>(`/admin/flags?status=${status}`);
  return (
    <div>
      <PageHeader title="Reported replies" subtitle="Users can report an AI reply they think is wrong, harmful or inappropriate." action={<div className="w-44"><Select value={status} onChange={(e) => setStatus(e.target.value)}><option value="open">Open</option><option value="actioned">Confirmed</option><option value="dismissed">Dismissed</option></Select></div>} />
      {error && <Alert>{error}</Alert>}
      {loading && !data ? <Spinner /> : <div className="space-y-4">{data?.map((f) => <FlagCard key={f.id} f={f} onDone={reload} />)}{data?.length === 0 && <p className="text-sm text-gray-500">Nothing here.</p>}</div>}
    </div>
  );
}
