"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Alert, Button, Card, Field, Input } from "@/components/ui";
import { useAuth } from "@/store/auth";

export default function RegisterPage() {
  const { register } = useAuth();
  const router = useRouter();
  const [f, setF] = useState({ full_name: "", email: "", phone: "", password: "", referral_code: "" });
  const [agree, setAgree] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!f.email.trim() && !f.phone.trim()) { setError("Enter an email or a mobile number"); return; }
    setBusy(true); setError(null);
    try {
      await register({
        full_name: f.full_name.trim(), password: f.password, accepted_terms: true, accepted_ai_disclosure: true,
        ...(f.email.trim() && { email: f.email.trim() }), ...(f.phone.trim() && { phone: f.phone.trim() }),
        ...(f.referral_code.trim() && { referral_code: f.referral_code.trim() }),
      });
      router.replace("/profiles/new?first=1");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create your account");
    } finally { setBusy(false); }
  }

  return (
    <main className="mx-auto max-w-md px-4 py-12">
      <Card>
        <h1 className="mb-1 text-xl font-semibold">Create your account</h1>
        <p className="mb-5 text-sm text-gray-600">Your first minute of chat with any AI astrologer is free.</p>
        <form onSubmit={submit} className="space-y-4">
          <Field label="Full name"><Input value={f.full_name} onChange={set("full_name")} required maxLength={120} autoComplete="name" /></Field>
          <Field label="Email"><Input type="email" value={f.email} onChange={set("email")} autoComplete="email" /></Field>
          <Field label="Mobile number (optional if you gave an email)" hint="International format, e.g. +919876543210">
            <Input value={f.phone} onChange={set("phone")} autoComplete="tel" />
          </Field>
          <Field label="Password" hint="At least 8 characters">
            <Input type="password" value={f.password} onChange={set("password")} required minLength={8} autoComplete="new-password" />
          </Field>
          <Field label="Referral code (optional)"><Input value={f.referral_code} onChange={set("referral_code")} maxLength={12} /></Field>
          <label className="flex items-start gap-2 text-sm text-gray-700">
            <input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} className="mt-1" required />
            <span>I understand that all astrologers on this platform are AI, that astrology offers perspective and not certainty, and I agree to the terms and privacy policy.</span>
          </label>
          {error && <Alert>{error}</Alert>}
          <Button type="submit" disabled={busy || !agree} className="w-full">{busy ? "Creating account…" : "Create account"}</Button>
        </form>
        <p className="mt-4 text-center text-sm text-gray-600">Already registered? <Link href="/login" className="text-indigo-600 underline">Sign in</Link></p>
      </Card>
    </main>
  );
}
