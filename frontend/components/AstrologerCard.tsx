import type { Astrologer } from "@/types/astrologer";

const STATUS: Record<Astrologer["status"], { label: string; dot: string }> = {
  available: { label: "Available", dot: "bg-green-500" },
  busy: { label: "Busy", dot: "bg-amber-500" },
  offline: { label: "Offline", dot: "bg-gray-400" },
};

function initials(name: string) {
  return name.replace(/^Acharya\s+/i, "").slice(0, 2).toUpperCase();
}

export default function AstrologerCard({ a, onStart }: { a: Astrologer; onStart?: (a: Astrologer) => void }) {
  const s = STATUS[a.status];
  return (
    <article className="flex flex-col rounded-xl border bg-white p-5 shadow-sm">
      <header className="flex items-center gap-4">
        {a.avatar_url ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={a.avatar_url} alt="" className="h-14 w-14 rounded-full object-cover" />
        ) : (
          <div aria-hidden className="flex h-14 w-14 items-center justify-center rounded-full bg-indigo-100 text-lg font-semibold text-indigo-700">
            {initials(a.name)}
          </div>
        )}
        <div className="min-w-0">
          <h2 className="truncate text-lg font-semibold">{a.name}</h2>
          <p className="truncate text-sm text-gray-600">{a.title}</p>
        </div>
        <span className="ml-auto shrink-0 rounded-full bg-indigo-50 px-2 py-0.5 text-xs font-medium text-indigo-700">AI</span>
      </header>
      <p className="mt-4 text-sm text-gray-700">{a.description}</p>
      <ul className="mt-3 flex flex-wrap gap-1.5">
        {a.specializations.map((t) => (
          <li key={t} className="rounded bg-gray-100 px-2 py-0.5 text-xs text-gray-700">{t}</li>
        ))}
      </ul>
      <p className="mt-3 text-xs text-gray-500">Languages: {a.languages.join(", ").toUpperCase()}</p>
      <p className="mt-3 rounded bg-amber-50 p-2 text-xs text-amber-900">{a.ai_disclosure}</p>
      <footer className="mt-4 flex items-center justify-between">
        <span className="text-base font-semibold">₹{a.price_per_minute_inr}<span className="text-xs font-normal text-gray-500">/min</span></span>
        <span className="flex items-center gap-1.5 text-sm text-gray-600">
          <span className={`h-2 w-2 rounded-full ${s.dot}`} />{s.label}
        </span>
      </footer>
      {onStart && (
        <button onClick={() => onStart(a)} disabled={a.status !== "available"}
          className="mt-4 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:bg-gray-300">
          {a.status === "available" ? "Chat now" : "Unavailable"}
        </button>
      )}
    </article>
  );
}
