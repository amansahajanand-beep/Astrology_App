export interface User {
  id: string; email: string | null; phone: string | null; full_name: string; role: string;
  email_verified: boolean; phone_verified: boolean; referral_code: string; created_at: string;
}
export interface Tokens { access_token: string; refresh_token: string; expires_in: number }

export interface BirthProfile {
  id: string; name: string; gender: string | null; date_of_birth: string; time_of_birth: string;
  time_accuracy: "exact" | "approx" | "unknown"; place_name: string; latitude: number; longitude: number;
  timezone: string; utc_offset_minutes: number; birth_datetime_utc: string; is_default: boolean;
}
export interface BirthProfileInput {
  name: string; gender: string | null; date_of_birth: string; time_of_birth: string;
  time_accuracy: "exact" | "approx" | "unknown"; place_name: string; latitude: number; longitude: number;
  timezone: string; ambiguous_time_fold?: 0 | 1 | null; is_default: boolean;
}

export interface PlanetPos {
  longitude: number; sign: string; sign_index: number; degree_in_sign: number; house: number;
  nakshatra: { name: string; pada: number; lord: string }; retrograde: boolean; dignity: string | null;
}
export interface Vargas { ascendant: { sign: string; sign_index: number }; planets: Record<string, { sign: string; sign_index: number; house: number }> }
export interface Ashtakavarga {
  signs: string[]; lagna_sign_index: number;
  bav: Record<string, number[]>; sav: number[]; bav_totals: Record<string, number>; sav_total: number;
  bav_by_house: Record<string, number[]>; sav_by_house: number[];
  prastara: Record<string, Record<string, number[]>>;
}
export interface KundaliChartData {
  ascendant: { sign: string; sign_index: number; degree_in_sign: number; nakshatra: { name: string; pada: number } };
  planets: Record<string, PlanetPos>;
  houses: { house: number; sign: string; lord: string; occupants: string[] }[];
  divisional: Record<"D1" | "D9" | "D10", Vargas> & Record<string, Vargas>;
  ashtakavarga?: Ashtakavarga;
  ayanamsha_deg: number;
}
export interface Kundali { chart_id: string; warnings: string[]; chart: KundaliChartData }
export interface DashaPeriod { level: number; lords: string[]; start: string; end: string }

export interface AstrologerPublic {
  id: string; slug: string; name: string; title: string; avatar_url: string | null; description: string;
  specializations: string[]; languages: string[]; intro: string; ai_disclosure: string;
  price_per_minute_paise: number; price_per_minute_inr: number; status: "available" | "busy" | "offline"; is_ai: true;
}

export interface Wallet { balance_paise: number; balance_inr: number; free_seconds: number }
export interface WalletTx {
  id: string; kind: string; amount_paise: number; free_seconds_delta: number; balance_after_paise: number;
  consultation_id: string | null; created_at: string;
}
export interface PaymentRow { id: string; amount_paise: number; status: string; refunded_paise: number; created_at: string }
export interface OrderOut { order_id: string; amount_paise: number; currency: string; key_id: string }

export interface ConsultationSummary {
  id: string; status: "active" | "ended"; end_reason: string | null;
  astrologer: { slug: string; name: string; is_ai: true }; rate_paise_per_min: number;
  billing_started: boolean; free_seconds_used: number; paid_seconds: number; charged_paise: number;
  created_at: string; ended_at: string | null; seconds_left?: number; balance_paise?: number; free_seconds?: number;
}
export interface ChatMsg { seq: number; role: "user" | "astrologer"; content: string; status: string; created_at: string }
export interface ConsultationDetail extends ConsultationSummary { summary: string | null; messages: ChatMsg[] }

// ---- Phase 10 ----
export interface TimePair { utc: string; local: string }
export interface Panchang {
  date: string; timezone: string; evaluated_at: string; sunrise: TimePair | null; sunset: TimePair | null;
  vara: { name: string; lord: string };
  tithi: { number: number; name: string; paksha: string; ends_at: TimePair };
  nakshatra: { name: string; pada: number; lord: string; ends_at: TimePair };
  yoga: { number: number; name: string; ends_at: TimePair };
  karana: { name: string; ends_at: TimePair };
  sun_sign: string; moon_sign: string;
}
export interface SlowTransit { sign: string; house_from_moon: number; house_from_lagna: number; retrograde: boolean; focus: string }
export interface SaturnStatus { house_from_moon: number; active: boolean; label: string | null; kind: string | null }
export interface DailyHoroscope {
  date: string; evaluated_at: string; panchang: Panchang;
  natal: { lagna: string; moon_sign: string; moon_nakshatra: string };
  moon_today: { sign: string; nakshatra: string; house_from_natal_moon: number; focus: string; traditional_rating: string; note: string };
  slow_transits: Record<string, SlowTransit>; saturn_status: SaturnStatus;
  dasha: { level: number; lords: string[]; start: string; end: string }[]; disclaimer: string;
}
export interface Koota { name: string; max: number; score: number; detail: string; note: string | null }
export interface Finding { name: string; kind: string; present: boolean; rule: string; details: Record<string, unknown>; note: string | null; meaning?: string | null }
export interface MatchResult {
  table_variant: string; total: number; max: number; band: string; kootas: Koota[];
  groom_moon: { sign: string; nakshatra: string; pada: number }; bride_moon: { sign: string; nakshatra: string; pada: number };
  manglik: { groom: Finding; bride: Finding }; people: { groom: string; bride: string }; notes: string[];
}
export interface CatalogItem { type: "kundali" | "matching" | "transit"; title: string; description: string; needs_partner: boolean; price_paise: number }
export interface ReportRow { id: string; type: CatalogItem["type"]; title: string; profile_id: string; partner_profile_id: string | null; price_paise: number; created_at: string }
export interface ReportFull extends ReportRow { payload: Record<string, any> }  // eslint-disable-line @typescript-eslint/no-explicit-any
