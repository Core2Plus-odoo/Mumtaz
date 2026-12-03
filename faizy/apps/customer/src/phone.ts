// Country dial codes for the sign-up phone field. The customer picks a
// country and types the local number; the full number is built here.
export type Dial = { iso: string; name: string; code: string };

export const DIALS: Dial[] = [
  { iso: "AE", name: "UAE", code: "971" }, { iso: "SA", name: "Saudi Arabia", code: "966" },
  { iso: "QA", name: "Qatar", code: "974" }, { iso: "KW", name: "Kuwait", code: "965" },
  { iso: "OM", name: "Oman", code: "968" }, { iso: "BH", name: "Bahrain", code: "973" },
  { iso: "GB", name: "UK", code: "44" }, { iso: "US", name: "USA", code: "1" },
  { iso: "CA", name: "Canada", code: "1" }, { iso: "AU", name: "Australia", code: "61" },
  { iso: "DE", name: "Germany", code: "49" }, { iso: "PK", name: "Pakistan", code: "92" },
];

export const OTHER = "";
export const DEFAULT_DIAL = "AE";

// "050 123 4567" with UAE picked becomes "+971501234567". A number already
// typed with + or 00 is kept as typed, so nobody ends up with two codes.
export function fullPhone(iso: string, typed: string): string {
  const raw = typed.replace(/[\s\-().]/g, "");
  if (!raw) return "";
  if (/^(\+|00)/.test(raw)) return raw;
  const dial = DIALS.find((d) => d.iso === iso);
  if (!dial) return raw;
  return "+" + dial.code + raw.replace(/^0+/, "");
}

// The flag is built from the two-letter country code (regional indicator letters).
export function flag(iso: string): string {
  if (!/^[A-Z]{2}$/.test(iso)) return "\u{1F310}";
  return String.fromCodePoint(...[...iso].map((c) => 0x1f1e6 + c.charCodeAt(0) - 65));
}
