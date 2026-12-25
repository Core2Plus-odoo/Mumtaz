import { Poppins_400Regular, Poppins_500Medium, Poppins_600SemiBold, Poppins_700Bold, useFonts } from "@expo-google-fonts/poppins";
import Ionicons from "@expo/vector-icons/Ionicons";
import AsyncStorage from "@react-native-async-storage/async-storage";
import * as Location from "expo-location";
import { StatusBar } from "expo-status-bar";
import { ComponentRef, ReactNode, useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AccessibilityInfo, ActivityIndicator, Animated, AppState, Easing, Image, Linking, Pressable, RefreshControl, ScrollView, StyleSheet, Switch, Text, TextInput, View,
} from "react-native";
import { SafeAreaProvider, useSafeAreaInsets } from "react-native-safe-area-context";

import {
  ApiError, CARE_NEEDS, CareNeed, createApi, Category, FamilyMember, Home, OrderDetail, OrderSummary, Profile,
  RELATIONSHIPS, Service,
  Schedule, About, SavedPlace,
} from "./src/api";
import Assistant from "./src/Assistant";
import Attach from "./src/Attach";
import { Pending } from "./src/attach";
import { assistantContext, resolveFill } from "./src/assistantLogic";
import type { AssistantScreen, FillRequest } from "./src/assistantTypes";
import Tour, { TourScreen } from "./src/Tour";
import { tourRef } from "./src/tourTargets";
import { nameLabel, stateLabel } from "./src/catalog";
import { API_BASE, ODOO_DB } from "./src/config";
import { LatLng, mapsLink, validPin } from "./src/geo";
import PinPicker from "./src/PinPicker";
import { errorText, fieldErrors, isRtl, Lang, strings } from "./src/i18n";
import { IconName, iconFor, inkFor, STEPS, tintFor, toneFor } from "./src/icons";
import { dayLabelFor, deliveryDays, DeliveryRules, hourLabel, slotBody, slotReady } from "./src/delivery";
import { countPlaces, filterPlaces, nextDays, noFilter, Place, placeMapsLink, smartSearch, PlaceFilter, Places, PlaceService } from "./src/places";
import { DEFAULT_DIAL, DIALS, flag, fullPhone, OTHER } from "./src/phone";
import { askPhone, lockEnabled, phoneCanLock, RELOCK_AFTER_MS, setLockEnabled } from "./src/lock";
import {
  arrangeNote, dayLabel, daysIn, Occasion, OCCASION_KINDS, occasionDate, occasionIcon, OccasionKind, soonest, sortOccasions, whenLabel,
} from "./src/occasions";
import { clearReminders, onReminderTap, remindersAvailable, remindersEnabled, setRemindersEnabled, syncReminders } from "./src/reminders";
import { color, motion, radius, space, touch, type } from "./src/theme";

type Screen =
  | "signin" | "signup" | "home" | "talk" | "new" | "review" | "sent" | "plan"
  | "requests" | "detail" | "family" | "addFamily" | "profile" | "deleteAccount" | "places" | "schedules" | "forgot" | "about" | "occasions" | "myPlaces";

const TOUR_KEY = "faizy_tour_seen";

// Where most Faizy customers live. Shown as chips; the server knows every country.
const LIVE_COUNTRIES: [string, string][] = [
  ["AE", "UAE"], ["SA", "Saudi Arabia"], ["QA", "Qatar"], ["KW", "Kuwait"], ["OM", "Oman"], ["BH", "Bahrain"],
  ["GB", "UK"], ["US", "USA"], ["CA", "Canada"], ["AU", "Australia"], ["DE", "Germany"], ["PK", "Pakistan"],
];

type MemberForm = {
  name: string; relationship: string; city: string; phone: string; email: string; pin: LatLng | null;
  care: CareNeed[]; notes: string; consent: boolean;
};
const emptyMember = (city: string): MemberForm => ({
  name: "", relationship: "", city, phone: "", email: "", pin: null, care: [], notes: "", consent: false,
});

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/** "29 Nov 2026" from an ISO date or datetime; the server sends UTC. */
function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(/T|\s/.test(iso) && !/Z|[+-]\d\d:?\d\d$/.test(iso) ? iso.replace(" ", "T") + "Z" : iso);
  if (isNaN(d.getTime())) return "";
  return `${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()}`;
}

type Draft = {
  service: Service | null; member: FamilyMember | null; city: string; description: string;
  urgent: boolean; requestId: string; pin: LatLng | null; savePin: boolean;
  place: Place | null; videoCall: boolean; date: string | null; repeat: "weekly" | "monthly" | null;
  /** For a delivery: the chosen window, or a request for urgent delivery instead of a slot. */
  window: string | null; urgentDelivery: boolean;
  /** Photos, a voice note and a file chosen on the phone, sent after the request itself. */
  attachments: Pending[];
};

const emptyDraft = (): Draft => ({
  service: null, member: null, city: "", description: "", urgent: false, pin: null, savePin: true, place: null, videoCall: false, date: null, repeat: null, window: null, urgentDelivery: false, attachments: [],
  requestId: Date.now().toString(36) + Math.random().toString(36).slice(2, 10),
});

const logo = require("./assets/faizy-logo.png");
const agentPhoto = require("./assets/faizy-agent.jpg");
const LANG_KEY = "faizy_lang";

export default function App() {
  return (
    <SafeAreaProvider>
      <Main />
    </SafeAreaProvider>
  );
}

