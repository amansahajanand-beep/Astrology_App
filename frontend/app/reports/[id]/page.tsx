"use client";

import { use } from "react";
import KundaliChart from "@/components/KundaliChart";
import { Alert, Button, Card, PageHeader, Spinner } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { useRequireAuth } from "@/hooks/useRequireAuth";
import { deg, fmtDate, fmtDay, inr } from "@/lib/format";
import type { Finding, KundaliChartData, MatchResult, ReportFull } from "@/types/api";

/* eslint-disable @typescript-eslint/no-explicit-any */
const ORDER = ["Sun", "Moon", "Mars", "Mercury", "Jupiter", "Venus", "Saturn", "Rahu", "Ketu"];
const LVL = ["", "Mahadasha", "Antardasha", "Pratyantardasha"];

function Findings({ items, title }: { items: Finding[]; title: string }) {
  return (
    <Card className="break-inside-avoid">
      <h3 className="mb-2 font-semibold">{title}</h3>
      <ul className="space-y-3 text-sm">{items.map((f) => (
        <li key={f.name}><p><strong>{f.name}</strong> - <span className={f.present ? "text-indigo-700" : "text-gray-500"}>{f.present ? "indicated" : "not indicated"}</span></p>
          {f.present && f.meaning && <p className="text-xs text-gray-700">{f.meaning}</p>}<p className="text-xs text-gray-500">Rule: {f.rule}</p>{f.note && <p className="text-xs text-gray-500">{f.note}</p>}</li>))}</ul>
    </Card>
  );
}

function Transits({ t }: { t: any }) {
  return (
    <Card className="break-inside-avoid">
      <h3 className="mb-2 font-semibold">Planets now (from your Moon sign and Lagna)</h3>
      <table className="w-full text-sm"><thead className="text-left text-xs uppercase text-gray-500"><tr><th>Planet</th><th>Sign</th><th>From Moon</th><th>From Lagna</th></tr></thead>
        <tbody>{ORDER.map((n) => <tr key={n} className="border-t"><td className="py-1">{n}</td><td>{t.planets[n].sign}</td><td>{t.planets[n].house_from_moon}</td><td>{t.planets[n].house_from_lagna}</td></tr>)}</tbody></table>
      {t.saturn_status.active && <p className="mt-2 text-sm">Saturn: {t.saturn_status.label}</p>}
    </Card>
  );
}

function KundaliBody({ p }: { p: any }) {
  const c: KundaliChartData = p.chart;
  const retro = Object.entries(c.planets).filter(([, x]) => x.retrograde).map(([n]) => n);
  return (
    <div className="space-y-4">
      <Card className="break-inside-avoid"><p>Ascendant: <strong>{c.ascendant.sign}</strong> {deg(c.ascendant.degree_in_sign)} · {c.ascendant.nakshatra.name}, pada {c.ascendant.nakshatra.pada}</p>
        <p className="text-xs text-gray-500">Sidereal zodiac, Lahiri ayanamsha, whole-sign houses. Engine {p.engine_version}.</p></Card>
      <div className="grid gap-4 sm:grid-cols-3 break-inside-avoid">
        <KundaliChart title="Rashi (D1)" varga={c.divisional.D1} retro={retro} /><KundaliChart title="Navamsa (D9)" varga={c.divisional.D9} /><KundaliChart title="Dashamsa (D10)" varga={c.divisional.D10} />
      </div>
      <Card className="overflow-x-auto break-inside-avoid"><h3 className="mb-2 font-semibold">Planetary positions</h3>
        <table className="w-full min-w-[560px] text-sm"><thead className="text-left text-xs uppercase text-gray-500"><tr><th>Planet</th><th>Sign</th><th>Degree</th><th>House</th><th>Nakshatra</th><th>Status</th></tr></thead>
          <tbody>{ORDER.map((n) => { const x = c.planets[n]; return <tr key={n} className="border-t"><td className="py-1">{n}</td><td>{x.sign}</td><td>{deg(x.degree_in_sign)}</td><td>{x.house}</td><td>{x.nakshatra.name} ({x.nakshatra.pada})</td>
            <td className="capitalize text-gray-600">{[x.dignity, x.retrograde && n !== "Rahu" && n !== "Ketu" ? "retrograde" : null].filter(Boolean).join(", ") || "-"}</td></tr>; })}</tbody></table></Card>
      <Card className="break-inside-avoid"><h3 className="mb-2 font-semibold">Running Dasha (as of the report date)</h3>
        <ul className="text-sm">{p.current_dasha.map((d: any) => <li key={d.level}>{LVL[d.level]}: <strong>{d.lords[d.lords.length - 1]}</strong> until {fmtDay(d.end)}</li>)}</ul></Card>
      <Card className="break-inside-avoid"><h3 className="mb-2 font-semibold">Vimshottari timeline</h3>
        <ul className="space-y-1 text-sm">{p.dasha_timeline.filter((d: any) => d.level === 1).map((d: any) => (
          <li key={d.start}><strong>{d.lords[0]}</strong> {fmtDay(d.start)} - {fmtDay(d.end)}</li>))}</ul>
        <p className="mt-2 text-xs text-gray-500">The first period began before birth; only its balance applies.</p></Card>
      <Findings title="Yogas (rule-based indicators)" items={p.analysis.yogas} />
      <Findings title="Doshas (rule-based indicators)" items={p.analysis.doshas} />
      <Transits t={p.transits_now} />
    </div>
  );
}

