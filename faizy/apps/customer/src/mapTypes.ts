import type { LatLng } from "./geo";

export type MapPickerProps = {
  pin: LatLng | null;
  city: string;
  onChange: (pin: LatLng) => void;
  /** Bumped by the parent to move the pin to `pin` (e.g. after "use my location"). */
  moveKey: number;
};
