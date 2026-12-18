"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/services/api";

export function useApi<T>(path: string | null, enabled = true) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  // Manual refresh (e.g. after a payment). Safe to call from event handlers.
  const reload = useCallback(async () => {
    if (!path) return;
    setLoading(true);
    try { setData(await api<T>(path)); setError(null); }
    catch (e) { setError(e instanceof Error ? e.message : "Something went wrong"); }
    finally { setLoading(false); }
  }, [path]);

  // Initial / path-change fetch: state is only set from the promise callbacks, never synchronously in the effect.
  useEffect(() => {
    if (!enabled || !path) return;
    let cancelled = false;
    api<T>(path).then(
      (d) => { if (!cancelled) { setData(d); setError(null); setLoading(false); } },
      (e) => { if (!cancelled) { setError(e instanceof Error ? e.message : "Something went wrong"); setLoading(false); } },
    );
    return () => { cancelled = true; };
  }, [enabled, path]);

  return { data, error, loading, reload };
}
