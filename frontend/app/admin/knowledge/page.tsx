"use client";

import { useState } from "react";
import { Alert, Button, Card, Field, Input, PageHeader, Select, Spinner } from "@/components/ui";
import { useApi } from "@/hooks/useApi";
import { API_URL, api, getAccessToken } from "@/services/api";
import { useAuth } from "@/store/auth";

interface Page<T> { items: T[]; total: number; page: number; size: number }
interface Source { id: string; title: string; traditional_author: string | null; edition: string | null; license_status: string; license_basis: string | null; license_evidence_ref: string | null }
interface Chunk { id: string; text: string; topic: string; source_reference: string | null; review_status: string; version: number; source_id: string; section_heading: string | null }
const LICENSES = ["unverified", "permitted", "public_domain_verified", "restricted", "rejected"];

function ChunkCard({ c, onDone }: { c: Chunk; onDone: () => void }) {
  const [notes, setNotes] = useState(""); const [err, setErr] = useState<string | null>(null);
  const act = async (status: string) => { setErr(null); try { await api(`/admin/knowledge/chunks/${c.id}/review`, { method: "POST", body: { status, notes: notes || null } }); onDone(); } catch (e) { setErr(e instanceof Error ? e.message : "Failed"); } };
  return (
    <Card>
      <p className="text-xs text-gray-500">{c.topic} · v{c.version} · {c.review_status}{c.section_heading && ` · ${c.section_heading}`}{c.source_reference ? ` · ref: ${c.source_reference}` : " · no source reference entered"}</p>
      <p className="mt-2 max-h-48 overflow-y-auto whitespace-pre-wrap text-sm">{c.text}</p>
      {err && <div className="mt-2"><Alert>{err}</Alert></div>}
      <div className="mt-3 flex flex-wrap gap-2"><Input className="w-64" placeholder="Notes (required to reject or dispute)" value={notes} onChange={(e) => setNotes(e.target.value)} />
        <Button onClick={() => act("approved")}>Approve</Button><Button variant="secondary" disabled={!notes} onClick={() => act("rejected")}>Reject</Button><Button variant="secondary" disabled={!notes} onClick={() => act("disputed")}>Dispute</Button></div>
    </Card>
  );
}

function SourceRow({ s, isAdmin, onSaved }: { s: Source; isAdmin: boolean; onSaved: () => void }) {
  const [status, setStatus] = useState(s.license_status); const [basis, setBasis] = useState(s.license_basis ?? ""); const [ev, setEv] = useState(s.license_evidence_ref ?? "");
  const [file, setFile] = useState<File | null>(null); const [title, setTitle] = useState("");
  const [msg, setMsg] = useState<{ kind: "error" | "success"; text: string } | null>(null);
  const usable = ["permitted", "public_domain_verified"].includes(s.license_status);
  const saveLicense = async () => { setMsg(null); try { await api(`/admin/knowledge/sources/${s.id}/license`, { method: "POST", body: { license_status: status, license_basis: basis || null, license_evidence_ref: ev || null } }); setMsg({ kind: "success", text: "License updated" }); onSaved(); } catch (e) { setMsg({ kind: "error", text: e instanceof Error ? e.message : "Failed" }); } };
  const upload = async () => {
    if (!file) return; setMsg(null);
    const fd = new FormData(); fd.append("file", file); fd.append("title", title || file.name);
    try {
      const res = await fetch(`${API_URL}/admin/knowledge/sources/${s.id}/documents`, { method: "POST", headers: { Authorization: `Bearer ${await getAccessToken()}` }, body: fd });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(body.detail ?? `Upload failed (${res.status})`);
      setMsg({ kind: "success", text: `Ingested ${body.chunk_count} chunks as pending review` }); setFile(null); setTitle("");
    } catch (e) { setMsg({ kind: "error", text: e instanceof Error ? e.message : "Failed" }); }
  };
  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-2"><div><h3 className="font-semibold">{s.title}</h3><p className="text-xs text-gray-500">{s.traditional_author ?? "author n/a"}{s.edition && ` · ${s.edition}`}</p></div>
        <span className={`rounded-full px-2 py-0.5 text-xs ${usable ? "bg-green-100 text-green-800" : "bg-amber-100 text-amber-800"}`}>{s.license_status}</span></div>
      {isAdmin && (
        <div className="mt-3 space-y-3">
          <div className="grid gap-2 sm:grid-cols-3">
            <Field label="Licence status"><Select value={status} onChange={(e) => setStatus(e.target.value)}>{LICENSES.map((l) => <option key={l}>{l}</option>)}</Select></Field>
            <Field label="Basis (why we may use it)"><Input value={basis} onChange={(e) => setBasis(e.target.value)} /></Field>
            <Field label="Evidence reference"><Input value={ev} onChange={(e) => setEv(e.target.value)} placeholder="contract / permission ID" /></Field></div>
          <Button variant="secondary" onClick={saveLicense}>Save licence</Button>
          {usable ? (
            <div className="flex flex-wrap items-end gap-2 border-t pt-3"><Field label="Upload .txt, .md or .pdf"><input type="file" accept=".txt,.md,.pdf" onChange={(e) => setFile(e.target.files?.[0] ?? null)} className="text-sm" /></Field>
              <Field label="Title"><Input value={title} onChange={(e) => setTitle(e.target.value)} /></Field><Button disabled={!file} onClick={upload}>Upload</Button></div>
          ) : <p className="border-t pt-2 text-xs text-gray-500">Uploads are blocked until this source is marked permitted or verified public domain, with a basis and evidence recorded.</p>}
        </div>)}
      {msg && <div className="mt-2"><Alert kind={msg.kind}>{msg.text}</Alert></div>}
    </Card>
  );
}

