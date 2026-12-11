// Scheduled delivery: anything a rider goes out for is booked for a day and a
// window, from the next day, so one route can be planned. The server owns the
// rules and sends them with the request options; this only shapes them for the
// screen. Pure, so it can be tested without a phone.

export type DeliveryWindow = { id: string; label: string; from_hour: number; to_hour: number };
export type DeliveryRules = {
  timezone: string; cutoff_hour: number; earliest_date: string; latest_date: string;
  windows: DeliveryWindow[]; urgent_charge: number | null;
};
export type DeliveryDay = { iso: string; label: string };

const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const ISO = /^(\d{4})-(\d{2})-(\d{2})$/;

const pad = (n: number) => String(n).padStart(2, "0");

/** "Sat 13 Dec" for a YYYY-MM-DD day, or the text unchanged when it is not one. */
export function dayLabelFor(iso: string): string {
  const m = ISO.exec(iso);
  if (!m) return iso;
  const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  return `${DAYS[d.getDay()]} ${d.getDate()} ${MONTHS[d.getMonth()]}`;
}

/** The days a delivery can be booked for: from the server's earliest day, never past its latest. */
export function deliveryDays(rules: DeliveryRules, count: number): DeliveryDay[] {
  const m = ISO.exec(rules.earliest_date);
  if (!m) return [];
  const out: DeliveryDay[] = [];
  for (let i = 0; i < count; i += 1) {
    const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]) + i);
    const iso = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
    if (ISO.test(rules.latest_date) && iso > rules.latest_date) break;
    out.push({ iso, label: dayLabelFor(iso) });
  }
  return out;
}

/** 18 -> "6pm", 10 -> "10am", 12 -> "12pm", 0 -> "12am". */
export function hourLabel(hour: number): string {
  const h = ((Math.round(hour) % 24) + 24) % 24;
  return `${h % 12 === 0 ? 12 : h % 12}${h < 12 ? "am" : "pm"}`;
}

export type SlotChoice = { date: string | null; window: string | null; urgent: boolean };

/** True when a delivery has either a bookable day and window, or an urgent request. */
export function slotReady(rules: DeliveryRules, choice: SlotChoice): boolean {
  if (choice.urgent) return true;
  if (!choice.date || !choice.window) return false;
  if (choice.date < rules.earliest_date || (ISO.test(rules.latest_date) && choice.date > rules.latest_date)) return false;
  return rules.windows.some((w) => w.id === choice.window);
}

/** What goes to the server for the timing of a delivery. */
export function slotBody(choice: SlotChoice): { urgent_delivery: true } | { scheduled_date: string; delivery_window: string } | Record<string, never> {
  if (choice.urgent) return { urgent_delivery: true };
  if (choice.date && choice.window) return { scheduled_date: choice.date, delivery_window: choice.window };
  return {};
}
