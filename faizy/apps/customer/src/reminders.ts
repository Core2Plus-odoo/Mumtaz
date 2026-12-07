// Reminders for special occasions are set on the phone itself. On the web
// there is nothing to set, so every call is a quiet no-op.
import type { Occasion, OccasionWords } from "./occasions";

export const remindersAvailable = false;
export async function remindersEnabled(): Promise<boolean> { return false; }
export async function setRemindersEnabled(_on: boolean): Promise<boolean> { return false; }
export async function syncReminders(_list: Occasion[], _t: OccasionWords): Promise<number> { return 0; }
export async function clearReminders(): Promise<void> { /* nothing to clear */ }
export function onReminderTap(_open: () => void): () => void { return () => {}; }
