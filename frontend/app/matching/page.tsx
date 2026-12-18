"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Alert, Button, Card, PageHeader, Select, Spinner } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { useRequireAuth } from "@/hooks/useRequireAuth";
import { api, ApiError } from "@/services/api";
import { inr } from "@/lib/format";
import type { BirthProfile, CatalogItem, MatchResult, ReportFull } from "@/types/api";

export default function MatchingPage() {
  const { ready } = useRequireAuth();
  const router = useRouter();
  const profiles = useApi<BirthProfile[]>("/birth-profiles", ready);
  const catalog = useApi<CatalogItem[]>("/reports/catalog", ready);
  const [groom, setGroom] = useState(""); const [bride, setBride] = useState("");
  const [res, setRes] = useState<MatchResult | null>(null);
  const [err, setErr] = useState<{ msg: string; code?: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const price = catalog.data?.find((c) => c.type === "matching")?.price_paise;

  async function run() {
    setBusy(true); setErr(null); setRes(null);
    try { setRes(await api<MatchResult>("/matching", { method: "POST", body: { groom_profile_id: groom, bride_profile_id: bride } })); }
    catch (e) { setErr({ msg: e instanceof Error ? e.message : "Failed" }); } finally { setBusy(false); }
  }
  async function save() {
    setBusy(true); setErr(null);
    try {
      const r = await api<ReportFull>("/reports", { method: "POST", body: { type: "matching", profile_id: groom, partner_profile_id: bride, idempotency_key: crypto.randomUUID() } });
      router.push(`/reports/${r.id}`);
    } catch (e) { setErr({ msg: e instanceof Error ? e.message : "Failed", code: e instanceof ApiError ? e.status : undefined }); setBusy(false); }
  }

  if (!ready || profiles.loading) return <Spinner />;
  const list = profiles.data ?? [];
  if (list.length < 2) return (
    <main className="mx-auto max-w-3xl px-4 py-8"><PageHeader title="Marriage matching" />
      <Card><p>Matching needs two saved birth profiles (yours and your partner&apos;s). You have {list.length}.</p>
        <Link href="/profiles/new" className="mt-3 inline-block rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white">Add a birth profile</Link></Card></main>);
  return (
    <main className="mx-auto max-w-4xl px-4 py-8">
      <PageHeader title="Marriage matching (Ashtakoota)" subtitle="Traditional 36-point Guna Milan from the Moon positions of two charts. A conversation starter, not a verdict." />
      <Card>
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="text-sm"><span className="block text-gray-600">Groom role</span><Select value={groom} onChange={(e) => setGroom(e.target.value)}><option value="">Choose…</option>{list.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</Select></label>
          <label className="text-sm"><span className="block text-gray-600">Bride role</span><Select value={bride} onChange={(e) => setBride(e.target.value)}><option value="">Choose…</option>{list.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</Select></label>
        </div>
        <p className="mt-2 text-xs text-gray-500">The scoring is directional, so the roles matter. Swap them to compare; either assignment is fine for any couple.</p>
        <div className="mt-4"><Button onClick={run} disabled={busy || !groom || !bride || groom === bride}>{busy ? "Calculating…" : "Check compatibility"}</Button></div>
      </Card>
      {err && <div className="mt-4"><Alert>{err.msg}{err.code === 402 && <> <Link href="/wallet" className="underline">Recharge your wallet</Link></>}</Alert></div>}
      {res && (
        <div className="mt-6 space-y-4">
          <Card>
            <p className="text-sm text-gray-600">{res.people.groom} & {res.people.bride}</p>
            <p className="text-4xl font-semibold">{res.total}<span className="text-lg text-gray-500"> / {res.max}</span></p>
            <p className="text-sm text-gray-700">Falls in the {res.band}.</p>
            <table className="mt-4 w-full text-sm"><thead className="text-left text-xs uppercase text-gray-500"><tr><th>Koota</th><th>Score</th><th>Basis</th></tr></thead>
              <tbody>{res.kootas.map((k) => (
                <tr key={k.name} className="border-t align-top"><td className="py-1.5 font-medium">{k.name}</td><td>{k.score} / {k.max}</td>
                  <td className="text-gray-600">{k.detail}{k.note && <span className="block text-xs text-gray-500">{k.note}</span>}</td></tr>))}</tbody></table>
          </Card>
          <Card>
            <h2 className="mb-2 font-semibold">Manglik indicator</h2>
            {(["groom", "bride"] as const).map((r) => (
              <p key={r} className="text-sm"><strong>{res.people[r]}:</strong> {res.manglik[r].present ? "Mars is in a Manglik position from the Lagna" : "not Manglik from the Lagna"}
                {Boolean(res.manglik[r].details.also_from_moon) && " (also from the Moon)"}{Boolean(res.manglik[r].details.also_from_venus) && " (also from Venus)"}.</p>))}
            <p className="mt-2 text-xs text-gray-500">{res.manglik.groom.note}</p>
          </Card>
          <ul className="list-disc space-y-1 pl-5 text-xs text-gray-500">{res.notes.map((n) => <li key={n}>{n}</li>)}<li>Table variant: {res.table_variant}.</li></ul>
          <Card><p className="text-sm">Want this saved as a printable report? {price != null && <>It costs <strong>{inr(price)}</strong> from your wallet.</>}</p>
            <div className="mt-3"><Button variant="secondary" onClick={save} disabled={busy}>Save as report</Button></div></Card>
        </div>
      )}
    </main>
  );
}
