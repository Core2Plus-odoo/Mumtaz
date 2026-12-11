// What the app does with the assistant's fill_request call. Pure, so it can
// be tested without a phone. It never sends anything.
import type { FamilyMember, Service } from "./api";
import type { FillRequest } from "./assistantTypes";

export type FillResult =
  | { ok: true; service: Service; member: FamilyMember | null; city: string; details: string; urgent: boolean; reply: string }
  | { ok: false; reply: string };

export const FILLED_REPLY =
  "The request is on the screen for review. It is not sent. Ask the customer to check it and tap Send request.";

/** A delivery is never sent from the review screen without a day and a time. */
export const DELIVERY_REPLY =
  "The request is filled in but not sent. It is a delivery, and deliveries are scheduled from the next day, not instant. "
  + "Ask the customer to choose a delivery day and time on the screen, or Urgent delivery if it cannot wait (the team confirms, and a delivery charge applies). Then they check it and tap Send request.";

const norm = (text: string | undefined | null) => (text ?? "").trim().toLowerCase();

export function resolveFill(values: FillRequest, services: Service[], family: FamilyMember[]): FillResult {
  const wanted = norm(values.service_name);
  const exact = services.filter((s) => norm(s.name) === wanted);
  const partial = wanted ? services.filter((s) => norm(s.name).includes(wanted)) : [];
  // A partial name that fits two services is a guess; make the assistant ask.
  const service = exact[0] ?? (partial.length === 1 ? partial[0] : undefined);
  if (!service) {
    return { ok: false, reply: "No single service with that name. Use exactly one of: " + services.map((s) => s.name).join("; ") };
  }
  const city = (values.city ?? "").trim();
  const details = (values.details ?? "").trim();
  if (!city || !details) return { ok: false, reply: "City and details are both needed." };

  const who = norm(values.for_whom);
  let member: FamilyMember | null = null;
  if (who) {
    member = family.find((m) => norm(m.name) === who) ?? null;
    if (!member) {
      const list = family.map((m) => m.name).join("; ") || "none";
      return { ok: false, reply: "No family member with that name. The family list is: " + list + ". Leave for_whom empty if it is for the customer." };
    }
  }
  return {
    ok: true, service, member, city, details, urgent: values.urgent === true,
    reply: service.needs_delivery ? DELIVERY_REPLY : FILLED_REPLY,
  };
}

export function assistantContext(firstName: string, services: Service[], family: FamilyMember[], needsPlan: boolean): string {
  return [
    "Customer first name: " + firstName,
    "Faizy services: " + services.map((s) => s.name).join("; "),
    // The relation is sent with each name: with names alone the assistant
    // once took the customer's wife for his mother.
    "Family members (name, relation to the customer): " + (family.map((m) =>
      m.name + ", " + (m.relationship_label || m.relationship || "relation not given")).join("; ") || "none yet"),
    "Anyone not in that list is not saved yet: fill the request with for_whom empty and name them in the details.",
    "The customer needs a plan before sending requests: " + (needsPlan ? "yes" : "no"),
    // Never promise instant delivery: the route for a day is planned the evening before.
    "Delivery services (booked for a day and a time from the next day, never instant; urgent delivery only if the team confirms, at a delivery charge): "
      + (services.filter((x) => x.needs_delivery).map((x) => x.name).join("; ") || "none"),
  ].join("\n");
}

/** Speech recognition sometimes writes Urdu speech in Hindi (Devanagari) letters.
 * The customer does not read that script, so such a line is not shown. */
export function showableLine(text: string): boolean {
  return !/[\u0900-\u097F]/.test(text);
}