export default function KnowledgeAdmin() {
  const { user } = useAuth(); const isAdmin = user?.role === "admin";
  const [status, setStatus] = useState("pending"); const [page, setPage] = useState(1);
  const stats = useApi<{ chunks_by_status: Record<string, number> }>("/admin/knowledge/stats");
  const chunks = useApi<Page<Chunk>>(`/admin/knowledge/chunks?review_status=${status}&page=${page}&size=10`);
  const sources = useApi<Page<Source>>("/admin/knowledge/sources?size=100");
  const refresh = () => { void chunks.reload(); void stats.reload(); };
  return (
    <div className="space-y-8">
      <PageHeader title="Knowledge base" subtitle="Only approved chunks from licensed sources are ever used to answer users." />
      {stats.data && <div className="flex flex-wrap gap-3">{["pending", "approved", "rejected", "disputed"].map((s) => <Card key={s}><p className="text-xs text-gray-500">{s}</p><p className="text-xl font-semibold">{stats.data!.chunks_by_status[s] ?? 0}</p></Card>)}</div>}
      <section>
        <div className="mb-3 flex items-center justify-between"><h2 className="font-semibold">Review queue</h2>
          <div className="w-44"><Select value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>{["pending", "approved", "rejected", "disputed"].map((s) => <option key={s}>{s}</option>)}</Select></div></div>
        {chunks.error && <Alert>{chunks.error}</Alert>}
        {chunks.loading && !chunks.data ? <Spinner /> : <div className="space-y-3">{chunks.data?.items.map((c) => <ChunkCard key={c.id + c.review_status} c={c} onDone={refresh} />)}{chunks.data?.items.length === 0 && <p className="text-sm text-gray-500">Nothing in this queue.</p>}</div>}
        <div className="mt-3 flex items-center gap-3 text-sm"><Button variant="secondary" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</Button><span>Page {page} of {Math.max(1, Math.ceil((chunks.data?.total ?? 0) / 10))}</span>
          <Button variant="secondary" disabled={page * 10 >= (chunks.data?.total ?? 0)} onClick={() => setPage(page + 1)}>Next</Button></div>
      </section>
      <section><h2 className="mb-3 font-semibold">Sources and licensing</h2>
        {sources.data?.items.length === 0 && <p className="text-sm text-gray-500">No sources yet. Run <code>python scripts_cli.py seed-sources</code> on the backend to create the five initial entries (all start as unverified).</p>}
        <div className="space-y-4">{sources.data?.items.map((s) => <SourceRow key={s.id + s.license_status} s={s} isAdmin={isAdmin} onSaved={sources.reload} />)}</div></section>
    </div>
  );
}
