// Navigation visibility only. The server enforces permissions on every endpoint (backend/app/api/deps.py).
export const STAFF_ROLES = ["support", "reviewer", "admin"];
export const ADMIN_NAV: { href: string; label: string; roles: string[] }[] = [
  { href: "/admin", label: "Dashboard", roles: ["admin"] },
  { href: "/admin/users", label: "Users", roles: ["admin", "support"] },
  { href: "/admin/consultations", label: "Consultations", roles: ["admin", "support"] },
  { href: "/admin/flags", label: "Reported replies", roles: ["admin", "support"] },
  { href: "/admin/personas", label: "AI personas", roles: ["admin"] },
  { href: "/admin/payments", label: "Payments", roles: ["admin"] },
  { href: "/admin/knowledge", label: "Knowledge", roles: ["admin", "reviewer"] },
  { href: "/admin/ai", label: "AI costs", roles: ["admin"] },
  { href: "/admin/audit", label: "Audit log", roles: ["admin"] },
];
export const isStaff = (role?: string) => !!role && STAFF_ROLES.includes(role);
export const usd = (n: number) => `$${n.toFixed(n < 1 ? 4 : 2)}`;
