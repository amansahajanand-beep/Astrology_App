export const inr = (paise: number) =>
  "₹" + (paise / 100).toLocaleString("en-IN", { minimumFractionDigits: paise % 100 ? 2 : 0, maximumFractionDigits: 2 });

export function mmss(totalSeconds: number): string {
  const s = Math.max(0, Math.floor(totalSeconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

export const fmtDate = (iso: string) =>
  new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });

export const fmtDay = (iso: string) =>
  new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });

export const deg = (d: number) => {
  const whole = Math.floor(d);
  return `${whole}°${String(Math.floor((d - whole) * 60)).padStart(2, "0")}′`;
};

export const END_REASON: Record<string, string> = {
  user: "You ended the consultation", low_balance: "Your balance ran out", idle: "Ended after a period of inactivity", admin: "Ended by support",
};
