"use client";

import { useState } from "react";
import { Alert, Button, Card, Field, Input, PageHeader, Spinner } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { useRequireAuth } from "@/hooks/useRequireAuth";
import { api } from "@/services/api";
import { fmtDate } from "@/lib/format";
import { useAuth } from "@/store/auth";

interface Consents {
  purposes: string[];
  required_at_signup: string[];
  current: Record<string, { granted: boolean; version: string; at: string }>;
}

const LABEL: Record<string, string> = {
  terms: "Terms of use", privacy: "Privacy policy", ai_disclosure: "I understand every astrologer here is an AI",
  birth_data: "Use my birth details to personalise answers", marketing: "Offers and updates",
};

export default function AccountPage() {
  const { ready } = useRequireAuth();
  const { user, logout } = useAuth();
  const consents = useApi<Consents>("/users/me/consents", ready);
  const [msg, setMsg] = useState<{ kind: "error" | "success"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");

  if (!ready || !user) return <Spinner />;

  async function download() {
    setBusy(true); setMsg(null);
    try {
      const data = await api<unknown>("/users/me/export");
      const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
      const a = document.createElement("a");
      a.href = url; a.download = "my-data.json"; a.click();
      URL.revokeObjectURL(url);
      setMsg({ kind: "success", text: "Your data has been downloaded." });
    } catch (e) { setMsg({ kind: "error", text: e instanceof Error ? e.message : "Could not export your data" }); }
    finally { setBusy(false); }
  }

  async function setConsent(purpose: string, granted: boolean) {
    setMsg(null);
    try {
      await api("/users/me/consents", { method: "POST", body: { purpose, granted } });
      consents.reload();
    } catch (e) { setMsg({ kind: "error", text: e instanceof Error ? e.message : "Could not save" }); }
  }

  async function erase() {
    setBusy(true); setMsg(null);
    try {
      await api("/users/me/delete", { method: "POST", body: { password, confirm } });
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- full reload on purpose
      window.location.assign("/");   // leave first: clearing the session below would otherwise bounce this page to /login
      void logout();
    } catch (e) { setMsg({ kind: "error", text: e instanceof Error ? e.message : "Could not delete the account" }); setBusy(false); }
  }

  return (
    <main className="mx-auto max-w-2xl space-y-6 px-4 py-8">
      <PageHeader title="Account and privacy" subtitle={user.email ?? user.phone ?? ""} />
      {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}

      <Card>
        <h2 className="font-semibold text-gray-900">Your consents</h2>
        <p className="mt-1 text-sm text-gray-600">What you agreed to and when. Required items cannot be withdrawn while you use the service; delete your account instead.</p>
        {consents.loading || !consents.data ? <Spinner /> : (
          <ul className="mt-3 divide-y text-sm">
            {consents.data.purposes.map((p) => {
              const c = consents.data!.current[p];
              const required = consents.data!.required_at_signup.includes(p);
              return (
                <li key={p} className="flex items-center justify-between gap-3 py-2">
                  <span>
                    <span className="text-gray-900">{LABEL[p] ?? p}</span>
                    <span className="block text-xs text-gray-500">{c ? `${c.granted ? "Agreed" : "Withdrawn"} · version ${c.version} · ${fmtDate(c.at)}` : "Not recorded"}</span>
                  </span>
                  {!required && (
                    <Button variant="secondary" onClick={() => setConsent(p, !(c?.granted))}>{c?.granted ? "Withdraw" : "Allow"}</Button>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </Card>

      <Card>
        <h2 className="font-semibold text-gray-900">Download your data</h2>
        <p className="mt-1 text-sm text-gray-600">A JSON file with your account, birth details, consultations and chat, wallet history, payments and reports.</p>
        <Button className="mt-3" variant="secondary" onClick={download} disabled={busy}>Download my data</Button>
      </Card>

      <Card className="border-red-200">
        <h2 className="font-semibold text-red-700">Delete my account</h2>
        <p className="mt-1 text-sm text-gray-600">
          This removes your name, contact details, birth details, charts, chat content and report contents, and signs you out everywhere. It cannot be undone.
          Payment and wallet records are kept without your identity because accounting rules require it. You must end any live consultation first, and your wallet must be empty:
          if it still holds money, contact support for a refund.
        </p>
        <div className="mt-3 space-y-3">
          <Field label="Password"><Input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
          <Field label="Type DELETE to confirm"><Input value={confirm} onChange={(e) => setConfirm(e.target.value)} /></Field>
          <Button variant="danger" onClick={erase} disabled={busy || !password || confirm !== "DELETE"}>Permanently delete my account</Button>
        </div>
      </Card>
    </main>
  );
}
