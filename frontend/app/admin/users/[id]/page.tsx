"use client";

import Link from "next/link";
import { use, useState } from "react";
import { Alert, Button, Card, Field, Input, PageHeader, Select, Spinner } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { api } from "@/services/api";
import { fmtDate, inr } from "@/lib/format";
import { useAuth } from "@/store/auth";

interface Detail {
  id: string; full_name: string; email: string | null; phone: string | null; role: string; is_active: boolean; created_at: string;
  wallet: { balance_paise: number; free_seconds: number }; birth_profile_count: number;
  consultations: { id: string; astrologer: string; status: string; charged_paise: number; created_at: string }[];
}
interface Birth { id: string; name: string; date_of_birth: string; time_of_birth: string; place_name: string; timezone: string }

export default function AdminUserPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { user: me } = useAuth();
  const isAdmin = me?.role === "admin";
  const { data: u, loading, error, reload } = useApi<Detail>(`/admin/users/${id}`);
  const [reason, setReason] = useState(""); const [role, setRole] = useState("");
  const [amount, setAmount] = useState(""); const [note, setNote] = useState("");
  const [birth, setBirth] = useState<Birth[] | null>(null);
  const [msg, setMsg] = useState<{ kind: "error" | "success"; text: string } | null>(null);

  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setMsg(null);
    try { await fn(); setMsg({ kind: "success", text: ok }); await reload(); } catch (e) { setMsg({ kind: "error", text: e instanceof Error ? e.message : "Failed" }); }
  };
  if (loading && !u) return <Spinner />;
  if (error || !u) return <Alert>{error ?? "Not found"}</Alert>;
  return (
    <div className="space-y-6">
      <PageHeader title={u.full_name} subtitle={`${u.email ?? u.phone} · ${u.role} · ${u.is_active ? "active" : "disabled"} · joined ${fmtDate(u.created_at)}`} />
      {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      <div className="grid gap-4 md:grid-cols-2">
        <Card><h2 className="font-semibold">Wallet</h2><p className="text-2xl">{inr(u.wallet.balance_paise)}</p><p className="text-sm text-gray-600">{u.wallet.free_seconds}s free chat time left · {u.birth_profile_count} birth profile(s)</p></Card>
        {isAdmin && (
          <Card>
            <h2 className="mb-2 font-semibold">Account</h2>
            <div className="space-y-2">
              <Field label="Role"><Select value={role || u.role} onChange={(e) => setRole(e.target.value)}><option>user</option><option>support</option><option>reviewer</option><option>admin</option></Select></Field>
              <Field label="Reason (recorded in the audit log)"><Input value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
              <div className="flex gap-2">
                <Button disabled={reason.length < 5 || (role || u.role) === u.role} onClick={() => run(() => api(`/admin/users/${id}`, { method: "PATCH", body: { role: role || u.role, reason } }), "Role updated")}>Change role</Button>
                <Button variant="secondary" disabled={reason.length < 5} onClick={() => confirm(`${u.is_active ? "Disable" : "Re-enable"} this account?`) && run(() => api(`/admin/users/${id}`, { method: "PATCH", body: { is_active: !u.is_active, reason } }), u.is_active ? "Account disabled and signed out everywhere" : "Account re-enabled")}>{u.is_active ? "Disable account" : "Re-enable"}</Button>
              </div>
            </div>
          </Card>)}
      </div>
      {isAdmin && (
        <Card>
          <h2 className="mb-2 font-semibold">Wallet adjustment</h2>
          <p className="mb-2 text-xs text-gray-500">Positive adds money, negative removes it (never below zero). Recorded in the ledger and audit log.</p>
          <div className="flex flex-wrap items-end gap-2">
            <Field label="Amount (₹, negative to debit)"><Input className="w-40" value={amount} onChange={(e) => setAmount(e.target.value.replace(/[^\d.-]/g, ""))} /></Field>
            <Field label="Note"><Input className="w-72" value={note} onChange={(e) => setNote(e.target.value)} /></Field>
            <Button disabled={!Number(amount) || note.length < 5} onClick={() => confirm(`Adjust wallet by ₹${amount}?`) && run(() => api("/admin/wallet/adjust", { method: "POST", body: { user_id: id, amount_paise: Math.round(Number(amount) * 100), note, idempotency_key: crypto.randomUUID() } }).then(() => { setAmount(""); setNote(""); }), "Wallet adjusted")}>Apply</Button>
          </div>
        </Card>)}
      {isAdmin && (
        <Card>
          <h2 className="mb-2 font-semibold">Birth details</h2>
          {birth ? <ul className="space-y-1 text-sm">{birth.map((b) => <li key={b.id}>{b.name} · {b.date_of_birth} {b.time_of_birth.slice(0, 5)} · {b.place_name} ({b.timezone})</li>)}</ul> : (
            <><p className="mb-2 text-xs text-gray-500">Sensitive personal data. Viewing is recorded in the audit log.</p>
              <Button variant="secondary" onClick={() => run(async () => setBirth(await api<Birth[]>(`/admin/users/${id}/birth-profiles`)), "Birth details loaded (access logged)")}>Show birth details</Button></>)}
        </Card>)}
      <Card>
        <h2 className="mb-2 font-semibold">Recent consultations</h2>
        {u.consultations.length === 0 ? <p className="text-sm text-gray-500">None.</p> : (
          <ul className="divide-y text-sm">{u.consultations.map((c) => (
            <li key={c.id} className="flex justify-between py-2"><Link className="text-indigo-700 underline" href={`/admin/consultations/${c.id}`}>{c.astrologer} · {fmtDate(c.created_at)}</Link><span>{c.status} · {inr(c.charged_paise)}</span></li>))}</ul>)}
      </Card>
    </div>
  );
}
