"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Alert, Button, Field, Select } from "@/components/ui";
import { api, ApiError } from "@/services/api";
import { inr } from "@/lib/format";
import type { AstrologerPublic, BirthProfile, ConsultationSummary, Wallet } from "@/types/api";

export default function StartConsultation({ astrologer, onClose }: { astrologer: AstrologerPublic; onClose: () => void }) {
  const router = useRouter();
  const [profiles, setProfiles] = useState<BirthProfile[] | null>(null);
  const [wallet, setWallet] = useState<Wallet | null>(null);
  const [profileId, setProfileId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ msg: string; code?: number; activeId?: string } | null>(null);

  useEffect(() => {
    api<BirthProfile[]>("/birth-profiles").then((p) => { setProfiles(p); setProfileId((p.find((x) => x.is_default) ?? p[0])?.id ?? ""); });
    api<Wallet>("/wallet").then(setWallet);
  }, []);

  const coverage = wallet ? wallet.free_seconds + Math.floor((wallet.balance_paise * 60) / Math.max(1, astrologer.price_per_minute_paise)) : null;

  async function start() {
    setBusy(true); setError(null);
    try {
      const c = await api<ConsultationSummary>("/consultations", { method: "POST", body: { astrologer_slug: astrologer.slug, birth_profile_id: profileId } });
      router.push(`/chat/${c.id}`);
    } catch (e) {
      const code = e instanceof ApiError ? e.status : undefined;
      let activeId: string | undefined;
      if (code === 409) {
        const list = await api<ConsultationSummary[]>("/consultations").catch(() => []);
        activeId = list.find((c) => c.status === "active")?.id;
      }
      setError({ msg: e instanceof Error ? e.message : "Could not start", code, activeId });
    } finally { setBusy(false); }
  }

  return (
    <div className="fixed inset-0 z-30 flex items-center justify-center bg-black/40 p-4" role="dialog" aria-modal="true" aria-label={`Start consultation with ${astrologer.name}`}>
      <div className="w-full max-w-md rounded-xl bg-white p-6 shadow-xl">
        <h2 className="text-lg font-semibold">Chat with {astrologer.name}</h2>
        <p className="mt-1 rounded bg-amber-50 p-2 text-xs text-amber-900">{astrologer.ai_disclosure}</p>
        {!profiles ? <p className="py-6 text-sm text-gray-500">Loading…</p> : profiles.length === 0 ? (
          <div className="mt-4 space-y-3"><Alert kind="info">Add your birth details first so the astrologer can read your chart.</Alert>
            <Link href="/profiles/new" className="inline-block rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white">Add birth details</Link></div>
        ) : (
          <div className="mt-4 space-y-4">
            <Field label="Whose chart should we use?">
              <Select value={profileId} onChange={(e) => setProfileId(e.target.value)}>{profiles.map((p) => <option key={p.id} value={p.id}>{p.name} — {p.place_name}</option>)}</Select>
            </Field>
            <ul className="space-y-1 text-sm text-gray-700">
              <li>Rate: <strong>{inr(astrologer.price_per_minute_paise)}/min</strong>, billed per second.</li>
              <li>Billing starts when the first reply arrives; time spent waiting for the AI is not billed.</li>
              {wallet && wallet.free_seconds > 0 && <li className="text-green-700">Your free minute ({wallet.free_seconds}s left) is used first.</li>}
              {wallet && <li>Your balance covers about <strong>{Math.floor((coverage ?? 0) / 60)} min {(coverage ?? 0) % 60}s</strong>.</li>}
            </ul>
            {error && (
              <Alert>{error.msg}{error.code === 402 && <> <Link href="/wallet" className="underline">Recharge your wallet</Link></>}
                {error.activeId && <> <Link href={`/chat/${error.activeId}`} className="underline">Resume your active consultation</Link></>}</Alert>
            )}
          </div>
        )}
        <div className="mt-6 flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          {profiles && profiles.length > 0 && <Button onClick={start} disabled={busy || !profileId || astrologer.status !== "available"}>{busy ? "Starting…" : "Start chat"}</Button>}
        </div>
      </div>
    </div>
  );
}
