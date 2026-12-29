import type { KundaliChartData, Vargas } from "@/types/api";

export interface ChartDef { key: string; label: string; about: string }

// "Main charts": the ones most readings start from.
export const MAIN_CHARTS: ChartDef[] = [
  { key: "D1", label: "Rashi (D1)", about: "The birth chart: the whole life, body and general destiny." },
  { key: "D9", label: "Navamsa (D9)", about: "Marriage, partnerships and the hidden strength of every planet." },
  { key: "D10", label: "Dashamsa (D10)", about: "Career, status and public achievements." },
  { key: "D2", label: "Hora (D2)", about: "Wealth and resources. Each sign splits into two 15° halves ruled by the Sun (Leo) or the Moon (Cancer), so planets fall in only these two signs." },
];

// "Other charts": divisional (varga) charts plus the Moon and Sun charts.
export const OTHER_CHARTS: ChartDef[] = [
  { key: "MOON", label: "Moon chart (Chandra Lagna)", about: "The chart counted from the Moon sign as the 1st house: mind, emotions and daily events. Used for transits and dashas." },
  { key: "SUN", label: "Sun chart (Surya Lagna)", about: "The chart counted from the Sun sign as the 1st house: soul, vitality, authority and father." },
  { key: "D3", label: "Drekkana (D3)", about: "Siblings, courage and effort." },
  { key: "D4", label: "Chaturthamsa (D4)", about: "Property, home, land and fixed assets." },
  { key: "D7", label: "Saptamsa (D7)", about: "Children and descendants." },
  { key: "D12", label: "Dwadasamsa (D12)", about: "Parents and ancestry." },
  { key: "D16", label: "Shodasamsa (D16)", about: "Vehicles, comforts and happiness." },
  { key: "D20", label: "Vimshamsa (D20)", about: "Spiritual practice and devotion." },
  { key: "D24", label: "Chaturvimshamsa (D24)", about: "Education, learning and knowledge." },
  { key: "D27", label: "Bhamsa (D27)", about: "Inherent strengths and weaknesses." },
  { key: "D30", label: "Trimsamsa (D30)", about: "Difficulties, misfortunes and health risks." },
  { key: "D40", label: "Khavedamsa (D40)", about: "Maternal lineage and the results of past good and bad actions." },
  { key: "D45", label: "Akshavedamsa (D45)", about: "Paternal lineage, character and conduct." },
  { key: "D60", label: "Shashtyamsa (D60)", about: "Past-life karma. Very sensitive to the exact birth time." },
];

/** A chart counted from a planet's sign (houses re-numbered so that sign is the 1st house). */
function fromPlanet(c: KundaliChartData, name: "Moon" | "Sun"): Vargas {
  const base = c.divisional.D1;
  const lag = base.planets[name].sign_index;
  return {
    ascendant: { sign: base.planets[name].sign, sign_index: lag },
    planets: Object.fromEntries(Object.entries(base.planets).map(([n, p]) => [n, { ...p, house: (p.sign_index - lag + 12) % 12 + 1 }])),
  };
}

export function getVarga(c: KundaliChartData, key: string): Vargas | undefined {
  if (key === "MOON") return fromPlanet(c, "Moon");
  if (key === "SUN") return fromPlanet(c, "Sun");
  return c.divisional[key];
}

export const isOther = (key: string) => OTHER_CHARTS.some((o) => o.key === key);