function Main() {
  const api = useMemo(() => createApi({ baseUrl: API_BASE, db: ODOO_DB }), []);
  const insets = useSafeAreaInsets();
  useFonts({ Poppins_400Regular, Poppins_500Medium, Poppins_600SemiBold, Poppins_700Bold, ...Ionicons.font });
  const [lang, setLangState] = useState<Lang>("en");
  const setLang = useCallback((next: Lang) => {
    setLangState(next);
    AsyncStorage.setItem(LANG_KEY, next).catch(() => {});
  }, []);
  useEffect(() => {
    AsyncStorage.getItem(LANG_KEY)
      .then((saved) => { if (saved === "en" || saved === "ur" || saved === "ro") setLangState(saved); })
      .catch(() => {});
  }, []);
  const t = strings[lang];
  const rtl = isRtl(lang);
  const [screen, setScreen] = useState<Screen>("signin");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [home, setHome] = useState<Home | null>(null);
  const [orders, setOrders] = useState<OrderSummary[]>([]);
  const [detail, setDetail] = useState<OrderDetail | null>(null);
  const [categories, setCategories] = useState<Category[]>([]);
  const [delivery, setDelivery] = useState<DeliveryRules | null>(null);
  const [draft, setDraft] = useState<Draft>(emptyDraft);
  const emptyForm = { name: "", phone: "", email: "", password: "", code: "", wa_code: "" };
  const [form, setForm] = useState(emptyForm);
  const [dial, setDial] = useState(DEFAULT_DIAL);
  const [extra, setExtra] = useState({ dial: DEFAULT_DIAL, phone: "" });
  const [codeSent, setCodeSent] = useState(false);
  // True when the server also wants a code sent to the WhatsApp number.
  const [waCode, setWaCode] = useState(false);
  const [lockOn, setLockOn] = useState(false);
  const [locked, setLocked] = useState(false);
  const leftAt = useRef(0);
  const unlock = useCallback(async () => {
    if (await askPhone(strings[lang].unlock, strings[lang].cancel)) setLocked(false);
  }, [lang]);
  // Locked from the first frame when the lock is on, and again after a minute away.
  useEffect(() => {
    lockEnabled().then((on) => { setLockOn(on); if (on) setLocked(true); });
    const watch = AppState.addEventListener("change", (state) => {
      if (state !== "active") { leftAt.current = Date.now(); return; }
      lockEnabled().then((on) => { if (on && leftAt.current && Date.now() - leftAt.current > RELOCK_AFTER_MS) setLocked(true); });
    });
    return () => watch.remove();
  }, []);
  useEffect(() => { if (locked) unlock(); }, [locked, unlock]);
  const [cities, setCities] = useState<string[]>(["Karachi"]);
  const [member, setMember] = useState<MemberForm>(emptyMember("Karachi"));
  const [profile, setProfile] = useState<Profile | null>(null);
  const [profileForm, setProfileForm] = useState({ name: "", phone: "" });
  const [info, setInfo] = useState("");
  const [invite, setInvite] = useState<{ id: number; email: string } | null>(null);
  // The assistant listens and speaks in Urdu unless the customer asks for
  // English, whatever language the app's screens are in: most customers read
  // English and speak Urdu.
  const [talkEnglish, setTalkEnglish] = useState(false);
  // The spoken tour plays once, the first time this phone reaches Home.
  const [tour, setTour] = useState(false);
  // The tour plays once per person, at their first sign-in: the server remembers
  // it, so a new phone or a reinstall does not play it again (decision §58). A
  // server that does not say (older version) falls back to this phone's memory.
  const tourSeen = home?.tour_seen;
  const tourReady = Boolean(home);
  useEffect(() => {
    if (!tourReady) return;
    if (tourSeen === false) setTour(true);
    else if (tourSeen === undefined) AsyncStorage.getItem(TOUR_KEY).then((seen) => { if (!seen) setTour(true); }).catch(() => {});
  }, [tourReady]); // eslint-disable-line react-hooks/exhaustive-deps
  // The tour opens the real screens as it goes (decision §56).
  const tourGo = (next: TourScreen) => {
    scroller.current?.scrollTo({ y: 0, animated: false });
    if (next === "home") { if (screen !== "home") go("home"); }
    else if (next === "places") openPlaces();
    else if (next === "schedules") openSchedules();
    else if (next === "requests") openRequests();
    else if (next === "family") openFamily();
    else openProfile();
  };
  const endTour = () => {
    setTour(false);
    AsyncStorage.setItem(TOUR_KEY, "1").catch(() => {});
    api.tourSeen().catch(() => {});
  };
  // The optional profile. `picks` is what the customer has tapped and not yet saved.
  const [about, setAbout] = useState<About | null>(null);
  const [picks, setPicks] = useState<{ country: string; city: string; work: string; property: "" | "yes" | "no"; cares: number[]; interests: number[] }>(
    { country: "", city: "", work: "", property: "", cares: [], interests: [] });
  const emptyPlace = { kind: "grave" as SavedPlace["kind"], name: "", locality: "", notes: "", pin: null as LatLng | null, open: false };
  const [place, setPlace] = useState(emptyPlace);
  const [deletePassword, setDeletePassword] = useState("");
  const [citiesSoon, setCitiesSoon] = useState<string[]>([]);
  const [places, setPlaces] = useState<Places | null>(null);
  const [placeFilter, setPlaceFilter] = useState<PlaceFilter>(noFilter);
  const [openGroups, setOpenGroups] = useState<number[]>([]);
  const [openCat, setOpenCat] = useState<number | null>(null);
  const [step, setStep] = useState(1);
  const [homeQ, setHomeQ] = useState("");
  const [schedules, setSchedules] = useState<Schedule[]>([]);
  // Account opens on a short list; plan, details and numbers each have their own page.
  const [acct, setAcct] = useState<"main" | "plan" | "details" | "numbers">("main");
  // Special occasions the family saved, and whether this phone reminds its owner.
  const emptyOccasion = { open: false, kind: "birthday" as OccasionKind, name: "", memberId: null as number | null, day: "", month: 0 };
  const [occasions, setOccasions] = useState<Occasion[]>([]);
  const [occasion, setOccasion] = useState(emptyOccasion);
  const [remindOn, setRemindOn] = useState(false);
  // Each screen and step eases in; skipped when the phone asks for less motion.
  const enter = useRef(new Animated.Value(1)).current;
  const scroller = useRef<ComponentRef<typeof ScrollView>>(null);
  const calm = useRef(false);
  useEffect(() => { AccessibilityInfo.isReduceMotionEnabled().then((on) => { calm.current = on; }).catch(() => {}); }, []);
  useEffect(() => {
    scroller.current?.scrollTo({ y: 0, animated: false });
    if (calm.current) { enter.setValue(1); return; }
    enter.setValue(0);
    Animated.timing(enter, { toValue: 1, duration: motion.enter, easing: Easing.out(Easing.cubic), useNativeDriver: true }).start();
  }, [screen, step, enter]);
  const days = useMemo(() => nextDays(new Date(), 14), []);

  const go = useCallback((next: Screen) => { setError(""); setInfo(""); setScreen(next); }, []);

  // One place turns a failed call into a message or a change of screen.
  const run = useCallback(async (work: () => Promise<void>) => {
    setBusy(true);
    setError("");
    setInfo("");
    try {
      await work();
    } catch (e) {
      const err = e instanceof ApiError ? e : new ApiError(0, "server");
      if (err.code === "signed_out") { setHome(null); setScreen("signin"); }
      else if (err.code === "needs_plan") { setScreen("plan"); return; }
      setError(Object.keys(err.fields).length ? fieldErrors(t, err.fields) : errorText(t, err.code));
    } finally {
      setBusy(false);
    }
  }, [t]);

  // Quietly fetched whenever Home shows, so it can search and suggest; Home
  // works without them.
  const signedIn = Boolean(home);
  useEffect(() => {
    if (screen !== "home" || !signedIn) return;
    api.requestOptions().then((o) => { setCategories(o.categories); setDelivery(o.delivery ?? null); }).catch(() => {});
    api.places().then(setPlaces).catch(() => {});
  }, [screen, signedIn, api]);

  const keepHome = useCallback((h: Home) => {
    setHome(h);
    if (h.cities && h.cities.length) setCities(h.cities);
    if (h.cities_soon) setCitiesSoon(h.cities_soon);
  }, []);

  const loadHome = useCallback(() => run(async () => {
    keepHome(await api.home());
    setHomeQ("");
    setScreen("home");
  }), [api, run]);

  const signIn = () => run(async () => {
    if (!form.email || !form.password) throw new ApiError(400, "required");
    await api.signIn(form.email, form.password);
    keepHome(await api.home());
    setForm(emptyForm);
    setCodeSent(false);
    setScreen("home");
  });

  // Step 1 of sign-up: prove the email. Step 2 needs the code that arrives.
  // Checked here first so the customer sees the exact problem before any code is sent.
  const localSignupErrors = (): Record<string, string> => {
    const fields: Record<string, string> = {};
    if (!form.name.trim()) fields.name = "required";
    const phone = fullPhone(dial, form.phone);
    if (!phone) fields.phone = "required";
    else if (!/^(\+|00)\d{8,15}$/.test(phone)) fields.phone = "needs_country_code";
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(form.email.trim())) fields.email = "invalid";
    if (form.password.length < 8) fields.password = "too_short";
    return fields;
  };

  const sendCode = () => run(async () => {
    const fields = localSignupErrors();
    if (Object.keys(fields).length) throw new ApiError(400, "fields", fields);
    await api.signUpCode(form.email);
    // A server that was installed before WhatsApp codes has no such route: carry on with email alone.
    let wanted = false;
    try {
      wanted = (await api.signUpWhatsappCode(fullPhone(dial, form.phone))).required;
    } catch (err) {
      if (!(err instanceof ApiError && err.status === 404)) throw err;
    }
    setWaCode(wanted);
    setCodeSent(true);
  });

  const signUp = () => run(async () => {
    const fields = localSignupErrors();
    if (!form.code.trim()) fields.code = "invalid";
    if (waCode && !form.wa_code.trim()) fields.wa_code = "invalid";
    if (Object.keys(fields).length) throw new ApiError(400, "fields", fields);
    const made = await api.signUp({ ...form, phone: fullPhone(dial, form.phone), ...(dial ? { country_code: dial } : {}) });
    await api.signIn(form.email, form.password);
    keepHome(await api.home());
    setForm(emptyForm);
    setCodeSent(false);
    setScreen("home");
    if (made.joined_family) setInfo(t.joinedFamily + " " + (made.family_of ?? ""));
  });

  const sendResetCode = () => run(async () => {
    if (!form.email.trim()) throw new ApiError(400, "fields", { email: "invalid" });
    await api.passwordCode(form.email.trim());
    setCodeSent(true);
  });

  const resetPassword = () => run(async () => {
    const fields: Record<string, string> = {};
    if (!form.code.trim()) fields.code = "invalid";
    if (form.password.length < 8) fields.password = "too_short";
    if (Object.keys(fields).length) throw new ApiError(400, "fields", fields);
    await api.passwordReset({ email: form.email.trim(), code: form.code.trim(), password: form.password });
    await api.signIn(form.email, form.password);
    keepHome(await api.home());
    setForm(emptyForm);
    setCodeSent(false);
    setScreen("home");
  });

  const toggleLock = (on: boolean) => run(async () => {
    if (!on) { await setLockEnabled(false); setLockOn(false); return; }
    if (!(await phoneCanLock())) { setInfo(t.lockNeedsSetup); return; }
    if (!(await askPhone(t.appLock, t.cancel))) return;
    await setLockEnabled(true);
    setLockOn(true);
  });

  const signOut = () => run(async () => {
    await api.signOut();
    // The next person to use this phone must not get this family's reminders.
    await clearReminders();
    setOccasions([]);
    setHome(null); setScreen("signin");
  });

  // The family's occasions are fetched quietly once signed in, so the home
  // screen can mention the next one and this phone's reminders stay current
  // (another family login may have added one). They are set again when the
  // language changes, so the reminder speaks the language the app is in.
  const signedInAs = home?.partner.id;
  useEffect(() => {
    if (!signedInAs) return;
    let stale = false;
    (async () => {
      try {
        api.requestOptions().then((options) => { if (!stale) { setCategories(options.categories); setDelivery(options.delivery ?? null); } }).catch(() => {});
        const loaded = (await api.dates()).dates;
        if (stale) return;
        setOccasions(loaded);
        setRemindOn(await remindersEnabled());
        await syncReminders(loaded, strings[lang]);
      } catch { /* an older server has no occasions yet; nothing to show */ }
    })();
    return () => { stale = true; };
  }, [api, signedInAs, lang]);

  const takeOccasions = async (loaded: Occasion[]) => {
    setOccasions(loaded);
    await syncReminders(loaded, strings[lang]);
  };
  const openOccasions = () => run(async () => {
    await takeOccasions((await api.dates()).dates);
    setRemindOn(await remindersEnabled());
    setOccasion(emptyOccasion);
    setScreen("occasions");
  });
  const saveOccasion = () => run(async () => {
    const date = occasionDate(Number(occasion.day), occasion.month);
    const name = occasion.name.trim();
    const errors: Record<string, string> = {};
    if (!name && !occasion.memberId) errors.name = "required";
    if (!date) errors.date = "invalid";
    if (!date || Object.keys(errors).length) throw new ApiError(400, "fields", errors);
    await api.addDate({
      kind: occasion.kind, name, date, ...(occasion.memberId ? { family_member_id: occasion.memberId } : {}),
    });
    await takeOccasions((await api.dates()).dates);
    setOccasion(emptyOccasion);
    setInfo(t.occSaved);
  });
  const removeOccasion = (id: number) => run(async () => {
    await api.deleteDate(id);
    await takeOccasions((await api.dates()).dates);
    setInfo(t.occRemoved);
  });
  // From an occasion straight to a request: the gift (or visit) service, the
  // family member and a note are filled in; the customer checks and sends it.
  const arrangeFor = (item: Occasion) => openNew({
    ...(item.arrange ? { service: { ...item.arrange, description: null } } : {}),
    member: home?.family.find((m) => m.id === item.family_member_id),
    description: arrangeNote(t, item),
  });
  // Tapping a reminder opens the occasions, once signed in and unlocked.
  const tapped = useRef(false);
  const [tapSeen, setTapSeen] = useState(0);
  useEffect(() => onReminderTap(() => { tapped.current = true; setTapSeen((n) => n + 1); }), []);
  useEffect(() => {
    if (!tapped.current || !signedInAs || locked) return;
    tapped.current = false;
    openOccasions();
  }, [tapSeen, signedInAs, locked]); // eslint-disable-line react-hooks/exhaustive-deps
  const toggleRemind = (on: boolean) => run(async () => {
    const now = await setRemindersEnabled(on);
    setRemindOn(now);
    if (now) await syncReminders(occasions, strings[lang]);
    else if (on) throw new ApiError(400, "remind_off");
  });

  const openRequests = () => run(async () => {
    setOrders((await api.orders()).orders);
    setScreen("requests");
  });

  const openDetail = (id: number) => run(async () => {
    setAdding([]);
    setCancelAsk(false);
    setMoving(null);
    setDetail(await api.order(id));
    setScreen("detail");
  });

  // `from`: a shop tapped in the directory, a search hit, or a suggestion.
  type Start = { place?: Place; service?: PlaceService; member?: FamilyMember; repeat?: "weekly" | "monthly"; description?: string };
  const openNew = (from?: Start) => run(async () => {
    const options = await api.requestOptions();
    if (options.needs_plan) { setScreen("plan"); return; }
    setCategories(options.categories);
    setDelivery(options.delivery ?? null);
    const served = options.cities && options.cities.length ? options.cities : cities;
    setCities(served);
    if (options.cities_soon) setCitiesSoon(options.cities_soon);
    const wanted = from?.service;
    const listed = wanted ? options.categories.flatMap((c) => c.services).find((x) => x.id === wanted.id) : undefined;
    const member = from?.member ?? null;
    setDraft({
      ...emptyDraft(), city: served.length === 1 ? served[0] : "",
      service: wanted ? (listed ?? wanted) : null, place: from?.place ?? null,
      member, pin: memberPin(member), repeat: from?.repeat ?? null, description: from?.description ?? "",
    });
    setOpenCat(null);
    setStep(wanted ? 2 : 1);
    setScreen("new");
  });

  const openSchedules = () => run(async () => {
    setSchedules((await api.schedules()).schedules);
    setScreen("schedules");
  });

  const openPlaces = (occasion?: string) => run(async () => {
    const data = await api.places();
    setPlaces(data);
    if (data.cities_soon) setCitiesSoon(data.cities_soon);
    setPlaceFilter(occasion ? { ...noFilter, occasion } : noFilter);
    setOpenGroups([]);
    setScreen("places");
  });

  const openFamily = () => run(async () => { keepHome(await api.home()); setScreen("family"); });

  const openAddFamily = () => { setMember(emptyMember(cities.length === 1 ? cities[0] : "")); go("addFamily"); };

  const saveMember = () => run(async () => {
    const fields: Record<string, string> = {};
    if (!member.name.trim()) fields.name = "required";
    if (!member.relationship) fields.relationship = "required";
    if (!member.city) fields.city = "required";
    if ((member.care.length || member.notes.trim()) && !member.consent) fields.care_consent = "required";
    if (Object.keys(fields).length) throw new ApiError(400, "fields", fields);
    const caring = member.care.length > 0 || member.notes.trim() !== "";
    await api.addFamily({
      name: member.name.trim(), relationship: member.relationship, city: member.city,
      ...(member.phone.trim() ? { phone: member.phone.trim() } : {}),
      ...(member.email.trim() ? { email: member.email.trim() } : {}),
      ...(validPin(member.pin) ? { latitude: member.pin.lat, longitude: member.pin.lng } : {}),
      ...(caring ? { care_needs: member.care, care_notes: member.notes.trim(), care_consent: member.consent } : {}),
    });
    keepHome(await api.home());
    setScreen("family");
    setInfo(t.memberSaved);
  });

  const sendInvite = () => run(async () => {
    if (!invite) return;
    const email = invite.email.trim();
    if (!email.includes("@")) throw new ApiError(400, "fields", { email: "invalid" });
    await api.inviteFamily(invite.id, email);
    keepHome(await api.home());
    setInvite(null);
    setInfo(t.inviteSent);
  });

  const removeAccess = (id: number) => run(async () => {
    await api.revokeFamily(id);
    keepHome(await api.home());
    setInfo(t.accessRemoved);
  });

  const takeAbout = (next: About) => {
    setAbout(next);
    setPicks({
      country: next.country_code ?? "", city: next.city ?? "", work: next.profession ?? "",
      property: next.has_property ?? "",
      cares: next.cares_for.filter((o) => o.picked).map((o) => o.id),
      interests: next.interests.filter((o) => o.picked).map((o) => o.id),
    });
  };
  const openAbout = () => run(async () => { takeAbout(await api.about()); setPlace(emptyPlace); setScreen("about"); });
  const openMyPlaces = () => run(async () => { takeAbout(await api.about()); setPlace(emptyPlace); setScreen("myPlaces"); });
  const saveAbout = () => run(async () => {
    const saved = await api.saveAbout({
      ...(picks.country ? { country_code: picks.country } : {}),
      city: picks.city.trim(),
      ...(picks.work ? { profession: picks.work } : {}),
      ...(picks.property ? { has_property: picks.property } : {}),
      cares_for: picks.cares, interests: picks.interests,
    });
    takeAbout(saved.about);
    keepHome(await api.home());
    setInfo(saved.earned_credits > 0 ? t.aboutEarned + " " + saved.earned_credits : t.aboutSaved);
  });
  const savePlace = () => run(async () => {
    if (!place.name.trim()) throw new ApiError(400, "fields", { name: "required" });
    await api.addPlace({
      kind: place.kind, name: place.name.trim(), city: "Karachi",
      ...(place.locality.trim() ? { locality: place.locality.trim() } : {}),
      ...(place.notes.trim() ? { notes: place.notes.trim() } : {}),
      ...(validPin(place.pin) ? { latitude: place.pin.lat, longitude: place.pin.lng } : {}),
    });
    takeAbout(await api.about());
    setPlace(emptyPlace);
    setInfo(t.placeSaved);
  });
  const removePlace = (id: number) => run(async () => { await api.deletePlace(id); takeAbout(await api.about()); });
  const toggle = (list: number[], id: number) => (list.includes(id) ? list.filter((x) => x !== id) : [...list, id]);

  const openProfile = (view: "main" | "plan" = "main") => run(async () => {
    const p = await api.profile();
    setAcct(view);
    setProfile(p);
    setProfileForm({ name: p.name, phone: p.phone ?? "" });
    setScreen("profile");
  });

  // Google Play requires deletion inside the app. The password is asked again.
  const deleteAccount = () => run(async () => {
    if (!deletePassword) throw new ApiError(400, "fields", { password: "wrong" });
    await api.deleteAccount(deletePassword);
    setDeletePassword("");
    setHome(null);
    setProfile(null);
    setScreen("signin");
    setInfo(t.deleteDone);
  });

  // Paying for a plan: choose it, pay from your own Easypaisa or bank app, send
  // the transaction ID. The Faizy team confirms it; nothing starts before that.
  const [pay, setPay] = useState<{ method: "easypaisa" | "bank" | ""; ref: string }>({ method: "", ref: "" });
  const choosePlan = (planId: number) => run(async () => {
    await api.choosePlan(planId);
    setPay({ method: "", ref: "" });
    setProfile(await api.profile());
    scroller.current?.scrollTo({ y: 0, animated: true });
  });
  const sendPaid = (id: number, only: "easypaisa" | "bank" | "") => run(async () => {
    const method = pay.method || only;
    const fields: Record<string, string> = {};
    if (!method) fields.method = "invalid";
    if (pay.ref.trim().length < 4) fields.transaction_ref = "required";
    if (!method || Object.keys(fields).length) throw new ApiError(400, "fields", fields);
    await api.paymentPaid(id, method, pay.ref.trim());
    setPay({ method: "", ref: "" });
    setProfile(await api.profile());
    setInfo(t.paySent);
  });
  const cancelPayment = (id: number) => run(async () => {
    await api.paymentCancel(id);
    setProfile(await api.profile());
  });

  const addPhone = () => run(async () => {
    const phone = fullPhone(extra.dial, extra.phone);
    if (!phone) throw new ApiError(400, "fields", { phone: "required" });
    await api.addPhone(phone);
    setExtra({ dial: extra.dial, phone: "" });
    setProfile(await api.profile());
    setInfo(t.saved);
  });

  const removePhone = (id: number) => run(async () => {
    await api.deletePhone(id);
    setProfile(await api.profile());
  });

  // The assistant notes a wish Faizy does not list yet; the team reads it in the ERP.
  const assistantWish = async (wish: string, city?: string): Promise<string> => {
    try {
      await api.wish(wish, city, "assistant");
      return "Noted and passed to the Faizy team. Tell the customer the team will look at it; promise nothing more.";
    } catch (err) {
      if (err instanceof ApiError && err.code === "too_many_attempts") {
        return "Not noted: this customer has reached today's limit. Suggest they message Faizy on WhatsApp.";
      }
      return "Not noted: it could not be saved. Suggest they message Faizy on WhatsApp.";
    }
  };

  const saveProfile = () => run(async () => {
    await api.saveProfile({ name: profileForm.name.trim(), phone: profileForm.phone.trim() });
    const p = await api.profile();
    setProfile(p);
    setInfo(t.saved);
  });

  // The assistant needs the service list before it can fill anything in.
  const openTalk = () => run(async () => {
    const options = await api.requestOptions();
    setCategories(options.categories);
    setDelivery(options.delivery ?? null);
    setDraft(emptyDraft());
    setScreen("talk");
  });

  const allServices = useMemo(() => categories.flatMap((c) => c.services), [categories]);
  // A delivery is booked for a day and a window, never "now" (decision 76).
  // The flag is read from the server's own list: a shop tapped in the directory
  // carries a service without it.
  const listedService = draft.service ? allServices.find((x) => x.id === draft.service?.id) : undefined;
  const isDelivery = Boolean(delivery && (listedService ?? draft.service)?.needs_delivery);
  const deliveryChoices = useMemo(() => (delivery ? deliveryDays(delivery, 14) : []), [delivery]);
  const slot = { date: draft.date, window: draft.window, urgent: draft.urgentDelivery };
  const cutoffLabel = delivery ? hourLabel(delivery.cutoff_hour) : "";
  const windowText = (id: string | null | undefined) => (id === "early" ? t.windowEarly : id === "late" ? t.windowLate
    : (delivery?.windows.find((w) => w.id === id)?.label ?? ""));
  const context = useMemo(() => {
    const base = assistantContext(home?.partner.first_name ?? "", allServices, home?.family ?? [], Boolean(home?.needs_plan));
    if (!home) return base;
    // What the assistant needs to guide and to suggest honestly: the plan
    // and the Care Credits left. No prices, no contact details.
    const sub = home.subscription;
    const credits = (sub ? sub.activities_remaining : 0) + (home.free_activities ?? 0);
    return [
      base,
      "Plan: " + (sub ? sub.plan : "none yet"),
      "Care Credits left: " + credits,
      "Open requests: " + home.open_count,
    ].join("\n");
  }, [home, allServices]);

  const assistantOpen = (target: AssistantScreen) => {
    if (target === "requests") openRequests();
    else if (target === "family") openFamily();
    else if (target === "add_family") openAddFamily();
    else if (target === "new_request") openNew();
    else if (target === "places") openPlaces();
    else if (target === "schedules") openSchedules();
    else if (target === "profile") openProfile();
    else loadHome();
  };

  // Called by the assistant. Fills the draft and shows it; it does not send.
  const assistantFill = (values: FillRequest): string => {
    const result = resolveFill(values, allServices, home?.family ?? []);
    if (result.ok) {
      // A delivery still needs its day and time, so it opens on the details
      // step instead of the review screen.
      const needsSlot = Boolean(delivery && result.service.needs_delivery);
      setDraft((current) => ({
        ...current, service: result.service, member: result.member, city: result.city,
        description: result.details, urgent: needsSlot ? false : result.urgent, pin: memberPin(result.member),
        date: null, window: null, urgentDelivery: needsSlot && result.urgent,
      }));
      if (needsSlot) { setStep(4); go("new"); } else go("review");
    }
    return result.reply;
  };

  // A saved family member already has a city (and usually a pin), so the
  // "where" step is skipped for them unless the customer asks to change it.
  const [whereOpen, setWhereOpen] = useState(false);
  const skipWhere = Boolean(draft.member && cities.includes(draft.member.city ?? "")) && !whereOpen;
  const steps = skipWhere ? 3 : 4;
  const shownStep = skipWhere && step === 4 ? 3 : step;

  const nextStep = () => {
    if (step === 3 && !draft.city.trim()) { setError(t.err_required); return; }
    setError("");
    setStep(step === 2 && skipWhere ? 4 : Math.min(step + 1, 4));
  };

  const prevStep = () => {
    setError("");
    if (step === 3) setWhereOpen(false);
    setStep(step === 4 && skipWhere ? 2 : step - 1);
  };

  const review = () => {
    if (!draft.service || !draft.city.trim() || !draft.description.trim()) { setError(t.err_required); return; }
    if (isDelivery && delivery && !slotReady(delivery, slot)) { setError(t.deliveryChoose); return; }
    go("review");
  };

  // The only place a request is created, and only from the customer's tap.
  const [sentNote, setSentNote] = useState("");
  const [adding, setAdding] = useState<Pending[]>([]);
  // More can be added to a request while it is open.
  const addToDetail = () => run(async () => {
    if (!detail || adding.length === 0) return;
    for (const item of adding) await api.attach(detail.id, item);
    setAdding([]);
    setDetail(await api.order(detail.id));
    setInfo(t.attachAdded);
  });
  // A request can be cancelled by the customer only before a helper has it.
  const [cancelAsk, setCancelAsk] = useState(false);
  // A delivery can be moved to another day or window until the cut-off the day before.
  const [moving, setMoving] = useState<{ date: string | null; window: string | null } | null>(null);
  const startMove = () => run(async () => {
    if (!detail) return;
    const options = await api.requestOptions();
    setDelivery(options.delivery ?? null);
    setMoving({ date: null, window: detail.delivery_window ?? null });
  });
  const saveMove = () => run(async () => {
    if (!detail || !moving || !delivery) return;
    if (!slotReady(delivery, { date: moving.date, window: moving.window, urgent: false }) || !moving.date || !moving.window) {
      setError(t.deliveryChoose);
      return;
    }
    const done = await api.rescheduleOrder(detail.id, moving.date, moving.window);
    setMoving(null);
    setDetail(done.order);
    setInfo(t.rescheduled);
  });
  const cancelRequest = () => run(async () => {
    if (!detail) return;
    const done = await api.cancelOrder(detail.id);
    setCancelAsk(false);
    setDetail(done.order);
    setInfo(done.credit_to_return ? t.cancelDoneCredit : t.cancelDone);
  });
  const send = () => run(async () => {
    if (!draft.service) return;
    const created = await api.createRequest({
      service_id: draft.service.id,
      family_member_id: draft.member ? draft.member.id : undefined,
      city: draft.city.trim(),
      description: draft.description.trim(),
      urgent: isDelivery ? false : draft.urgent,
      client_request_id: draft.requestId,
      ...(validPin(draft.pin) ? {
        latitude: draft.pin.lat, longitude: draft.pin.lng,
        save_location: Boolean(draft.member && draft.savePin),
      } : {}),
      ...(draft.place ? { place_id: draft.place.id, video_call: draft.videoCall } : {}),
      ...(isDelivery ? slotBody(slot) : draft.date ? { scheduled_date: draft.date } : {}),
      delivery_aware: true,
      ...(draft.repeat ? { repeat: draft.repeat } : {}),
    });
    // The request is in. Attachments follow one by one; if one fails the
    // request still stands, and the customer is told to add it from the request.
    let failed = 0;
    for (const item of draft.attachments) {
      try { await api.attach(created.order.id, item); } catch { failed += 1; }
    }
    setSentNote(failed ? t.attachSomeFailed : "");
    setScreen("sent");
  });

  const whatsapp = (url: string | null | undefined) => { if (url) Linking.openURL(url).catch(() => {}); };

  // For when the customer is standing at the place. Most are abroad, so the
  // map pin is the normal way; this only moves the pin, it sends nothing.
  const useMyLocation = () => run(async () => {
    const permission = await Location.requestForegroundPermissionsAsync();
    if (permission.status !== "granted") throw new ApiError(0, "location");
    const here = await Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.Balanced });
    setDraft((current) => ({ ...current, pin: { lat: here.coords.latitude, lng: here.coords.longitude } }));
  });

  useEffect(() => { /* a saved session, if any, is tried once on start */
    api.home().then((h) => { keepHome(h); setScreen("home"); }).catch(() => {});
  }, [api, keepHome]);

  const hour = new Date().getHours();
  const greeting = hour < 12 ? t.goodMorning : hour < 17 ? t.goodAfternoon : t.goodEvening;
  const hits = useMemo(
    () => smartSearch(homeQ, categories, places?.groups ?? [], (name) => nameLabel(lang, name)),
    [homeQ, categories, places, lang],
  );
  type Tip = { key: string; icon: IconName; kicker: string; title: string; go: () => void };
  const tips: Tip[] = [];
  const lastService = allServices.find((x) => x.name === home?.recent_orders[0]?.service);
  if (lastService) tips.push({ key: "again", icon: "refresh-outline", kicker: t.sugAgain, title: nameLabel(lang, lastService.name), go: () => openNew({ service: lastService }) });
  const season = places?.occasions[0];
  if (season) tips.push({ key: "season", icon: (season.icon as IconName) ?? "sparkles-outline", kicker: t.sugSeason, title: nameLabel(lang, season.name), go: () => openPlaces(season.code) });
  const firstMember = home?.family[0];
  if (firstMember) tips.push({ key: "schedule", icon: "calendar-outline", kicker: t.sugSchedule, title: firstMember.name, go: () => openNew({ member: firstMember, repeat: "monthly" }) });
  else if (home) tips.push({ key: "family", icon: "person-add-outline", kicker: t.family, title: t.addFamily, go: openAddFamily });

  const align = { textAlign: rtl ? ("right" as const) : ("left" as const), writingDirection: rtl ? ("rtl" as const) : ("ltr" as const) };
  const row = [s.row, rtl && s.rowRtl];
  const nextOccasion = soonest(occasions);
  // Home shows the few services most people ask for; the rest are one tap away.
  const homeTiles = useMemo(() => {
    const wanted = ["Grocery & Daily", "Medicines & Pharmacy", "Bills & Utilities", "Eldercare Visits", "Gifts to Relatives"];
    const picked = wanted.map((name) => allServices.find((x) => x.name === name)).filter((x): x is Service => Boolean(x));
    return (picked.length >= 3 ? picked : allServices).slice(0, 5);
  }, [allServices]);
  const activeOrder = home?.recent_orders.find((o) => o.state !== "completed" && o.state !== "cancelled") ?? null;
  // A new customer is walked through three steps before the full Home appears.
  const startSteps = home ? [
    { key: "family", done: home.family.length > 0, title: t.start1, sub: t.start1Sub, cta: t.start1Cta, go: () => openAddFamily() },
    { key: "plan", done: !home.needs_plan, title: t.start2, sub: t.start2Sub, cta: t.start2Cta, go: () => openProfile("plan") },
    { key: "request", done: home.order_count > 0, title: t.start3, sub: t.start3Sub, cta: t.start3Cta, go: () => openNew() },
  ] : [];
  const firstTime = Boolean(home) && home!.order_count === 0 && startSteps.slice(0, 2).some((x) => !x.done);
  const requestsTab = screen === "requests" || screen === "schedules";
  const familyTab = screen === "family" || screen === "occasions" || screen === "myPlaces";
  const reqSeg = screen === "schedules" ? "repeat" : "jobs";
  const famSeg = screen === "occasions" ? "occasions" : screen === "myPlaces" ? "places" : "people";
  const tabs = screen === "home" || requestsTab || familyTab || screen === "places" || screen === "profile";
  const top = insets.top;
  const categoryIndex = (service: Service | null) =>
    Math.max(0, categories.findIndex((c) => c.services.some((x) => x.id === service?.id)));

  // Fixed action bar for the two steps of a new request.
  const actionBar =
    screen === "new" ? (
      step === 4 ? <Btn label={t.review} icon="arrow-forward" onPress={review} rtl={rtl} /> :
      draft.service ? <Btn label={t.next} icon="arrow-forward" onPress={nextStep} rtl={rtl} /> : null
    ) :
    screen === "review" ? <Btn label={t.send} icon="paper-plane" onPress={send} busy={busy} rtl={rtl} /> :
    screen === "addFamily" ? <Btn label={t.saveMember} icon="checkmark" onPress={saveMember} busy={busy} rtl={rtl} /> :
    screen === "about" ? <Btn label={t.aboutSave} icon="checkmark" onPress={saveAbout} busy={busy} rtl={rtl} /> : null;

  if (locked && home) {
    return (
      <View style={[s.root, s.lockScreen]}>
        <StatusBar style="light" />
        <View style={s.logoRing}><Image source={logo} style={s.logoBig} accessibilityLabel="Faizy logo" /></View>
        <Text style={s.lockTitle}>{t.lockedTitle}</Text>
        <Pressable accessibilityRole="button" onPress={unlock} style={({ pressed }) => [s.lockBtn, pressed && s.pressed]}>
          <Ionicons name="finger-print" size={22} color={color.navy} />
          <Text style={s.lockBtnText}>{t.unlock}</Text>
        </Pressable>
        <LinkBtn label={t.signOut} onPress={() => { setLocked(false); signOut(); }} />
      </View>
    );
  }

  return (
    <View style={s.root}>
      <StatusBar style="light" />
      <ScrollView ref={scroller} contentContainerStyle={s.scroll} keyboardShouldPersistTaps="handled"
        refreshControl={tabs ? (
          <RefreshControl refreshing={false} tintColor={color.navy} colors={[color.navy]}
            onRefresh={screen === "requests" ? openRequests : screen === "family" ? openFamily : screen === "profile" ? () => openProfile(acct === "plan" ? "plan" : "main") : loadHome} />
        ) : undefined}>
        <Animated.View style={{ opacity: enter, transform: [{ translateY: enter.interpolate({ inputRange: [0, 1], outputRange: [16, 0] }) }] }}>

        {(screen === "signin" || screen === "signup") && (
          <>
            <View style={[s.hero, { paddingTop: top + 28 }]}>
              <View style={s.logoRing}><Image source={logo} style={s.logoBig} accessibilityLabel="Faizy logo" /></View>
              <Text style={[s.heroTitle, s.centerText]}>{screen === "signin" ? t.welcome : t.createAccount}</Text>
              <Text style={[s.heroSub, s.centerText]}>{t.tagline}</Text>
              <LangSwitch lang={lang} onChange={setLang} dark />
            </View>
            <View style={s.sheet}>
              {screen === "signup" && <Progress step={codeSent ? 2 : 1} of={2} label={codeSent ? t.signStep2 : t.signStep1} rtl={rtl} />}
              {screen === "signup" && !codeSent && (
                <>
                  <Field icon="person-outline" label={t.fullName} value={form.name} onChange={(name) => setForm({ ...form, name })} align={align} rtl={rtl} />
                  <PhoneInput label={t.whatsapp} dial={dial} onDial={setDial} value={form.phone} onChange={(phone) => setForm({ ...form, phone })} t={t} align={align} />
                </>
              )}
              {!(screen === "signup" && codeSent) && (
                <>
                  <Field icon="mail-outline" label={t.email} value={form.email} onChange={(email) => setForm({ ...form, email })} keyboard="email-address" align={align} rtl={rtl} />
                  <Field icon="lock-closed-outline" label={t.password} value={form.password} onChange={(password) => setForm({ ...form, password })} secure align={align} rtl={rtl} hint={screen === "signup" ? t.passwordHint : undefined} />
                </>
              )}
              {screen === "signup" && codeSent && (
                <>
                  <Notice text={t.codeSentTo + " " + form.email.trim() + "\n" + t.codeSent + " " + t.codeSpam} icon="mail-unread-outline" rtl={rtl} soft />
                  <Field icon="keypad-outline" label={waCode ? t.emailCode : t.code} value={form.code} onChange={(code) => setForm({ ...form, code: code.replace(/\D/g, "").slice(0, 6) })} keyboard="number-pad" align={align} rtl={rtl} />
                  {waCode && (
                    <>
                      <Notice text={t.waCodeSent + " " + fullPhone(dial, form.phone)} icon="logo-whatsapp" rtl={rtl} soft />
                      <Field icon="keypad-outline" label={t.waCode} value={form.wa_code} onChange={(wa_code) => setForm({ ...form, wa_code: wa_code.replace(/\D/g, "").slice(0, 6) })} keyboard="number-pad" align={align} rtl={rtl} />
                    </>
                  )}
                </>
              )}
              <Notice text={info} icon="checkmark-circle-outline" rtl={rtl} soft />
              <Notice text={error} rtl={rtl} />
              {screen === "signin" && <Btn label={t.signIn} onPress={signIn} busy={busy} rtl={rtl} />}
              {screen === "signup" && !codeSent && <Btn label={t.sendCode} icon="mail-outline" onPress={sendCode} busy={busy} rtl={rtl} />}
              {screen === "signup" && codeSent && <Btn label={t.createBtn} onPress={signUp} busy={busy} rtl={rtl} />}
              {screen === "signup" && codeSent && <LinkBtn label={t.codeAgain} onPress={sendCode} />}
              {screen === "signup" && codeSent && <LinkBtn label={t.codeChange} onPress={() => { setCodeSent(false); setForm({ ...form, code: "", wa_code: "" }); }} small />}
              {screen === "signin" && <LinkBtn label={t.forgot} onPress={() => { setCodeSent(false); setForm({ ...form, password: "", code: "" }); go("forgot"); }} />}
              <LinkBtn label={screen === "signin" ? t.newHere : t.haveAccount} onPress={() => go(screen === "signin" ? "signup" : "signin")} />
            </View>
          </>
        )}

        {screen === "forgot" && (
          <>
            <Header title={t.resetTitle} top={top} onBack={() => { setCodeSent(false); go("signin"); }} rtl={rtl} align={align} />
            <View style={s.pad}>
              <Text style={[s.body16, align]}>{t.resetIntro}</Text>
              <Field icon="mail-outline" label={t.email} value={form.email} onChange={(email) => setForm({ ...form, email })} keyboard="email-address" align={align} rtl={rtl} />
              {codeSent && (
                <>
                  <Notice text={t.resetCodeSent} icon="mail-unread-outline" rtl={rtl} soft />
                  <Field icon="keypad-outline" label={t.code} value={form.code} onChange={(code) => setForm({ ...form, code })} keyboard="number-pad" align={align} rtl={rtl} />
                  <Field icon="lock-closed-outline" label={t.newPassword} value={form.password} onChange={(password) => setForm({ ...form, password })} secure align={align} rtl={rtl} hint={t.passwordHint} />
                </>
              )}
              <Notice text={error} rtl={rtl} />
              {!codeSent && <Btn label={t.sendCode} icon="mail-outline" onPress={sendResetCode} busy={busy} rtl={rtl} />}
              {codeSent && <Btn label={t.setPassword} icon="checkmark" onPress={resetPassword} busy={busy} rtl={rtl} />}
              {codeSent && <LinkBtn label={t.sendCode} onPress={sendResetCode} />}
            </View>
          </>
        )}

        {screen === "home" && home && (
          <>
            <View style={[s.brandBar, { paddingTop: top + 12 }]}>
              <View style={row}>
                <Image source={logo} style={s.brandLogo} accessibilityLabel="Faizy logo" />
                <Text style={[s.brandTag, align, s.flex]} numberOfLines={2}>{t.tagline}</Text>
                <View style={s.langMini}><LangSwitch lang={lang} onChange={setLang} dark mini /></View>
              </View>
              <View style={row}>
                <Image source={agentPhoto} style={s.brandAgent} accessibilityLabel={t.aiLabel} />
                <View style={s.flex}>
                  <Text style={[s.heroHello, align]} numberOfLines={1}>{greeting} {home.partner.first_name}</Text>
                  <Text style={[s.brandLine, align]}>
                    {firstTime ? t.welcomeLine : t.homeLine} <Text style={s.brandWord}>Faizy</Text>{firstTime ? "" : " " + t.haiNa}
                  </Text>
                </View>
              </View>
              {!firstTime && (
                <>
                  <Pressable ref={tourRef("talk")} collapsable={false} accessibilityRole="button" accessibilityLabel={t.talk} onPress={openTalk}
                    style={({ pressed }) => [s.talkCta, rtl && s.rowRtl, pressed && s.pressed]}>
                    <Ionicons name="mic" size={24} color={color.navy} />
                    <Text style={s.talkCtaText}>{t.talk}</Text>
                  </Pressable>
                  <Text style={s.talkCtaSub}>{t.talkSub}</Text>
                </>
              )}
            </View>
            <View style={s.pad}>
              {firstTime && (
                <>
                  <Text style={[s.muted, align]}>{t.startIntro}</Text>
                  {startSteps.map((item, i) => {
                    const current = startSteps.findIndex((x) => !x.done) === i;
                    return (
                      <View key={item.key} style={[s.card, { gap: space.lg }, current && s.cardCurrent]}>
                        <View style={row}>
                          <View style={[s.stepDot, (current || item.done) && s.stepDotOn]}>
                            {item.done
                              ? <Ionicons name="checkmark" size={18} color={color.white} />
                              : <Text style={[s.stepDotText, current && { color: color.white }]}>{i + 1}</Text>}
                          </View>
                          <View style={s.flex}>
                            <Text style={[s.cardTitle, align]}>{item.title}</Text>
                            <Text style={[s.muted, align]}>{item.sub}</Text>
                          </View>
                        </View>
                        {current && <Btn label={item.cta} icon="arrow-forward" onPress={item.go} rtl={rtl} />}
                      </View>
                    );
                  })}
                  <LinkBtn label={t.tourReplay} onPress={() => setTour(true)} />
                </>
              )}
              {!firstTime && (
                <>
                  <Pressable accessibilityRole="button" onPress={() => openProfile("plan")} style={({ pressed }) => [s.card, s.creditRow, row, pressed && s.pressed]}>
                    <Ionicons name="ticket-outline" size={20} color={color.navy} />
                    <Text style={[s.body16, align, s.flex]}>{home.subscription ? t.activitiesLeft : t.freeLeft}</Text>
                    <Text style={s.creditCount}>{home.subscription ? home.subscription.activities_remaining : (home.free_activities ?? 0)}</Text>
                    <Ionicons name={rtl ? "chevron-back" : "chevron-forward"} size={18} color={color.muted} />
                  </Pressable>
                  <Field icon="search-outline" label="" placeholder={t.searchAll} value={homeQ} onChange={setHomeQ} align={align} rtl={rtl} />
                  {hits.length > 0 && (
                    <View style={s.listCard}>
                      {hits.map((hit, i) => (
                        <Row key={hit.kind + (hit.kind === "service" ? hit.service.id : hit.place.id)} first={i === 0} accent
                          left={<IconCircle icon={hit.kind === "service" ? iconFor(hit.service.name) : "storefront-outline"} tint={tintFor(i)} size={36} />}
                          title={hit.kind === "service" ? nameLabel(lang, hit.service.name) : hit.place.name}
                          sub={hit.kind === "service" ? nameLabel(lang, hit.category) : [t.shop, hit.place.speciality, hit.place.area].filter(Boolean).join(" · ")}
                          onPress={() => openNew(hit.kind === "service" ? { service: hit.service } : { place: hit.place, service: hit.service })}
                          rtl={rtl} align={align} />
                      ))}
                    </View>
                  )}
                  {!homeQ.trim() && (
                    <>
                      <Text style={[s.sectionLabel, align]}>{t.orChoose}</Text>
                      <View ref={tourRef("new")} collapsable={false} style={[s.tileGrid, rtl && s.rowRtl]}>
                        {homeTiles.map((service) => (
                          <Pressable key={service.id} accessibilityRole="button" accessibilityLabel={nameLabel(lang, service.name)}
                            onPress={() => openNew({ service })} style={({ pressed }) => [s.tile, pressed && s.pressed]}>
                            <View style={s.tileIcon}><Ionicons name={iconFor(service.name)} size={20} color={color.navy} /></View>
                            <Text style={s.tileText} numberOfLines={2}>{nameLabel(lang, service.name)}</Text>
                          </Pressable>
                        ))}
                        <Pressable accessibilityRole="button" accessibilityLabel={t.allServices} onPress={() => openNew()}
                          style={({ pressed }) => [s.tile, pressed && s.pressed]}>
                          <View style={s.tileIcon}><Ionicons name="grid-outline" size={20} color={color.navy} /></View>
                          <Text style={s.tileText} numberOfLines={2}>{t.allServices}</Text>
                        </Pressable>
                      </View>
                    </>
                  )}
                  <Notice text={error} rtl={rtl} />
                  {/* One card for the next thing that matters: a job under way, else an occasion coming up. */}
                  {activeOrder ? (
                    <>
                      <Text style={[s.sectionLabel, align]}>{t.latest}</Text>
                      <OrderCard order={activeOrder} lang={lang} rtl={rtl} align={align} onPress={() => openDetail(activeOrder.id)} />
                    </>
                  ) : nextOccasion ? (
                    <Pressable accessibilityRole="button" onPress={openOccasions} style={({ pressed }) => [s.card, row, pressed && s.pressed]}>
                      <IconCircle icon={occasionIcon(nextOccasion.kind)} tint={tintFor(2)} size={44} />
                      <View style={s.flex}>
                        <Text style={[s.rowSub, align]}>{t.occNext + " · " + whenLabel(t, nextOccasion.days_away)}</Text>
                        <Text style={[s.cardTitle, align]} numberOfLines={1}>{nextOccasion.name}</Text>
                        <Text style={[s.muted, align]} numberOfLines={1}>
                          {t[("occ_" + nextOccasion.kind) as keyof typeof t] as string} · {dayLabel(t, nextOccasion.date)}
                        </Text>
                      </View>
                      <Ionicons name={rtl ? "chevron-back" : "chevron-forward"} size={18} color={color.muted} />
                    </Pressable>
                  ) : null}
                </>
              )}
            </View>
          </>
        )}

        {screen === "talk" && (
          <>
            <Header title={t.talk} top={top} onBack={() => go("home")} rtl={rtl} align={align} />
            <View style={[s.pad, s.center]}>
              <View style={s.aiPill}>
                <Ionicons name="sparkles" size={14} color={color.navy} />
                <Text style={s.aiPillText}>{t.aiLabel}</Text>
              </View>
              <View style={s.agentHalo}>
                <Image source={agentPhoto} style={s.agent} accessibilityLabel="Faizy assistant" />
                <View style={s.agentBadge}><Image source={logo} style={s.agentBadgeImg} accessibilityLabel="Faizy logo" /></View>
              </View>
              <Notice text={error} rtl={rtl} />
              <LinkBtn small label={talkEnglish ? t.speakUrdu : t.speakEnglish} onPress={() => setTalkEnglish(!talkEnglish)} />
              <LinkBtn label={t.newRequest} onPress={() => openNew()} />
            </View>
          </>
        )}

        {screen === "schedules" && (
          <>
            <Header title={t.myRequests} top={top} rtl={rtl} align={align} />
            <View style={s.pad}>
              <Seg rtl={rtl} value={reqSeg} onChange={(key) => (key === "repeat" ? openSchedules() : openRequests())}
                items={[{ key: "jobs", label: t.segJobs }, { key: "repeat", label: t.segRepeat }]} />
              {schedules.length === 0 && <Empty icon="calendar-outline" text={t.schedulesEmpty} />}
              {schedules.map((item, i) => (
                <Pressable key={item.id} accessibilityRole="button" onPress={() => openDetail(item.id)}
                  style={({ pressed }) => [s.card, s.navRow, row, pressed && s.pressed]}>
                  <IconCircle icon={iconFor(item.service)} tint={tintFor(i)} size={48} />
                  <View style={s.flex}>
                    <Text style={[s.cardTitle, align]} numberOfLines={1}>{nameLabel(lang, item.service ?? item.title)}</Text>
                    <Text style={[s.muted, align]} numberOfLines={1}>
                      {[item.family_member ?? t.me, item.repeat === "weekly" ? t.repeatWeekly : t.repeatMonthly, item.place].filter(Boolean).join(" · ")}
                    </Text>
                    <Text style={[s.rowSub, align, { color: item.status === "active" ? color.ok : color.muted }]} numberOfLines={1}>
                      {item.status === "active" ? `${t.scheduleActive} · ${t.nextOn} ${fmtDate(item.next_date)}` : t.schedulePending}
                    </Text>
                  </View>
                  <Ionicons name={rtl ? "chevron-back" : "chevron-forward"} size={18} color={color.muted} />
                </Pressable>
              ))}
              <Btn label={t.scheduleAdd} icon="add" onPress={() => openNew({ repeat: "monthly" })} rtl={rtl} />
              <Notice text={error} rtl={rtl} />
            </View>
          </>
        )}

        {screen === "places" && places && (() => {
          const shown = filterPlaces(places.groups, placeFilter);
          return (
            <>
              <Header title={t.places} top={top} rtl={rtl} align={align} />
              <View style={s.pad}>
                <Field icon="search-outline" label="" placeholder={t.placesSearch} value={placeFilter.q}
                  onChange={(q) => setPlaceFilter({ ...placeFilter, q })} align={align} rtl={rtl} />
                <Text style={[s.label, align]}>{t.filterKind}</Text>
                <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={[s.chipRow, rtl && s.rowRtl]}>
                  <Chip label={t.allKinds} on={placeFilter.service === null} onPress={() => setPlaceFilter({ ...placeFilter, service: null })} />
                  {places.groups.map((g) => (
                    <Chip key={g.service.id} label={nameLabel(lang, g.service.name)} icon={iconFor(g.service.name)}
                      on={placeFilter.service === g.service.id}
                      onPress={() => setPlaceFilter({ ...placeFilter, service: placeFilter.service === g.service.id ? null : g.service.id })} />
                  ))}
                </ScrollView>
                {places.occasions.length > 0 && (
                  <>
                  <Text style={[s.label, align]}>{t.filterOccasion}</Text>
                  <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={[s.chipRow, rtl && s.rowRtl]}>
                    <Chip label={t.allOccasions} on={placeFilter.occasion === null} onPress={() => setPlaceFilter({ ...placeFilter, occasion: null })} />
                    {places.occasions.map((o) => (
                      <Chip key={o.code} label={nameLabel(lang, o.name)} icon={(o.icon as IconName) ?? "sparkles-outline"}
                        on={placeFilter.occasion === o.code}
                        onPress={() => setPlaceFilter({ ...placeFilter, occasion: placeFilter.occasion === o.code ? null : o.code })} />
                    ))}
                  </ScrollView>
                  </>
                )}
                {countPlaces(shown) === 0 && <Empty icon="search-outline" text={t.placesNone} />}
                {shown.map((group, gi) => {
                  const filtering = Boolean(placeFilter.q.trim()) || placeFilter.occasion !== null || placeFilter.service !== null;
                  const all = filtering || openGroups.includes(group.service.id) || group.places.length <= 4;
                  const rows = all ? group.places : group.places.slice(0, 3);
                  return (
                    <View key={group.service.id} style={s.listCard}>
                      <View style={[row, s.between, s.listHead, { backgroundColor: tintFor(gi) }]}>
                        <View style={row}>
                          <Ionicons name={iconFor(group.service.name)} size={16} color={inkFor(tintFor(gi))} />
                          <Text style={[s.listTitle, align]}>{nameLabel(lang, group.service.name)}</Text>
                        </View>
                        {!all && <LinkBtn label={`${t.showAll} (${group.places.length})`} small
                          onPress={() => setOpenGroups([...openGroups, group.service.id])} />}
                      </View>
                      {rows.map((place) => (
                        <Pressable key={place.id} accessibilityRole="button"
                          accessibilityLabel={`${t.orderFromHere}: ${place.name}`}
                          onPress={() => openNew({ place, service: group.service })}
                          style={({ pressed }) => [s.listRow, row, pressed && s.pressed]}>
                          {place.image_url
                            ? <Image source={{ uri: API_BASE + place.image_url }} style={s.placeImage} accessibilityLabel={place.name} />
                            : <IconCircle icon={iconFor(group.service.name)} tint={tintFor(gi)} size={36} />}
                          <View style={s.flex}>
                            <Text style={[s.rowTitle, align]} numberOfLines={1}>{place.name}</Text>
                            <Text style={[s.rowSub, align]} numberOfLines={1}>{[place.speciality, place.area, place.opening_hours].filter(Boolean).join(" · ")}</Text>
                          </View>
                          <Pressable accessibilityRole="link" accessibilityLabel={`${t.seeMap}: ${place.name}`} hitSlop={10}
                            onPress={() => Linking.openURL(placeMapsLink(place)).catch(() => {})} style={s.rowIcon}>
                            <Ionicons name="map-outline" size={18} color={color.muted} />
                          </Pressable>
                          <Ionicons name={rtl ? "chevron-back" : "chevron-forward"} size={18} color={color.orangeDeep} />
                        </Pressable>
                      ))}
                    </View>
                  );
                })}
                <Notice text={t.placesNote} icon="information-circle-outline" rtl={rtl} soft />
                <LinkBtn label={t.anyOtherShop} onPress={() => openNew()} />
                <Notice text={error} rtl={rtl} />
              </View>
            </>
          );
        })()}

        {screen === "new" && (
          <>
            <Header title={t.newRequest} top={top} rtl={rtl} align={align}
              onBack={() => (step > 1 ? prevStep() : go(draft.place ? "places" : "home"))} />
            <View style={s.pad}>
              <Progress step={shownStep} of={steps} label={`${t.stepWord} ${shownStep} ${t.stepOfWord} ${steps}`} rtl={rtl} />
              {draft.place && (
                <View style={[s.card, s.placesCard, row]}>
                  <IconCircle icon="storefront-outline" tint={color.peachTint} size={44} />
                  <View style={s.flex}>
                    <Text style={[s.muted, align]}>{t.orderingFrom}</Text>
                    <Text style={[s.cardTitle, align]} numberOfLines={2}>{draft.place.name}</Text>
                    <Text style={[s.muted, align]} numberOfLines={1}>{[draft.place.speciality, draft.place.area].filter(Boolean).join(" · ")}</Text>
                  </View>
                  <IconBtn icon="close-circle-outline" label={t.removePlace} onPress={() => setDraft({ ...draft, place: null, videoCall: false })} />
                </View>
              )}
              {step === 1 && (
                <>
                  <Text style={[s.stepHead, align]}>{t.chooseService}</Text>
              {draft.service ? (
                <View style={[s.card, s.pickedRow, row]}>
                  <IconCircle icon={iconFor(draft.service.name)} tint={tintFor(categoryIndex(draft.service))} size={38} />
                  <Text style={[s.rowTitle, align, s.flex]} numberOfLines={2}>{nameLabel(lang, draft.service.name)}</Text>
                  <LinkBtn label={t.change} small onPress={() => setDraft({ ...draft, service: null })} />
                </View>
              ) : (
                <>
                  <View style={[s.catGrid, rtl && s.rowRtl]}>
                    {categories.map((category, ci) => (
                      <Pressable key={category.id} accessibilityRole="button" accessibilityState={{ expanded: openCat === category.id }}
                        onPress={() => setOpenCat(openCat === category.id ? null : category.id)}
                        style={({ pressed }) => [s.catTile, { backgroundColor: tintFor(ci) }, openCat === category.id && s.catTileOn, pressed && s.pressed]}>
                        <Ionicons name={iconFor(category.name)} size={26} color={openCat === category.id ? color.white : inkFor(tintFor(ci))} />
                        <Text style={[s.catTileText, openCat === category.id && { color: color.white }]} numberOfLines={2}>{nameLabel(lang, category.name)}</Text>
                      </Pressable>
                    ))}
                  </View>
                  {categories.filter((category) => category.id === openCat).map((category) => (
                    <View key={category.id} style={s.listCard}>
                      {category.services.map((service, si) => (
                        <Row key={service.id} first={si === 0} accent
                          left={<IconCircle icon={iconFor(service.name)} tint={tintFor(categories.indexOf(category))} size={36} />}
                          title={nameLabel(lang, service.name)} onPress={() => { setDraft({ ...draft, service }); setStep(2); }}
                          rtl={rtl} align={align} />
                      ))}
                    </View>
                  ))}
                </>
              )}
                </>
              )}
              {step === 2 && (
                <>
                  <Text style={[s.stepHead, align]}>{t.requestFor}</Text>
              <View style={[s.wrap, rtl && s.rowRtl]}>
                <Person name={t.me} on={!draft.member} onPress={() => { setWhereOpen(false); setDraft({ ...draft, member: null }); }} />
                {(home?.family ?? []).map((member) => (
                  <Person key={member.id} name={member.name} on={draft.member?.id === member.id}
                    onPress={() => { setWhereOpen(false); setDraft({ ...draft, member, city: cities.includes(member.city ?? "") ? (member.city as string) : draft.city, pin: memberPin(member) }); }} />
                ))}
              </View>
                  <LinkBtn label={t.addFamily} onPress={openAddFamily} />
                </>
              )}
              {step === 3 && (
                <>
                  <Text style={[s.stepHead, align]}>{t.stepWhere}</Text>
              <Text style={[s.label, align]}>{t.city}</Text>
              <View style={[s.wrap, rtl && s.rowRtl]}>
                {cities.map((city) => (
                  <Chip key={city} label={city} icon="location-outline" on={draft.city === city} onPress={() => setDraft({ ...draft, city })} />
                ))}
                {citiesSoon.map((city) => <Tag key={city} icon="time-outline" text={`${city} · ${t.comingSoon}`} soft />)}
              </View>
              <Text style={[s.muted, align]}>{t.serviceArea}</Text>
              <View style={[s.card, { gap: 10 }]}>
                <View style={row}>
                  <Ionicons name="map-outline" size={20} color={color.navy} />
                  <Text style={[s.label, align, s.flex]}>{t.whereTitle}</Text>
                  {validPin(draft.pin) && <Ionicons name="checkmark-circle" size={20} color={color.ok} />}
                </View>
                {/* No map here: the map is only where a family member and their
                    address are added. A request uses that saved pin, or the
                    phone's own location when the customer is at the place. */}
                <Text style={[s.muted, align]}>{validPin(draft.pin) ? t.wherePinSaved : t.wherePinNone}</Text>
                <Btn label={t.useMyLocation} icon="locate-outline" onPress={useMyLocation} rtl={rtl} outline />
                {draft.member && validPin(draft.pin) && (
                  <View style={[row, s.between]}>
                    <Text style={[s.body16, align, s.flex]}>{t.savePin}</Text>
                    <Switch value={draft.savePin} onValueChange={(savePin) => setDraft({ ...draft, savePin })}
                      trackColor={{ true: color.orange, false: color.line }} thumbColor={color.white} />
                  </View>
                )}
              </View>
                </>
              )}
              {step === 4 && (
                <>
                  <Text style={[s.stepHead, align]}>{t.stepDetails}</Text>
              {skipWhere && draft.member && (
                <View style={[s.card, row, s.between]}>
                  <Ionicons name="location-outline" size={20} color={color.navy} />
                  <View style={s.flex}>
                    <Text style={[s.label, align]}>{draft.member.name} · {draft.city}</Text>
                    <Text style={[s.muted, align]}>{validPin(draft.pin) ? t.wherePinSaved : t.wherePinNone}</Text>
                  </View>
                  <LinkBtn label={validPin(draft.pin) ? t.change : t.whereAddPin} onPress={() => { setWhereOpen(true); setStep(3); }} small />
                </View>
              )}
              <Field icon="create-outline" label={draft.place ? t.whatFromHere : t.details} value={draft.description} onChange={(description) => setDraft({ ...draft, description })} multiline error={error && !draft.description.trim() ? t.err_required : undefined} align={align} rtl={rtl} />
              <Attach items={draft.attachments} onChange={(attachments) => setDraft((current) => ({ ...current, attachments }))} t={t} rtl={rtl} align={align} />
              <View style={[s.card, { gap: 10 }]}>
                <View style={row}>
                  <Ionicons name="calendar-outline" size={20} color={color.navy} />
                  <Text style={[s.label, align]}>{isDelivery ? t.deliveryTitle : t.when}</Text>
                </View>
                {isDelivery && delivery ? (
                  <>
                    <Text style={[s.muted, align]}>{t.deliveryNote.replace("{cutoff}", cutoffLabel)}</Text>
                    {!draft.urgentDelivery && (
                      <>
                        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={[s.chipRow, rtl && s.rowRtl]}>
                          {deliveryChoices.map((day) => (
                            <Chip key={day.iso} label={day.label} on={draft.date === day.iso} onPress={() => { setError(""); setDraft({ ...draft, date: day.iso }); }} />
                          ))}
                        </ScrollView>
                        <View style={row}>
                          <Ionicons name="time-outline" size={20} color={color.navy} />
                          <Text style={[s.label, align]}>{t.deliveryWindow}</Text>
                        </View>
                        <View style={[s.wrap, rtl && s.rowRtl]}>
                          {delivery.windows.map((w) => (
                            <Chip key={w.id} label={windowText(w.id)} on={draft.window === w.id} onPress={() => { setError(""); setDraft({ ...draft, window: w.id }); }} />
                          ))}
                        </View>
                      </>
                    )}
                    <View style={[row, s.between]}>
                      <View style={[row, s.flex]}>
                        <Ionicons name="flash-outline" size={20} color={color.navy} />
                        <Text style={[s.label, align, s.flex]}>{t.urgentDelivery}</Text>
                      </View>
                      <Switch value={draft.urgentDelivery} onValueChange={(urgentDelivery) => setDraft({ ...draft, urgentDelivery })}
                        trackColor={{ true: color.orange, false: color.line }} thumbColor={color.white} />
                    </View>
                    <Text style={[s.muted, align]}>{t.urgentDeliveryHint}</Text>
                    {delivery.urgent_charge ? (
                      <Text style={[s.muted, align]}>{t.urgentDeliveryCharge + ": PKR " + String(delivery.urgent_charge)}</Text>
                    ) : null}
                  </>
                ) : (
                  <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={[s.chipRow, rtl && s.rowRtl]}>
                    <Chip label={t.asap} on={draft.date === null} onPress={() => setDraft({ ...draft, date: null })} />
                    {days.map((day) => (
                      <Chip key={day.iso} label={day.label} on={draft.date === day.iso} onPress={() => { setError(""); setDraft({ ...draft, date: day.iso }); }} />
                    ))}
                  </ScrollView>
                )}
                <View style={row}>
                  <Ionicons name="repeat-outline" size={20} color={color.navy} />
                  <Text style={[s.label, align]}>{t.repeat}</Text>
                </View>
                <View style={[s.wrap, rtl && s.rowRtl]}>
                  <Chip label={t.repeatOnce} on={draft.repeat === null} onPress={() => setDraft({ ...draft, repeat: null })} />
                  <Chip label={t.repeatWeekly} on={draft.repeat === "weekly"} onPress={() => setDraft({ ...draft, repeat: "weekly" })} />
                  <Chip label={t.repeatMonthly} on={draft.repeat === "monthly"} onPress={() => setDraft({ ...draft, repeat: "monthly" })} />
                </View>
                <Text style={[s.muted, align]}>{t.repeatHint}</Text>
              </View>
              {draft.place && (
                <View style={[s.card, { gap: 8 }]}>
                  <View style={[row, s.between]}>
                    <View style={[row, s.flex]}>
                      <Ionicons name="videocam-outline" size={20} color={color.navy} />
                      <Text style={[s.label, align, s.flex]}>{t.videoCall}</Text>
                    </View>
                    <Switch value={draft.videoCall} onValueChange={(videoCall) => setDraft({ ...draft, videoCall })}
                      trackColor={{ true: color.orange, false: color.line }} thumbColor={color.white} />
                  </View>
                  <Text style={[s.muted, align]}>{t.videoCallHint}</Text>
                </View>
              )}
              {!isDelivery && (
              <View style={[s.card, row, s.between]}>
                <View style={row}>
                  <Ionicons name="alarm-outline" size={20} color={color.navy} />
                  <Text style={s.label}>{t.urgent}</Text>
                </View>
                <Switch value={draft.urgent} onValueChange={(urgent) => setDraft({ ...draft, urgent })}
                  trackColor={{ true: color.orange, false: color.line }} thumbColor={color.white} />
              </View>
              )}
                </>
              )}
              <Notice text={error} rtl={rtl} />
            </View>
          </>
        )}

        {screen === "review" && draft.service && (
          <>
            <Header title={t.review} top={top} onBack={() => go("new")} rtl={rtl} align={align} />
            <View style={s.pad}>
              <View style={[s.card, row]}>
                <IconCircle icon={iconFor(draft.service.name)} tint={tintFor(categoryIndex(draft.service))} size={52} />
                <View style={s.flex}>
                  <Text style={[s.muted, align]}>{t.service}</Text>
                  <Text style={[s.cardTitle, align]}>{nameLabel(lang, draft.service.name)}</Text>
                </View>
              </View>
              <View style={s.card}>
                {draft.place && <Line icon="storefront-outline" label={t.from} value={[draft.place.name, draft.place.area].filter(Boolean).join(", ")} rtl={rtl} align={align} />}
                {draft.place && draft.videoCall && <Line icon="videocam-outline" label={t.videoCall} value={t.videoCallYes} rtl={rtl} align={align} />}
                <Line icon="person-outline" label={t.forWhom} value={draft.member ? draft.member.name : t.me} rtl={rtl} align={align} />
                <Line icon="location-outline" label={t.city} value={draft.city} rtl={rtl} align={align} />
                {validPin(draft.pin) && <Line icon="map-outline" label={t.pinTitle} value={t.pinSet} rtl={rtl} align={align} />}
                {isDelivery ? (
                  <Line icon="calendar-outline" label={t.deliveryTitle} value={draft.urgentDelivery ? t.urgentDelivery
                    : [draft.date ? dayLabelFor(draft.date) : "", windowText(draft.window)].filter(Boolean).join(" · ")} rtl={rtl} align={align} />
                ) : (
                  <Line icon="calendar-outline" label={t.when} value={draft.date ? (days.find((d) => d.iso === draft.date)?.label ?? draft.date) : t.asap} rtl={rtl} align={align} />
                )}
                {draft.repeat && <Line icon="repeat-outline" label={t.repeat} value={draft.repeat === "weekly" ? t.repeatWeekly : t.repeatMonthly} rtl={rtl} align={align} />}
                <Line icon="create-outline" label={t.details} value={draft.description} rtl={rtl} align={align} last={isDelivery || !draft.urgent} />
                {!isDelivery && draft.urgent && <Line icon="alarm-outline" label={t.urgent} value="✓" rtl={rtl} align={align} last />}
              </View>
              <Notice text={t.sendNote} icon="information-circle-outline" rtl={rtl} soft />
              <Notice text={error} rtl={rtl} />
            </View>
          </>
        )}

        {screen === "sent" && (
          <>
            <Header title={t.newRequest} top={top} rtl={rtl} align={align} />
            <View style={[s.pad, s.center, { paddingTop: 40 }]}>
              <View style={s.bigCheck}><Ionicons name="checkmark" size={56} color={color.white} /></View>
              <Text style={[s.h1, s.centerText]}>{t.sent}</Text>
              <Notice text={sentNote} rtl={rtl} />
              <Btn label={t.myRequests} icon="list-outline" onPress={openRequests} busy={busy} rtl={rtl} />
              <LinkBtn label={t.home} onPress={loadHome} />
            </View>
          </>
        )}

        {screen === "plan" && (
          <>
            <Header title={t.newRequest} top={top} onBack={() => go("home")} rtl={rtl} align={align} />
            <View style={[s.pad, s.center, { paddingTop: 32 }]}>
              <IconCircle icon="chatbubbles-outline" tint={tintFor(0)} size={96} />
              <Text style={[s.h1, s.centerText]}>{t.planTitle}</Text>
              <Text style={[s.body16, s.centerText]}>{t.planBody}</Text>
              <Btn label={t.askPlan} icon="logo-whatsapp" onPress={() => whatsapp(home?.wa_change_plan)} rtl={rtl} />
            </View>
          </>
        )}

        {screen === "requests" && (
          <>
            <Header title={t.myRequests} top={top} rtl={rtl} align={align} />
            <View style={s.pad}>
              <Seg rtl={rtl} value={reqSeg} onChange={(key) => (key === "repeat" ? openSchedules() : openRequests())}
                items={[{ key: "jobs", label: t.segJobs }, { key: "repeat", label: t.segRepeat }]} />
              <Notice text={error} rtl={rtl} />
              {orders.length === 0 && <Empty icon="file-tray-outline" text={t.noRequests} />}
              {orders.map((order) => (
                <OrderCard key={order.id} order={order} lang={lang} rtl={rtl} align={align} onPress={() => openDetail(order.id)} />
              ))}
              <Btn label={t.newRequest} icon="add" onPress={() => openNew()} busy={busy} rtl={rtl} />
            </View>
          </>
        )}

        {screen === "detail" && detail && (
          <>
            <Header title={detail.name} top={top} onBack={openRequests} rtl={rtl} align={align} />
            <View style={s.pad}>
              <View style={[s.card, row]}>
                <IconCircle icon={iconFor(detail.service)} tint={tintFor(1)} size={52} />
                <View style={s.flex}>
                  <Text style={[s.cardTitle, align]}>{detail.title || detail.name}</Text>
                  <Text style={[s.muted, align]}>{[nameLabel(lang, detail.service), detail.family_member, detail.city].filter(Boolean).join(" · ")}</Text>
                </View>
              </View>
              <View style={s.card}>
                <Line icon="pricetag-outline" label={t.reference} value={detail.name} rtl={rtl} align={align} />
                {detail.place ? <Line icon="storefront-outline" label={t.from} value={detail.place} rtl={rtl} align={align} /> : null}
                {detail.video_call ? <Line icon="videocam-outline" label={t.videoCall} value={t.videoCallYes} rtl={rtl} align={align} /> : null}
                {detail.repeat ? <Line icon="repeat-outline" label={t.repeat} value={detail.repeat === "weekly" ? t.repeatWeekly : t.repeatMonthly} rtl={rtl} align={align} /> : null}
                {detail.created_at && <Line icon="calendar-outline" label={t.requested} value={fmtDate(detail.created_at)} rtl={rtl} align={align} last={!detail.scheduled_date && !detail.urgent_delivery} />}
                {detail.scheduled_date && <Line icon="time-outline" label={t.scheduled} value={[fmtDate(detail.scheduled_date), windowText(detail.delivery_window)].filter(Boolean).join(" · ")} rtl={rtl} align={align} last={!detail.urgent_delivery} />}
                {detail.urgent_delivery ? (
                  <Line icon="flash-outline" label={t.urgentDelivery} rtl={rtl} align={align} last
                    value={detail.urgent_delivery === "accepted"
                      ? [t.urgentAccepted, detail.urgent_delivery_charge ? t.urgentDeliveryCharge + ": PKR " + String(detail.urgent_delivery_charge) : ""].filter(Boolean).join(" · ")
                      : detail.urgent_delivery === "declined" ? t.urgentDeclined : t.urgentRequested} />
                ) : null}
              </View>
              <View style={s.card}>
                <Text style={[s.section, align, { marginBottom: 6 }]}>{t.stepsTitle}</Text>
                <Steps state={detail.state} lang={lang} rtl={rtl} align={align} />
              </View>
              {detail.worker_name && (
                <View style={[s.card, row]}>
                  <IconCircle icon="person" tint={tintFor(2)} size={44} />
                  <View style={s.flex}>
                    <Text style={[s.muted, align]}>{t.helper}</Text>
                    <Text style={[s.cardTitle, align]}>{detail.worker_name}</Text>
                  </View>
                </View>
              )}
              {detail.latitude != null && detail.longitude != null && (
                <Btn label={t.viewMap} icon="map-outline" onPress={() => Linking.openURL(mapsLink({ lat: detail.latitude as number, lng: detail.longitude as number })).catch(() => {})} rtl={rtl} outline />
              )}
              {detail.description && (
                <View style={s.card}><Line icon="create-outline" label={t.details} value={detail.description} rtl={rtl} align={align} last /></View>
              )}
              {(detail.attachments ?? []).length > 0 && (
                <View style={[s.card, { gap: space.md }]}>
                  <Text style={[s.section, align]}>{t.attachTitle}</Text>
                  <View style={[s.wrap, rtl && s.rowRtl]}>
                    {(detail.attachments ?? []).filter((a) => a.kind === "photo").map((a) => (
                      <Image key={a.id} source={{ uri: API_BASE + a.url }} style={s.attachThumb} accessibilityLabel={a.name} />
                    ))}
                  </View>
                  {(detail.attachments ?? []).filter((a) => a.kind !== "photo").map((a) => (
                    <View key={a.id} style={row}>
                      <Ionicons name={a.kind === "voice" ? "mic-outline" : "document-text-outline"} size={20} color={color.navy} />
                      <Text style={[s.body16, align, s.flex]}>{a.kind === "voice" ? t.attachVoiceNote : a.name}</Text>
                    </View>
                  ))}
                </View>
              )}
              {detail.can_attach && (
                <View style={[s.card, { gap: space.md }]}>
                  <Text style={[s.section, align]}>{t.attachAdd}</Text>
                  <Attach items={adding} onChange={setAdding} t={t} rtl={rtl} align={align} />
                  {adding.length > 0 && <Btn label={t.attachAdd} icon="cloud-upload-outline" onPress={addToDetail} busy={busy} rtl={rtl} />}
                  <Notice text={error} rtl={rtl} />
                  <Notice text={info} icon="checkmark-circle-outline" rtl={rtl} soft />
                </View>
              )}
              {!detail.can_attach && <Notice text={info} icon="checkmark-circle-outline" rtl={rtl} soft />}
              {!detail.can_attach && <Notice text={error} rtl={rtl} />}
              {detail.can_reschedule && (
                <View style={[s.card, { gap: space.md }]}>
                  {!moving && <LinkBtn label={t.reschedule} onPress={startMove} />}
                  {moving && delivery && (
                    <>
                      <Text style={[s.section, align]}>{t.reschedule}</Text>
                      <Text style={[s.muted, align]}>{t.rescheduleHint.replace("{cutoff}", cutoffLabel)}</Text>
                      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={[s.chipRow, rtl && s.rowRtl]}>
                        {deliveryChoices.map((day) => (
                          <Chip key={day.iso} label={day.label} on={moving.date === day.iso} onPress={() => setMoving({ ...moving, date: day.iso })} />
                        ))}
                      </ScrollView>
                      <View style={[s.wrap, rtl && s.rowRtl]}>
                        {delivery.windows.map((w) => (
                          <Chip key={w.id} label={windowText(w.id)} on={moving.window === w.id} onPress={() => setMoving({ ...moving, window: w.id })} />
                        ))}
                      </View>
                      <Btn label={t.rescheduleSave} icon="checkmark" onPress={saveMove} busy={busy} rtl={rtl} outline />
                      <LinkBtn label={t.cancelNo} onPress={() => setMoving(null)} />
                    </>
                  )}
                </View>
              )}
              {detail.can_cancel && (
                <View style={[s.card, { gap: space.md }]}>
                  {!cancelAsk && <LinkBtn label={t.cancelRequest} onPress={() => { setError(""); setInfo(""); setCancelAsk(true); }} />}
                  {cancelAsk && (
                    <>
                      <Text style={[s.section, align]}>{t.cancelAsk}</Text>
                      <Text style={[s.muted, align]}>{t.cancelHint}</Text>
                      <Btn label={t.cancelYes} icon="close-circle-outline" onPress={cancelRequest} busy={busy} rtl={rtl} outline />
                      <LinkBtn label={t.cancelNo} onPress={() => setCancelAsk(false)} />
                    </>
                  )}
                </View>
              )}
              <Evidence label={t.proof} uri={detail.proof_image_url} waiting={t.checking} rtl={rtl} align={align} />
              <Evidence label={t.receipt} uri={detail.receipt_image_url} waiting={t.checking} rtl={rtl} align={align} />
              <Btn label={t.help} icon="logo-whatsapp" onPress={() => whatsapp(home?.wa_new_task)} rtl={rtl} outline />
            </View>
          </>
        )}

        {screen === "family" && home && (
          <>
            <Header title={t.family} top={top} rtl={rtl} align={align} />
            <View style={s.pad}>
              <Seg rtl={rtl} value={famSeg}
                onChange={(key) => (key === "occasions" ? openOccasions() : key === "places" ? openMyPlaces() : openFamily())}
                items={[{ key: "people", label: t.segPeople }, { key: "occasions", label: t.segOccasions }, { key: "places", label: t.segPlaces }]} />
              {home.family.length === 0 && <Empty icon="people-outline" text={t.noFamily} />}
              {home.household && !home.household.is_owner && (
                <Notice text={t.familyOf + " " + home.household.owner_name} icon="people-outline" rtl={rtl} soft />
              )}
              {home.family.map((member) => {
                const owner = !home.household || home.household.is_owner;
                const access = member.app_access ?? "none";
                return (
                  <View key={member.id} style={s.card}>
                    <View style={row}>
                      <View style={s.avatar}><Text style={s.avatarText}>{member.name.slice(0, 1).toUpperCase()}</Text></View>
                      <View style={s.flex}>
                        <Text style={[s.cardTitle, align]}>{member.name}</Text>
                        <Text style={[s.muted, align]}>{[member.relationship_label, member.city].filter(Boolean).join(" · ")}</Text>
                      </View>
                      {access !== "none" && (
                        <View style={[s.pill, { backgroundColor: access === "active" ? color.okSoft : color.orangeSoft }]}>
                          <Text style={[s.pillText, { color: access === "active" ? color.ok : color.navy }]}>{access === "active" ? t.usesApp : t.invited}</Text>
                        </View>
                      )}
                      {access === "none" && member.latitude != null && (
                        <View style={[s.pill, { backgroundColor: color.okSoft }]}><Text style={[s.pillText, { color: color.ok }]}>{t.pinSaved}</Text></View>
                      )}
                    </View>
                    {owner && access === "none" && invite?.id !== member.id && (
                      <LinkBtn small label={t.giveAccess} onPress={() => { setError(""); setInfo(""); setInvite({ id: member.id, email: "" }); }} />
                    )}
                    {owner && access !== "none" && (
                      <LinkBtn small label={t.removeAccess} onPress={() => removeAccess(member.id)} />
                    )}
                    {owner && invite?.id === member.id && (
                      <View style={{ marginTop: space.lg, gap: space.lg }}>
                        <Text style={[s.muted, align]}>{t.giveAccessHint}</Text>
                        <Field icon="mail-outline" label={t.theirEmail} value={invite.email} onChange={(email) => setInvite({ id: member.id, email })} keyboard="email-address" align={align} rtl={rtl} />
                        <Btn label={t.sendInvite} icon="paper-plane" onPress={sendInvite} busy={busy} rtl={rtl} />
                      </View>
                    )}
                  </View>
                );
              })}
              <Notice text={error} rtl={rtl} />
              <Notice text={info} icon="checkmark-circle-outline" rtl={rtl} soft />
              <Btn label={t.addFamily} icon="person-add-outline" onPress={openAddFamily} rtl={rtl} />
            </View>
          </>
        )}

        {screen === "addFamily" && (
          <>
            <Header title={t.addFamilyTitle} top={top} onBack={() => go("family")} rtl={rtl} align={align} />
            <View style={s.pad}>
              <Field icon="person-outline" label={t.memberName} value={member.name} onChange={(name) => setMember({ ...member, name })} align={align} rtl={rtl} />
              <Text style={[s.label, align]}>{t.relationship}</Text>
              <View style={[s.wrap, rtl && s.rowRtl]}>
                {RELATIONSHIPS.map((rel) => (
                  <Chip key={rel} label={t[`rel_${rel}` as keyof typeof t] as string} on={member.relationship === rel}
                    onPress={() => setMember({ ...member, relationship: rel })} />
                ))}
              </View>
              <Text style={[s.label, align]}>{t.city}</Text>
              <View style={[s.wrap, rtl && s.rowRtl]}>
                {cities.map((city) => (
                  <Chip key={city} label={city} icon="location-outline" on={member.city === city} onPress={() => setMember({ ...member, city })} />
                ))}
              </View>
              <Text style={[s.muted, align]}>{t.serviceArea}</Text>
              <Field icon="call-outline" label={t.memberPhone} value={member.phone} onChange={(phone) => setMember({ ...member, phone })} keyboard="phone-pad" align={align} rtl={rtl} placeholder="0300 1234567" />
              {(!home?.household || home.household.is_owner) && (
                <Field icon="mail-outline" label={t.memberEmail} value={member.email} onChange={(email) => setMember({ ...member, email })} keyboard="email-address" align={align} rtl={rtl} />
              )}
              <View style={[s.card, { gap: 10 }]}>
                <View style={row}>
                  <Ionicons name="map-outline" size={20} color={color.navy} />
                  <Text style={[s.label, align, s.flex]}>{t.pinTitle}</Text>
                  {validPin(member.pin) && <Ionicons name="checkmark-circle" size={20} color={color.ok} />}
                </View>
                <Text style={[s.muted, align]}>{t.pinHint}</Text>
                <PinPicker api={api} t={t} align={align} key={"m-" + (member.city || "none")} pin={member.pin} city={member.city} moveKey={0}
                  onChange={(pin) => setMember((current) => ({ ...current, pin }))} />
              </View>
              <View style={[s.card, { gap: 10 }]}>
                <View style={row}>
                  <Ionicons name="heart-outline" size={20} color={color.navy} />
                  <Text style={[s.label, align, s.flex]}>{t.careTitle}</Text>
                </View>
                <View style={[row, { alignItems: "flex-start" }]}>
                  <Ionicons name="lock-closed-outline" size={16} color={color.muted} style={{ marginTop: 2 }} />
                  <Text style={[s.muted, align, s.flex]}>{t.careHint}</Text>
                </View>
                <View style={[s.wrap, rtl && s.rowRtl]}>
                  {CARE_NEEDS.map((need) => {
                    const on = member.care.includes(need);
                    return (
                      <Chip key={need} label={t[`care_${need}` as keyof typeof t] as string} on={on}
                        onPress={() => setMember({ ...member, care: on ? member.care.filter((n) => n !== need) : [...member.care, need] })} />
                    );
                  })}
                </View>
                <Field icon="create-outline" label={t.careNotes} value={member.notes} onChange={(notes) => setMember({ ...member, notes })} multiline align={align} rtl={rtl} />
                {(member.care.length > 0 || member.notes.trim() !== "") && (
                  <View style={[row, s.between]}>
                    <Text style={[s.body16, align, s.flex]}>{t.careConsent}</Text>
                    <Switch value={member.consent} onValueChange={(consent) => setMember({ ...member, consent })}
                      trackColor={{ true: color.orange, false: color.line }} thumbColor={color.white} />
                  </View>
                )}
              </View>
              <Notice text={error} rtl={rtl} />
            </View>
          </>
        )}

        {screen === "profile" && profile && (
          <>
            <Header title={acct === "plan" ? t.yourPlan : acct === "details" ? t.account : acct === "numbers" ? t.otherNumbers : t.accountTab}
              top={top} onBack={acct === "main" ? undefined : () => { setError(""); setInfo(""); setAcct("main"); }} rtl={rtl} align={align} />
            <View style={s.pad}>
              {acct === "plan" && (
                <>
              <View style={[s.card, { gap: 6 }]}>
                <Text style={[s.section, align]}>{t.yourPlan}</Text>
                {profile.subscription ? (
                  <>
                    <Text style={[s.cardTitle, align]}>{profile.subscription.plan}</Text>
                    <Text style={[s.muted, align]}>{`${t.activitiesLeft}: ${profile.subscription.activities_remaining} (${profile.subscription.activities_used} ${t.activitiesUsed} ${profile.subscription.activities_included})`}</Text>
                    {profile.subscription.period_end && <Text style={[s.muted, align]}>{`${t.renews}: ${fmtDate(profile.subscription.period_end)}`}</Text>}
                  </>
                ) : (
                  <>
                    <Text style={[s.cardTitle, align]}>{t.noPlan}</Text>
                    {profile.free_activities > 0 && <Text style={[s.muted, align]}>{`${t.freeLeft}: ${profile.free_activities}`}</Text>}
                  </>
                )}
              </View>
              {profile.wallet.lines.length > 0 && (
              <View style={[s.card, { gap: 8 }]}>
                <View style={[row, s.between]}>
                  <View style={row}>
                    <Ionicons name="wallet-outline" size={22} color={color.navy} />
                    <Text style={[s.section, align]}>{t.wallet}</Text>
                  </View>
                  {profile.wallet.lines.length > 0
                    ? <Text style={s.cardTitle}>{`${profile.wallet.currency} ${profile.wallet.balance.toFixed(2)}`}</Text>
                    : <Tag icon="time-outline" text={t.soonTitle} soft />}
                </View>
                {profile.wallet.lines.map((line, i) => (
                  <View key={i} style={[row, s.between]}>
                    <Text style={[s.muted, align, s.flex]} numberOfLines={1}>
                      {[fmtDate(line.date), (t[`txn_${line.type}` as keyof typeof t] as string) ?? line.type, line.reference].filter(Boolean).join(" · ")}
                    </Text>
                    <Text style={[s.body16, { color: line.amount < 0 ? color.navy : color.ok }]}>
                      {`${line.amount > 0 ? "+" : ""}${line.amount.toFixed(2)}`}
                    </Text>
                  </View>
                ))}
              </View>
              )}
              {profile.pending_payment && (() => {
                const due = profile.pending_payment;
                const details = profile.payment;
                const only = details?.easypaisa && !details.bank ? "easypaisa" : details?.bank && !details.easypaisa ? "bank" : "";
                const method = pay.method || only;
                return (
                  <View style={[s.card, { gap: 10, borderColor: color.orange, borderWidth: 1 }]}>
                    <Text style={[s.section, align]}>{due.plan}</Text>
                    <Text style={[s.cardTitle, align]}>{due.currency} {due.amount.toLocaleString("en")}</Text>
                    {due.state === "awaiting" && details && (
                      <>
                        <Text style={[s.body16, align]}>{t.payHow}</Text>
                        <Line icon="pricetag-outline" label={t.payReference} value={due.reference} rtl={rtl} align={align} />
                        {details.easypaisa && details.bank && (
                          <View style={[s.wrap, rtl && s.rowRtl]}>
                            <Chip label="Easypaisa" on={method === "easypaisa"} onPress={() => setPay({ ...pay, method: "easypaisa" })} />
                            <Chip label={t.payBank} on={method === "bank"} onPress={() => setPay({ ...pay, method: "bank" })} />
                          </View>
                        )}
                        {method === "easypaisa" && details.easypaisa && (
                          <>
                            <Line icon="phone-portrait-outline" label="Easypaisa" value={details.easypaisa.number} rtl={rtl} align={align} />
                            <Line icon="person-outline" label={t.payAccountName} value={details.easypaisa.title} rtl={rtl} align={align} last />
                          </>
                        )}
                        {method === "bank" && details.bank && (
                          <>
                            <Line icon="business-outline" label={t.payBank} value={details.bank.bank} rtl={rtl} align={align} />
                            <Line icon="person-outline" label={t.payAccountName} value={details.bank.title} rtl={rtl} align={align} />
                            <Line icon="card-outline" label="IBAN" value={details.bank.iban} rtl={rtl} align={align} last />
                          </>
                        )}
                        <Field icon="receipt-outline" label={t.payTransaction} value={pay.ref} onChange={(ref) => setPay({ ...pay, ref })} align={align} rtl={rtl} hint={t.payTransactionHint} />
                        <Notice text={error} rtl={rtl} />
                        <Btn label={t.payDone} icon="checkmark" onPress={() => sendPaid(due.id, only)} busy={busy} rtl={rtl} />
                        <LinkBtn label={t.payCancel} onPress={() => cancelPayment(due.id)} small />
                      </>
                    )}
                    {due.state === "submitted" && (
                      <Notice text={t.payChecking} icon="time-outline" rtl={rtl} soft />
                    )}
                    {due.state === "rejected" && (
                      <Notice text={t.payRejected + (due.reject_reason ? " " + due.reject_reason : "")} rtl={rtl} />
                    )}
                  </View>
                );
              })()}
              <Text style={[s.section, align]}>{t.plans}</Text>
              {profile.plans.map((plan) => (
                <View key={plan.id} style={[s.card, { gap: 6 }]}>
                  <Text style={[s.cardTitle, align]}>{plan.name}</Text>
                  {plan.description ? <Text style={[s.muted, align]}>{plan.description}</Text> : null}
                  {plan.features.map((f) => (
                    <View key={f} style={row}>
                      <Ionicons name="checkmark-circle-outline" size={18} color={color.ok} />
                      <Text style={[s.body16, align, s.flex]}>{f}</Text>
                    </View>
                  ))}
                  <Text style={[s.label, align]}>
                    {plan.prices && plan.prices.length ? plan.prices.map((p) => `${p.currency} ${p.amount}`).join(" · ") : t.priceOnWhatsapp}
                  </Text>
                  {plan.credits ? <Text style={[s.muted, align]}>{plan.credits} {t.planCredits}</Text> : null}
                  {profile.payment?.ready && plan.prices && plan.prices.length > 0 && profile.household?.is_owner !== false
                    && profile.pending_payment?.state !== "submitted" && (
                    <Btn label={t.planChoose} icon="arrow-forward" onPress={() => choosePlan(plan.id)} busy={busy} rtl={rtl} outline />
                  )}
                  <LinkBtn label={t.askThisPlan} onPress={() => whatsapp(profile.wa_change_plan)} small />
                </View>
              ))}
                </>
              )}
              {acct === "details" && (
                <>
              <View style={[s.card, { gap: 12 }]}>
                <Text style={[s.section, align]}>{t.account}</Text>
                <Field icon="person-outline" label={t.fullName} value={profileForm.name} onChange={(name) => setProfileForm({ ...profileForm, name })} align={align} rtl={rtl} />
                <Field icon="logo-whatsapp" label={t.whatsapp} value={profileForm.phone} onChange={(phone) => setProfileForm({ ...profileForm, phone })} keyboard="phone-pad" align={align} rtl={rtl} hint={t.phoneHint} />
                <Line icon="mail-outline" label={t.email} value={profile.email} rtl={rtl} align={align} last />
                <Text style={[s.muted, align]}>{t.emailFixed}</Text>
                <Notice text={info} icon="checkmark-circle-outline" rtl={rtl} soft />
                <Notice text={error} rtl={rtl} />
                <Btn label={t.save} icon="checkmark" onPress={saveProfile} busy={busy} rtl={rtl} outline />
              </View>
                </>
              )}
              {acct === "numbers" && (
                <>
              {profile.household?.is_owner !== false && (
                <View style={[s.card, { gap: 12 }]}>
                  <Text style={[s.section, align]}>{t.otherNumbers}</Text>
                  <Text style={[s.muted, align]}>{t.otherNumbersHint}</Text>
                  {(profile.phones ?? []).map((row) => (
                    <View key={row.id} style={[s.between, rtl && s.rowRtl]}>
                      <Text style={s.dialCode}>{row.phone}</Text>
                      <LinkBtn label={t.removeSaved} onPress={() => removePhone(row.id)} small />
                    </View>
                  ))}
                  <PhoneInput label={t.addNumber} dial={extra.dial} onDial={(d) => setExtra({ ...extra, dial: d })} value={extra.phone} onChange={(phone) => setExtra({ ...extra, phone })} t={t} align={align} />
                  <Btn label={t.addNumber} icon="add" onPress={addPhone} busy={busy} rtl={rtl} outline />
                </View>
              )}
                </>
              )}
              {acct === "main" && (
                <>
                  <View style={[s.card, row]}>
                    <View style={s.avatar}><Text style={s.avatarText}>{(profile.name || "?").slice(0, 1).toUpperCase()}</Text></View>
                    <View style={s.flex}>
                      <Text style={[s.cardTitle, align]} numberOfLines={1}>{profile.name}</Text>
                      <Text style={[s.muted, align]} numberOfLines={1}>{profile.email}</Text>
                    </View>
                  </View>
                  {profile.pending_payment && profile.pending_payment.state !== "submitted" && (
                    <Pressable accessibilityRole="button" onPress={() => setAcct("plan")}>
                      <Notice text={t.payWaiting} icon="card-outline" rtl={rtl} />
                    </Pressable>
                  )}
                  <Text style={[s.sectionLabel, align]}>{t.grpPlan}</Text>
                  <View style={s.listCard}>
                    <Row first icon="ticket-outline" title={t.yourPlan}
                      sub={profile.subscription
                        ? `${profile.subscription.plan} · ${t.activitiesLeft}: ${profile.subscription.activities_remaining}`
                        : `${t.noPlan} · ${t.freeLeft}: ${profile.free_activities}`}
                      onPress={() => setAcct("plan")} rtl={rtl} align={align} />
                  </View>
                  <Text style={[s.sectionLabel, align]}>{t.grpYou}</Text>
                  <View style={s.listCard}>
                    <Row first icon="person-outline" title={t.account} sub={profile.phone || undefined} onPress={() => setAcct("details")} rtl={rtl} align={align} />
                    {profile.household?.is_owner !== false && (
                      <Row icon="call-outline" title={t.otherNumbers} onPress={() => setAcct("numbers")} rtl={rtl} align={align} />
                    )}
                    <Row icon="person-circle-outline" title={t.aboutTitle} onPress={openAbout} rtl={rtl} align={align} />
                  </View>
                  <Text style={[s.sectionLabel, align]}>{t.grpApp}</Text>
              <View style={[s.card, { gap: 10 }]}>
                <Text style={[s.section, align]}>{t.language}</Text>
                <LangSwitch lang={lang} onChange={setLang} />
              </View>
              <View style={[s.card, { gap: 8 }]}>
                <View style={[row, s.between]}>
                  <View style={[row, s.flex]}>
                    <Ionicons name="finger-print-outline" size={22} color={color.navy} />
                    <Text style={[s.section, align, s.flex]}>{t.appLock}</Text>
                  </View>
                  <Switch value={lockOn} onValueChange={toggleLock} accessibilityLabel={t.appLock}
                    trackColor={{ true: color.orange, false: color.line }} thumbColor={color.white} />
                </View>
                <Text style={[s.muted, align]}>{t.appLockHint}</Text>
              </View>
              <View style={s.listCard}>
                <Row first icon="play-circle-outline" title={t.tourReplay} onPress={() => setTour(true)} rtl={rtl} align={align} />
                <Row icon="logo-whatsapp" title={t.help} onPress={() => whatsapp(home?.wa_new_task ?? null)} rtl={rtl} align={align} />
              </View>
              <Btn label={t.signOut} icon="log-out-outline" onPress={signOut} rtl={rtl} outline />
              <LinkBtn label={t.deleteAccount} onPress={() => { setDeletePassword(""); go("deleteAccount"); }} small />
              <View style={s.brandFoot}>
                <Image source={logo} style={s.brandFootLogo} accessibilityLabel="Faizy logo" />
                <Text style={s.muted}>{t.tagline}</Text>
              </View>
                </>
              )}
            </View>
          </>
        )}

        {screen === "about" && about && (
          <>
            <Header title={t.aboutTitle} top={top} onBack={loadHome} rtl={rtl} align={align} />
            <View style={s.pad}>
              <Progress step={Math.round(about.progress / 20)} of={5} label={about.progress + "%"} rtl={rtl} />
              <Text style={[s.muted, align]}>{t.aboutWhy}</Text>
              {!about.rewarded && about.reward_credits > 0 && (
                <Notice text={t.aboutEarn + " " + about.reward_credits} icon="gift-outline" rtl={rtl} soft />
              )}
              <View style={[s.card, { gap: space.md }]}>
                <Text style={[s.label, align]}>{t.aboutLives}</Text>
                <View style={[s.wrap, rtl && s.rowRtl]}>
                  {LIVE_COUNTRIES.map(([code, name]) => (
                    <Chip key={code} label={name} on={picks.country === code} onPress={() => setPicks({ ...picks, country: code })} />
                  ))}
                </View>
                <Field icon="location-outline" label={t.aboutCity} value={picks.city} onChange={(city) => setPicks({ ...picks, city })} align={align} rtl={rtl} />
              </View>
              <View style={[s.card, { gap: space.md }]}>
                <Text style={[s.label, align]}>{t.aboutCares}</Text>
                <View style={[s.wrap, rtl && s.rowRtl]}>
                  {about.cares_for.map((o) => (
                    <Chip key={o.id} label={o.name} on={picks.cares.includes(o.id)} onPress={() => setPicks({ ...picks, cares: toggle(picks.cares, o.id) })} />
                  ))}
                </View>
              </View>
              <View style={[s.card, { gap: space.md }]}>
                <Text style={[s.label, align]}>{t.aboutMatters}</Text>
                <View style={[s.wrap, rtl && s.rowRtl]}>
                  {about.interests.map((o) => (
                    <Chip key={o.id} label={o.name} on={picks.interests.includes(o.id)} onPress={() => setPicks({ ...picks, interests: toggle(picks.interests, o.id) })} />
                  ))}
                </View>
              </View>
              <View style={[s.card, { gap: space.md }]}>
                <Text style={[s.label, align]}>{t.aboutWork}</Text>
                <View style={[s.wrap, rtl && s.rowRtl]}>
                  {about.professions.map((p) => (
                    <Chip key={p.code} label={p.name} on={picks.work === p.code} onPress={() => setPicks({ ...picks, work: p.code })} />
                  ))}
                </View>
              </View>
              <View style={[s.card, { gap: space.md }]}>
                <Text style={[s.label, align]}>{t.aboutProperty}</Text>
                <View style={[s.wrap, rtl && s.rowRtl]}>
                  <Chip label={t.yes} on={picks.property === "yes"} onPress={() => setPicks({ ...picks, property: "yes" })} />
                  <Chip label={t.no} on={picks.property === "no"} onPress={() => setPicks({ ...picks, property: "no" })} />
                </View>
              </View>
              {about.for_you.length > 0 && (
                <View style={[s.card, { gap: space.sm }]}>
                  <Text style={[s.section, align]}>{t.forYou}</Text>
                  {about.for_you.map((item) => (
                    <Pressable key={item.id} accessibilityRole="button" onPress={() => openNew()}>
                      <Text style={[s.cardTitle, align]}>{item.name}</Text>
                      {item.description ? <Text style={[s.muted, align]}>{item.description}</Text> : null}
                    </Pressable>
                  ))}
                </View>
              )}
              <Notice text={error} rtl={rtl} />
              <Notice text={info} icon="checkmark-circle-outline" rtl={rtl} soft />
            </View>
          </>
        )}

        {screen === "occasions" && home && (
          <>
            <Header title={t.family} top={top} rtl={rtl} align={align} />
            <View style={s.pad}>
              <Seg rtl={rtl} value={famSeg}
                onChange={(key) => (key === "occasions" ? openOccasions() : key === "places" ? openMyPlaces() : openFamily())}
                items={[{ key: "people", label: t.segPeople }, { key: "occasions", label: t.segOccasions }, { key: "places", label: t.segPlaces }]} />
              <Text style={[s.muted, align]}>{t.occIntro}</Text>
              <View style={[s.card, { gap: space.sm }]}>
                <View style={[s.between, rtl && s.rowRtl]}>
                  <View style={[row, s.flex]}>
                    <Ionicons name="notifications-outline" size={22} color={color.navy} />
                    <Text style={[s.section, align, s.flex]}>{t.occRemind}</Text>
                  </View>
                  {remindersAvailable && (
                    <Switch value={remindOn} onValueChange={toggleRemind} accessibilityLabel={t.occRemind}
                      trackColor={{ true: color.orange, false: color.line }} thumbColor={color.white} />
                  )}
                </View>
                <Text style={[s.muted, align]}>{remindersAvailable ? t.occRemindHint : t.occRemindWeb}</Text>
              </View>
              {occasions.length === 0 && !occasion.open && <Empty icon="gift-outline" text={t.occEmpty} />}
              {sortOccasions(occasions).map((item, i) => (
                <View key={item.id} style={[s.card, { gap: space.sm }]}>
                  <View style={row}>
                  <IconCircle icon={occasionIcon(item.kind)} tint={tintFor(i)} size={44} />
                  <View style={s.flex}>
                    <Text style={[s.cardTitle, align]} numberOfLines={1}>{item.name}</Text>
                    <Text style={[s.muted, align]} numberOfLines={1}>
                      {[t[("occ_" + item.kind) as keyof typeof t] as string, dayLabel(t, item.date)].join(" · ")}
                    </Text>
                    <Text style={[s.rowSub, align, { color: item.days_away <= 7 ? color.ok : color.muted }]}>{whenLabel(t, item.days_away)}</Text>
                  </View>
                  </View>
                  <View style={[row, { justifyContent: "space-between" }]}>
                    <LinkBtn small label={item.kind === "remembrance" ? t.occArrangeVisit : t.occArrangeGift} onPress={() => arrangeFor(item)} />
                    {item.can_remove && <LinkBtn small label={t.removeSaved} onPress={() => removeOccasion(item.id)} />}
                  </View>
                </View>
              ))}
              {!occasion.open && <Btn label={t.occAdd} icon="add" onPress={() => { setError(""); setInfo(""); setOccasion({ ...emptyOccasion, open: true }); }} rtl={rtl} />}
              {occasion.open && (
                <View style={[s.card, { gap: space.md }]}>
                  <Text style={[s.section, align]}>{t.occAdd}</Text>
                  <View style={[s.wrap, rtl && s.rowRtl]}>
                    {OCCASION_KINDS.map((kind) => (
                      <Chip key={kind} icon={occasionIcon(kind)} label={t[("occ_" + kind) as keyof typeof t] as string}
                        on={occasion.kind === kind} onPress={() => setOccasion({ ...occasion, kind })} />
                    ))}
                  </View>
                  {home.family.length > 0 && (
                    <>
                      <Text style={[s.label, align]}>{t.occWhose}</Text>
                      <View style={[s.wrap, rtl && s.rowRtl]}>
                        {home.family.map((member) => (
                          <Person key={member.id} name={member.name} on={occasion.memberId === member.id}
                            onPress={() => setOccasion(occasion.memberId === member.id
                              ? { ...occasion, memberId: null }
                              : { ...occasion, memberId: member.id, name: occasion.name.trim() ? occasion.name : member.name })} />
                        ))}
                      </View>
                    </>
                  )}
                  <Field icon="create-outline" label={t.occName} value={occasion.name} onChange={(name) => setOccasion({ ...occasion, name })}
                    hint={t.occNameHint} align={align} rtl={rtl} />
                  <Text style={[s.label, align]}>{t.occMonth}</Text>
                  <View style={[s.wrap, rtl && s.rowRtl]}>
                    {t.months.split(",").map((label, i) => (
                      <Chip key={label} label={label} on={occasion.month === i + 1} onPress={() => setOccasion({ ...occasion, month: i + 1 })} />
                    ))}
                  </View>
                  <Field icon="calendar-number-outline" label={t.occDay} value={occasion.day} keyboard="number-pad"
                    onChange={(day) => setOccasion({ ...occasion, day: day.replace(/\D/g, "").slice(0, 2) })}
                    hint={occasion.month ? "1 – " + daysIn(occasion.month) : undefined} align={align} rtl={rtl} />
                  <Btn label={t.occSave} icon="checkmark" onPress={saveOccasion} busy={busy} rtl={rtl} />
                  <LinkBtn label={t.cancel} onPress={() => setOccasion(emptyOccasion)} />
                </View>
              )}
              <Notice text={error} rtl={rtl} />
              <Notice text={info} icon="checkmark-circle-outline" rtl={rtl} soft />
            </View>
          </>
        )}

        {screen === "myPlaces" && home && about && (
          <>
            <Header title={t.family} top={top} rtl={rtl} align={align} />
            <View style={s.pad}>
              <Seg rtl={rtl} value={famSeg}
                onChange={(key) => (key === "occasions" ? openOccasions() : key === "places" ? openMyPlaces() : openFamily())}
                items={[{ key: "people", label: t.segPeople }, { key: "occasions", label: t.segOccasions }, { key: "places", label: t.segPlaces }]} />
              <View style={[s.card, { gap: space.md }]}>
                <Text style={[s.section, align]}>{t.myPlaces}</Text>
                <Text style={[s.muted, align]}>{t.myPlacesHint}</Text>
                {about.places.map((saved) => (
                  <View key={saved.id} style={row}>
                    <Ionicons name={saved.latitude != null ? "location" : "location-outline"} size={20} color={color.navy} />
                    <View style={s.flex}>
                      <Text style={[s.cardTitle, align]}>{saved.name}</Text>
                      <Text style={[s.muted, align]}>{[t[("kind_" + saved.kind) as keyof typeof t] as string, saved.locality, saved.city].filter(Boolean).join(" · ")}</Text>
                    </View>
                    <LinkBtn small label={t.removeSaved} onPress={() => removePlace(saved.id)} />
                  </View>
                ))}
                {!place.open && <Btn outline label={t.addPlace} icon="add" onPress={() => setPlace({ ...emptyPlace, open: true })} rtl={rtl} />}
                {place.open && (
                  <View style={{ gap: space.md }}>
                    <View style={[s.wrap, rtl && s.rowRtl]}>
                      {(["grave", "property", "home", "other"] as const).map((kind) => (
                        <Chip key={kind} label={t[("kind_" + kind) as keyof typeof t] as string} on={place.kind === kind} onPress={() => setPlace({ ...place, kind })} />
                      ))}
                    </View>
                    <Field icon="bookmark-outline" label={t.placeName} value={place.name} onChange={(name) => setPlace({ ...place, name })} align={align} rtl={rtl} />
                    <Field icon="navigate-outline" label={t.placeLocality} value={place.locality} onChange={(locality) => setPlace({ ...place, locality })} align={align} rtl={rtl} />
                    <Field icon="create-outline" label={t.placeNotes} value={place.notes} onChange={(notes) => setPlace({ ...place, notes })} multiline align={align} rtl={rtl} />
                    <Text style={[s.label, align]}>{t.pinTitle}</Text>
                    <PinPicker api={api} t={t} align={align} key="saved-place" pin={place.pin} city="Karachi" moveKey={0}
                      onChange={(pin) => setPlace((current) => ({ ...current, pin }))} />
                    <Btn label={t.savePlace} icon="checkmark" onPress={savePlace} busy={busy} rtl={rtl} />
                  </View>
                )}
              </View>
              <Notice text={error} rtl={rtl} />
              <Notice text={info} icon="checkmark-circle-outline" rtl={rtl} soft />
            </View>
          </>
        )}

        {screen === "deleteAccount" && (
          <>
            <Header title={t.deleteTitle} top={top} onBack={() => openProfile()} rtl={rtl} align={align} />
            <View style={s.pad}>
              <View style={[s.card, { gap: 10 }]}>
                <Ionicons name="warning-outline" size={28} color={color.navy} />
                <Text style={[s.body16, align]}>{t.deleteBody}</Text>
              </View>
              <Field icon="lock-closed-outline" label={t.password} value={deletePassword} onChange={setDeletePassword} secure align={align} rtl={rtl} />
              <Notice text={error} rtl={rtl} />
              <Btn label={t.deleteConfirm} icon="trash-outline" onPress={deleteAccount} busy={busy} rtl={rtl} outline />
            </View>
          </>
        )}

        {busy && !home && <ActivityIndicator color={color.navy} style={{ marginTop: 16 }} />}
        </Animated.View>
      </ScrollView>

      {tour && home && <Tour lang={lang} onGo={tourGo} onDone={() => { endTour(); loadHome(); }} />}

      {/* One conversation for the whole app: mounted here, not on the Talk
          screen, so it keeps going while the customer moves around. */}
      {home && (
        <View style={screen === "talk" ? s.talkDock : undefined}>
          <Assistant key={talkEnglish ? "en" : "ur"} api={api} t={t} lang={talkEnglish ? "en" : "ur"} context={context}
            compact={screen !== "talk"} where={screen} onReturn={() => setScreen("talk")} onOpenScreen={assistantOpen}
            onFillRequest={assistantFill} onNoteWish={assistantWish} onError={(code) => setError(errorText(t, code))} />
        </View>
      )}

      {actionBar && <View style={[s.actionBar, { paddingBottom: 12 + insets.bottom }]}>{actionBar}</View>}

      {tabs && (
        <View style={[s.tabs, rtl && s.rowRtl, { paddingBottom: insets.bottom }]}>
          <Tab icon="home" label={t.home} on={screen === "home"} onPress={loadHome} />
          <Tab icon="list" label={t.requests} on={requestsTab} onPress={openRequests} tour="tab_requests" />
          <Tab icon="people" label={t.family} on={familyTab} onPress={openFamily} tour="tab_family" />
          <Tab icon="storefront" label={t.shopsTab} on={screen === "places"} onPress={() => openPlaces()} />
          <Tab icon="person-circle" label={t.accountTab} on={screen === "profile"} onPress={() => openProfile()} tour="tab_profile" />
        </View>
      )}
    </View>
  );
}

