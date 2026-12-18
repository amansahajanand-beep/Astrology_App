"use client";

import { useEffect, useState } from "react";
import AstrologerCard from "@/components/AstrologerCard";
import { apiGet } from "@/services/api";
import type { Astrologer } from "@/types/astrologer";

export default function AstrologersPage() {
  const [items, setItems] = useState<Astrologer[] | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    apiGet<Astrologer[]>("/astrologers").then(setItems, () => setError(true));
  }, []);

  return (
    <main className="mx-auto max-w-5xl p-6 md:p-12">
      <h1 className="text-2xl font-semibold">Our AI astrologers</h1>
      <p className="mt-2 max-w-2xl text-sm text-gray-600">
        Every astrologer here is an AI persona, not a human. They all use the same verified chart calculations and
        knowledge base, each with a different focus and style.
      </p>
      {error && <p className="mt-8 text-red-600">Could not load astrologers. Please try again.</p>}
      {!items && !error && <p className="mt-8 text-gray-500">Loading…</p>}
      {items && items.length === 0 && <p className="mt-8 text-gray-500">No astrologers are available right now.</p>}
      <div className="mt-8 grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
        {items?.map((a) => <AstrologerCard key={a.id} a={a} />)}
      </div>
    </main>
  );
}
