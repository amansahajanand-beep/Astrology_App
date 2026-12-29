"use client";

import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { Alert, Button, Card, Field, Input, PageHeader, Select, Spinner } from "@/components/ui";
import { useRequireAuth } from "@/hooks/useRequireAuth";
import { api } from "@/services/api";
import type { BirthProfile, BirthProfileInput } from "@/types/api";

type Place = { id: number; name: string; admin1?: string; country?: string; latitude: number; longitude: number; timezone?: string };
const placeLabel = (p: Place) => [p.name, p.admin1, p.country].filter(Boolean).join(", ");

// Quick presets; any other place is found via the place search on the "Place of birth" field.
const CITIES = [
  ["Delhi", 28.6139, 77.209], ["Mumbai", 19.076, 72.8777], ["Kolkata", 22.5726, 88.3639], ["Chennai", 13.0827, 80.2707],
  ["Bengaluru", 12.9716, 77.5946], ["Hyderabad", 17.385, 78.4867], ["Pune", 18.5204, 73.8567],
  ["Ahmedabad", 23.0225, 72.5714], ["Jaipur", 26.9124, 75.7873], ["Lucknow", 26.8467, 80.9462],
] as const;

export default function ProfileForm({ initial }: { initial?: BirthProfile }) {
  const { ready } = useRequireAuth();
  const editing = !!initial;
  const router = useRouter();
  const zones = useMemo<string[]>(() => {
    try { return (Intl as unknown as { supportedValuesOf(k: string): string[] }).supportedValuesOf("timeZone"); }
    catch { return ["Asia/Kolkata"]; }
  }, []);
  const [f, setF] = useState({ name: initial?.name ?? "", gender: initial?.gender ?? "", date_of_birth: initial?.date_of_birth ?? "",
    time_of_birth: initial?.time_of_birth.slice(0, 5) ?? "", time_accuracy: initial?.time_accuracy ?? "exact",
    place_name: initial?.place_name ?? "", latitude: initial ? String(initial.latitude) : "", longitude: initial ? String(initial.longitude) : "",
    timezone: initial?.timezone ?? "Asia/Kolkata" });
  const [fold, setFold] = useState<0 | 1 | null>(null);
  const [needFold, setNeedFold] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [matches, setMatches] = useState<Place[]>([]);
  const [searching, setSearching] = useState(false);
  const [open, setOpen] = useState(false);
  const picked = useRef<string>(initial?.place_name ?? "");   // label just chosen, so we don't re-search it
  useEffect(() => {
    const q = f.place_name.trim();
    if (q.length < 2 || q === picked.current) { setMatches([]); return; }
    const ctl = new AbortController();
    const t = setTimeout(async () => {
      setSearching(true);
      try {
        const r = await fetch(`https://geocoding-api.open-meteo.com/v1/search?name=${encodeURIComponent(q.split(",")[0].trim())}&count=8&language=en&format=json`, { signal: ctl.signal });
        const j = await r.json();
        setMatches((j.results ?? []) as Place[]); setOpen(true);
      } catch { /* aborted or offline: user can still type coordinates */ }
      finally { setSearching(false); }
    }, 300);
    return () => { clearTimeout(t); ctl.abort(); };
  }, [f.place_name]);

  function pickPlace(p: Place) {
    const label = placeLabel(p); picked.current = label;
    setF((cur) => ({ ...cur, place_name: label, latitude: String(p.latitude), longitude: String(p.longitude), timezone: p.timezone || cur.timezone }));
    setMatches([]); setOpen(false);
  }

  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });

  function pickCity(name: string) {
    const c = CITIES.find((x) => x[0] === name);
    if (c) { picked.current = `${c[0]}, India`; setF({ ...f, place_name: `${c[0]}, India`, latitude: String(c[1]), longitude: String(c[2]), timezone: "Asia/Kolkata" }); }
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const lat = Number(f.latitude), lon = Number(f.longitude);
    if (!f.latitude || !f.longitude || Number.isNaN(lat) || Number.isNaN(lon) || Math.abs(lat) > 90 || Math.abs(lon) > 180) {
      setError("Enter a valid latitude (-90 to 90) and longitude (-180 to 180), or pick a city."); return;
    }
    const body: BirthProfileInput = { name: f.name.trim(), gender: f.gender || null, date_of_birth: f.date_of_birth,
      time_of_birth: f.time_of_birth.length === 5 ? `${f.time_of_birth}:00` : f.time_of_birth,
      time_accuracy: f.time_accuracy as BirthProfileInput["time_accuracy"], place_name: f.place_name.trim(),
      latitude: lat, longitude: lon, timezone: f.timezone, ambiguous_time_fold: fold, is_default: initial?.is_default ?? false };
    setBusy(true); setError(null);
    try {
      const p = editing
        ? await api<BirthProfile>(`/birth-profiles/${initial!.id}`, { method: "PUT", body })
        : await api<BirthProfile>("/birth-profiles", { method: "POST", body });
      router.replace(`/kundali/${p.id}`);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Could not save";
      if (msg.includes("ambiguous_time_fold")) setNeedFold(true);
      setError(msg);
    } finally { setBusy(false); }
  }

  if (!ready) return <Spinner />;
  return (
    <main className="mx-auto max-w-2xl px-4 py-8">
      <PageHeader title={editing ? "Edit birth details" : "Birth details"} subtitle={editing ? "Changing the date, time or place recalculates the Kundali." : "An accurate birth time and place give an accurate Kundali. If you are unsure of the time, say so — we will note which parts of the reading depend on it."} />
      <Card>
        <form onSubmit={submit} className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Name"><Input value={f.name} onChange={set("name")} required maxLength={120} /></Field>
            <Field label="Gender (optional)">
              <Select value={f.gender} onChange={set("gender")}><option value="">Prefer not to say</option><option value="female">Female</option><option value="male">Male</option><option value="other">Other</option></Select>
            </Field>
            <Field label="Date of birth"><Input type="date" value={f.date_of_birth} onChange={set("date_of_birth")} required max={new Date().toISOString().slice(0, 10)} /></Field>
            <Field label="Time of birth" hint="Local time at the place of birth"><Input type="time" value={f.time_of_birth} onChange={set("time_of_birth")} required /></Field>
          </div>
          <Field label="How sure are you of the birth time?">
            <Select value={f.time_accuracy} onChange={set("time_accuracy")}>
              <option value="exact">Exact (from a birth certificate or hospital record)</option>
              <option value="approx">Approximate (within an hour or two)</option>
              <option value="unknown">Not known</option>
            </Select>
          </Field>
          <Field label="Quick pick: city in India"><Select defaultValue="" onChange={(e) => pickCity(e.target.value)}>
            <option value="">Choose a city…</option>{CITIES.map((c) => <option key={c[0]}>{c[0]}</option>)}</Select></Field>
          <Field label="Place of birth" hint={searching ? "Searching…" : "Start typing a city and pick it from the list — coordinates and time zone fill in automatically"}>
            <div className="relative">
              <Input value={f.place_name} onChange={set("place_name")} onFocus={() => matches.length && setOpen(true)} onBlur={() => setTimeout(() => { setOpen(false); if (!f.latitude && !f.longitude && matches[0]) pickPlace(matches[0]); }, 150)}
                required maxLength={200} placeholder="City, State, Country" autoComplete="off" />
              {open && matches.length > 0 && (
                <ul className="absolute z-10 mt-1 max-h-64 w-full overflow-auto rounded-lg border border-gray-200 bg-white text-sm shadow-lg">
                  {matches.map((m) => (
                    <li key={m.id}><button type="button" className="w-full px-3 py-2 text-left hover:bg-indigo-50" onMouseDown={(e) => { e.preventDefault(); pickPlace(m); }}>
                      {placeLabel(m)} <span className="text-xs text-gray-500">· {m.timezone}</span></button></li>
                  ))}
                </ul>
              )}
            </div>
          </Field>
          <div className="grid gap-4 sm:grid-cols-3">
            <Field label="Latitude" hint="e.g. 18.5204"><Input value={f.latitude} onChange={set("latitude")} inputMode="decimal" required /></Field>
            <Field label="Longitude" hint="e.g. 73.8567"><Input value={f.longitude} onChange={set("longitude")} inputMode="decimal" required /></Field>
            <Field label="Time zone at birth" hint="Historic offsets and DST are handled">
              <Select value={f.timezone} onChange={set("timezone")}>{(zones.includes(f.timezone) ? zones : [f.timezone, ...zones]).map((z) => <option key={z}>{z}</option>)}</Select>
            </Field>
          </div>
          {needFold && (
            <Alert kind="warn">
              <p className="mb-2">That clock time happened twice on that date (daylight saving ended). Which one was it?</p>
              <label className="mr-4"><input type="radio" name="fold" onChange={() => setFold(0)} /> First (before the clocks went back)</label>
              <label><input type="radio" name="fold" onChange={() => setFold(1)} /> Second (after)</label>
            </Alert>
          )}
          {error && <Alert>{error}</Alert>}
          <Button type="submit" disabled={busy} className="w-full">{busy ? "Calculating your Kundali…" : editing ? "Save changes" : "Save and view my Kundali"}</Button>
        </form>
      </Card>
    </main>
  );
}
