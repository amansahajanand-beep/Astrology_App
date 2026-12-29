"use client";

import Link from "next/link";
import { useState } from "react";
import { Alert, Button, Card, LinkButton, PageHeader, Spinner } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { useRequireAuth } from "@/hooks/useRequireAuth";
import { api } from "@/services/api";
import { fmtDay } from "@/lib/format";
import type { BirthProfile } from "@/types/api";

export default function ProfilesPage() {
  const { ready } = useRequireAuth();
  const { data, error, loading, reload } = useApi<BirthProfile[]>("/birth-profiles", ready);
  const [err, setErr] = useState<string | null>(null);

  async function makeDefault(p: BirthProfile) {
    try {
      await api(`/birth-profiles/${p.id}`, { method: "PUT", body: {
        name: p.name, gender: p.gender, date_of_birth: p.date_of_birth, time_of_birth: p.time_of_birth,
        time_accuracy: p.time_accuracy, place_name: p.place_name, latitude: p.latitude, longitude: p.longitude,
        timezone: p.timezone, is_default: true } });
      await reload();
    } catch (e) { setErr(e instanceof Error ? e.message : "Could not update"); }
  }
  async function remove(p: BirthProfile) {
    if (!confirm(`Delete the birth profile for ${p.name}?`)) return;
    try { await api(`/birth-profiles/${p.id}`, { method: "DELETE" }); await reload(); }
    catch (e) { setErr(e instanceof Error ? e.message : "Could not delete"); }
  }

  if (!ready || loading) return <Spinner />;
  return (
    <main className="mx-auto max-w-4xl px-4 py-8">
      <PageHeader title="Birth profiles" subtitle="Your Kundali is calculated from these details. You can save profiles for family and friends too."
        action={<LinkButton href="/profiles/new">Add birth profile</LinkButton>} />
      {(error || err) && <Alert>{error || err}</Alert>}
      {data?.length === 0 && (
        <Card><p className="text-gray-700">You have no birth profiles yet. Add one to see your Kundali and start a consultation.</p>
          <div className="mt-4"><LinkButton href="/profiles/new">Add your birth details</LinkButton></div></Card>
      )}
      <div className="grid gap-4 sm:grid-cols-2">
        {data?.map((p) => (
          <Card key={p.id}>
            <div className="flex items-start justify-between gap-2">
              <div>
                <h2 className="text-lg font-semibold">{p.name}</h2>
                <p className="text-sm text-gray-600">{fmtDay(p.date_of_birth)} · {p.time_of_birth.slice(0, 5)}{p.time_accuracy !== "exact" && <span className="text-amber-700"> (approx.)</span>}</p>
                <p className="text-sm text-gray-600">{p.place_name}</p>
              </div>
              {p.is_default && <span className="rounded-full bg-indigo-50 px-2 py-0.5 text-xs font-medium text-indigo-700">Default</span>}
            </div>
            <div className="mt-4 flex flex-wrap gap-2">
              <Link href={`/kundali/${p.id}`} className="rounded-lg bg-indigo-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-indigo-700">View Kundali</Link>
              <Link href={`/profiles/${p.id}/edit`} className="rounded-lg border border-gray-300 px-3 py-1.5 text-sm font-medium text-gray-700 hover:bg-gray-50">Edit</Link>
              {!p.is_default && <Button variant="secondary" onClick={() => makeDefault(p)}>Make default</Button>}
              <Button variant="ghost" onClick={() => remove(p)}>Delete</Button>
            </div>
          </Card>
        ))}
      </div>
    </main>
  );
}
