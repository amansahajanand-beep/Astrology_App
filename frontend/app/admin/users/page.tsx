"use client";

import Link from "next/link";
import { useState } from "react";
import { Alert, Button, Input, PageHeader, Select, Spinner } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { fmtDate } from "@/lib/format";

interface Row { id: string; full_name: string; email: string | null; phone: string | null; role: string; is_active: boolean; created_at: string }

export default function UsersPage() {
  const [q, setQ] = useState(""); const [role, setRole] = useState(""); const [page, setPage] = useState(1);
  const [applied, setApplied] = useState({ q: "", role: "" });
  const qs = `?page=${page}&size=25${applied.q ? `&q=${encodeURIComponent(applied.q)}` : ""}${applied.role ? `&role=${applied.role}` : ""}`;
  const { data, loading, error } = useApi<Row[]>(`/admin/users${qs}`);
  return (
    <div>
      <PageHeader title="Users" />
      <form className="mb-4 flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); setPage(1); setApplied({ q, role }); }}>
        <Input className="w-64" placeholder="Search name, email or phone" value={q} onChange={(e) => setQ(e.target.value)} />
        <Select value={role} onChange={(e) => setRole(e.target.value)}><option value="">All roles</option><option>user</option><option>support</option><option>reviewer</option><option>admin</option></Select>
        <Button type="submit">Search</Button>
      </form>
      {error && <Alert>{error}</Alert>}
      {loading && !data ? <Spinner /> : (
        <div className="overflow-x-auto rounded-xl border bg-white"><table className="w-full min-w-[640px] text-sm">
          <thead className="bg-gray-50 text-left text-xs uppercase text-gray-500"><tr><th className="p-3">Name</th><th>Contact</th><th>Role</th><th>Status</th><th>Joined</th></tr></thead>
          <tbody>{data?.map((u) => (
            <tr key={u.id} className="border-t hover:bg-gray-50"><td className="p-3"><Link className="text-indigo-700 underline" href={`/admin/users/${u.id}`}>{u.full_name}</Link></td>
              <td className="text-gray-600">{u.email ?? u.phone}</td><td>{u.role}</td>
              <td>{u.is_active ? "Active" : <span className="text-red-700">Disabled</span>}</td><td className="text-gray-600">{fmtDate(u.created_at)}</td></tr>))}
            {data?.length === 0 && <tr><td className="p-4 text-gray-500" colSpan={5}>No users found.</td></tr>}</tbody></table></div>)}
      <div className="mt-3 flex items-center gap-3 text-sm"><Button variant="secondary" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</Button>
        <span>Page {page}</span><Button variant="secondary" disabled={(data?.length ?? 0) < 25} onClick={() => setPage(page + 1)}>Next</Button></div>
    </div>
  );
}