type Align = { textAlign: "left" | "right"; writingDirection: "ltr" | "rtl" };

function memberPin(member: FamilyMember | null): LatLng | null {
  if (!member || member.latitude == null || member.longitude == null) return null;
  return { lat: member.latitude, lng: member.longitude };
}

function Header({ title, top, onBack, rtl, align }: { title: string; top: number; onBack?: () => void; rtl: boolean; align: Align }) {
  return (
    <View style={[s.header, { paddingTop: top + 12 }]}>
      <View style={[s.row, rtl && s.rowRtl]}>
        {onBack && <IconBtn icon={rtl ? "arrow-forward" : "arrow-back"} label="Back" onPress={onBack} light />}
        <Text style={[s.headerTitle, align, s.flex]} numberOfLines={1}>{title}</Text>
      </View>
    </View>
  );
}

function IconBtn({ icon, label, onPress, light }: { icon: IconName; label: string; onPress: () => void; light?: boolean }) {
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={label} onPress={onPress}
      style={({ pressed }) => [s.iconBtn, light && s.iconBtnLight, pressed && s.pressed]}>
      <Ionicons name={icon} size={22} color={light ? color.white : color.navy} />
    </Pressable>
  );
}

function IconCircle({ icon, tint, size }: { icon: IconName; tint: string; size: number }) {
  return (
    <View style={{ width: size, height: size, borderRadius: size / 2, backgroundColor: tint, alignItems: "center", justifyContent: "center" }}>
      <Ionicons name={icon} size={Math.round(size * 0.46)} color={tint === color.white ? color.navy : inkFor(tint)} />
    </View>
  );
}

