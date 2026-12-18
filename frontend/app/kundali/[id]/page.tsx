"use client";

import Link from "next/link";
import { use, useState } from "react";
import KundaliChart from "@/components/KundaliChart";
import { Alert, Card, LinkButton, PageHeader, Spinner } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { useRequireAuth } from "@/hooks/useRequireAuth";
import { deg, fmtDay } from "@/lib/format";
import type { BirthProfile, DashaPeriod, Kundali } from "@/types/api";

const TABS = [["D1", "Rashi (D1)"], ["D9", "Navamsa (D9)"], ["D10", "Dashamsa (D10)"]] as const;
const ORDER = ["Sun", "Moon", "Mars", "Mercury", "Jupiter", "Venus", "Saturn", "Rahu", "Ketu"];
const LEVEL = ["", "Mahadasha", "Antardasha", "Pratyantardasha"];

export default function KundaliPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { ready } = useRequireAuth();
  const k = useApi<Kundali>(`/kundali/${id}`, ready);
  const profile = useApi<BirthProfile>(`/birth-profiles/${id}`, ready);
  const cur = useApi<{ periods: DashaPeriod[] }>(`/kundali/${id}/dasha?level=3&current_only=true`, ready);
  const maha = useApi<{ periods: DashaPeriod[] }>(`/kundali/${id}/dasha?level=1`, ready);
  const [tab, setTab] = useState<"D1" | "D9" | "D10">("D1");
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
        action={<LinkButton href="/astrologers">Consult an AI astrologer</LinkButton>} />
      {k.data.warnings.map((w) => <div key={w} className="mb-3"><Alert kind="warn">{w}</Alert></div>)}

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <div className="mb-4 flex gap-1" role="tablist" aria-label="Charts">
            {TABS.map(([key, label]) => (
              <button key={key} role="tab" aria-selected={tab === key} onClick={() => setTab(key)}
                className={`rounded-md px-3 py-1.5 text-sm ${tab === key ? "bg-indigo-600 text-white" : "bg-gray-100 text-gray-700 hover:bg-gray-200"}`}>{label}</button>
            ))}
          </div>
          <KundaliChart title={TABS.find((t) => t[0] === tab)![1]} varga={c.divisional[tab]} retro={tab === "D1" ? retro : []} />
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
              <summary className="cursor-pointer text-indigo-700">All Mahadashas</summary>
              <ul className="mt-2 space-y-1">
                {maha.data?.periods.map((d) => {
                  const active = new Date(d.start).getTime() <= now && now < new Date(d.end).getTime();
                  return <li key={d.start} className={`flex justify-between ${active ? "font-semibold text-indigo-700" : "text-gray-700"}`}>
                    <span>{d.lords[0]}</span><span>{fmtDay(d.start)} – {fmtDay(d.end)}</span></li>;
                })}
              </ul>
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
      <p className="mt-6 text-center text-sm text-gray-600">
        Want this explained? <Link href="/astrologers" className="text-indigo-700 underline">Chat with an AI astrologer</Link> — your first minute is free.
      </p>
    </main>
  );
}
