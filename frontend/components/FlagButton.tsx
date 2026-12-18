"use client";

import { useState } from "react";
import { api, ApiError } from "@/services/api";

export default function FlagButton({ consultationId, seq }: { consultationId: string; seq: number }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("inaccurate");
  const [comment, setComment] = useState("");
  const [state, setState] = useState<"idle" | "busy" | "done">("idle");
  const [err, setErr] = useState<string | null>(null);
  if (state === "done") return <p className="mt-1 text-xs text-green-700">Thanks - our team will review this reply.</p>;
  if (!open) return <button onClick={() => setOpen(true)} className="mt-1 text-xs text-gray-500 underline hover:text-gray-800">Report this reply</button>;
  return (
    <div className="mt-2 space-y-2 rounded-lg border bg-white p-3 text-sm">
      <label className="block"><span className="text-xs text-gray-600">What is wrong with it?</span>
        <select value={reason} onChange={(e) => setReason(e.target.value)} className="mt-1 w-full rounded border px-2 py-1">
          <option value="inaccurate">It is inaccurate or contradicts my chart</option><option value="harmful">It could be harmful</option>
          <option value="inappropriate">It is inappropriate</option><option value="other">Something else</option></select></label>
      <textarea value={comment} onChange={(e) => setComment(e.target.value)} maxLength={1000} rows={2} placeholder="Details (optional)" className="w-full rounded border px-2 py-1" />
      {err && <p className="text-xs text-red-700">{err}</p>}
      <div className="flex gap-2">
        <button disabled={state === "busy"} className="rounded bg-indigo-600 px-3 py-1 text-xs font-medium text-white disabled:bg-gray-300" onClick={async () => {
          setState("busy"); setErr(null);
          try { await api(`/consultations/${consultationId}/messages/${seq}/flag`, { method: "POST", body: { reason, comment: comment.trim() || null } }); setState("done"); }
          catch (e) { setErr(e instanceof ApiError && e.status === 409 ? "You have already reported this reply." : e instanceof Error ? e.message : "Failed"); setState("idle"); }
        }}>Send report</button>
        <button className="text-xs text-gray-600 underline" onClick={() => setOpen(false)}>Cancel</button></div>
    </div>
  );
}
