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
export interface KundaliChartData {
  ascendant: { sign: string; sign_index: number; degree_in_sign: number; nakshatra: { name: string; pada: number } };
  planets: Record<string, PlanetPos>;
  houses: { house: number; sign: string; lord: string; occupants: string[] }[];
  divisional: Record<"D1" | "D9" | "D10", Vargas>;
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