// The flag and country code sit inside the number field; tapping them opens the list.
function PhoneInput({ label, dial, onDial, value, onChange, t, align }: {
  label: string; dial: string; onDial: (iso: string) => void; value: string; onChange: (value: string) => void;
  t: (typeof strings)[Lang]; align: Align;
}) {
  const [open, setOpen] = useState(false);
  return (
    <View style={s.gapSmall}>
      <Text style={[s.label, align]}>{label}</Text>
      <View style={[s.inputWrap, open && s.inputFocus]}>
        <Pressable accessibilityRole="button" accessibilityLabel={t.dialCountry} onPress={() => setOpen(!open)} hitSlop={8}
          style={({ pressed }) => [s.dialBtn, pressed && s.pressed]}>
          <Text style={s.dialFlag}>{flag(dial)}</Text>
          <Text style={s.dialCode}>{dial ? "+" + (DIALS.find((d) => d.iso === dial)?.code ?? "") : t.dialOther}</Text>
          <Ionicons name={open ? "chevron-up" : "chevron-down"} size={16} color={color.muted} />
        </Pressable>
        <View style={s.dialDivider} />
        <TextInput accessibilityLabel={label} value={value} onChangeText={onChange}
          keyboardType="phone-pad" autoCapitalize="none" placeholder={dial ? "50 123 4567" : "+971 50 123 4567"}
          placeholderTextColor={color.muted} style={s.input} />
      </View>
      {open && (
        <View style={s.dialList}>
          {[...DIALS, { iso: OTHER, name: t.dialOther, code: "" }].map((d) => (
            <Pressable key={d.iso || "other"} accessibilityRole="button" onPress={() => { onDial(d.iso); setOpen(false); }}
              style={({ pressed }) => [s.dialItem, dial === d.iso && s.dialItemOn, pressed && s.pressed]}>
              <Text style={s.dialFlag}>{flag(d.iso)}</Text>
              <Text style={s.dialName}>{d.name}</Text>
              <Text style={s.dialCode}>{d.code ? "+" + d.code : ""}</Text>
            </Pressable>
          ))}
        </View>
      )}
      <Text style={[s.muted, align]}>{dial && value.trim() ? t.dialHint + " " + fullPhone(dial, value) : dial ? t.dialPick : t.phoneHint}</Text>
    </View>
  );
}

