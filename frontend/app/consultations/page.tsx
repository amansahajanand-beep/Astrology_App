"use client";

import Link from "next/link";
import { Card, LinkButton, PageHeader, Spinner } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { useRequireAuth } from "@/hooks/useRequireAuth";
import { END_REASON, fmtDate, inr, mmss } from "@/lib/format";
import type { ConsultationSummary } from "@/types/api";

export default function HistoryPage() {
  const { ready } = useRequireAuth();
  const { data, loading, error } = useApi<ConsultationSummary[]>("/consultations", ready);
  if (!ready || loading) return <Spinner />;
  return (
    <main className="mx-auto max-w-3xl px-4 py-8">
      <PageHeader title="Consultation history" action={<LinkButton href="/astrologers">New consultation</LinkButton>} />
      {error && <p className="text-red-600">{error}</p>}
      {data?.length === 0 && <Card><p className="text-gray-700">No consultations yet. Your first minute is free.</p></Card>}
      <ul className="space-y-3">
        {data?.map((c) => (
          <li key={c.id}>
            <Link href={c.status === "active" ? `/chat/${c.id}` : `/consultations/${c.id}`} className="block rounded-xl border bg-white p-4 shadow-sm hover:border-indigo-300">
              <div className="flex items-start justify-between gap-3">
                <div><p className="font-medium">{c.astrologer.name}</p><p className="text-xs text-gray-500">{fmtDate(c.created_at)}</p></div>
                <div className="text-right text-sm">
                  {c.status === "active" ? <span className="rounded-full bg-green-100 px-2 py-0.5 text-xs text-green-800">Active · resume</span>
                    : <><p>{inr(c.charged_paise)}</p><p className="text-xs text-gray-500">{mmss(c.free_seconds_used + c.paid_seconds)} chatted</p></>}
                </div>
              </div>
              {c.end_reason && <p className="mt-1 text-xs text-gray-500">{END_REASON[c.end_reason] ?? c.end_reason}</p>}
            </Link>
          </li>
        ))}
      </ul>
    </main>
  );
}
