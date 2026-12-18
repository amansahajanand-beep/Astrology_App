"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { apiGet } from "@/services/api";

type Status = "checking" | "up" | "down";

function useHealth(path: string): Status {
  const [status, setStatus] = useState<Status>("checking");
  useEffect(() => {
    apiGet(path).then(() => setStatus("up"), () => setStatus("down"));
  }, [path]);
  return status;
}

function Row({ label, status }: { label: string; status: Status }) {
  const color = status === "up" ? "text-green-600" : status === "down" ? "text-red-600" : "text-gray-500";
  return (
    <li className="flex justify-between gap-8">
      <span>{label}</span>
      <span className={`font-medium ${color}`}>{status}</span>
    </li>
  );
}

export default function Home() {
  const api = useHealth("/health");
  const db = useHealth("/health/db");
  return (
    <main className="mx-auto max-w-md p-12">
      <h1 className="mb-6 text-2xl font-semibold">Vedic AI Platform</h1>
      <ul className="space-y-2 rounded border p-4">
        <Row label="Backend API" status={api} />
        <Row label="Database" status={db} />
      </ul>
      <Link href="/astrologers" className="mt-6 inline-block text-indigo-600 underline">Meet our AI astrologers</Link>
    </main>
  );
}
