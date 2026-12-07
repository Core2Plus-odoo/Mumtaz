// Reminders for special occasions, set on the phone itself. No server and no
// push service is involved: the phone holds two yearly reminders per occasion
// (a few days before, and on the day) and shows them even with no internet.
// They are refreshed every time the app loads the family's occasions.
import AsyncStorage from "@react-native-async-storage/async-storage";
import * as Notifications from "expo-notifications";
import { AndroidImportance } from "expo-notifications";
import { Platform } from "react-native";

import { Occasion, OccasionWords, REMIND_HOUR, reminderPlan, reminderText } from "./occasions";

const KEY = "faizy_occasion_reminders";
const CHANNEL = "occasions";

export const remindersAvailable = true;

// A reminder that arrives while the app is open is still shown.
Notifications.setNotificationHandler({
  handleNotification: async () => ({
    shouldShowBanner: true, shouldShowList: true, shouldPlaySound: false, shouldSetBadge: false,
  }),
});

async function allowed(): Promise<boolean> {
  try { return (await Notifications.getPermissionsAsync()).granted; } catch { return false; }
}

/** On when the customer switched it on and the phone still allows notifications. */
export async function remindersEnabled(): Promise<boolean> {
  try { return (await AsyncStorage.getItem(KEY)) === "1" && (await allowed()); } catch { return false; }
}

/** Switch reminders on or off. Switching on asks the phone for permission;
 *  the answer returned is whether they are really on. */
export async function setRemindersEnabled(on: boolean): Promise<boolean> {
  try {
    if (!on) {
      await AsyncStorage.removeItem(KEY);
      await clearReminders();
      return false;
    }
    const granted = (await allowed()) || (await Notifications.requestPermissionsAsync()).granted;
    if (granted) await AsyncStorage.setItem(KEY, "1"); else await AsyncStorage.removeItem(KEY);
    return granted;
  } catch { return false; }
}

export async function clearReminders(): Promise<void> {
  try { await Notifications.cancelAllScheduledNotificationsAsync(); } catch { /* best effort */ }
}

/** Replace what the phone holds with the family's current occasions.
 *  Returns how many reminders are now set. */
export async function syncReminders(list: Occasion[], t: OccasionWords): Promise<number> {
  if (!(await remindersEnabled())) return 0;
  try {
    if (Platform.OS === "android") {
      await Notifications.setNotificationChannelAsync(CHANNEL, {
        name: "Special occasions", importance: AndroidImportance.DEFAULT,
      });
    }
    await Notifications.cancelAllScheduledNotificationsAsync();
    const byId = new Map(list.map((o) => [o.id, o]));
    let set = 0;
    for (const item of reminderPlan(list)) {
      const occasion = byId.get(item.occasionId);
      if (!occasion) continue;
      await Notifications.scheduleNotificationAsync({
        identifier: item.key,
        content: { ...reminderText(t, occasion, item.lead), data: { occasionId: occasion.id } },
        trigger: {
          type: Notifications.SchedulableTriggerInputTypes.YEARLY, channelId: CHANNEL,
          // The phone counts months from 0.
          month: item.month - 1, day: item.day, hour: REMIND_HOUR, minute: 0,
        },
      });
      set += 1;
    }
    return set;
  } catch { return 0; }
}

/** Run `open` when the customer taps a reminder, including the tap that
 *  started the app. Returns how to stop listening. */
export function onReminderTap(open: () => void): () => void {
  const mine = (response: Notifications.NotificationResponse | null) =>
    Boolean(response?.notification.request.identifier.startsWith("occasion-"));
  try {
    const first = Notifications.getLastNotificationResponse();
    if (mine(first)) { Notifications.clearLastNotificationResponse(); open(); }
  } catch { /* nothing waiting */ }
  const watch = Notifications.addNotificationResponseReceivedListener((response) => { if (mine(response)) open(); });
  return () => watch.remove();
}
