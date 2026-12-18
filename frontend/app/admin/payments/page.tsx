"use client";

import { useState } from "react";
import { Alert, Button, Card, Input, PageHeader, Spinner } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { api } from "@/services/api";
import { fmtDate, inr } from "@/lib/format";

interface Pay { id: string; user_id: string; order_id: string; payment_id: string | null; amount_paise: number; status: string; refunded_paise: number; failure_reason: string | null; created_at: string }
interface Refund { id: string; payment_id: string; amount_paise: number; status: string; reason: string; created_at: string }
interface Integrity { ok: boolean; mismatches: unknown[] }

export default function PaymentsAdmin() {
  const pays = useApi<Pay[]>("/admin/payments?size=50");
  const refunds = useApi<Refund[]>("/admin/payments/refunds");
  const integrity = useApi<Integrity>("/admin/payments/ledger-integrity");
  const [msg, setMsg] = useState<{ kind: "error" | "success" | "info"; text: string } | null>(null);
  const [refundFor, setRefundFor] = useState<string | null>(null);
  const [amount, setAmount] = useState(""); const [reason, setReason] = useState("");

  const refreshAll = () => { void pays.reload(); void refunds.reload(); void integrity.reload(); };
  const reconcile = async () => { setMsg(null); try { const r = await api<Record<string, unknown>>("/admin/payments/reconcile", { method: "POST" }); setMsg({ kind: "info", text: `Reconciliation result: ${JSON.stringify(r)}` }); refreshAll(); } catch (e) { setMsg({ kind: "error", text: e instanceof Error ? e.message : "Failed" }); } };
  const refund = async (p: Pay) => {
    const paise = Math.round(Number(amount) * 100);
    if (!confirm(`Refund ${inr(paise)} on this payment? The user's wallet is debited first, then Razorpay is asked to refund.`)) return;
    setMsg(null);
    try { const r = await api<{ status: string }>(`/admin/payments/${p.id}/refund`, { method: "POST", body: { amount_paise: paise, reason, idempotency_key: crypto.randomUUID() } });
      setMsg({ kind: "success", text: `Refund requested (${r.status})` }); setRefundFor(null); setAmount(""); setReason(""); refreshAll(); }
    catch (e) { setMsg({ kind: "error", text: e instanceof Error ? e.message : "Failed" }); }
  };
  if (pays.loading && !pays.data) return <Spinner />;
  return (
    <div className="space-y-6">
      <PageHeader title="Payments" action={<Button variant="secondary" onClick={reconcile}>Run reconciliation</Button>} />
      {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      {integrity.data && (integrity.data.ok ? <Alert kind="success">Ledger integrity: every wallet balance equals the sum of its ledger entries.</Alert> : <Alert>Ledger mismatches found: {JSON.stringify(integrity.data.mismatches)}</Alert>)}
      <Card className="overflow-x-auto"><h2 className="mb-2 font-semibold">Recent payments</h2>
        <table className="w-full min-w-[720px] text-sm"><thead className="text-left text-xs uppercase text-gray-500"><tr><th>When</th><th>Order</th><th>Amount</th><th>Status</th><th>Refunded</th><th /></tr></thead>
          <tbody>{pays.data?.map((p) => (
            <tr key={p.id} className="border-t align-top"><td className="py-1.5">{fmtDate(p.created_at)}</td><td className="font-mono text-xs">{p.order_id}</td><td>{inr(p.amount_paise)}</td>
              <td className={p.status === "amount_mismatch" ? "font-medium text-red-700" : ""}>{p.status}{p.failure_reason && <span className="block text-xs text-gray-500">{p.failure_reason}</span>}</td><td>{inr(p.refunded_paise)}</td>
              <td>{["captured", "partially_refunded"].includes(p.status) && (refundFor === p.id ? (
                <div className="flex flex-wrap gap-1"><Input className="w-24" placeholder="₹ amount" value={amount} onChange={(e) => setAmount(e.target.value.replace(/[^\d.]/g, ""))} />
                  <Input className="w-48" placeholder="Reason" value={reason} onChange={(e) => setReason(e.target.value)} />
                  <Button disabled={!Number(amount) || reason.length < 5} onClick={() => refund(p)}>Refund</Button><Button variant="ghost" onClick={() => setRefundFor(null)}>Cancel</Button></div>
              ) : <Button variant="secondary" onClick={() => { setRefundFor(p.id); setAmount(String((p.amount_paise - p.refunded_paise) / 100)); }}>Refund…</Button>)}</td></tr>))}</tbody></table></Card>
      <Card className="overflow-x-auto"><h2 className="mb-2 font-semibold">Refunds</h2>
        {refunds.data?.length === 0 ? <p className="text-sm text-gray-500">None.</p> : (
          <table className="w-full text-sm"><thead className="text-left text-xs uppercase text-gray-500"><tr><th>When</th><th>Amount</th><th>Status</th><th>Reason</th></tr></thead>
            <tbody>{refunds.data?.map((r) => <tr key={r.id} className="border-t"><td className="py-1.5">{fmtDate(r.created_at)}</td><td>{inr(r.amount_paise)}</td><td>{r.status}</td><td className="text-gray-600">{r.reason}</td></tr>)}</tbody></table>)}</Card>
    </div>
  );
}
