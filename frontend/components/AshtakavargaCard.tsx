"use client";

import { useState } from "react";
import { Card } from "@/components/ui";
import type { Ashtakavarga } from "@/types/api";

// North-Indian layout (same geometry as KundaliChart): house 1 = top diamond, then anticlockwise; signs rotate with the Lagna.
const HOUSE_XY: [number, number][] = [[200, 95], [100, 35], [35, 100], [95, 200], [35, 300], [100, 365], [200, 305], [300, 365], [365, 300], [305, 200], [365, 100], [300, 35]];
const SIGN_NUM_XY: [number, number][] = [[200, 170], [100, 85], [82, 104], [165, 204], [82, 304], [100, 322], [200, 240], [300, 322], [322, 304], [240, 204], [322, 104], [300, 85]];
const PLANETS = ["Sun", "Moon", "Mars", "Mercury", "Jupiter", "Venus", "Saturn"] as const;
// Common rule of thumb: in the SAV a sign with 28 or more points is strong, under 25 is weak.
const tone = (v: number, sav: boolean) => (sav ? (v >= 28 ? "text-emerald-700" : v < 25 ? "text-rose-700" : "text-gray-900")
  : (v >= 5 ? "text-emerald-700" : v <= 2 ? "text-rose-700" : "text-gray-900"));

export default function AshtakavargaCard({ a }: { a: Ashtakavarga }) {
  const [sel, setSel] = useState<"SAV" | (typeof PLANETS)[number]>("SAV");
  const row = sel === "SAV" ? a.sav : a.bav[sel];
  const total = sel === "SAV" ? a.sav_total : a.bav_totals[sel];
  const lag = a.lagna_sign_index;
  return (
    <Card className="mt-6">
      <h2 className="font-semibold">Ashtakavarga</h2>
      <p className="mt-1 text-sm text-gray-600">
        Benefic points (bindus) that each planet and the Lagna give to every sign. A planet&apos;s own chart is its Bhinnashtakavarga (0–8 per sign);
        the Sarvashtakavarga adds all seven (337 in total). More points mean a stronger house for results.
      </p>
      <div className="mt-3 flex flex-wrap gap-1 text-sm" role="group" aria-label="Ashtakavarga chart">
        {(["SAV", ...PLANETS] as const).map((k) => (
          <button key={k} aria-pressed={sel === k} onClick={() => setSel(k)}
            className={`rounded-md px-3 py-1.5 ${sel === k ? "bg-indigo-600 text-white" : "bg-gray-100 text-gray-700 hover:bg-gray-200"}`}>
            {k === "SAV" ? "Sarva (all)" : k}
          </button>
        ))}
      </div>
      <div className="mt-4 grid gap-6 md:grid-cols-2">
        <figure>
          <figcaption className="mb-2 text-center text-sm font-medium text-gray-700">
            {sel === "SAV" ? "Sarvashtakavarga" : `${sel} Bhinnashtakavarga`} · total {total}
          </figcaption>
          <svg viewBox="0 0 400 400" className="mx-auto block w-full max-w-sm bg-white text-gray-900" role="img"
            aria-label={`${sel} ashtakavarga points by house, North Indian layout`}>
            <g fill="none" stroke="#9ca3af" strokeWidth="1.5">
              <rect x="1" y="1" width="398" height="398" />
              <line x1="1" y1="1" x2="399" y2="399" /><line x1="399" y1="1" x2="1" y2="399" />
              <polygon points="200,1 1,200 200,399 399,200" />
            </g>
            {HOUSE_XY.map(([x, y], h) => {
              const sign = (lag + h) % 12, v = row[sign], [nx, ny] = SIGN_NUM_XY[h];
              return (
                <g key={h} textAnchor="middle">
                  <text x={nx} y={ny} fontSize="12" fill="#6b7280">{sign + 1}</text>
                  <text x={x} y={y + 6} fontSize="22" fontWeight="600" fill={tone(v, sel === "SAV").includes("emerald") ? "#047857" : tone(v, sel === "SAV").includes("rose") ? "#be123c" : "#111827"}>{v}</text>
                  {h === 0 && <text x={x} y={y - 24} fontSize="11" fontWeight="600" fill="#4338ca">Asc</text>}
                </g>
              );
            })}
          </svg>
        </figure>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[420px] text-center text-xs">
            <caption className="mb-2 text-left text-sm font-medium text-gray-700">Points by house (counted from the Lagna)</caption>
            <thead className="text-gray-500"><tr>
              <th className="py-1 text-left">Planet</th>
              {Array.from({ length: 12 }, (_, h) => <th key={h}>{h + 1}</th>)}
              <th>Total</th>
            </tr></thead>
            <tbody>
              {PLANETS.map((p) => (
                <tr key={p} className="border-t">
                  <td className="py-1 text-left font-medium">{p}</td>
                  {a.bav_by_house[p].map((v, h) => <td key={h} className={tone(v, false)}>{v}</td>)}
                  <td className="font-semibold">{a.bav_totals[p]}</td>
                </tr>
              ))}
              <tr className="border-t-2 font-semibold">
                <td className="py-1 text-left">Sarva</td>
                {a.sav_by_house.map((v, h) => <td key={h} className={tone(v, true)}>{v}</td>)}
                <td>{a.sav_total}</td>
              </tr>
            </tbody>
          </table>
          <p className="mt-2 text-xs text-gray-500">
            Green: strong (SAV 28+ or a planet 5+). Red: weak (SAV under 25 or a planet 2 or fewer). Counted from the Lagna ({a.signs[lag]}).
          </p>
        </div>
      </div>
    </Card>
  );
}
