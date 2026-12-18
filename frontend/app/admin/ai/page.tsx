"use client";

import { useState } from "react";
import { Alert, Button, Card, Input, PageHeader, Select, Spinner } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { api } from "@/services/api";
import { fmtDate, inr } from "@/lib/format";
import { usd } from "@/lib/admin";

interface Analytics {
  window_days: number; by_model: { kind: string; model: string; calls: number; input_tokens: number; output_tokens: number; cost_usd: number }[];
  by_persona: { persona: string; consultations: number; ai_cost_usd: number; charged_paise: number; seconds: number }[];
  per_consultation: { count: number; avg_usd: number; max_usd: number; top5_usd: number[] };
  replies: { by_status: Record<string, number>; ok_by_tier: Record<string, number>; escalation_rate: number | null; validation_failure_rate: number | null }; note: string;
}
interface Route { tier: string; model_id: string; input_price_per_million: number; output_price_per_million: number; enabled: boolean; verified_at: string | null }

function RouteRow({ r, onSaved }: { r: Route; onSaved: () => void }) {
  const [model, setModel] = useState(r.model_id); const [pin, setPin] = useState(String(r.input_price_per_million)); const [pout, setPout] = useState(String(r.output_price_per_million));
  const [err, setErr] = useState<string | null>(null);
  const save = async () => { setErr(null);
    try { await api(`/admin/ai/routes/${r.tier}`, { method: "PATCH", body: { model_id: model, input_price_per_million: Number(pin), output_price_per_million: Number(pout) } }); onSaved(); } catch (e) { setErr(e instanceof Error ? e.message : "Failed"); } };
  return (
    <tr className="border-t align-top"><td className="py-2 font-medium">{r.tier}</td>
      <td><Input value={model} onChange={(e) => setModel(e.target.value)} className="w-64" />{err && <p className="text-xs text-red-700">{err}</p>}</td>
      <td><Input value={pin} onChange={(e) => setPin(e.target.value)} className="w-20" /></td><td><Input value={pout} onChange={(e) => setPout(e.target.value)} className="w-20" /></td>
      <td className="text-xs text-gray-600">{r.verified_at ? `verified ${fmtDate(r.verified_at)}` : "not verified"}</td><td><Button variant="secondary" onClick={save}>Save</Button></td></tr>
  );
}

export default function AiAdmin() {
  const [days, setDays] = useState(30);
  const an = useApi<Analytics>(`/admin/analytics/ai?days=${days}`);
  const routes = useApi<Route[]>("/admin/ai/routes");
  if (an.loading && !an.data) return <Spinner />;
  const a = an.data;
  return (
    <div className="space-y-6">
      <PageHeader title="AI usage and cost" action={<div className="w-44"><Select value={days} onChange={(e) => setDays(Number(e.target.value))}><option value={7}>7 days</option><option value={30}>30 days</option><option value={90}>90 days</option></Select></div>} />
      {an.error && <Alert>{an.error}</Alert>}
      {a && (<>
        <Alert kind="warn">{a.note}</Alert>
        <div className="grid gap-4 sm:grid-cols-4">
          <Card><p className="text-xs text-gray-500">Avg AI cost / consultation</p><p className="text-2xl font-semibold">{usd(a.per_consultation.avg_usd)}</p><p className="text-xs text-gray-500">max {usd(a.per_consultation.max_usd)} · {a.per_consultation.count} consultations</p></Card>
          <Card><p className="text-xs text-gray-500">Escalation rate</p><p className="text-2xl font-semibold">{a.replies.escalation_rate == null ? "-" : `${(a.replies.escalation_rate * 100).toFixed(1)}%`}</p><p className="text-xs text-gray-500">replies answered by the stronger model</p></Card>
          <Card><p className="text-xs text-gray-500">Validation failures</p><p className="text-2xl font-semibold">{a.replies.validation_failure_rate == null ? "-" : `${(a.replies.validation_failure_rate * 100).toFixed(1)}%`}</p><p className="text-xs text-gray-500">replies blocked by the safety validator</p></Card>
          <Card><p className="text-xs text-gray-500">Replies by outcome</p><p className="text-sm">{Object.entries(a.replies.by_status).map(([k, v]) => `${k}: ${v}`).join(" · ") || "-"}</p></Card>
        </div>
        <Card className="overflow-x-auto"><h2 className="mb-2 font-semibold">By model</h2>
          <table className="w-full text-sm"><thead className="text-left text-xs uppercase text-gray-500"><tr><th>Kind</th><th>Model</th><th>Calls</th><th>Input tok.</th><th>Output tok.</th><th>Cost</th></tr></thead>
            <tbody>{a.by_model.map((m) => <tr key={m.kind + m.model} className="border-t"><td className="py-1.5">{m.kind}</td><td>{m.model}</td><td>{m.calls}</td><td>{m.input_tokens}</td><td>{m.output_tokens}</td><td>{usd(m.cost_usd)}</td></tr>)}</tbody></table></Card>
        <Card className="overflow-x-auto"><h2 className="mb-2 font-semibold">By persona</h2>
          <table className="w-full text-sm"><thead className="text-left text-xs uppercase text-gray-500"><tr><th>Persona</th><th>Consultations</th><th>AI cost</th><th>Charged</th></tr></thead>
            <tbody>{a.by_persona.map((p) => <tr key={p.persona} className="border-t"><td className="py-1.5">{p.persona}</td><td>{p.consultations}</td><td>{usd(p.ai_cost_usd)}</td><td>{inr(p.charged_paise)}</td></tr>)}</tbody></table></Card>
      </>)}
      <Card className="overflow-x-auto"><h2 className="mb-1 font-semibold">Model routing</h2>
        <p className="mb-2 text-xs text-gray-500">Changing a model id clears its verified status. Prices are USD per million tokens and drive every cost figure above.</p>
        <table className="w-full min-w-[720px] text-sm"><thead className="text-left text-xs uppercase text-gray-500"><tr><th>Tier</th><th>Model id</th><th>In $/M</th><th>Out $/M</th><th>Status</th><th /></tr></thead>
          <tbody>{routes.data?.map((r) => <RouteRow key={r.tier + r.model_id + r.input_price_per_million + r.output_price_per_million} r={r} onSaved={routes.reload} />)}</tbody></table></Card>
    </div>
  );
}
