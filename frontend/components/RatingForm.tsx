"use client";

import { useState } from "react";
import { Alert, Button } from "@/components/ui";
import { api } from "@/services/api";

export default function RatingForm({ consultationId }: { consultationId: string }) {
  const [stars, setStars] = useState(0);
  const [comment, setComment] = useState("");
  const [state, setState] = useState<"idle" | "busy" | "done">("idle");
  const [error, setError] = useState<string | null>(null);
  if (state === "done") return <Alert kind="success">Thank you for your feedback.</Alert>;
  return (
    <div className="space-y-3">
      <p className="text-sm font-medium">How was this consultation?</p>
      <div className="flex gap-1" role="radiogroup" aria-label="Rating">
        {[1, 2, 3, 4, 5].map((n) => (
          <button key={n} role="radio" aria-checked={stars === n} aria-label={`${n} star${n > 1 ? "s" : ""}`} onClick={() => setStars(n)}
            className={`text-2xl ${n <= stars ? "text-amber-500" : "text-gray-300"}`}>★</button>
        ))}
      </div>
      <textarea value={comment} onChange={(e) => setComment(e.target.value)} maxLength={1000} rows={2} placeholder="Anything to add? (optional)"
        className="w-full rounded-lg border px-3 py-2 text-sm" />
      {error && <Alert>{error}</Alert>}
      <Button disabled={!stars || state === "busy"} onClick={async () => {
        setState("busy"); setError(null);
        try { await api(`/consultations/${consultationId}/rating`, { method: "POST", body: { stars, comment: comment.trim() || null } }); setState("done"); }
        catch (e) { setError(e instanceof Error ? e.message : "Could not submit"); setState("idle"); }
      }}>Submit</Button>
    </div>
  );
}