function Btn({ label, onPress, busy, icon, rtl, outline }: {
  label: string; onPress: () => void; busy?: boolean; icon?: IconName; rtl?: boolean; outline?: boolean;
}) {
  return (
    <Pressable accessibilityRole="button" disabled={busy} onPress={onPress}
      style={({ pressed }) => [s.btn, outline && s.btnOutline, rtl && s.rowRtl, (busy || pressed) && s.dim]}>
      {busy ? <ActivityIndicator color={color.navy} /> : (
        <>
          <Text style={s.btnText}>{label}</Text>
          {icon && <Ionicons name={icon} size={20} color={color.navy} />}
        </>
      )}
    </Pressable>
  );
}

function LinkBtn({ label, onPress, small }: { label: string; onPress: () => void; small?: boolean }) {
  return (
    <Pressable accessibilityRole="button" onPress={onPress} style={[s.link, small && s.linkSmall]}>
      <Text style={[s.linkText, small && s.linkTextSmall]}>{label}</Text>
    </Pressable>
  );
}

function Person({ name, on, onPress }: { name: string; on: boolean; onPress: () => void }) {
  return (
    <Pressable accessibilityRole="button" accessibilityState={{ selected: on }} onPress={onPress} style={[s.person, on && s.personOn]}>
      <View style={[s.avatarSmall, on && s.avatarSmallOn]}><Text style={[s.avatarSmallText, on && { color: color.navy }]}>{name.slice(0, 1).toUpperCase()}</Text></View>
      <Text style={[s.personText, on && { color: color.white }]}>{name}</Text>
    </Pressable>
  );
}

