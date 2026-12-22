// What a customer can add to a request: photos, one voice note, one file.
// Pure logic, so it can be tested without a phone. The server enforces the
// same limits (ATTACH_KINDS in faizy_website/controllers/api.py).
export type AttachKind = "photo" | "voice" | "file";

/** Something chosen on the phone, waiting to be sent with the request. */
export type Pending = { key: string; kind: AttachKind; uri: string; name: string; mime: string; seconds?: number };

/** Something already saved on a request. */
export type Saved = { id: number; kind: AttachKind; name: string; size: number; url: string };

export const ATTACH_LIMITS: Record<AttachKind, number> = { photo: 5, voice: 1, file: 1 };
/** A voice note stops by itself after this long. */
export const VOICE_MAX_SECONDS = 120;

export function countOf(list: { kind: AttachKind }[], kind: AttachKind): number {
  return list.filter((item) => item.kind === kind).length;
}

/** How many more of this kind fit. */
export function roomFor(list: { kind: AttachKind }[], kind: AttachKind): number {
  return Math.max(0, ATTACH_LIMITS[kind] - countOf(list, kind));
}

/** Add what was picked, never going over the limit for its kind. */
export function addPending(list: Pending[], picked: Pending[]): Pending[] {
  const next = [...list];
  for (const item of picked) if (roomFor(next, item.kind) > 0) next.push(item);
  return next;
}

/** "0:18" for a voice note. */
export function clock(seconds: number): string {
  const whole = Math.max(0, Math.round(seconds));
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
}

let serial = 0;
export const pendingKey = () => `a${Date.now().toString(36)}${(serial++).toString(36)}`;
