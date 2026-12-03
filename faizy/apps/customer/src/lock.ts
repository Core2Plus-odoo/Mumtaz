// App lock: the phone's own fingerprint, face or screen-lock PIN guards Faizy.
// Nothing secret is stored by the app; only whether the lock is switched on.
import AsyncStorage from "@react-native-async-storage/async-storage";
import * as LocalAuthentication from "expo-local-authentication";

const KEY = "faizy_app_lock";
/** How long the app may sit in the background before it locks again. */
export const RELOCK_AFTER_MS = 60_000;

export async function lockEnabled(): Promise<boolean> {
  try { return (await AsyncStorage.getItem(KEY)) === "1"; } catch { return false; }
}

export async function setLockEnabled(on: boolean): Promise<void> {
  try { if (on) await AsyncStorage.setItem(KEY, "1"); else await AsyncStorage.removeItem(KEY); } catch { /* best effort */ }
}

/** True when the phone has a fingerprint, a face or a screen-lock PIN set up. */
export async function phoneCanLock(): Promise<boolean> {
  try {
    const level = await LocalAuthentication.getEnrolledLevelAsync();
    return level !== LocalAuthentication.SecurityLevel.NONE;
  } catch { return false; }
}

/** Ask the phone to check it is the owner. The phone's PIN is the fallback. */
export async function askPhone(promptMessage: string, cancelLabel: string): Promise<boolean> {
  try {
    const result = await LocalAuthentication.authenticateAsync({ promptMessage, cancelLabel, disableDeviceFallback: false });
    return result.success;
  } catch { return false; }
}
