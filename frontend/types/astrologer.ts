export interface Astrologer {
  id: string;
  slug: string;
  name: string;
  title: string;
  avatar_url: string | null;
  description: string;
  specializations: string[];
  languages: string[];
  intro: string;
  ai_disclosure: string;
  price_per_minute_paise: number;
  price_per_minute_inr: number;
  status: "available" | "busy" | "offline";
  is_ai: true;
}
