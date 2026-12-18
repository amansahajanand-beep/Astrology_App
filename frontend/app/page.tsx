"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Card, LinkButton, Spinner } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { END_REASON, fmtDate, inr } from "@/lib/format";
import { apiGet } from "@/services/api";
import { useAuth } from "@/store/auth";
import type { AstrologerPublic, BirthProfile, ConsultationSummary, Wallet } from "@/types/api";

function Landing() {
  const [list, setList] = useState<AstrologerPublic[]>([]);
  useEffect(() => { apiGet<AstrologerPublic[]>("/astrologers").then(setList, () => undefined); }, []);
  return (
    <main className="mx-auto max-w-5xl px-4 py-12">
      <section className="text-center">
        <h1 className="text-4xl font-bold tracking-tight">Vedic astrology, explained by AI</h1>
        <p className="mx-auto mt-4 max-w-2xl text-lg text-gray-600">Get your Kundali calculated with Swiss Ephemeris precision, then talk it through with an AI astrologer. Every astrologer here is an AI persona — never a human.</p>
        <div className="mt-6 flex justify-center gap-3">
          <LinkButton href="/register">Get started — first minute free</LinkButton>
          <Link href="/login" className="rounded-lg border px-4 py-2 text-sm font-medium hover:bg-gray-50">Sign in</Link>
        </div>
      </section>
      <section className="mt-12 grid gap-4 sm:grid-cols-3">
        {[["1. Enter birth details", "Date, exact time and place. We handle historic time zones and DST."],
          ["2. See your Kundali", "Sidereal chart (Lahiri), D1/D9/D10 and your Vimshottari Dasha."],
          ["3. Chat with an AI astrologer", "Pay per second from a prepaid wallet. Billing starts only when the first reply arrives."]].map(([t, d]) => (
          <Card key={t}><h2 className="font-semibold">{t}</h2><p className="mt-1 text-sm text-gray-600">{d}</p></Card>))}
      </section>
      {list.length > 0 && (
        <section className="mt-12">
          <h2 className="mb-4 text-xl font-semibold">Meet our AI astrologers</h2>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {list.map((a) => <Card key={a.id}><p className="font-medium">{a.name}</p><p className="text-sm text-gray-600">{a.title}</p>
              <p className="mt-2 text-sm">{inr(a.price_per_minute_paise)}/min</p></Card>)}
          </div>
        </section>
      )}
      <p className="mt-12 text-center text-xs text-gray-500">Astrology offers perspective, not certainty. Nothing here is medical, legal or financial advice.</p>
    </main>
  );
}

function Dashboard() {
  const { user } = useAuth();
  const wallet = useApi<Wallet>("/wallet");
  const profiles = useApi<BirthProfile[]>("/birth-profiles");
  const recent = useApi<ConsultationSummary[]>("/consultations");
  if (profiles.loading || wallet.loading) return <Spinner />;
  const def = profiles.data?.find((p) => p.is_default) ?? profiles.data?.[0];
  const active = recent.data?.find((c) => c.status === "active");
  return (
    <main className="mx-auto max-w-5xl px-4 py-8">
      <h1 className="text-2xl font-semibold">Namaste, {user?.full_name.split(" ")[0]}</h1>
      {active && <Card className="mt-4 border-green-300 bg-green-50"><p className="text-sm">You have an active consultation with {active.astrologer.name}. <Link href={`/chat/${active.id}`} className="font-medium underline">Resume</Link></p></Card>}
      <div className="mt-6 grid gap-4 md:grid-cols-3">
        <Card><p className="text-sm text-gray-600">Wallet</p><p className="text-2xl font-semibold">{wallet.data ? inr(wallet.data.balance_paise) : "—"}</p>
          {wallet.data && wallet.data.free_seconds > 0 && <p className="text-sm text-green-700">+ {wallet.data.free_seconds}s free chat</p>}
          <div className="mt-3"><LinkButton href="/wallet">Add money</LinkButton></div></Card>
        <Card><p className="text-sm text-gray-600">Your Kundali</p>
          {def ? <><p className="font-medium">{def.name}</p><div className="mt-3"><LinkButton href={`/kundali/${def.id}`}>View Kundali</LinkButton></div></>
            : <><p className="text-sm">Add your birth details to begin.</p><div className="mt-3"><LinkButton href="/profiles/new">Add birth details</LinkButton></div></>}</Card>
        <Card><p className="text-sm text-gray-600">Talk to an AI astrologer</p><p className="text-sm">Career, marriage, family, Dasha and more.</p>
          <div className="mt-3"><LinkButton href="/astrologers">Choose an astrologer</LinkButton></div></Card>
      </div>
      <section className="mt-8">
        <div className="mb-3 flex items-center justify-between"><h2 className="font-semibold">Recent consultations</h2><Link href="/consultations" className="text-sm text-indigo-700 underline">All</Link></div>
        {recent.data?.length === 0 && <p className="text-sm text-gray-500">None yet.</p>}
        <ul className="space-y-2">{recent.data?.slice(0, 3).map((c) => (
          <li key={c.id}><Link href={c.status === "active" ? `/chat/${c.id}` : `/consultations/${c.id}`} className="flex justify-between rounded-lg border bg-white p-3 text-sm hover:border-indigo-300">
            <span>{c.astrologer.name} · {fmtDate(c.created_at)}</span><span className="text-gray-600">{c.status === "active" ? "Active" : `${inr(c.charged_paise)} · ${END_REASON[c.end_reason ?? ""] ?? ""}`}</span></Link></li>))}</ul>
      </section>
      <p className="mt-10 text-center text-xs text-gray-500">All astrologers are AI. Astrology offers perspective, not certainty.</p>
    </main>
  );
}

export default function Home() {
  const { user, loading } = useAuth();
  if (loading) return <Spinner />;
  return user ? <Dashboard /> : <Landing />;
}
