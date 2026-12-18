"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Alert, Button, Card, PageHeader, Select, Spinner } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { useRequireAuth } from "@/hooks/useRequireAuth";
import { api, ApiError } from "@/services/api";
import { fmtDate, inr } from "@/lib/format";
import type { BirthProfile, CatalogItem, ReportFull, ReportRow } from "@/types/api";

function BuyCard({ item, profiles }: { item: CatalogItem; profiles: BirthProfile[] }) {
  const router = useRouter();
  const [p, setP] = useState((profiles.find((x) => x.is_default) ?? profiles[0])?.id ?? "");
  const [partner, setPartner] = useState("");
  const [err, setErr] = useState<{ msg: string; code?: number } | null>(null);
  const [busy, setBusy] = useState(false);
  async function buy() {
    if (!confirm(`Buy "${item.title}" for ${inr(item.price_paise)} from your wallet?`)) return;
    setBusy(true); setErr(null);
    try {
      const r = await api<ReportFull>("/reports", { method: "POST", body: {
        type: item.type, profile_id: p, ...(item.needs_partner && { partner_profile_id: partner }), idempotency_key: crypto.randomUUID() } });
      router.push(`/reports/${r.id}`);
    } catch (e) { setErr({ msg: e instanceof Error ? e.message : "Failed", code: e instanceof ApiError ? e.status : undefined }); setBusy(false); }
  }
  return (
    <Card>
      <h2 className="font-semibold">{item.title}</h2>
      <p className="mt-1 text-sm text-gray-600">{item.description}</p>
      <div className="mt-3 space-y-2">
        <label className="block text-sm"><span className="text-gray-600">{item.needs_partner ? "Groom role" : "Profile"}</span>
          <Select value={p} onChange={(e) => setP(e.target.value)}>{profiles.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</Select></label>
        {item.needs_partner && <label className="block text-sm"><span className="text-gray-600">Bride role</span>
          <Select value={partner} onChange={(e) => setPartner(e.target.value)}><option value="">Choose…</option>{profiles.filter((x) => x.id !== p).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</Select></label>}
      </div>
      {err && <div className="mt-3"><Alert>{err.msg}{err.code === 402 && <> <Link href="/wallet" className="underline">Recharge your wallet</Link></>}</Alert></div>}
      <Button className="mt-4 w-full" onClick={buy} disabled={busy || !p || (item.needs_partner && !partner)}>{busy ? "Preparing…" : `Buy for ${inr(item.price_paise)}`}</Button>
    </Card>
  );
}

export default function ReportsPage() {
  const { ready } = useRequireAuth();
  const catalog = useApi<CatalogItem[]>("/reports/catalog", ready);
  const profiles = useApi<BirthProfile[]>("/birth-profiles", ready);
  const mine = useApi<ReportRow[]>("/reports", ready);
  if (!ready || catalog.loading || profiles.loading) return <Spinner />;
  const list = profiles.data ?? [];
  return (
    <main className="mx-auto max-w-5xl px-4 py-8">
      <PageHeader title="Astrology reports" subtitle="Calculated documents you keep. Each is generated from your chart data and rule-based indicators, with the method stated." />
      {list.length === 0 ? <Card><p>Add a birth profile to order reports.</p><Link href="/profiles/new" className="mt-3 inline-block text-indigo-700 underline">Add birth details</Link></Card> : (
        <div className="grid gap-4 md:grid-cols-3">{catalog.data?.map((c) => <BuyCard key={c.type} item={c} profiles={list} />)}</div>)}
      <h2 className="mb-3 mt-10 font-semibold">Your reports</h2>
      {mine.data?.length === 0 && <p className="text-sm text-gray-500">None yet.</p>}
      <ul className="space-y-2">{mine.data?.map((r) => (
        <li key={r.id}><Link href={`/reports/${r.id}`} className="flex justify-between rounded-lg border bg-white p-3 text-sm hover:border-indigo-300"><span>{r.title}</span><span className="text-gray-600">{fmtDate(r.created_at)} · {inr(r.price_paise)}</span></Link></li>))}</ul>
      <p className="mt-8 text-center text-xs text-gray-500">The price is charged from your wallet once, when you confirm. Buying the same report twice by accident (for example a double click) charges only once.</p>
    </main>
  );
}