/** The app's list row: something on the left, a title, an optional second
 *  line, and an arrow. Used inside a `listCard`. */
function Row({ icon, left, title, sub, onPress, first, accent, rtl, align }: {
  icon?: IconName; left?: ReactNode; title: string; sub?: string; onPress: () => void;
  first?: boolean; accent?: boolean; rtl: boolean; align: Align;
}) {
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={sub ? `${title}, ${sub}` : title} onPress={onPress}
      style={({ pressed }) => [s.listRow, first && s.listRowFirst, s.row, rtl && s.rowRtl, pressed && s.pressed]}>
      {left ?? (icon ? <Ionicons name={icon} size={20} color={color.navy} /> : null)}
      <View style={s.flex}>
        <Text style={[s.rowTitle, align]} numberOfLines={sub ? 1 : 2}>{title}</Text>
        {sub ? <Text style={[s.rowSub, align]} numberOfLines={1}>{sub}</Text> : null}
      </View>
      <Ionicons name={rtl ? "chevron-back" : "chevron-forward"} size={18} color={accent ? color.orangeDeep : color.muted} />
    </Pressable>
  );
}

function Stat({ value, label, onPress }: { value: string; label: string; onPress: () => void }) {
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={`${label}: ${value}`} onPress={onPress}
      style={({ pressed }) => [s.stat, pressed && s.pressed]}>
      <Text style={s.statValue}>{value}</Text>
      <Text style={s.statLabel} numberOfLines={2}>{label}</Text>
    </Pressable>
  );
}

