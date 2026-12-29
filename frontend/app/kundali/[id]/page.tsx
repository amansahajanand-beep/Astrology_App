"use client";

import Link from "next/link";
import { use, useState } from "react";
import AshtakavargaCard from "@/components/AshtakavargaCard";
import KundaliChart from "@/components/KundaliChart";
import { Alert, Card, LinkButton, PageHeader, Spinner } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { useRequireAuth } from "@/hooks/useRequireAuth";
import { MAIN_CHARTS, OTHER_CHARTS, getVarga, isOther } from "@/lib/charts";
import { deg, fmtDay } from "@/lib/format";
import type { BirthProfile, DashaPeriod, Finding, Kundali } from "@/types/api";

const ORDER = ["Sun", "Moon", "Mars", "Mercury", "Jupiter", "Venus", "Saturn", "Rahu", "Ketu"];
const LEVEL = ["", "Mahadasha", "Antardasha", "Pratyantardasha"];

const label = (k: string) => k.replace(/_/g, " ");
const show = (v: unknown): string => Array.isArray(v) ? v.join("; ") : typeof v === "boolean" ? (v ? "yes" : "no") : String(v);

function FindingCard({ f }: { f: Finding }) {
  const facts = Object.entries(f.details).filter(([, v]) => v !== null && v !== undefined && !(Array.isArray(v) && v.length === 0));
  return (
    <li className="rounded-lg border border-indigo-100 bg-indigo-50/40 p-3 text-sm">
      <p className="font-semibold text-indigo-900">{f.name}</p>
      {f.meaning && <p className="mt-1 text-gray-800">{f.meaning}</p>}
      <p className="mt-2 text-xs text-gray-600"><span className="font-medium">Why it applies:</span> {f.rule}</p>
      {facts.length > 0 && <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-xs text-gray-600">
        {facts.map(([k, v]) => <div key={k} className="contents"><dt className="capitalize text-gray-500">{label(k)}</dt><dd>{show(v)}</dd></div>)}
      </dl>}
      {f.note && <p className="mt-1 text-xs italic text-gray-500">{f.note}</p>}
    </li>
  );
}

function YogaDosha({ id, enabled }: { id: string; enabled: boolean }) {
  const a = useApi<{ yogas: Finding[]; doshas: Finding[] }>(`/kundali/${id}/yogas`, enabled);
  if (a.loading) return <Card className="mt-6"><Spinner label="Checking yogas and doshas…" /></Card>;
  if (a.error || !a.data) return <div className="mt-6"><Alert>{a.error ?? "Could not load yogas and doshas"}</Alert></div>;
  const group = (title: string, items: Finding[], none: string) => {
    const on = items.filter((x) => x.present), off = items.filter((x) => !x.present);
    return (
      <div>
        <h3 className="mb-2 font-semibold">{title} <span className="text-sm font-normal text-gray-500">({on.length} of {items.length} indicated)</span></h3>
        {on.length ? <ul className="space-y-3">{on.map((f) => <FindingCard key={f.name} f={f} />)}</ul> : <p className="text-sm text-gray-600">{none}</p>}
        {off.length > 0 && <details className="mt-3 text-sm"><summary className="cursor-pointer text-indigo-700">Checked and not indicated ({off.length})</summary>
          <ul className="mt-2 space-y-1.5 text-gray-600">{off.map((f) => <li key={f.name}><span className="font-medium text-gray-700">{f.name}</span> <span className="text-xs">— {f.rule}</span></li>)}</ul></details>}
      </div>
    );
  };
  return (
    <Card className="mt-6">
      <h2 className="mb-1 font-semibold">Yogas &amp; Doshas</h2>
      <p className="mb-4 text-xs text-gray-500">Rule-based indicators from the classical forms, each showing the exact rule applied. Definitions differ between traditions and teachers; these describe tendencies, not certainties.</p>
      <div className="grid gap-6 lg:grid-cols-2">
        {group("Yogas", a.data.yogas, "None of the checked yogas apply to this chart.")}
        {group("Doshas", a.data.doshas, "None of the checked doshas are indicated.")}
      </div>
    </Card>
  );
}

