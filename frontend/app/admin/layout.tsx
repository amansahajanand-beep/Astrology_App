"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Alert, Spinner } from "@/components/ui";
import { useRequireAuth } from "@/hooks/useRequireAuth";
import { ADMIN_NAV, isStaff } from "@/lib/admin";
import { useAuth } from "@/store/auth";

export default function AdminLayout({ children }: { children: React.ReactNode }) {
  const { ready } = useRequireAuth();
  const { user } = useAuth();
  const path = usePathname();
  if (!ready) return <Spinner />;
  if (!isStaff(user?.role)) return <main className="mx-auto max-w-xl px-4 py-12"><Alert>This area is for staff only.</Alert></main>;
  const items = ADMIN_NAV.filter((n) => n.roles.includes(user!.role));
  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-6 px-4 py-6 md:flex-row">
      <nav aria-label="Admin" className="md:w-52 md:shrink-0">
        <p className="mb-2 text-xs uppercase tracking-wide text-gray-500">Admin · {user!.role}</p>
        <ul className="flex flex-wrap gap-1 md:flex-col">
          {items.map((n) => {
            const active = n.href === "/admin" ? path === "/admin" : path.startsWith(n.href);
            return <li key={n.href}><Link href={n.href} className={`block rounded-md px-3 py-1.5 text-sm ${active ? "bg-indigo-600 text-white" : "text-gray-700 hover:bg-gray-100"}`}>{n.label}</Link></li>;
          })}
        </ul>
      </nav>
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  );
}