function Progress({ step, of, label, rtl }: { step: number; of: number; label: string; rtl: boolean }) {
  return (
    <View style={{ gap: 8 }} accessibilityRole="progressbar" accessibilityLabel={label}>
      <View style={[s.progress, rtl && s.rowRtl]}>
        {Array.from({ length: of }, (_, i) => <View key={i} style={[s.progressBit, i < step && s.progressOn]} />)}
      </View>
      <Text style={[s.rowSub, rtl && { textAlign: "right" }]}>{label}</Text>
    </View>
  );
}

function Tag({ icon, text, soft }: { icon: IconName; text: string; soft?: boolean }) {
  return (
    <View style={[s.tag, soft && s.tagSoft]}>
      <Ionicons name={icon} size={14} color={soft ? color.muted : color.navy} />
      <Text style={[s.tagText, soft && { color: color.muted }]}>{text}</Text>
    </View>
  );
}

function Chip({ label, on, onPress, icon }: { label: string; on: boolean; onPress: () => void; icon?: IconName }) {
  return (
    <Pressable accessibilityRole="checkbox" accessibilityState={{ checked: on }} onPress={onPress}
      style={({ pressed }) => [s.chip, on && s.chipOn, pressed && s.pressed]}>
      {on ? <Ionicons name="checkmark" size={16} color={color.white} /> : icon ? <Ionicons name={icon} size={16} color={color.navy} /> : null}
      <Text style={[s.chipText, on && s.chipTextOn]}>{label}</Text>
    </Pressable>
  );
}

/** Two or three views of one tab, side by side. */
function Seg({ items, value, onChange, rtl }: { items: { key: string; label: string }[]; value: string; onChange: (key: string) => void; rtl: boolean }) {
  return (
    <View style={[s.tabSeg, rtl && s.rowRtl]} accessibilityRole="tablist">
      {items.map((item) => (
        <Pressable key={item.key} accessibilityRole="tab" accessibilityState={{ selected: item.key === value }}
          onPress={() => { if (item.key !== value) onChange(item.key); }} style={[s.tabSegItem, item.key === value && s.tabSegItemOn]}>
          <Text style={[s.tabSegText, item.key === value && s.tabSegTextOn]} numberOfLines={1}>{item.label}</Text>
        </Pressable>
      ))}
    </View>
  );
}

function Tab({ icon, label, on, onPress, tour }: { icon: IconName; label: string; on: boolean; onPress: () => void; tour?: string }) {
  return (
    <Pressable ref={tour ? tourRef(tour) : undefined} collapsable={false} accessibilityRole="tab" accessibilityState={{ selected: on }} onPress={onPress} style={s.tab}>
      <View style={[s.tabMark, on && s.tabMarkOn]} />
      <Ionicons name={on ? icon : (`${icon}-outline` as IconName)} size={24} color={on ? color.navy : color.muted} />
      <Text style={[s.tabText, on && s.tabTextOn]}>{label}</Text>
    </Pressable>
  );
}

function Line({ icon, label, value, rtl, align, last }: { icon: IconName; label: string; value: string; rtl: boolean; align: Align; last?: boolean }) {
  return (
    <View style={[s.row, rtl && s.rowRtl, s.line, last && s.lineLast]}>
      <Ionicons name={icon} size={20} color={color.muted} style={{ alignSelf: "flex-start", marginTop: 2 }} />
      <View style={s.flex}>
        <Text style={[s.muted, align]}>{label}</Text>
        <Text style={[s.body16, align]}>{value}</Text>
      </View>
    </View>
  );
}

function OrderCard({ order, lang, rtl, align, onPress }: {
  order: OrderSummary; lang: Lang; rtl: boolean; align: Align; onPress: () => void;
}) {
  const tone = toneFor(order.state);
  return (
    <Pressable accessibilityRole="button" onPress={onPress} style={({ pressed }) => [s.card, s.row, rtl && s.rowRtl, pressed && s.pressed]}>
      <IconCircle icon={iconFor(order.service ?? order.title)} tint={tintFor(1)} size={44} />
      <View style={[s.flex, { gap: 4 }]}>
        <Text style={[s.cardTitle, align]} numberOfLines={1}>{order.title || order.name}</Text>
        <Text style={[s.muted, align]} numberOfLines={1}>{[order.name, fmtDate(order.created_at)].filter(Boolean).join(" · ")}</Text>
        <View style={[s.row, rtl && s.rowRtl, { gap: 8 }]}>
          <View style={[s.pill, { backgroundColor: tone.bg }]}><Text style={[s.pillText, { color: tone.fg }]}>{stateLabel(lang, order.state, order.state_label)}</Text></View>
          {order.family_member ? <Text style={s.muted} numberOfLines={1}>{order.family_member}</Text> : null}
        </View>
      </View>
      <Ionicons name={rtl ? "chevron-back" : "chevron-forward"} size={20} color={color.muted} />
    </Pressable>
  );
}

function Steps({ state, lang, rtl, align }: { state: string; lang: Lang; rtl: boolean; align: Align }) {
  if (state === "cancelled") {
    const tone = toneFor(state);
    return <View style={[s.pill, { backgroundColor: tone.bg, alignSelf: rtl ? "flex-end" : "flex-start" }]}><Text style={[s.pillText, { color: tone.fg }]}>{stateLabel(lang, state)}</Text></View>;
  }
  const current = Math.max(0, STEPS.indexOf(state as (typeof STEPS)[number]));
  return (
    <View>
      {STEPS.map((step, i) => {
        const done = i < current || state === "completed";
        const now = i === current && state !== "completed";
        return (
          <View key={step} style={[s.row, rtl && s.rowRtl, s.stepRow]}>
            <View style={s.stepRail}>
              <View style={[s.dot, done && s.dotDone, now && s.dotNow]}>
                {done && <Ionicons name="checkmark" size={14} color={color.white} />}
              </View>
              {i < STEPS.length - 1 && <View style={[s.rail, done && s.railDone]} />}
            </View>
            <Text style={[now ? s.stepNow : done ? s.stepDone : s.stepTodo, align, s.flex]}>{stateLabel(lang, step)}</Text>
          </View>
        );
      })}
    </View>
  );
}

function Evidence({ label, uri, waiting, rtl, align }: { label: string; uri: string | null; waiting: string; rtl: boolean; align: Align }) {
  return (
    <View style={s.card}>
      <Text style={[s.section, align, { marginBottom: 8 }]}>{label}</Text>
      {uri
        ? <Image source={{ uri: API_BASE + uri }} style={s.evidence} accessibilityLabel={label} />
        : (
          <View style={[s.row, rtl && s.rowRtl, s.waiting]}>
            <Ionicons name="shield-checkmark-outline" size={22} color={color.muted} />
            <Text style={[s.muted, align, s.flex]}>{waiting}</Text>
          </View>
        )}
    </View>
  );
}

function Empty({ icon, text }: { icon: IconName; text: string }) {
  return (
    <View style={[s.center, { paddingVertical: 28 }]}>
      <IconCircle icon={icon} tint={color.surface} size={72} />
      <Text style={[s.muted, s.centerText]}>{text}</Text>
    </View>
  );
}

function Notice({ text, icon, rtl, soft }: { text: string; icon?: IconName; rtl?: boolean; soft?: boolean }) {
  if (!text) return null;
  return (
    <View accessibilityRole="alert" style={[s.notice, soft && s.noticeSoft, s.row, rtl && s.rowRtl]}>
      <Ionicons name={icon ?? "alert-circle-outline"} size={20} color={color.navy} style={{ alignSelf: "flex-start" }} />
      <Text style={[s.noticeText, s.flex]}>{text}</Text>
    </View>
  );
}

function Field(props: {
  icon: IconName; label: string; value: string; onChange: (value: string) => void; align: Align; rtl: boolean;
  secure?: boolean; multiline?: boolean; keyboard?: "email-address" | "phone-pad" | "number-pad";
  hint?: string; placeholder?: string; error?: string;
}) {
  const plain = props.keyboard || props.secure;
  const [focused, setFocused] = useState(false);
  return (
    <View style={s.gapSmall}>
      {props.label ? <Text style={[s.label, props.align]}>{props.label}</Text> : null}
      <View style={[s.inputWrap, props.multiline && s.inputWrapTall, props.rtl && !plain && s.rowRtl, focused && s.inputFocus, props.error ? s.inputError : null]}>
        <Ionicons name={props.icon} size={20} color={color.muted} style={props.multiline ? { marginTop: 14 } : undefined} />
        <TextInput
          accessibilityLabel={props.label || props.placeholder}
          value={props.value}
          onChangeText={props.onChange}
          secureTextEntry={props.secure}
          multiline={props.multiline}
          keyboardType={props.keyboard ?? "default"}
          autoCapitalize={plain ? "none" : "sentences"}
          placeholder={props.placeholder}
          placeholderTextColor={color.muted}
          onFocus={() => setFocused(true)}
          onBlur={() => setFocused(false)}
          style={[s.input, props.multiline && s.inputTall, plain ? null : props.align]}
        />
      </View>
      {props.error ? <Text style={[s.fieldError, props.align]} accessibilityLiveRegion="polite">{props.error}</Text> : null}
      {props.hint ? <Text style={[s.muted, props.align]}>{props.hint}</Text> : null}
    </View>
  );
}

function LangSwitch({ lang, onChange, dark, mini }: { lang: Lang; onChange: (lang: Lang) => void; dark?: boolean; mini?: boolean }) {
  const options: [Lang, string][] = mini ? [["en", "EN"], ["ur", "اردو"], ["ro", "Roman"]] : [["en", "English"], ["ur", "اردو"], ["ro", "Roman Urdu"]];
  return (
    <View style={[s.seg, dark && s.segDark]} accessibilityRole="tablist">
      {options.map(([code, label]) => {
        const on = lang === code;
        return (
          <Pressable key={code} accessibilityRole="tab" accessibilityState={{ selected: on }}
            onPress={() => onChange(code)} hitSlop={mini ? { top: (touch - 36) / 2 + 2, bottom: (touch - 36) / 2 + 2 } : undefined}
            accessibilityLabel={code === "en" ? "English" : code === "ur" ? "اردو" : "Roman Urdu"}
            style={[s.segItem, mini && s.segItemMini, on && (dark ? s.segOnDark : s.segOn)]}>
            <Text numberOfLines={1} adjustsFontSizeToFit minimumFontScale={0.7}
              style={[s.segText, mini && s.segTextMini, dark && s.segTextDark, on && (dark ? s.segTextOnDark : s.segTextOn)]}>{label}</Text>
          </Pressable>
        );
      })}
    </View>
  );
}

const shadow = {
  shadowColor: color.shadow, shadowOpacity: 0.06, shadowRadius: 10, shadowOffset: { width: 0, height: 4 }, elevation: 2,
};

