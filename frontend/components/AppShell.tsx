"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api } from "@/services/api";
import { useAuth } from "@/store/auth";
import { isStaff } from "@/lib/admin";
import { inr } from "@/lib/format";
import type { Wallet } from "@/types/api";

const NAV = [
  { href: "/", label: "Home" },
  { href: "/horoscope", label: "Horoscope" },
  { href: "/astrologers", label: "Astrologers" },
  { href: "/matching", label: "Matching" },
  { href: "/reports", label: "Reports" },
  { href: "/profiles", label: "Birth profiles" },
  { href: "/consultations", label: "History" },
  { href: "/wallet", label: "Wallet" },
  { href: "/account", label: "Account" },
];

export default function AppShell({ children }: { children: React.ReactNode }) {
  const { user, logout } = useAuth();
  const path = usePathname();
  const router = useRouter();
  const [wallet, setWallet] = useState<Wallet | null>(null);
  const [open, setOpen] = useState(false);
  const inChat = path.startsWith("/chat/");

  useEffect(() => {
    if (!user) return;
    api<Wallet>("/wallet").then(setWallet, () => {});
  }, [user, path]);

  return (
    <div className="flex min-h-screen flex-col bg-gray-50">
      <header className="sticky top-0 z-20 border-b bg-white print:hidden">
        <div className="mx-auto flex max-w-6xl items-center gap-4 px-4 py-3">
          <Link href="/" className="text-lg font-semibold text-indigo-700">Vedic AI</Link>
          {user && (
            <nav className="ml-4 hidden gap-1 md:flex" aria-label="Main">
              {NAV.map((n) => (
                <Link key={n.href} href={n.href}
                  className={`rounded-md px-3 py-1.5 text-sm ${path === n.href ? "bg-indigo-50 font-medium text-indigo-700" : "text-gray-600 hover:bg-gray-100"}`}>
                  {n.label}
                </Link>
              ))}
              {isStaff(user.role) && <Link href="/admin" className={`rounded-md px-3 py-1.5 text-sm ${path.startsWith("/admin") ? "bg-indigo-50 font-medium text-indigo-700" : "text-gray-600 hover:bg-gray-100"}`}>Admin</Link>}
            </nav>
          )}
          <div className="ml-auto flex items-center gap-3">
            {user ? (
              <>
                {wallet && !inChat && (
                  <Link href="/wallet" className="rounded-full border px-3 py-1 text-sm text-gray-700 hover:bg-gray-50" title="Wallet balance">
                    {inr(wallet.balance_paise)}{wallet.free_seconds > 0 && <span className="ml-1 text-green-700">+ {wallet.free_seconds}s free</span>}
                  </Link>
                )}
                <button className="hidden text-sm text-gray-600 hover:text-gray-900 md:block"
                  onClick={async () => { await logout(); router.replace("/login"); }}>Sign out</button>
                <button className="rounded-md border px-2 py-1 text-sm md:hidden" aria-label="Menu" onClick={() => setOpen(!open)}>☰</button>
              </>
            ) : (
              <>
                <Link href="/login" className="text-sm text-gray-700 hover:text-gray-900">Sign in</Link>
                <Link href="/register" className="rounded-lg bg-indigo-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-indigo-700">Get started</Link>
              </>
            )}
          </div>
        </div>
        {user && open && (
          <nav className="border-t px-4 py-2 md:hidden" aria-label="Mobile">
            {NAV.map((n) => <Link key={n.href} href={n.href} onClick={() => setOpen(false)} className="block py-2 text-sm text-gray-700">{n.label}</Link>)}
            {isStaff(user.role) && <Link href="/admin" onClick={() => setOpen(false)} className="block py-2 text-sm text-gray-700">Admin</Link>}
            <button className="py-2 text-sm text-gray-700" onClick={async () => { await logout(); router.replace("/login"); }}>Sign out</button>
          </nav>
        )}
      </header>
      <div className="flex-1">{children}</div>
      <footer className="print:hidden border-t bg-white py-4 text-center text-xs text-gray-500">
        All astrologers are AI. Astrology offers perspective, not certainty, and is not a substitute for medical, legal or financial advice.
      </footer>
    </div>
  );
}