function MatchingBody({ p }: { p: any }) {
  const m: MatchResult = p.matching;
  return (
    <div className="space-y-4">
      <Card><p>{m.people.groom} (groom role) &amp; {m.people.bride} (bride role)</p>
        <p className="text-4xl font-semibold">{m.total}<span className="text-lg text-gray-500"> / {m.max}</span></p><p className="text-sm">In the {m.band}.</p></Card>
      <Card className="break-inside-avoid"><table className="w-full text-sm"><thead className="text-left text-xs uppercase text-gray-500"><tr><th>Koota</th><th>Score</th><th>Basis</th></tr></thead>
        <tbody>{m.kootas.map((k) => <tr key={k.name} className="border-t align-top"><td className="py-1 font-medium">{k.name}</td><td>{k.score}/{k.max}</td><td className="text-gray-600">{k.detail}{k.note && <span className="block text-xs text-gray-500">{k.note}</span>}</td></tr>)}</tbody></table></Card>
      <Findings title="Manglik indicators" items={[m.manglik.groom, m.manglik.bride].map((f, i) => ({ ...f, name: `${i ? m.people.bride : m.people.groom}: ${f.name}` }))} />
      <ul className="list-disc pl-5 text-xs text-gray-500">{m.notes.map((n) => <li key={n}>{n}</li>)}<li>Table variant: {m.table_variant}</li></ul>
    </div>
  );
}

function TransitBody({ p }: { p: any }) {
  return (
    <div className="space-y-4">
      <Transits t={p.transits_now} />
      <Card className="break-inside-avoid"><h3 className="mb-2 font-semibold">Sign changes of Jupiter, Saturn, Rahu and Ketu, {fmtDay(p.window.from)} to {fmtDay(p.window.to)}</h3>
        {p.ingresses.length === 0 ? <p className="text-sm text-gray-600">None of these planets changes sign in this window.</p> : (
          <ul className="space-y-3 text-sm">{p.ingresses.map((e: any) => (
            <li key={e.planet + e.at}><strong>{e.planet}</strong> moves {e.from_sign} → {e.to_sign} on {fmtDay(e.at)}{e.retrograde && e.planet !== "Rahu" && e.planet !== "Ketu" ? " (retrograde)" : ""}
              <span className="block text-gray-600">From your Moon sign: house {e.house_from_moon}; from your Lagna: house {e.house_from_lagna}. Emphasis: {e.focus}.{e.saturn_status && ` Saturn status: ${e.saturn_status}.`}</span></li>))}</ul>)}
      </Card>
      <Card className="break-inside-avoid"><h3 className="mb-2 font-semibold">Antardashas running in this window</h3>
        <ul className="space-y-1 text-sm">{p.dasha_in_window.map((d: any) => <li key={d.start}>{d.lords.join(" / ")}: {fmtDay(d.start)} - {fmtDay(d.end)}</li>)}</ul></Card>
    </div>
  );
}

export default function ReportPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { ready } = useRequireAuth();
  const { data: r, loading, error } = useApi<ReportFull>(`/reports/${id}`, ready);
  if (!ready || loading) return <Spinner />;
  if (error || !r) return <main className="mx-auto max-w-3xl px-4 py-8"><Alert>{error ?? "Report not found"}</Alert></main>;
  const p = r.payload;
  return (
    <main className="mx-auto max-w-4xl px-4 py-8">
      <PageHeader title={r.title} subtitle={`${p.profile.name} · generated ${fmtDate(r.created_at)} · ${inr(r.price_paise)}`}
        action={<span className="print:hidden"><Button variant="secondary" onClick={() => window.print()}>Print / save as PDF</Button></span>} />
      {p.birth_time_warning && <div className="mb-4"><Alert kind="warn">{p.birth_time_warning}</Alert></div>}
      {r.type === "kundali" && <KundaliBody p={p} />}
      {r.type === "matching" && <MatchingBody p={p} />}
      {r.type === "transit" && <TransitBody p={p} />}
      <p className="mt-8 text-center text-xs text-gray-500">{p.disclaimer} Method: engine {p.engine_version}, rule set {p.rule_version}.</p>
    </main>
  );
}