function DashaTree({ periods, now }: { periods: DashaPeriod[]; now: number }) {
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const key = (d: DashaPeriod) => d.lords.join(">");
  const isNow = (d: DashaPeriod) => new Date(d.start).getTime() <= now && now < new Date(d.end).getTime();
  const kids = (parent: DashaPeriod) =>
    periods.filter((d) => d.level === parent.level + 1 && parent.lords.every((l, i) => d.lords[i] === l));
  const rows = (list: DashaPeriod[]) => (
    <ul className="space-y-1">
      {list.map((d) => {
        const k = key(d), canOpen = d.level < 3, isOpen = !!open[k];
        return (
          <li key={k}>
            <div className={`flex items-center justify-between gap-2 ${isNow(d) ? "font-semibold text-indigo-700" : "text-gray-700"}`}>
              <button type="button" disabled={!canOpen} onClick={() => setOpen((o) => ({ ...o, [k]: !o[k] }))}
                className="flex items-center gap-1 text-left disabled:cursor-default">
                <span className="w-4 text-xs">{canOpen ? (isOpen ? "▾" : "▸") : ""}</span>
                <span>{d.lords.join(" – ")}</span>
                <span className="text-xs font-normal text-gray-500">{LEVEL[d.level]}</span>
              </button>
              <span className="whitespace-nowrap">{fmtDay(d.start)} – {fmtDay(d.end)}</span>
            </div>
            {canOpen && isOpen && <div className="ml-5 mt-1 border-l pl-3">{rows(kids(d))}</div>}
          </li>
        );
      })}
    </ul>
  );
  return rows(periods.filter((d) => d.level === 1));
}

