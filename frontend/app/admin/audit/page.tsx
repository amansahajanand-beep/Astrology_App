"use client";

import { useState } from "react";
import { Alert, Button, Input, PageHeader, Spinner } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { fmtDate } from "@/lib/format";

interface Row { id: string; actor: string | null; action: string; entity: string; entity_id: string; details: Record<string, unknown>; created_at: string }

export default function AuditPage() {
  const [action, setAction] = useState(""); const [applied, setApplied] = useState(""); const [page, setPage] = useState(1);
  const { data, loading, error } = useApi<Row[]>(`/admin/audit-logs?page=${page}&size=50${applied ? `&action=${encodeURIComponent(applied)}` : ""}`);
  return (
    <div>
      <PageHeader title="Audit log" subtitle="Who did what, when. Sensitive reads (birth data, transcripts) are logged here too." />
      <form className="mb-4 flex gap-2" onSubmit={(e) => { e.preventDefault(); setPage(1); setApplied(action.trim()); }}>
        <Input className="w-72" placeholder="Filter by exact action, e.g. user.update" value={action} onChange={(e) => setAction(e.target.value)} /><Button type="submit">Filter</Button></form>
      {error && <Alert>{error}</Alert>}
      {loading && !data ? <Spinner /> : (
        <div className="overflow-x-auto rounded-xl border bg-white"><table className="w-full min-w-[760px] text-sm">
          <thead className="bg-gray-50 text-left text-xs uppercase text-gray-500"><tr><th className="p-3">When</th><th>Actor</th><th>Action</th><th>Entity</th><th>Details</th></tr></thead>
          <tbody>{data?.map((r) => <tr key={r.id} className="border-t align-top"><td className="p-3 whitespace-nowrap">{fmtDate(r.created_at)}</td><td>{r.actor ?? "-"}</td><td className="font-mono text-xs">{r.action}</td>
            <td className="font-mono text-xs">{r.entity}:{r.entity_id.slice(0, 8)}</td><td className="max-w-md break-words text-xs text-gray-600">{JSON.stringify(r.details)}</td></tr>)}</tbody></table></div>)}
      <div className="mt-3 flex items-center gap-3 text-sm"><Button variant="secondary" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</Button><span>Page {page}</span>
        <Button variant="secondary" disabled={(data?.length ?? 0) < 50} onClick={() => setPage(page + 1)}>Next</Button></div>
    </div>
  );
}
