// Icons and tints for the ERP's services, categories and request states.
// Anything not listed gets a neutral icon, so a service added later in the
// ERP still shows. Type-only import: this file also loads in node tests.
import type Ionicons from "@expo/vector-icons/Ionicons";

export type IconName = keyof typeof Ionicons.glyphMap;

const byName: Record<string, IconName> = {
  "Daily Life": "sunny-outline",
  "Medicines & Pharmacy": "medkit-outline",
  "Bills & Utilities": "flash-outline",
  "Grocery & Daily": "cart-outline",
  "Maid & Cleaning": "sparkles-outline",
  "Family Care": "heart-outline",
  "Eldercare Visits": "heart-circle-outline",
  "Hospital Escort": "medical-outline",
  "School Matters": "school-outline",
  "Companionship": "people-outline",
  "Documents": "folder-open-outline",
  "NADRA Renewal": "id-card-outline",
  "Passport Services": "airplane-outline",
  "Attestation": "ribbon-outline",
  "FBR & Tax Filing": "document-text-outline",
  "Occasions": "gift-outline",
  "Eid Groceries & Hampers": "basket-outline",
  "Qurbani Arrangements": "moon-outline",
  "Wedding Support": "rose-outline",
  "Gifts to Relatives": "gift-outline",
  "Flowers & Bouquets": "flower-outline",
  "Karachi Favourites": "fast-food-outline",
  "Famous Karachi Food": "restaurant-outline",
  "Mithai & Sweets": "ice-cream-outline",
  "Bakery & Cakes": "cafe-outline",
  "Nimco & Dry Fruits": "nutrition-outline",
  "Brands & Shopping": "bag-handle-outline",
  "Property & Errands": "business-outline",
  "Property Visits": "home-outline",
  "Court & Legal Visits": "briefcase-outline",
  "Repairs & Vendors": "construct-outline",
  "Pickup & Drop": "car-outline",
  "Business & Money": "briefcase-outline",
  "Company Registration": "business-outline",
  "NTN & Business Tax Registration": "receipt-outline",
  "Bank & Account Errands": "card-outline",
  "Power of Attorney": "document-lock-outline",
  "Succession & Inheritance Papers": "people-circle-outline",
  "Property Purchase & Sale Papers": "key-outline",
  "Investment Paperwork": "trending-up-outline",
  "Other": "apps-outline",
  "Emergency Response": "alert-circle-outline",
  "Product Finder": "search-outline",
};

// One soft tint per category; services take their category's tint.
const tints = ["#ffe9c7", "#dfe8ff", "#d8f5e3", "#ffdfe9", "#d9f1fb", "#eae2ff"];
// The icon colour that goes with each tint; anything else keeps brand navy.
const inks: Record<string, string> = {
  "#ffe9c7": "#b25e00", "#dfe8ff": "#2450c4", "#d8f5e3": "#11794a", "#ffdfe9": "#b81f58",
  "#d9f1fb": "#0a6c80", "#eae2ff": "#5b37cf", "#fde8d7": "#b25e00", "#e3e8f4": "#2450c4",
};
export function inkFor(tint: string): string {
  return inks[tint] ?? "#1e2842";
}

export function iconFor(name: string | null | undefined): IconName {
  return (name && byName[name]) || "clipboard-outline";
}

export function tintFor(index: number): string {
  return tints[((index % tints.length) + tints.length) % tints.length];
}

export type Tone = { bg: string; fg: string };

/** Status pill colours. Text stays dark enough to read on every tint. */
export function toneFor(state: string): Tone {
  if (state === "completed") return { bg: "#dff3e6", fg: "#1b5e37" };
  if (state === "cancelled") return { bg: "#ececec", fg: "#4a4f5c" };
  if (state === "in_progress") return { bg: "#e0eefa", fg: "#1b4a7a" };
  return { bg: "#fdecd0", fg: "#7a4a06" };
}

/** The steps a request moves through, in order. */
export const STEPS = ["pending", "assigned", "scheduled", "in_progress", "completed"] as const;
