"use client";

import { useCallback, useEffect, useState } from "react";
import { Alert, Button, Card, PageHeader, Spinner } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { useRequireAuth } from "@/hooks/useRequireAuth";
import { api } from "@/services/api";
import { fmtDate, inr } from "@/lib/format";
import { useAuth } from "@/store/auth";
import type { OrderOut, PaymentRow, Wallet, WalletTx } from "@/types/api";

declare global { interface Window { Razorpay?: new (o: Record<string, unknown>) => { open(): void; on(e: string, cb: (r: { error?: { description?: string } }) => void): void } } }

const PRESETS = [10000, 20000, 50000, 100000];
const KIND: Record<string, string> = {
  recharge: "Wallet recharge", consultation_debit: "Consultation", free_trial_grant: "Free minute granted", free_trial_use: "Free minute used",
  promo_credit: "Promotional credit", refund: "Refund", refund_reversal: "Refund reversed", adjustment: "Adjustment",
};

function loadCheckout(): Promise<boolean> {
  return new Promise((resolve) => {
    if (window.Razorpay) return resolve(true);
    const s = document.createElement("script");
    s.src = "https://checkout.razorpay.com/v1/checkout.js";
    s.onload = () => resolve(true); s.onerror = () => resolve(false);
    document.body.appendChild(s);
  });
}

