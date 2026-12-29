import type { Vargas } from "@/types/api";

// South-Indian layout: signs sit in fixed cells. [row, col] for Aries..Pisces.
const CELL: [number, number][] = [[0, 1], [0, 2], [0, 3], [1, 3], [2, 3], [3, 3], [3, 2], [3, 1], [3, 0], [2, 0], [1, 0], [0, 0]];
const ABBR: Record<string, string> = { Sun: "Su", Moon: "Mo", Mars: "Ma", Mercury: "Me", Jupiter: "Ju", Venus: "Ve", Saturn: "Sa", Rahu: "Ra", Ketu: "Ke" };
const SIGN_ABBR = ["Ari", "Tau", "Gem", "Can", "Leo", "Vir", "Lib", "Sco", "Sag", "Cap", "Aqu", "Pis"];

// North-Indian layout: houses are fixed (house 1 = top diamond, then anticlockwise); the signs rotate with the ascendant.
// Centres of each house's text, on a 400x400 canvas.
const HOUSE_XY: [number, number][] = [[200, 95], [100, 35], [35, 100], [95, 200], [35, 300], [100, 365], [200, 305], [300, 365], [365, 300], [305, 200], [365, 100], [300, 35]];
// Where each house's sign number goes: inside the same region, next to the inner corner (verified against the line geometry).
const SIGN_NUM_XY: [number, number][] = [[200, 170], [100, 85], [82, 104], [165, 204], [82, 304], [100, 322], [200, 240], [300, 322], [322, 304], [240, 204], [322, 104], [300, 85]];

function NorthChart({ title, varga, retro }: { title: string; varga: Vargas; retro: string[] }) {
  const lag = varga.ascendant.sign_index;
  const byHouse: Record<number, string[]> = {};
  for (const [name, p] of Object.entries(varga.planets)) (byHouse[(p.sign_index - lag + 12) % 12] ??= []).push(ABBR[name] + (retro.includes(name) ? "ᴿ" : ""));
  return (
    <svg viewBox="0 0 400 400" className="mx-auto block w-full max-w-sm bg-white text-gray-900" role="img" aria-label={`${title}. Ascendant ${varga.ascendant.sign}.`}>
      <g fill="none" stroke="#9ca3af" strokeWidth="1.5">
        <rect x="1" y="1" width="398" height="398" />
        <line x1="1" y1="1" x2="399" y2="399" /><line x1="399" y1="1" x2="1" y2="399" />
        <polygon points="200,1 1,200 200,399 399,200" />
      </g>
      {HOUSE_XY.map(([x, y], h) => {
        const ps = byHouse[h] ?? [];
        const lines = [ps.slice(0, 3).join(" "), ps.slice(3, 6).join(" "), ps.slice(6).join(" ")].filter(Boolean);
        const [nx, ny] = SIGN_NUM_XY[h];
        return (
          <g key={h} textAnchor="middle">
            <text x={nx} y={ny} fontSize="12" fill="#6b7280">{(lag + h) % 12 + 1}</text>
            <text fontSize="15" fontWeight="600" fill="#111827">
              {lines.map((l, i) => <tspan key={i} x={x} y={y - ((lines.length - 1) * 9) + i * 18}>{l}</tspan>)}
            </text>
            {h === 0 && <text x={x} y={y - 38} fontSize="11" fontWeight="600" fill="#4338ca">Asc</text>}
          </g>
        );
      })}
    </svg>
  );
}

export default function KundaliChart({ title, varga, retro = [], layout = "south" }: { title: string; varga: Vargas; retro?: string[]; layout?: "south" | "north" }) {
  if (layout === "north") return <figure><figcaption className="mb-2 text-center text-sm font-medium text-gray-700">{title}</figcaption><NorthChart title={title} varga={varga} retro={retro} /></figure>;
  const bySign: Record<number, string[]> = {};
  for (const [name, p] of Object.entries(varga.planets)) (bySign[p.sign_index] ??= []).push(name);
  return (
    <figure>
      <figcaption className="mb-2 text-center text-sm font-medium text-gray-700">{title}</figcaption>
      <div className="mx-auto grid aspect-square max-w-sm grid-cols-4 grid-rows-4 border border-gray-400 bg-white text-xs" role="img"
        aria-label={`${title}. Ascendant ${varga.ascendant.sign}.`}>
        {CELL.map(([r, c], sign) => (
          <div key={sign} style={{ gridRow: r + 1, gridColumn: c + 1 }}
            className={`relative border border-gray-300 p-1 ${varga.ascendant.sign_index === sign ? "bg-indigo-50" : ""}`}>
            <span className="absolute right-1 top-0.5 text-[10px] text-gray-400">{SIGN_ABBR[sign]}</span>
            {varga.ascendant.sign_index === sign && <span className="absolute left-1 top-0.5 text-[10px] font-semibold text-indigo-700">Asc</span>}
            <div className="mt-4 flex flex-wrap gap-x-1.5 gap-y-0.5 font-medium">
              {(bySign[sign] ?? []).map((n) => <span key={n}>{ABBR[n]}{retro.includes(n) && "ᴿ"}</span>)}
            </div>
          </div>
        ))}
        <div style={{ gridRow: "2 / 4", gridColumn: "2 / 4" }} className="flex items-center justify-center border border-gray-300 bg-gray-50 text-center text-sm text-gray-500">
          {title}
        </div>
      </div>
    </figure>
  );
}
