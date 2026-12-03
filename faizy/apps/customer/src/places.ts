// The "Karachi Favourites" directory: pure filtering, kept apart from the UI
// so it can be tested in node.
export type Place = {
  id: number; name: string; area: string | null; city: string; speciality: string | null;
  occasions: string[]; latitude?: number | null; longitude?: number | null;
  opening_hours?: string | null; image_url?: string | null;
};
export type PlaceService = { id: number; name: string; description: string | null };
export type PlaceGroup = { service: PlaceService; places: Place[] };
export type Occasion = { code: string; name: string; icon: string | null };
export type Places = { groups: PlaceGroup[]; occasions: Occasion[]; cities?: string[]; cities_soon?: string[] };
export type PlaceFilter = { q: string; occasion: string | null; service: number | null };

export const noFilter: PlaceFilter = { q: "", occasion: null, service: null };

/** Groups left after the search box and the chips; empty groups drop out. */
export function filterPlaces(groups: PlaceGroup[], filter: PlaceFilter): PlaceGroup[] {
  const words = filter.q.trim().toLowerCase().split(/\s+/).filter(Boolean);
  return groups
    .filter((group) => filter.service === null || group.service.id === filter.service)
    .map((group) => ({
      service: group.service,
      places: group.places.filter((place) => {
        if (filter.occasion && !place.occasions.includes(filter.occasion)) return false;
        const text = [place.name, place.area, place.speciality, group.service.name].join(" ").toLowerCase();
        return words.every((word) => text.includes(word));
      }),
    }))
    .filter((group) => group.places.length > 0);
}

export const countPlaces = (groups: PlaceGroup[]) => groups.reduce((n, group) => n + group.places.length, 0);

/** A Google Maps search for the place: live hours, photos and directions, no API key. */
export function placeMapsLink(place: Place): string {
  if (typeof place.latitude === "number" && typeof place.longitude === "number") {
    return `https://www.google.com/maps/search/?api=1&query=${place.latitude},${place.longitude}`;
  }
  const words = [place.name, /any .* branch/i.test(place.area ?? "") ? null : place.area, place.city].filter(Boolean).join(" ");
  return "https://www.google.com/maps/search/?api=1&query=" + encodeURIComponent(words);
}

const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export type DayChoice = { iso: string; label: string };
/** The next `count` days after `from`, for the "When" chips. Starts tomorrow:
 *  the customer may be a day behind Karachi, and today is "as soon as possible". */
export function nextDays(from: Date, count: number): DayChoice[] {
  const out: DayChoice[] = [];
  for (let i = 1; i <= count; i += 1) {
    const d = new Date(from.getFullYear(), from.getMonth(), from.getDate() + i);
    const pad = (n: number) => String(n).padStart(2, "0");
    out.push({
      iso: `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`,
      label: `${DAYS[d.getDay()]} ${d.getDate()} ${MONTHS[d.getMonth()]}`,
    });
  }
  return out;
}

export type Hit =
  | { kind: "service"; service: PlaceService; category: string }
  | { kind: "place"; place: Place; service: PlaceService };
type SearchCategory = { name: string; services: PlaceService[] };

/** One box for everything: services and shops that match every word typed.
 *  `label` gives a name in the customer's language so Urdu words match too. */
export function smartSearch(
  q: string, categories: SearchCategory[], groups: PlaceGroup[], label: (name: string) => string = (n) => n, limit = 6,
): Hit[] {
  const words = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return [];
  const has = (text: string) => words.every((word) => text.toLowerCase().includes(word));
  const hits: Hit[] = [];
  for (const category of categories) {
    for (const service of category.services) {
      if (has([service.name, label(service.name), service.description, category.name, label(category.name)].join(" "))) {
        hits.push({ kind: "service", service, category: category.name });
      }
    }
  }
  for (const group of groups) {
    for (const place of group.places) {
      if (has([place.name, place.area, place.speciality].join(" "))) hits.push({ kind: "place", place, service: group.service });
    }
  }
  // Names that start with what was typed come first.
  const first = words[0];
  const rank = (hit: Hit) => ((hit.kind === "service" ? hit.service.name : hit.place.name).toLowerCase().startsWith(first) ? 0 : 1);
  return hits.sort((a, b) => rank(a) - rank(b)).slice(0, limit);
}
