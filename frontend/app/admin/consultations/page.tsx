"use client";

import Link from "next/link";
import { useState } from "react";
import { Alert, Button, PageHeader, Select, Spinner } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { END_REASON, fmtDate, inr, mmss } from "@/lib/format";
import { usd } from "@/lib/admin";

export interface CRow { id: string; user: string | null; user_id: string; astrologer: string; status: string; end_reason: string | null; rate_paise_per_min: number;
  free_seconds_used: number; paid_seconds: number; charged_paise: number; shortfall_paise: number; ai_cost_usd: number; created_at: string }

export default function AdminConsultations() {
  const [status, setStatus] = useState(""); const [page, setPage] = useState(1);
  const { data, loading, error } = useApi<CRow[]>(`/admin/consultations?page=${page}&size=25${status ? `&status=${status}` : ""}`);
  return (
    <div>
      <PageHeader title="Consultations" action={<div className="w-44"><Select value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}><option value="">All</option><option value="active">Active</option><option value="ended">Ended</option></Select></div>} />
      {error && <Alert>{error}</Alert>}
      {loading && !data ? <Spinner /> : (
        <div className="overflow-x-auto rounded-xl border bg-white"><table className="w-full min-w-[760px] text-sm">
          <thead className="bg-gray-50 text-left text-xs uppercase text-gray-500"><tr><th className="p-3">When</th><th>User</th><th>Persona</th><th>Status</th><th>Time</th><th>Charged</th><th>Shortfall</th><th>AI cost</th></tr></thead>
          <tbody>{data?.map((c) => (
            <tr key={c.id} className="border-t hover:bg-gray-50"><td className="p-3"><Link className="text-indigo-700 underline" href={`/admin/consultations/${c.id}`}>{fmtDate(c.created_at)}</Link></td>
              <td>{c.user}</td><td>{c.astrologer}</td><td>{c.status}{c.end_reason && <span className="text-xs text-gray-500"> · {END_REASON[c.end_reason] ?? c.end_reason}</span>}</td>
              <td>{mmss(c.free_seconds_used + c.paid_seconds)}</td><td>{inr(c.charged_paise)}</td><td className={c.shortfall_paise ? "text-red-700" : ""}>{inr(c.shortfall_paise)}</td><td>{usd(c.ai_cost_usd)}</td></tr>))}
            {data?.length === 0 && <tr><td className="p-4 text-gray-500" colSpan={8}>None.</td></tr>}</tbody></table></div>)}
      <div className="mt-3 flex items-center gap-3 text-sm"><Button variant="secondary" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</Button><span>Page {page}</span>
        <Button variant="secondary" disabled={(data?.length ?? 0) < 25} onClick={() => setPage(page + 1)}>Next</Button></div>
    </div>
  );
}