const s = StyleSheet.create({
  // Home, version 2: the brand first. Navy and white lead; orange is the one main action.
  brandBar: { backgroundColor: color.navy, paddingHorizontal: 20, paddingBottom: 22, gap: 16, borderBottomLeftRadius: 28, borderBottomRightRadius: 28 },
  brandLogo: { width: 40, height: 40 },
  brandTag: { fontSize: type.caption, fontFamily: "Poppins_400Regular", color: color.onNavyMuted },
  brandAgent: { width: 76, height: 76, borderRadius: 38, borderWidth: 3, borderColor: color.orange, backgroundColor: color.white },
  brandLine: { fontSize: type.title, lineHeight: 27, fontFamily: "Poppins_700Bold", color: color.white },
  brandWord: { color: color.orange },
  talkCta: { minHeight: 60, borderRadius: 18, backgroundColor: color.orange, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 10 },
  talkCtaText: { fontSize: 17, fontFamily: "Poppins_700Bold", color: color.navy },
  talkCtaSub: { fontSize: type.caption, fontFamily: "Poppins_400Regular", color: color.onNavyMuted, textAlign: "center", marginTop: -8 },
  tileGrid: { flexDirection: "row", flexWrap: "wrap", gap: 10 },
  tile: { width: "31%", flexGrow: 1, minHeight: 98, borderRadius: radius.lg, borderWidth: 1, borderColor: color.line, backgroundColor: color.white, alignItems: "center", justifyContent: "center", gap: 8, padding: 8 },
  tileIcon: { width: 38, height: 38, borderRadius: 19, backgroundColor: color.navySoft, alignItems: "center", justifyContent: "center" },
  tileText: { fontSize: type.caption, lineHeight: 15, fontFamily: "Poppins_600SemiBold", color: color.navy, textAlign: "center" },
  cardCurrent: { borderWidth: 2, borderColor: color.navy },
  stepDot: { width: 36, height: 36, borderRadius: 18, backgroundColor: color.navySoft, alignItems: "center", justifyContent: "center" },
  stepDotOn: { backgroundColor: color.navy },
  stepDotText: { fontSize: type.input, fontFamily: "Poppins_700Bold", color: color.navy },
  attachThumb: { width: 84, height: 84, borderRadius: radius.md, backgroundColor: color.navySoft },
  creditRow: { paddingVertical: 12 },
  creditCount: { fontSize: type.title, fontFamily: "Poppins_700Bold", color: color.navy },
  brandFoot: { flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 10 },
  brandFootLogo: { width: 32, height: 32 },
  tabSeg: { flexDirection: "row", backgroundColor: color.navySoft, borderRadius: 14, padding: 4 },
  tabSegItem: { flex: 1, minHeight: touch, borderRadius: 10, alignItems: "center", justifyContent: "center", paddingHorizontal: 4 },
  tabSegItemOn: { backgroundColor: color.white },
  tabSegText: { fontSize: type.body, fontFamily: "Poppins_500Medium", color: color.muted, textAlign: "center" },
  tabSegTextOn: { fontFamily: "Poppins_600SemiBold", color: color.navy },
  chip: { flexDirection: "row", alignItems: "center", gap: 6, minHeight: 44, paddingHorizontal: 16, borderRadius: radius.md, backgroundColor: color.white, borderWidth: 1, borderColor: color.line },
  chipOn: { backgroundColor: color.navy, borderColor: color.navy },
  chipText: { fontSize: type.body, fontFamily: "Poppins_500Medium", color: color.navy },
  chipTextOn: { color: color.white },
  root: { flex: 1, backgroundColor: color.page },
  scroll: { paddingBottom: 24 },
  pad: { paddingHorizontal: 20, paddingTop: 20, gap: 20 },
  gapSmall: { gap: 8 },
  flex: { flex: 1 },
  center: { alignItems: "center", gap: 12 },
  centerText: { textAlign: "center" },
  row: { flexDirection: "row", alignItems: "center", gap: 12 },
  rowRtl: { flexDirection: "row-reverse" },
  between: { justifyContent: "space-between" },
  wrap: { flexDirection: "row", flexWrap: "wrap", gap: 12 },
  pressed: { opacity: 0.85, transform: [{ scale: 0.98 }] },

  hero: { backgroundColor: color.navy, paddingHorizontal: 20, paddingBottom: 32, gap: 12, alignItems: "stretch" },
  heroTitle: { fontSize: type.display, lineHeight: 36, fontFamily: "Poppins_700Bold", color: color.white },
  heroSub: { fontSize: type.body, lineHeight: 22, fontFamily: "Poppins_400Regular", color: color.onNavyMuted, marginTop: -8 },
  heroHello: { fontSize: type.small, fontFamily: "Poppins_400Regular", color: color.onNavyMuted },
  heroName: { fontSize: type.heading, lineHeight: 30, fontFamily: "Poppins_600SemiBold", color: color.white },
  logoRing: { alignSelf: "center", width: 112, height: 112, borderRadius: 56, backgroundColor: color.white, alignItems: "center", justifyContent: "center" },
  logoBig: { width: 96, height: 96 },
  logoRingSmall: { width: 52, height: 52, borderRadius: 26, backgroundColor: color.white, alignItems: "center", justifyContent: "center" },
  logoSmall: { width: 44, height: 44 },
  sheet: { marginTop: -20, marginHorizontal: 16, backgroundColor: color.white, borderRadius: radius.lg, padding: 20, gap: 12, borderWidth: 1, borderColor: color.line, ...shadow },

  header: { backgroundColor: color.navy, paddingHorizontal: 12, paddingBottom: 12 },
  headerTitle: { fontSize: type.title, lineHeight: 26, fontFamily: "Poppins_600SemiBold", color: color.white, paddingHorizontal: 8 },
  iconBtn: { width: 44, height: 44, borderRadius: radius.xl, alignItems: "center", justifyContent: "center" },
  iconBtnLight: { backgroundColor: "rgba(255,255,255,0.12)" },


  h1: { fontSize: type.display, lineHeight: 34, fontFamily: "Poppins_700Bold", color: color.navy },
  section: { fontSize: type.input, lineHeight: 24, fontFamily: "Poppins_600SemiBold", color: color.navy },
  sectionLabel: { fontSize: type.caption, letterSpacing: 0.6, textTransform: "uppercase", fontFamily: "Poppins_600SemiBold", color: color.muted },
  body16: { fontFamily: "Poppins_400Regular", fontSize: type.input, lineHeight: 25, color: color.navy },
  label: { fontSize: type.body, fontFamily: "Poppins_600SemiBold", color: color.navy },
  muted: { fontFamily: "Poppins_400Regular", fontSize: type.small, lineHeight: 20, color: color.muted },

  card: { backgroundColor: color.white, borderRadius: radius.lg, padding: 16, borderWidth: 1, borderColor: color.line, ...shadow },
  cardTitle: { fontSize: type.bodyLg, lineHeight: 22, fontFamily: "Poppins_600SemiBold", color: color.navy },



  person: { flexDirection: "row", alignItems: "center", gap: 8, minHeight: 48, paddingLeft: 6, paddingRight: 16, borderRadius: radius.md, backgroundColor: color.white, borderWidth: 1, borderColor: color.line },
  personOn: { backgroundColor: color.navy },
  personText: { fontSize: type.body, fontFamily: "Poppins_600SemiBold", color: color.navy },
  avatarSmall: { width: 36, height: 36, borderRadius: radius.xl, backgroundColor: color.orangeSoft, alignItems: "center", justifyContent: "center" },
  avatarSmallOn: { backgroundColor: color.orange },
  avatarSmallText: { fontSize: type.bodyLg, fontFamily: "Poppins_700Bold", color: color.navy },
  avatar: { width: 48, height: 48, borderRadius: radius.xl, backgroundColor: color.orangeSoft, alignItems: "center", justifyContent: "center" },
  avatarText: { fontSize: type.title, fontFamily: "Poppins_700Bold", color: color.navy },


  inputWrap: { flexDirection: "row", alignItems: "center", gap: 12, minHeight: 52, borderRadius: radius.md, backgroundColor: color.white, paddingHorizontal: 16, borderWidth: 1, borderColor: color.inputLine },
  inputWrapTall: { alignItems: "flex-start" },
  inputFocus: { borderColor: color.navy, borderWidth: 1.5 },
  inputError: { borderColor: color.danger, borderWidth: 1.5 },
  fieldError: { fontSize: type.small, lineHeight: 19, fontFamily: "Poppins_500Medium", color: color.danger },
  input: { flex: 1, fontFamily: "Poppins_400Regular", minHeight: 52, fontSize: type.input, color: color.navy },
  inputTall: { minHeight: 104, paddingTop: 16, textAlignVertical: "top" },

  btn: { minHeight: 52, borderRadius: radius.md, backgroundColor: color.orange, alignItems: "center", justifyContent: "center", paddingHorizontal: 24, flexDirection: "row", gap: 8, alignSelf: "stretch" },
  btnOutline: { backgroundColor: color.white, borderWidth: 1.5, borderColor: color.outline },
  btnText: { fontSize: type.bodyLg, fontFamily: "Poppins_600SemiBold", color: color.navy },
  dim: { opacity: 0.7 },
  link: { minHeight: 44, alignItems: "center", justifyContent: "center" },
  linkSmall: { minHeight: 36 },
  linkText: { fontSize: type.body, fontFamily: "Poppins_600SemiBold", color: color.navy, textDecorationLine: "underline" },
  linkTextSmall: { fontSize: type.small, textDecorationLine: "none", color: color.muted },

  aiPill: { flexDirection: "row", alignItems: "center", gap: 6, backgroundColor: color.orangeSoft, borderRadius: radius.pill, paddingHorizontal: 12, paddingVertical: 6 },
  aiPillText: { fontSize: type.caption, fontFamily: "Poppins_600SemiBold", color: color.navy },
  agentHalo: { width: 196, height: 196, borderRadius: 98, backgroundColor: "rgba(246,158,34,0.18)", alignItems: "center", justifyContent: "center" },
  agent: { width: 168, height: 168, borderRadius: 84, borderWidth: 4, borderColor: color.orange },
  agentBadge: { position: "absolute", right: 10, bottom: 10, width: 50, height: 50, borderRadius: 25, backgroundColor: color.white, alignItems: "center", justifyContent: "center", ...shadow },
  agentBadgeImg: { width: 42, height: 42 },

  pill: { borderRadius: radius.sm, paddingHorizontal: 8, paddingVertical: 2 },
  pillText: { fontSize: type.caption, fontFamily: "Poppins_600SemiBold" },

  line: { paddingVertical: 12, borderBottomWidth: 1, borderBottomColor: color.line },
  lineLast: { borderBottomWidth: 0 },

  stepRow: { alignItems: "stretch", gap: 12 },
  stepRail: { width: 24, alignItems: "center" },
  dot: { width: 24, height: 24, borderRadius: radius.md, borderWidth: 2, borderColor: color.line, backgroundColor: color.white, alignItems: "center", justifyContent: "center" },
  dotDone: { backgroundColor: color.navy, borderColor: color.navy },
  dotNow: { borderColor: color.orange, borderWidth: 6 },
  rail: { flex: 1, width: 2, minHeight: 16, backgroundColor: color.line },
  railDone: { backgroundColor: color.navy },
  stepDone: { fontSize: type.body, lineHeight: 24, fontFamily: "Poppins_500Medium", color: color.navy, paddingBottom: 16 },
  stepNow: { fontSize: type.bodyLg, lineHeight: 24, fontFamily: "Poppins_700Bold", color: color.navy, paddingBottom: 16 },
  stepTodo: { fontSize: type.body, lineHeight: 24, fontFamily: "Poppins_400Regular", color: color.muted, paddingBottom: 16 },

  evidence: { width: "100%", height: 200, borderRadius: radius.lg, backgroundColor: color.surface },
  waiting: { backgroundColor: color.surface, borderRadius: radius.lg, padding: 16 },
  bigCheck: { width: 104, height: 104, borderRadius: 52, backgroundColor: color.ok, alignItems: "center", justifyContent: "center", borderWidth: 8, borderColor: color.okSoft },

  notice: { backgroundColor: color.warnFill, borderRadius: radius.md, padding: 12, alignItems: "flex-start", borderWidth: 1, borderColor: color.warnLine },
  noticeSoft: { backgroundColor: color.infoFill, borderColor: color.infoLine },
  noticeText: { fontFamily: "Poppins_400Regular", color: color.navy, fontSize: type.body, lineHeight: 21 },

  seg: { flexDirection: "row", backgroundColor: color.surface, borderRadius: radius.md, padding: 3 },
  segDark: { backgroundColor: "rgba(255,255,255,0.10)" },
  segItem: { flex: 1, minHeight: 36, borderRadius: radius.sm, alignItems: "center", justifyContent: "center", paddingHorizontal: 6 },
  segOn: { backgroundColor: color.navy },
  segOnDark: { backgroundColor: color.white },
  segText: { fontSize: type.small, fontFamily: "Poppins_600SemiBold", color: color.navy },
  segTextDark: { color: color.onNavySoft },
  segTextOn: { color: color.white },
  segTextOnDark: { color: color.navy },

  talkDock: { paddingHorizontal: 20, paddingTop: 16, paddingBottom: 16, backgroundColor: color.white, borderTopWidth: 1, borderTopColor: color.line },
  actionBar: { paddingHorizontal: 20, paddingTop: 12, backgroundColor: color.white, borderTopWidth: 1, borderTopColor: color.line },
  homeBar: { backgroundColor: color.navy, paddingHorizontal: 20, paddingBottom: 24, gap: 12, borderBottomLeftRadius: 24, borderBottomRightRadius: 24, overflow: "hidden" },
  placesCard: { borderColor: color.peachLine, backgroundColor: color.peachPaper },
  placeImage: { width: 36, height: 36, borderRadius: radius.sm, backgroundColor: color.white },
  blobA: { position: "absolute", width: 230, height: 230, borderRadius: 115, backgroundColor: color.navyRaised, top: -100, right: -70 },
  blobB: { position: "absolute", width: 150, height: 150, borderRadius: 75, backgroundColor: color.navySunk, bottom: -80, left: -50 },
  heroCard: { backgroundColor: color.orange, borderRadius: radius.xl, padding: 20, gap: 12, shadowColor: color.orange, shadowOpacity: 0.35, shadowRadius: 14, shadowOffset: { width: 0, height: 8 }, elevation: 6 },
  heroCardTitle: { fontSize: type.heading, lineHeight: 30, fontFamily: "Poppins_700Bold", color: color.navy },
  heroCta: { flexDirection: "row", alignItems: "center", alignSelf: "flex-start", gap: 8, marginTop: 12, backgroundColor: color.navy, borderRadius: radius.pill, paddingHorizontal: 16, minHeight: 40 },
  heroCtaText: { fontSize: type.body, fontFamily: "Poppins_600SemiBold", color: color.white },
  heroPlus: { width: 64, height: 64, borderRadius: 32, backgroundColor: color.white, alignItems: "center", justifyContent: "center" },
  tipRow: { flexDirection: "row", gap: 12, paddingRight: 20 },
  tip: { width: 168, minHeight: 118, borderRadius: radius.xl, padding: 16, gap: 6 },
  tipKicker: { fontSize: type.micro, letterSpacing: 0.4, textTransform: "uppercase", fontFamily: "Poppins_600SemiBold" },
  tipTitle: { fontSize: type.bodyLg, lineHeight: 21, fontFamily: "Poppins_600SemiBold", color: color.navy },
  navRow: { paddingVertical: 16, gap: 12 },
  lockScreen: { backgroundColor: color.navy, alignItems: "center", justifyContent: "center", gap: 20, padding: 24 },
  lockTitle: { fontSize: type.heading, lineHeight: 30, fontFamily: "Poppins_600SemiBold", color: color.white },
  lockBtn: { flexDirection: "row", alignItems: "center", gap: 12, minHeight: 56, paddingHorizontal: 24, borderRadius: radius.lg, backgroundColor: color.orange },
  lockBtnText: { fontSize: type.input, fontFamily: "Poppins_600SemiBold", color: color.navy },
  langMini: { width: 148 },
  segItemMini: { minHeight: 36, paddingHorizontal: 2 },
  segTextMini: { fontSize: type.micro },
  duo: { flexDirection: "row", gap: 12 },
  duoTile: { flex: 1, minHeight: 156, borderRadius: radius.xl, padding: 16, gap: 6 },
  duoNavy: { backgroundColor: color.navy },
  duoPeach: { backgroundColor: color.peach },
  duoIcon: { width: 44, height: 44, borderRadius: radius.lg, backgroundColor: color.orange, alignItems: "center", justifyContent: "center", marginBottom: 6 },
  duoTitle: { fontSize: type.bodyLg, lineHeight: 21, fontFamily: "Poppins_600SemiBold", color: color.navy },
  duoSub: { fontSize: type.caption, lineHeight: 17, fontFamily: "Poppins_400Regular", color: color.peachInk },
  stats: { flexDirection: "row", alignItems: "stretch", paddingVertical: 16, paddingHorizontal: 6 },
  stat: { flex: 1, alignItems: "center", gap: 2, paddingHorizontal: 6 },
  statValue: { fontSize: type.heading, lineHeight: 28, fontFamily: "Poppins_700Bold", color: color.navy },
  statLabel: { fontSize: type.micro, lineHeight: 15, fontFamily: "Poppins_500Medium", color: color.muted, textAlign: "center" },
  statLine: { width: 1, backgroundColor: color.line },
  progress: { flexDirection: "row", gap: 6 },
  progressBit: { flex: 1, height: 6, borderRadius: 3, backgroundColor: color.track },
  progressOn: { backgroundColor: color.orange },
  stepHead: { fontSize: type.title, lineHeight: 28, fontFamily: "Poppins_600SemiBold", color: color.navy, marginTop: 2 },
  listRowFirst: { borderTopWidth: 0 },
  soonRow: { flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: 6 },
  soonLabel: { fontSize: type.micro, letterSpacing: 0.5, textTransform: "uppercase", fontFamily: "Poppins_600SemiBold", color: color.muted, marginRight: 2 },
  listCard: { backgroundColor: color.white, borderRadius: radius.lg, borderWidth: 1, borderColor: color.line, overflow: "hidden" },
  listHead: { paddingHorizontal: 16, minHeight: 44, backgroundColor: color.headFill },
  listTitle: { fontSize: type.small, fontFamily: "Poppins_600SemiBold", color: color.navy },
  listRow: { paddingHorizontal: 16, minHeight: 64, borderTopWidth: 1, borderTopColor: color.line, gap: 12 },
  rowTitle: { fontSize: type.body, lineHeight: 20, fontFamily: "Poppins_600SemiBold", color: color.navy },
  rowSub: { fontSize: type.caption, lineHeight: 17, fontFamily: "Poppins_400Regular", color: color.muted },
  rowIcon: { width: 32, height: 44, alignItems: "center", justifyContent: "center" },
  pickedRow: { padding: 12, borderColor: color.navy },
  catGrid: { flexDirection: "row", flexWrap: "wrap", gap: 12 },
  catTile: { flexBasis: "30%", flexGrow: 1, minHeight: 96, borderRadius: radius.lg, alignItems: "center", justifyContent: "center", gap: 8, padding: 12 },
  catTileOn: { backgroundColor: color.navy },
  catTileText: { fontSize: type.micro, lineHeight: 15, fontFamily: "Poppins_600SemiBold", color: color.navy, textAlign: "center" },
  chipRow: { flexDirection: "row", gap: 8, paddingRight: 20 },
  dialBtn: { flexDirection: "row", alignItems: "center", gap: 6, minHeight: 52 },
  dialDivider: { width: 1, height: 28, backgroundColor: color.inputLine },
  dialFlag: { fontSize: 20 },
  dialCode: { fontFamily: "Poppins_500Medium", fontSize: type.input, color: color.navy },
  dialName: { flex: 1, fontFamily: "Poppins_400Regular", fontSize: type.input, color: color.navy },
  dialList: { borderWidth: 1, borderColor: color.inputLine, borderRadius: radius.md, backgroundColor: color.white, overflow: "hidden" },
  dialItem: { flexDirection: "row", alignItems: "center", gap: 12, paddingHorizontal: 16, minHeight: 48 },
  dialItemOn: { backgroundColor: color.surface },
  tag: { flexDirection: "row", alignItems: "center", gap: 4, paddingHorizontal: 12, minHeight: 30, borderRadius: radius.pill, backgroundColor: color.tagFill },
  tagSoft: { backgroundColor: color.tagSoft },
  tagText: { fontSize: type.caption, fontFamily: "Poppins_500Medium", color: color.navy },
  tabs: { flexDirection: "row", borderTopWidth: 1, borderTopColor: color.line, backgroundColor: color.white },
  tab: { flex: 1, minHeight: 62, alignItems: "center", justifyContent: "center", gap: 2 },
  tabMark: { position: "absolute", top: 0, width: 36, height: 3, borderRadius: 2, backgroundColor: "transparent" },
  tabMarkOn: { backgroundColor: color.navy },
  tabText: { fontSize: type.caption, fontFamily: "Poppins_500Medium", color: color.muted },
  tabTextOn: { fontFamily: "Poppins_700Bold", color: color.navy },
});
