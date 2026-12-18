"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import AstrologerCard from "@/components/AstrologerCard";
import StartConsultation from "@/components/StartConsultation";
import { PageHeader } from "@/components/ui";
import { apiGet } from "@/services/api";
import { useAuth } from "@/store/auth";
import type { Astrologer } from "@/types/astrologer";
import type { AstrologerPublic } from "@/types/api";

export default function AstrologersPage() {
  const { user } = useAuth();
  const [items, setItems] = useState<Astrologer[] | null>(null);
  const [error, setError] = useState(false);
  const [picked, setPicked] = useState<Astrologer | null>(null);

  useEffect(() => {
    apiGet<Astrologer[]>("/astrologers").then(setItems, () => setError(true));
  }, []);

  return (
    <main className="mx-auto max-w-6xl px-4 py-8">
      <PageHeader title="Our AI astrologers"
        subtitle="Every astrologer here is an AI persona, not a human. They all use the same verified chart calculations and knowledge base, each with a different focus and style." />
      {!user && <p className="mb-6 rounded-lg bg-indigo-50 p-3 text-sm text-indigo-900">
        <Link href="/register" className="font-medium underline">Create a free account</Link> to chat — your first minute is free.</p>}
      {error && <p className="text-red-600">Could not load astrologers. Please try again.</p>}
      {!items && !error && <p className="text-gray-500">Loading…</p>}
      {items?.length === 0 && <p className="text-gray-500">No astrologers are available right now.</p>}
      <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
        {items?.map((a) => <AstrologerCard key={a.id} a={a} onStart={user ? setPicked : undefined} />)}
      </div>
      {picked && <StartConsultation astrologer={picked as unknown as AstrologerPublic} onClose={() => setPicked(null)} />}
    </main>
  );
}
