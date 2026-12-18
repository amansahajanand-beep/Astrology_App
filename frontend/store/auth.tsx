"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { api, refreshAccessToken, tokenStore } from "@/services/api";
import type { Tokens, User } from "@/types/api";

interface AuthState {
  user: User | null;
  loading: boolean;
  login(identifier: string, password: string): Promise<void>;
  register(input: { full_name: string; email?: string; phone?: string; password: string; referral_code?: string; accepted_terms: boolean; accepted_ai_disclosure: boolean }): Promise<void>;
  logout(): Promise<void>;
  reload(): Promise<void>;
}

const Ctx = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    try {
      setUser(await api<User>("/users/me"));
    } catch {
      setUser(null);
    }
  }, []);

  useEffect(() => {
    (async () => {
      if (tokenStore.refresh && (await refreshAccessToken())) await load();
      setLoading(false);
    })();
    return tokenStore.onSignedOut(() => setUser(null));
  }, [load]);

  const accept = async (t: Tokens) => { tokenStore.set(t.access_token, t.refresh_token); await load(); };

  const value = useMemo<AuthState>(() => ({
    user, loading,
    login: async (identifier, password) => accept(await api<Tokens>("/auth/login", { method: "POST", auth: false, body: { identifier, password } })),
    register: async (input) => accept(await api<Tokens>("/auth/register", { method: "POST", auth: false, body: input })),
    logout: async () => {
      const rt = tokenStore.refresh;
      if (rt) await api("/auth/logout", { method: "POST", auth: false, body: { refresh_token: rt } }).catch(() => {});
      tokenStore.clear();
      setUser(null);
    },
    reload: load,
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }), [user, loading, load]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

const noopSubscribe = () => () => {};

export function useAuth(): AuthState {
  const v = useContext(Ctx);
  // false during server render AND the client's hydration render, true afterwards. Components that hydrate late
  // (streamed boundaries) would otherwise see already-loaded auth state and mismatch the server HTML.
  const hydrated = useSyncExternalStore(noopSubscribe, () => true, () => false);
  if (!v) throw new Error("useAuth must be used inside AuthProvider");
  return hydrated ? v : { ...v, user: null, loading: true };
}
