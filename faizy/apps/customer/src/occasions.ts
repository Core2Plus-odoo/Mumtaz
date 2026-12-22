// Special occasions: a birthday, an anniversary, the day a loved one passed
// away. The family saves them once; each phone then reminds its own owner.
// Pure logic only, so it can be tested without a phone.
import type { IconName } from "./icons";

export type OccasionKind = "birthday" | "anniversary" | "remembrance" | "other";
export const OCCASION_KINDS: OccasionKind[] = ["birthday", "anniversary", "remembrance", "other"];

export type Occasion = {
  id: number; kind: OccasionKind; name: string;
  /** The date as saved. Only its day and month matter. */
  date: string; next_date: string | null; days_away: number;
  family_member_id: number | null; family_member: string | null; can_remove: boolean;
  /** The service Faizy can arrange for it (a gift, a grave visit), when one is on. */
  arrange?: { id: number; name: string } | null;
};

export const occasionIcon = (kind: OccasionKind): IconName =>
  kind === "birthday" ? "gift-outline" : kind === "anniversary" ? "heart-outline" :
  kind === "remembrance" ? "flower-outline" : "calendar-outline";

/** Days in a month (1-12), counting 29 for February so a leap-day birthday can be saved. */
export function daysIn(month: number): number {
  return month === 2 ? 29 : [4, 6, 9, 11].includes(month) ? 30 : 31;
}

/** The date sent to the server for a day and month, or null when there is no such day.
 *  The year is a leap year on purpose: only the day and month are used. */
export function occasionDate(day: number, month: number): string | null {
  if (!Number.isInteger(day) || !Number.isInteger(month)) return null;
  if (month < 1 || month > 12 || day < 1 || day > daysIn(month)) return null;
  return `2000-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}

/** Day and month (1-12) of a saved date. */
export function dayMonth(iso: string): { day: number; month: number } | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  if (!m) return null;
  const day = Number(m[3]), month = Number(m[2]);
  return occasionDate(day, month) ? { day, month } : null;
}

/** Soonest first; the server already counts the days. */
export function sortOccasions(list: Occasion[]): Occasion[] {
  return [...list].sort((a, b) => a.days_away - b.days_away || a.id - b.id);
}

/** The next occasion, when it is close enough to mention on the home screen. */
export function soonest(list: Occasion[], withinDays = 7): Occasion | null {
  const next = sortOccasions(list)[0];
  return next && next.days_away <= withinDays ? next : null;
}

/** How many days before the day itself the first reminder comes. */
export const LEAD_DAYS = 3;
/** Reminders arrive at ten in the morning, by the phone's own clock. */
export const REMIND_HOUR = 10;

export type Reminder = {
  key: string; occasionId: number; lead: number;
  /** Day of the month and month (1-12) the reminder fires on, every year. */
  day: number; month: number;
};

/** The two yearly reminders for each occasion: a few days before, and on the day.
 *  A 29 February occasion is reminded on 28 February, which exists every year. */
export function reminderPlan(list: Occasion[]): Reminder[] {
  const plan: Reminder[] = [];
  for (const occasion of list) {
    const when = dayMonth(occasion.date);
    if (!when) continue;
    const day = when.month === 2 && when.day === 29 ? 28 : when.day;
    // A year without a leap day, so "three days before 1 March" is 26 February.
    const on = new Date(Date.UTC(2001, when.month - 1, day));
    for (const lead of [LEAD_DAYS, 0]) {
      const at = new Date(on.getTime() - lead * 86_400_000);
      plan.push({
        key: `occasion-${occasion.id}-${lead}`, occasionId: occasion.id, lead,
        day: at.getUTCDate(), month: at.getUTCMonth() + 1,
      });
    }
  }
  return plan;
}

export type OccasionWords = {
  occToday: string; occTomorrow: string; occInDays: string; months: string;
  occ_birthday: string; occ_anniversary: string; occ_remembrance: string; occ_other: string;
  occTapGift: string; occFor: string;
};

/** "12 Jun" in the customer's language. */
export function dayLabel(t: OccasionWords, iso: string): string {
  const when = dayMonth(iso);
  return when ? `${when.day} ${t.months.split(",")[when.month - 1]}` : "";
}

/** "Today", "Tomorrow" or "In 5 days". */
export function whenLabel(t: OccasionWords, days: number): string {
  return days <= 0 ? t.occToday : days === 1 ? t.occTomorrow : t.occInDays.replace("{n}", String(days));
}

/** What the phone shows: when, who and what. A happy occasion adds one line
 *  that Faizy can arrange a gift; a day of remembrance stays quiet. */
export function reminderText(t: OccasionWords, occasion: Occasion, lead: number): { title: string; body: string } {
  const what = `${t[("occ_" + occasion.kind) as keyof OccasionWords]} · ${dayLabel(t, occasion.date)}`;
  const offer = occasion.kind !== "remembrance" && occasion.arrange;
  return { title: `${whenLabel(t, lead)}: ${occasion.name}`, body: offer ? `${what}. ${t.occTapGift}` : what };
}

/** The note a request starts with when it is made from an occasion. */
export function arrangeNote(t: OccasionWords, occasion: Occasion): string {
  return `${t.occFor} ${occasion.name} · ${t[("occ_" + occasion.kind) as keyof OccasionWords]} · ${dayLabel(t, occasion.date)}`;
}