export default function WalletPage() {
  const { ready } = useRequireAuth();
  const { user } = useAuth();
  const wallet = useApi<Wallet>("/wallet", ready);
  const txs = useApi<WalletTx[]>("/wallet/transactions?size=30", ready);
  const pays = useApi<PaymentRow[]>("/payments", ready);
  const [amount, setAmount] = useState(50000);
  const [custom, setCustom] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ kind: "error" | "success" | "info"; text: string } | null>(null);

  const refreshAll = useCallback(() => { void wallet.reload(); void txs.reload(); void pays.reload(); }, [wallet, txs, pays]);

  // After paying, the webhook may take a moment: poll the balance briefly if the server said "pending".
  const [polling, setPolling] = useState(0);
  useEffect(() => {
    if (!polling) return;
    const t = setTimeout(() => { refreshAll(); setPolling((n) => (n > 1 ? n - 1 : 0)); }, 3000);
    return () => clearTimeout(t);
  }, [polling, refreshAll]);

  async function pay() {
    const value = custom ? Math.round(Number(custom) * 100) : amount;
    if (!Number.isFinite(value) || value < 5000 || value > 1000000) { setMsg({ kind: "error", text: "Enter an amount between ₹50 and ₹10,000." }); return; }
    setBusy(true); setMsg(null);
    try {
      if (!(await loadCheckout())) throw new Error("Could not load the payment window. Check your connection and try again.");
      const order = await api<OrderOut>("/payments/orders", { method: "POST", body: { amount_paise: value } });
      const rz = new window.Razorpay!({
        key: order.key_id, amount: order.amount_paise, currency: order.currency, order_id: order.order_id,
        name: "Vedic AI", description: "Wallet recharge", prefill: { name: user?.full_name, email: user?.email ?? undefined, contact: user?.phone ?? undefined },
        theme: { color: "#4f46e5" },
        handler: async (r: { razorpay_order_id: string; razorpay_payment_id: string; razorpay_signature: string }) => {
          try {
            const v = await api<{ outcome: string }>("/payments/verify", { method: "POST", body: r });
            if (v.outcome === "pending") { setMsg({ kind: "info", text: "Payment received. Your wallet will update in a few seconds." }); setPolling(5); }
            else setMsg({ kind: "success", text: "Payment successful. Your wallet has been recharged." });
          } catch (e) {
            setMsg({ kind: "info", text: `We could not confirm the payment instantly (${e instanceof Error ? e.message : "error"}). If money was debited it will be credited automatically; check back shortly.` });
            setPolling(5);
          }
          refreshAll();
        },
        modal: { ondismiss: () => setBusy(false) },
      });
      rz.on("payment.failed", (r) => setMsg({ kind: "error", text: r.error?.description ?? "The payment failed. You were not charged for a wallet credit; please try again." }));
      rz.open();
    } catch (e) {
      setMsg({ kind: "error", text: e instanceof Error ? e.message : "Could not start the payment" });
    } finally { setBusy(false); }
  }

  if (!ready || wallet.loading) return <Spinner />;
  const w = wallet.data;
  return (
    <main className="mx-auto max-w-4xl px-4 py-8">
      <PageHeader title="Wallet" subtitle="Prepaid balance for consultations. Billed per second at each astrologer's rate." />
      {msg && <div className="mb-4"><Alert kind={msg.kind}>{msg.text}</Alert></div>}
      <div className="grid gap-6 md:grid-cols-2">
        <Card>
          <p className="text-sm text-gray-600">Balance</p>
          <p className="text-3xl font-semibold">{w ? inr(w.balance_paise) : "—"}</p>
          {w && w.free_seconds > 0 && <p className="mt-2 text-sm text-green-700">Plus {w.free_seconds} seconds of free chat time</p>}
        </Card>
        <Card>
          <h2 className="mb-3 font-semibold">Add money</h2>
          <div className="flex flex-wrap gap-2">
            {PRESETS.map((p) => (
              <button key={p} onClick={() => { setAmount(p); setCustom(""); }} aria-pressed={!custom && amount === p}
                className={`rounded-lg border px-3 py-2 text-sm ${!custom && amount === p ? "border-indigo-600 bg-indigo-50 text-indigo-700" : "hover:bg-gray-50"}`}>{inr(p)}</button>
            ))}
          </div>
          <label className="mt-3 block text-sm"><span className="text-gray-600">Or enter an amount (₹50–₹10,000)</span>
            <input value={custom} onChange={(e) => setCustom(e.target.value.replace(/[^\d.]/g, ""))} inputMode="decimal"
              className="mt-1 w-full rounded-lg border px-3 py-2" placeholder="e.g. 750" /></label>
          <Button onClick={pay} disabled={busy} className="mt-4 w-full">{busy ? "Opening payment…" : `Pay ${custom ? inr(Math.round(Number(custom || 0) * 100)) : inr(amount)}`}</Button>
          <p className="mt-2 text-xs text-gray-500">Payments are processed securely by Razorpay. Your balance is credited only after the payment is confirmed.</p>
        </Card>
      </div>

      <Card className="mt-6">
        <h2 className="mb-3 font-semibold">Transactions</h2>
        {txs.data?.length === 0 && <p className="text-sm text-gray-500">No transactions yet.</p>}
        <ul className="divide-y text-sm">
          {txs.data?.map((t) => (
            <li key={t.id} className="flex items-center justify-between gap-3 py-2">
              <div><p className="font-medium">{KIND[t.kind] ?? t.kind}</p><p className="text-xs text-gray-500">{fmtDate(t.created_at)}</p></div>
              <div className="text-right">
                {t.amount_paise !== 0 && <p className={t.amount_paise > 0 ? "text-green-700" : "text-gray-800"}>{t.amount_paise > 0 ? "+" : "−"}{inr(Math.abs(t.amount_paise))}</p>}
                {t.free_seconds_delta !== 0 && <p className="text-green-700">{t.free_seconds_delta > 0 ? "+" : "−"}{Math.abs(t.free_seconds_delta)}s free</p>}
              </div>
            </li>
          ))}
        </ul>
      </Card>
      {pays.data && pays.data.length > 0 && (
        <Card className="mt-6"><h2 className="mb-3 font-semibold">Recharge history</h2>
          <ul className="divide-y text-sm">{pays.data.map((p) => (
            <li key={p.id} className="flex justify-between py-2"><span>{fmtDate(p.created_at)}</span><span>{inr(p.amount_paise)} · <span className="capitalize text-gray-600">{p.status.replace("_", " ")}</span></span></li>))}</ul>
        </Card>
      )}
    </main>
  );
}
