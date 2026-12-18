"use client";

import { useState } from "react";
import { Alert, Button, Card, Field, Input, PageHeader, Select, Spinner } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { api } from "@/services/api";
import { inr } from "@/lib/format";

interface Persona { id: string; slug: string; name: string; title: string; price_per_minute_paise: number; status: string; is_active: boolean;
  languages: string[]; specializations: string[]; preferred_topics: string[]; model_tier: string | null; instructions: string }

function Editor({ p, onSaved }: { p: Persona; onSaved: () => void }) {
  const [price, setPrice] = useState(String(p.price_per_minute_paise / 100));
  const [status, setStatus] = useState(p.status); const [active, setActive] = useState(p.is_active);
  const [langs, setLangs] = useState(p.languages.join(", "));
  const [instr, setInstr] = useState(p.instructions);
  const [msg, setMsg] = useState<{ kind: "error" | "success"; text: string } | null>(null);
  const save = async () => {
    setMsg(null);
    try {
      await api(`/admin/astrologers/${p.id}`, { method: "PATCH", body: { price_per_minute_paise: Math.round(Number(price) * 100), status, is_active: active,
        languages: langs.split(",").map((x) => x.trim()).filter(Boolean) } });
      if (instr !== p.instructions) await api(`/admin/astrologers/${p.id}/prompts`, { method: "POST", body: { instructions: instr } });
      setMsg({ kind: "success", text: "Saved" }); onSaved();
    } catch (e) { setMsg({ kind: "error", text: e instanceof Error ? e.message : "Failed" }); }
  };
  return (
    <Card>
      <div className="flex items-start justify-between"><div><h2 className="font-semibold">{p.name}</h2><p className="text-sm text-gray-600">{p.title} · {p.slug}</p></div>
        <span className="text-sm">{inr(p.price_per_minute_paise)}/min · {p.is_active ? p.status : "hidden"}</span></div>
      <div className="mt-3 grid gap-3 sm:grid-cols-4">
        <Field label="Price (₹/min)" hint="Billed per second"><Input value={price} onChange={(e) => setPrice(e.target.value.replace(/[^\d.]/g, ""))} /></Field>
        <Field label="Availability"><Select value={status} onChange={(e) => setStatus(e.target.value)}><option>available</option><option>busy</option><option>offline</option></Select></Field>
        <Field label="Listed in marketplace"><Select value={active ? "yes" : "no"} onChange={(e) => setActive(e.target.value === "yes")}><option value="yes">Yes</option><option value="no">No (hidden)</option></Select></Field>
        <Field label="Languages"><Input value={langs} onChange={(e) => setLangs(e.target.value)} /></Field>
      </div>
      <Field label="Persona instructions" hint="Saving changed text creates a new version (old versions are kept). The AI disclosure and safety rules are enforced separately and cannot be removed here.">
        <textarea value={instr} onChange={(e) => setInstr(e.target.value)} rows={5} className="w-full rounded-lg border px-3 py-2 text-sm" /></Field>
      {msg && <div className="mt-2"><Alert kind={msg.kind}>{msg.text}</Alert></div>}
      <div className="mt-3"><Button onClick={save} disabled={!Number(price) && Number(price) !== 0}>Save changes</Button></div>
    </Card>
  );
}

export default function PersonasAdmin() {
  const { data, loading, error, reload } = useApi<Persona[]>("/admin/astrologers");
  return (
    <div>
      <PageHeader title="AI personas" subtitle="Price changes apply to new consultations only; a running consultation keeps the rate it started with." />
      {error && <Alert>{error}</Alert>}
      {loading && !data ? <Spinner /> : <div className="space-y-4">{data?.map((p) => <Editor key={p.id + p.instructions + p.price_per_minute_paise + p.status + p.is_active} p={p} onSaved={reload} />)}</div>}
    </div>
  );
}
