"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Alert, Button, Card, LinkButton, PageHeader, Select, Spinner } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { useRequireAuth } from "@/hooks/useRequireAuth";
import { api } from "@/services/api";
import { fmtDay } from "@/lib/format";
import type { BirthProfile, DailyHoroscope } from "@/types/api";

const hhmm = (iso?: string) => (iso ? iso.slice(11, 16) : "—");
const dayTime = (iso: string) => `${fmtDay(iso.slice(0, 10))}, ${hhmm(iso)}`;
const addDays = (d: string, n: number) => { const x = new Date(d + "T00:00:00Z"); x.setUTCDate(x.getUTCDate() + n); return x.toISOString().slice(0, 10); };

export default function HoroscopePage() {
  const { ready } = useRequireAuth();
  const profiles = useApi<BirthProfile[]>("/birth-profiles", ready);
  const [picked, setPicked] = useState("");
  const pid = picked || (profiles.data?.find((p) => p.is_default) ?? profiles.data?.[0])?.id || "";
  const [on, setOn] = useState<string | null>(null);
  const [data, setData] = useState<DailyHoroscope | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!pid) return;
    let cancelled = false;
    setBusy(true); setErr(null); // eslint-disable-line react-hooks/set-state-in-effect
    api<DailyHoroscope>(`/horoscope/daily?profile_id=${pid}${on ? `&on=${on}` : ""}`).then(
      (d) => { if (!cancelled) { setData(d); setBusy(false); } },
      (e) => { if (!cancelled) { setErr(e instanceof Error ? e.message : "Could not load"); setBusy(false); } });
    return () => { cancelled = true; };
  }, [pid, on]);

  if (!ready || profiles.loading) return <Spinner />;
  if (profiles.data?.length === 0) return (
    <main className="mx-auto max-w-3xl px-4 py-8"><PageHeader title="Daily horoscope" />
      <Card><p>Add your birth details to see a personalised daily reading.</p><div className="mt-3"><LinkButton href="/profiles/new">Add birth details</LinkButton></div></Card></main>);
  const d = data, p = d?.panchang;
  return (
    <main className="mx-auto max-w-5xl px-4 py-8">
      <PageHeader title="Daily horoscope & Panchang" subtitle="Calculated for your birth chart and your birthplace. Facts first; interpretation is general guidance, never a prediction." />
      <div className="mb-4 flex flex-wrap items-end gap-3">
        <label className="text-sm"><span className="block text-gray-600">Profile</span>
          <Select value={pid} onChange={(e) => { setPicked(e.target.value); setOn(null); }}>{profiles.data?.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</Select></label>
        <Button variant="secondary" onClick={() => d && setOn(addDays(d.date, -1))} disabled={busy || !d}>← Previous day</Button>
        <Button variant="secondary" onClick={() => setOn(null)} disabled={busy}>Today</Button>
        <Button variant="secondary" onClick={() => d && setOn(addDays(d.date, 1))} disabled={busy || !d}>Next day →</Button>
      </div>
      {err && <Alert>{err}</Alert>}
      {busy && !d && <Spinner />}
      {d && p && (
        <div className={busy ? "opacity-60" : ""}>
          <h2 className="mb-3 text-lg font-medium">{fmtDay(d.date)} · {p.vara.name}</h2>
          {d.saturn_status.active && <div className="mb-4"><Alert kind="info">Saturn status: {d.saturn_status.label}. A long-running theme, not a daily event.</Alert></div>}
          <div className="grid gap-4 md:grid-cols-2">
            <Card>
              <h3 className="mb-2 font-semibold">Panchang <span className="text-xs font-normal text-gray-500">({d.evaluated_at})</span></h3>
              <dl className="grid grid-cols-[7rem_1fr] gap-y-1.5 text-sm">
                <dt className="text-gray-500">Sunrise / sunset</dt><dd>{hhmm(p.sunrise?.local)} / {hhmm(p.sunset?.local)}</dd>
                <dt className="text-gray-500">Tithi</dt><dd>{p.tithi.paksha} {p.tithi.name} <span className="text-gray-500">until {dayTime(p.tithi.ends_at.local)}</span></dd>
                <dt className="text-gray-500">Nakshatra</dt><dd>{p.nakshatra.name} (pada {p.nakshatra.pada}) <span className="text-gray-500">until {dayTime(p.nakshatra.ends_at.local)}</span></dd>
                <dt className="text-gray-500">Yoga</dt><dd>{p.yoga.name} <span className="text-gray-500">until {dayTime(p.yoga.ends_at.local)}</span></dd>
                <dt className="text-gray-500">Karana</dt><dd>{p.karana.name} <span className="text-gray-500">until {dayTime(p.karana.ends_at.local)}</span></dd>
                <dt className="text-gray-500">Sun / Moon sign</dt><dd>{p.sun_sign} / {p.moon_sign}</dd>
              </dl>
              <p className="mt-2 text-xs text-gray-500">Times are local to {p.timezone}.</p>
            </Card>
            <Card>
              <h3 className="mb-2 font-semibold">The Moon today, from your Moon sign</h3>
              <p className="text-sm">Moon in <strong>{d.moon_today.sign}</strong> ({d.moon_today.nakshatra}) is in house <strong>{d.moon_today.house_from_natal_moon}</strong> from your natal Moon ({d.natal.moon_sign}).</p>
              <p className="mt-2 text-sm">Emphasis: <strong>{d.moon_today.focus}</strong>.</p>
              <p className="mt-2 text-sm">Traditional grouping: <span className="rounded bg-gray-100 px-1.5 py-0.5">{d.moon_today.traditional_rating}</span></p>
              <p className="mt-2 text-xs text-gray-500">{d.moon_today.note}</p>
            </Card>
            <Card>
              <h3 className="mb-2 font-semibold">Slow-moving transits</h3>
              <table className="w-full text-sm"><thead className="text-left text-xs uppercase text-gray-500"><tr><th className="pr-3 pb-1">Planet</th><th className="pr-3">Sign</th><th className="pr-3">House</th><th>Emphasis</th></tr></thead>
                <tbody>{Object.entries(d.slow_transits).map(([n, t]) => (
                  <tr key={n} className="border-t"><td className="py-1.5 pr-3 whitespace-nowrap">{n}{t.retrograde && n !== "Rahu" && n !== "Ketu" ? " ᴿ" : ""}</td><td className="pr-3">{t.sign}</td><td className="pr-3">{t.house_from_lagna}</td><td className="text-gray-600">{t.focus}</td></tr>))}</tbody></table>
            </Card>
            <Card>
              <h3 className="mb-2 font-semibold">Your running Dasha</h3>
              <ul className="space-y-1 text-sm">{d.dasha.map((x) => (
                <li key={x.level} className="flex justify-between"><span><span className="text-gray-500">{["", "Mahadasha", "Antardasha", "Pratyantardasha"][x.level]}:</span> <strong>{x.lords[x.lords.length - 1]}</strong></span><span className="text-gray-600">until {fmtDay(x.end)}</span></li>))}</ul>
              <p className="mt-3 text-sm"><Link href="/astrologers" className="text-indigo-700 underline">Ask an AI astrologer what this means for you</Link></p>
            </Card>
          </div>
          <p className="mt-6 text-center text-xs text-gray-500">{d.disclaimer}</p>
        </div>
      )}
    </main>
  );
}
