// The "Karachi Favourites" directory: pure filtering, kept apart from the UI
// so it can be tested in node.
export type Place = {
  id: number; name: string; area: string | null; city: string; speciality: string | null;
  occasions: string[]; latitude?: number | null; longitude?: number | null;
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
