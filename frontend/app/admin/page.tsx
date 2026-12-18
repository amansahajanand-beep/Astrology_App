"use client";

import Link from "next/link";
import { useState } from "react";
import { Alert, Card, PageHeader, Select, Spinner } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { useAuth } from "@/store/auth";
import { inr } from "@/lib/format";
import { usd } from "@/lib/admin";

interface Dash {
  window_days: number; users: { total: number; active_in_window: number };
  consultations: { in_window: number; active_now: number; total: number };
  money_paise: Record<string, number>; free_trial_seconds_outstanding: number; ai_cost_usd_in_window: number;
  popular_personas: { name: string; consultations: number; charged_paise: number }[]; open_flags: number; definitions: Record<string, string>;
}

function Stat({ label, value, hint }: { label: string; value: string | number; hint?: string }) {
  return <Card><p className="text-xs text-gray-500">{label}</p><p className="text-2xl font-semibold">{value}</p>{hint && <p className="mt-1 text-xs text-gray-500">{hint}</p>}</Card>;
}

export default function AdminDashboard() {
  const { user } = useAuth();
  const [days, setDays] = useState(30);
  const dash = useApi<Dash>(`/admin/dashboard?days=${days}`, user?.role === "admin");
  if (user?.role !== "admin") return <Alert kind="info">The dashboard is for admins. Use the menu to open your tools.</Alert>;
  if (dash.loading && !dash.data) return <Spinner />;
  const d = dash.data;
  return (
    <div>
      <PageHeader title="Dashboard" action={<div className="w-44"><Select value={days} onChange={(e) => setDays(Number(e.target.value))}><option value={7}>Last 7 days</option><option value={30}>Last 30 days</option><option value={90}>Last 90 days</option></Select></div>} />
      {dash.error && <Alert>{dash.error}</Alert>}
      {d && (
        <div className="space-y-6">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Stat label="Customers" value={d.users.total} hint={`${d.users.active_in_window} active in window`} />
            <Stat label="Consultations" value={d.consultations.in_window} hint={`${d.consultations.active_now} live now · ${d.consultations.total} all time`} />
            <Stat label="Revenue (consumed)" value={inr(d.money_paise.recognised_revenue_in_window)} hint={`chats ${inr(d.money_paise.consultation_revenue)} · reports ${inr(d.money_paise.report_revenue)}`} />
            <Stat label="AI cost" value={usd(d.ai_cost_usd_in_window)} hint="USD; prices are unverified placeholders" />
            <Stat label="Cash received" value={inr(d.money_paise.cash_received_in_window)} hint={`refunds ${inr(d.money_paise.refunds_in_window)}`} />
            <Stat label="Wallet liability" value={inr(d.money_paise.wallet_liability)} hint="prepaid money users can still spend" />
            <Stat label="Free time outstanding" value={`${Math.round(d.free_trial_seconds_outstanding / 60)} min`} />
            <Stat label="Absorbed shortfall" value={inr(d.money_paise.shortfall_absorbed)} hint="billing gaps the platform covered" />
          </div>
          {d.open_flags > 0 && <Alert kind="warn">{d.open_flags} reported repl{d.open_flags === 1 ? "y is" : "ies are"} waiting. <Link href="/admin/flags" className="underline">Review</Link></Alert>}
          <Card>
            <h2 className="mb-3 font-semibold">Popular personas</h2>
            {d.popular_personas.length === 0 ? <p className="text-sm text-gray-500">No consultations in this window.</p> : (
              <table className="w-full text-sm"><thead className="text-left text-xs uppercase text-gray-500"><tr><th>Persona</th><th>Consultations</th><th>Charged</th></tr></thead>
                <tbody>{d.popular_personas.map((p) => <tr key={p.name} className="border-t"><td className="py-1.5">{p.name}</td><td>{p.consultations}</td><td>{inr(p.charged_paise)}</td></tr>)}</tbody></table>)}
          </Card>
          <details className="text-xs text-gray-500"><summary className="cursor-pointer">How these numbers are defined</summary>
            <ul className="mt-2 list-disc pl-5">{Object.entries(d.definitions).map(([k, v]) => <li key={k}><strong>{k.replaceAll("_", " ")}:</strong> {v}</li>)}</ul></details>
        </div>
      )}
    </div>
  );
}