export default function KundaliPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { ready } = useRequireAuth();
  const k = useApi<Kundali>(`/kundali/${id}`, ready);
  const profile = useApi<BirthProfile>(`/birth-profiles/${id}`, ready);
  const cur = useApi<{ periods: DashaPeriod[] }>(`/kundali/${id}/dasha?level=3&current_only=true`, ready);
  const maha = useApi<{ periods: DashaPeriod[] }>(`/kundali/${id}/dasha?level=3`, ready);
  const [tab, setTab] = useState<string>("D1");
  const [now] = useState(() => Date.now());

  if (!ready || k.loading) return <Spinner label="Calculating your Kundali…" />;
  if (k.error || !k.data) return <main className="mx-auto max-w-3xl px-4 py-8"><Alert>{k.error ?? "Could not load the Kundali"}</Alert></main>;
  const c = k.data.chart;
  const retro = Object.entries(c.planets).filter(([, p]) => p.retrograde).map(([n]) => n);
  const p = profile.data;

  return (
    <main className="mx-auto max-w-6xl px-4 py-8">
      <PageHeader title={p ? `${p.name}'s Kundali` : "Kundali"}
        subtitle={p ? `${fmtDay(p.date_of_birth)}, ${p.time_of_birth.slice(0, 5)} · ${p.place_name}` : undefined}
        action={<div className="flex gap-2"><Link href={`/profiles/${id}/edit`} className="rounded-lg border border-gray-300 px-3 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50">Edit birth details</Link><LinkButton href="/astrologers">Consult an AI astrologer</LinkButton></div>} />
      {k.data.warnings.map((w) => <div key={w} className="mb-3"><Alert kind="warn">{w}</Alert></div>)}

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <div className="mb-3 flex gap-1 text-sm" role="group" aria-label="Chart category">
            {([["main", "Main charts"], ["other", "Other charts"]] as const).map(([cat, label]) => {
              const active = (cat === "other") === isOther(tab);
              return (
                <button key={cat} aria-pressed={active} onClick={() => setTab(cat === "other" ? OTHER_CHARTS[0].key : "D1")}
                  className={`rounded-md border px-3 py-1.5 ${active ? "border-indigo-600 bg-indigo-50 font-medium text-indigo-700" : "border-gray-300 text-gray-600 hover:bg-gray-50"}`}>{label}</button>
              );
            })}
          </div>
          <div className="mb-4 flex flex-wrap gap-1" role="tablist" aria-label="Charts">
            {(isOther(tab) ? OTHER_CHARTS : MAIN_CHARTS).filter((d) => getVarga(c, d.key)).map((d) => (
              <button key={d.key} role="tab" aria-selected={tab === d.key} onClick={() => setTab(d.key)}
                className={`rounded-md px-3 py-1.5 text-sm ${tab === d.key ? "bg-indigo-600 text-white" : "bg-gray-100 text-gray-700 hover:bg-gray-200"}`}>{d.label}</button>
            ))}
          </div>
          {(() => {
            const def = [...MAIN_CHARTS, ...OTHER_CHARTS].find((d) => d.key === tab) ?? MAIN_CHARTS[0];
            const v = getVarga(c, def.key) ?? c.divisional.D1;
            return (<>
              <KundaliChart title={def.label} varga={v} retro={tab === "D1" ? retro : []} layout="north" />
              <p className="mt-2 text-center text-xs text-gray-500">{def.about}</p>
            </>);
          })()}
          <p className="mt-3 text-center text-xs text-gray-500">Sidereal zodiac, Lahiri ayanamsha ({c.ayanamsha_deg.toFixed(2)}°), whole-sign houses. ᴿ = retrograde.</p>
        </Card>

        <div className="space-y-6">
          <Card>
            <h2 className="mb-3 font-semibold">Ascendant</h2>
            <p className="text-lg">{c.ascendant.sign} <span className="text-sm text-gray-600">{deg(c.ascendant.degree_in_sign)} · {c.ascendant.nakshatra.name}, pada {c.ascendant.nakshatra.pada}</span></p>
          </Card>
          <Card>
            <h2 className="mb-3 font-semibold">Current Dasha periods</h2>
            {cur.loading ? <Spinner /> : (
              <ul className="space-y-2 text-sm">
                {cur.data?.periods.sort((a, b) => a.level - b.level).map((d) => (
                  <li key={d.level} className="flex justify-between gap-3">
                    <span><span className="text-gray-500">{LEVEL[d.level]}:</span> <strong>{d.lords[d.lords.length - 1]}</strong></span>
                    <span className="text-gray-600">until {fmtDay(d.end)}</span>
                  </li>
                ))}
              </ul>
            )}
            <details className="mt-4 text-sm">
              <summary className="cursor-pointer text-indigo-700">All Mahadashas (tap one for Antardasha, then Pratyantardasha)</summary>
              <div className="mt-2">{maha.loading ? <Spinner /> : <DashaTree periods={maha.data?.periods ?? []} now={now} />}</div>
              <p className="mt-2 text-xs text-gray-500">The first period began before birth; only its balance applies to you.</p>
            </details>
          </Card>
        </div>
      </div>

      <Card className="mt-6 overflow-x-auto">
        <h2 className="mb-3 font-semibold">Planetary positions</h2>
        <table className="w-full min-w-[640px] text-left text-sm">
          <thead className="text-xs uppercase text-gray-500"><tr>
            <th className="py-2 pr-3">Planet</th><th className="pr-3">Sign</th><th className="pr-3">Degree</th><th className="pr-3">House</th>
            <th className="pr-3">Nakshatra (pada)</th><th className="pr-3">Status</th><th>D9 sign</th></tr></thead>
          <tbody>
            {ORDER.map((n) => { const pl = c.planets[n]; return (
              <tr key={n} className="border-t">
                <td className="py-2 pr-3 font-medium">{n}</td><td className="pr-3">{pl.sign}</td><td className="pr-3">{deg(pl.degree_in_sign)}</td>
                <td className="pr-3">{pl.house}</td><td className="pr-3">{pl.nakshatra.name} ({pl.nakshatra.pada})</td>
                <td className="pr-3 capitalize text-gray-600">{[pl.dignity, pl.retrograde && n !== "Rahu" && n !== "Ketu" ? "retrograde" : null].filter(Boolean).join(", ") || "—"}</td>
                <td>{c.divisional.D9.planets[n].sign}</td>
              </tr>); })}
          </tbody>
        </table>
      </Card>
      {c.ashtakavarga && <AshtakavargaCard a={c.ashtakavarga} />}

      <YogaDosha id={id} enabled={ready} />
      <p className="mt-6 text-center text-sm text-gray-600">
        Want this explained? <Link href="/astrologers" className="text-indigo-700 underline">Chat with an AI astrologer</Link> — your first minute is free.
      </p>
    </main>
  );
}
