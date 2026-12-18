import type { Vargas } from "@/types/api";

// South-Indian layout: signs sit in fixed cells. [row, col] for Aries..Pisces.
const CELL: [number, number][] = [[0, 1], [0, 2], [0, 3], [1, 3], [2, 3], [3, 3], [3, 2], [3, 1], [3, 0], [2, 0], [1, 0], [0, 0]];
const ABBR: Record<string, string> = { Sun: "Su", Moon: "Mo", Mars: "Ma", Mercury: "Me", Jupiter: "Ju", Venus: "Ve", Saturn: "Sa", Rahu: "Ra", Ketu: "Ke" };
const SIGN_ABBR = ["Ari", "Tau", "Gem", "Can", "Leo", "Vir", "Lib", "Sco", "Sag", "Cap", "Aqu", "Pis"];

export default function KundaliChart({ title, varga, retro = [] }: { title: string; varga: Vargas; retro?: string[] }) {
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
          {title.split(" ")[0]}<br />Rashi chart
        </div>
      </div>
    </figure>
  );
}
