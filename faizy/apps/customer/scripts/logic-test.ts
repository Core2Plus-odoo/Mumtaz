// node --test scripts/logic-test.ts
import assert from "node:assert/strict";
import { test } from "node:test";

import { assistantContext, DELIVERY_REPLY, FILLED_REPLY, resolveFill, showableLine } from "../src/assistantLogic.ts";
import { addPending, clock, roomFor } from "../src/attach.ts";
import { nameLabel, stateLabel } from "../src/catalog.ts";
import { dayLabelFor, deliveryDays, hourLabel, slotBody, slotReady } from "../src/delivery.ts";
import { mapsLink, PAKISTAN, startFor, validPin } from "../src/geo.ts";
import { errorText, strings } from "../src/i18n.ts";
import {
  arrangeNote, dayLabel, dayMonth, occasionDate, reminderPlan, reminderText, soonest, sortOccasions, whenLabel,
} from "../src/occasions.ts";
import { fullPhone } from "../src/phone.ts";
import { countPlaces, filterPlaces, nextDays, noFilter, placeMapsLink, smartSearch } from "../src/places.ts";

const services = [
  { id: 1, name: "Medicines & Pharmacy", description: null },
  { id: 2, name: "Bills & Utilities", description: null },
  { id: 3, name: "Property Visits", description: null },
  { id: 4, name: "Eldercare Visits", description: null },
];
const family = [
  { id: 7, name: "Abbu", relationship: "father", relationship_label: "Father", city: "Karachi", fmb_id: "FMB-7" },
];
const base = { service_name: "medicines & pharmacy", for_whom: "abbu", city: " Karachi ", details: " daily medicine " };

test("fills a request for a known service and family member", () => {
  const r = resolveFill(base, services, family);
  assert.equal(r.ok, true);
  if (!r.ok) return;
  assert.equal(r.service.id, 1);
  assert.equal(r.member?.id, 7);
  assert.equal(r.city, "Karachi");
  assert.equal(r.details, "daily medicine");
  assert.equal(r.urgent, false);
  assert.equal(r.reply, FILLED_REPLY);
  assert.match(r.reply, /not sent/);
});

test("empty for_whom means the customer", () => {
  const r = resolveFill({ ...base, for_whom: "" }, services, family);
  assert.equal(r.ok && r.member, null);
});

test("an unknown family member is refused, not silently dropped", () => {
  const r = resolveFill({ ...base, for_whom: "Chacha" }, services, family);
  assert.equal(r.ok, false);
  assert.match(r.reply, /Abbu/);
});

test("an unknown service is refused and the real list is returned", () => {
  const r = resolveFill({ ...base, service_name: "Car wash" }, services, family);
  assert.equal(r.ok, false);
  assert.match(r.reply, /Medicines & Pharmacy/);
});

test("a partial name matching two services is refused", () => {
  assert.equal(resolveFill({ ...base, service_name: "visits" }, services, family).ok, false);
});

test("a partial name matching one service is accepted", () => {
  const r = resolveFill({ ...base, service_name: "pharmacy" }, services, family);
  assert.equal(r.ok && r.service.id, 1);
});

test("city and details are required", () => {
  assert.equal(resolveFill({ ...base, city: " " }, services, family).ok, false);
  assert.equal(resolveFill({ ...base, details: "" }, services, family).ok, false);
});

test("urgent only when the assistant says true", () => {
  const r = resolveFill({ ...base, urgent: true }, services, family);
  assert.equal(r.ok && r.urgent, true);
});

test("context carries names and relation, nothing else about the family", () => {
  const text = assistantContext("Ayesha", services, family, false);
  assert.match(text, /Ayesha/);
  // The relation goes with the name so the assistant does not guess who is who.
  assert.match(text, /Abbu, father/i);
  assert.doesNotMatch(text, /FMB-7|Karachi/i);
});

test("labels fall back to the ERP text", () => {
  assert.equal(nameLabel("en", "Medicines & Pharmacy"), "Medicines & Pharmacy");
  assert.notEqual(nameLabel("ur", "Medicines & Pharmacy"), "Medicines & Pharmacy");
  assert.equal(nameLabel("ur", "A New Service"), "A New Service");
  assert.equal(stateLabel("ro", "in_progress", "In Progress"), "Jaari hai");
  assert.equal(stateLabel("en", "on_hold", "On hold"), "On hold");
});

test("every language has every string, and none is empty", () => {
  const keys = Object.keys(strings.en);
  for (const lang of ["ur", "ro"] as const) {
    assert.deepEqual(Object.keys(strings[lang]).sort(), [...keys].sort());
    for (const key of keys) assert.ok((strings[lang] as Record<string, string>)[key].trim(), lang + "." + key);
  }
  assert.equal(errorText(strings.en, "no_such_code"), strings.en.err_server);
});

test("no price, amount or statistic in any string", () => {
  for (const lang of ["en", "ur", "ro"] as const) {
    for (const [key, value] of Object.entries(strings[lang])) {
      assert.doesNotMatch(value, /Rs\.?\s?\d|PKR|AED|\$\d|\d+\s?%/, lang + "." + key);
    }
  }
});

test("the map starts on the pin, else the city, else Pakistan", () => {
  assert.deepEqual(startFor({ lat: 24.9, lng: 67.1 }, "Lahore"), { center: { lat: 24.9, lng: 67.1 }, zoom: 17 });
  assert.equal(startFor(null, " karachi ").zoom, 12);
  assert.deepEqual(startFor(null, "Chitral"), { center: PAKISTAN, zoom: 5 });
});

test("pins must be real places", () => {
  assert.equal(validPin({ lat: 24.86, lng: 67.0 }), true);
  assert.equal(validPin({ lat: 0, lng: 0 }), false);
  assert.equal(validPin({ lat: 95, lng: 10 }), false);
  assert.equal(validPin(null), false);
  assert.equal(mapsLink({ lat: 24.8607, lng: 67.0011 }), "https://www.google.com/maps?q=24.8607000,67.0011000");
});

test("the places directory filters by word, occasion and kind", () => {
  const groups = [
    { service: { id: 1, name: "Famous Karachi Food", description: null }, places: [
      { id: 1, name: "Al-Hussaini Chicken Corn Soup", area: "North Nazimabad", city: "Karachi", speciality: "Chicken corn soup", occasions: ["winter"] },
      { id: 2, name: "Javed Nihari", area: "Federal B Area", city: "Karachi", speciality: "Nihari", occasions: ["winter"] },
    ] },
    { service: { id: 2, name: "Brands & Shopping", description: null }, places: [
      { id: 3, name: "Khaadi", area: null, city: "Karachi", speciality: "Clothes and fabric", occasions: ["eid", "winter"] },
      { id: 4, name: "Liberty Books", area: null, city: "Karachi", speciality: "Books and gifts", occasions: ["birthday"] },
    ] },
  ];
  assert.equal(countPlaces(filterPlaces(groups, noFilter)), 4);
  assert.deepEqual(filterPlaces(groups, { ...noFilter, q: "  SOUP nazimabad " }).map((g) => g.places.map((p) => p.id)), [[1]]);
  assert.deepEqual(filterPlaces(groups, { ...noFilter, occasion: "eid" }).map((g) => g.service.id), [2]);
  assert.equal(countPlaces(filterPlaces(groups, { ...noFilter, occasion: "winter", service: 1 })), 2);
  assert.equal(countPlaces(filterPlaces(groups, { ...noFilter, q: "shopping" })), 2, "a kind's name matches too");
  assert.equal(filterPlaces(groups, { ...noFilter, q: "zzz" }).length, 0);
});

test("a place links to Google Maps by pin, else by name", () => {
  const base = { id: 1, city: "Karachi", speciality: null, occasions: [] };
  assert.equal(placeMapsLink({ ...base, name: "Khaadi", area: "Any Karachi branch" }),
    "https://www.google.com/maps/search/?api=1&query=Khaadi%20Karachi");
  assert.equal(placeMapsLink({ ...base, name: "Mama Soup", area: "Saddar" }),
    "https://www.google.com/maps/search/?api=1&query=Mama%20Soup%20Saddar%20Karachi");
  assert.match(placeMapsLink({ ...base, name: "X", area: null, latitude: 24.9, longitude: 67.04 }), /query=24.9,67.04$/);
});

test("the When chips start tomorrow and cross a month end", () => {
  const days = nextDays(new Date(2026, 11, 30), 3);
  assert.deepEqual(days.map((d) => d.iso), ["2026-12-31", "2027-01-01", "2027-01-02"]);
  assert.equal(days[0].label, "Thu 31 Dec");
});

test("one search box finds services and shops", () => {
  const categories = [{ name: "Daily Life", services: [
    { id: 1, name: "Medicines & Pharmacy", description: "Monthly refill" }, { id: 2, name: "Bills & Utilities", description: null }] }];
  const groups = [{ service: { id: 9, name: "Famous Karachi Food", description: null }, places: [
    { id: 5, name: "Javed Nihari", area: "Federal B Area", city: "Karachi", speciality: "Nihari", occasions: [] },
    { id: 6, name: "Mama Soup", area: "Saddar", city: "Karachi", speciality: "Chicken corn soup", occasions: [] }] }];
  assert.deepEqual(smartSearch("", categories, groups), []);
  assert.deepEqual(smartSearch("med", categories, groups).map((h) => h.kind), ["service"]);
  assert.deepEqual(smartSearch("soup saddar", categories, groups).map((h) => (h.kind === "place" ? h.place.id : 0)), [6]);
  assert.equal(smartSearch("refill", categories, groups).length, 1, "descriptions match");
  assert.equal(smartSearch("dawai", categories, groups, (n) => (n.startsWith("Med") ? "Dawaiyan aur pharmacy" : n)).length, 1);
  const mixed = smartSearch("m", categories, groups);
  assert.equal(mixed[0].kind === "service" ? mixed[0].service.name : mixed[0].place.name, "Medicines & Pharmacy");
});

test("Hindi-script lines are not shown, Urdu and English are", () => {
  assert.equal(showableLine("\u0905\u091a\u094d\u091b\u093e, Synflex"), false);
  assert.equal(showableLine("\u0679\u06be\u06cc\u06a9 \u06c1\u06d2\u060c Synflex"), true);
  assert.equal(showableLine("Yaar mujhe dawai mangwani hai"), true);
});

test("the picked country code is added to a local number once", () => {
  assert.equal(fullPhone("AE", "050 123 4567"), "+971501234567");
  assert.equal(fullPhone("PK", "0300-1234567"), "+923001234567");
  assert.equal(fullPhone("GB", "7700 900123"), "+447700900123");
  assert.equal(fullPhone("AE", "+44 7700 900123"), "+447700900123", "a typed code wins");
  assert.equal(fullPhone("AE", "00971501234567"), "00971501234567");
  assert.equal(fullPhone("", "0501234567"), "0501234567", "Other adds nothing");
  assert.equal(fullPhone("AE", "  "), "");
});

const occ = (id: number, date: string, days_away: number, kind: "birthday" | "remembrance" = "birthday") => ({
  id, kind, name: "Ammi", date, next_date: null, days_away, family_member_id: null, family_member: null, can_remove: true,
});

test("an occasion needs a day that exists in its month", () => {
  assert.equal(occasionDate(12, 6), "2000-06-12");
  assert.equal(occasionDate(29, 2), "2000-02-29");
  assert.equal(occasionDate(30, 2), null);
  assert.equal(occasionDate(31, 4), null);
  assert.equal(occasionDate(0, 5), null);
  assert.equal(occasionDate(NaN, 5), null);
  assert.equal(occasionDate(5, 0), null);
  assert.deepEqual(dayMonth("1958-11-03"), { day: 3, month: 11 });
  assert.equal(dayMonth("soon"), null);
});

test("each occasion gets a reminder three days before and on the day, every year", () => {
  const plan = reminderPlan([occ(4, "1960-06-12", 40)]);
  assert.deepEqual(plan.map((r) => [r.key, r.lead, r.day, r.month]), [
    ["occasion-4-3", 3, 9, 6], ["occasion-4-0", 0, 12, 6],
  ]);
});

test("reminders cross a month or a year end, and a leap day falls back to 28 February", () => {
  assert.deepEqual(reminderPlan([occ(1, "2000-03-01", 5)]).map((r) => [r.day, r.month]), [[26, 2], [1, 3]]);
  assert.deepEqual(reminderPlan([occ(2, "1990-01-02", 5)]).map((r) => [r.day, r.month]), [[30, 12], [2, 1]]);
  assert.deepEqual(reminderPlan([occ(3, "2000-02-29", 5)]).map((r) => [r.day, r.month]), [[25, 2], [28, 2]]);
  assert.deepEqual(reminderPlan([{ ...occ(9, "bad", 5) }]), []);
});

test("the reminder says when, who and what in every language, and sells nothing", () => {
  for (const lang of ["en", "ur", "ro"] as const) {
    const t = strings[lang];
    assert.equal(t.months.split(",").length, 12);
    const early = reminderText(t, occ(1, "1960-06-12", 3, "remembrance"), 3);
    const today = reminderText(t, occ(1, "1960-06-12", 0, "remembrance"), 0);
    assert.ok(early.title.includes("Ammi") && early.title.includes("3"));
    assert.ok(today.title.startsWith(t.occToday));
    assert.ok(today.body.includes(t.occ_remembrance) && today.body.includes("12"));
    assert.doesNotMatch(early.title + early.body + today.body, /\{n\}/);
    // A day of remembrance never carries the gift line; a birthday with a gift service does.
    const gift = { id: 5, name: "Gifts to Relatives" };
    assert.ok(!reminderText(t, { ...occ(1, "1960-06-12", 3, "remembrance"), arrange: gift }, 3).body.includes(t.occTapGift));
    assert.ok(reminderText(t, { ...occ(1, "1960-06-12", 3), arrange: gift }, 3).body.endsWith(t.occTapGift));
    assert.ok(!reminderText(t, occ(1, "1960-06-12", 3), 3).body.includes(t.occTapGift));
    assert.ok(arrangeNote(t, occ(1, "1960-06-12", 3)).includes("Ammi"));
  }
  assert.equal(whenLabel(strings.en, 1), "Tomorrow");
  assert.equal(whenLabel(strings.en, 5), "In 5 days");
  assert.equal(dayLabel(strings.en, "1960-06-12"), "12 Jun");
});

test("the home screen mentions only an occasion within a week, soonest first", () => {
  const list = [occ(1, "2000-06-12", 30), occ(2, "2000-01-05", 4), occ(3, "2000-01-03", 2)];
  assert.deepEqual(sortOccasions(list).map((o) => o.id), [3, 2, 1]);
  assert.equal(soonest(list)?.id, 3);
  assert.equal(soonest([occ(1, "2000-06-12", 30)]), null);
  assert.equal(soonest([]), null);
});

test("a request takes at most five photos, one voice note and one file", () => {
  const item = (kind: "photo" | "voice" | "file", n: number) => ({ key: kind + n, kind, uri: "file:///x", name: "x", mime: "x" });
  let list = addPending([], [1, 2, 3, 4, 5, 6, 7].map((n) => item("photo", n)));
  assert.equal(list.length, 5);
  assert.equal(roomFor(list, "photo"), 0);
  list = addPending(list, [item("voice", 1), item("voice", 2), item("file", 1), item("file", 2)]);
  assert.deepEqual([roomFor(list, "voice"), roomFor(list, "file"), list.length], [0, 0, 7]);
  assert.equal(clock(18), "0:18");
  assert.equal(clock(125), "2:05");
});

test("every screen word exists in all three languages", () => {
  const keys = Object.keys(strings.en);
  for (const lang of ["ur", "ro"] as const) {
    assert.deepEqual(Object.keys(strings[lang]).filter((k) => !keys.includes(k)), []);
    assert.deepEqual(keys.filter((k) => !(k in strings[lang])), []);
  }
});

// ── Scheduled delivery (decision 76) ─────────────────────────────────────────
const rules = {
  timezone: "Asia/Karachi", cutoff_hour: 18, earliest_date: "2026-12-30", latest_date: "2027-01-02",
  windows: [
    { id: "early", label: "10am to 3pm", from_hour: 10, to_hour: 15 },
    { id: "late", label: "3pm to 9pm", from_hour: 15, to_hour: 21 },
  ],
  urgent_charge: null,
};

test("delivery days start on the server's earliest day and stop at its latest", () => {
  const days = deliveryDays(rules, 14);
  assert.deepEqual(days.map((d) => d.iso), ["2026-12-30", "2026-12-31", "2027-01-01", "2027-01-02"]);
  assert.equal(days[0].label, "Wed 30 Dec");
  assert.equal(days[2].label, "Fri 1 Jan");
  assert.deepEqual(deliveryDays({ ...rules, earliest_date: "soon" }, 14), []);
});

test("a delivery is ready only with a bookable day and a window, or as urgent", () => {
  assert.equal(slotReady(rules, { date: null, window: null, urgent: false }), false);
  assert.equal(slotReady(rules, { date: "2026-12-30", window: null, urgent: false }), false);
  assert.equal(slotReady(rules, { date: "2026-12-29", window: "early", urgent: false }), false, "before the earliest day");
  assert.equal(slotReady(rules, { date: "2027-01-03", window: "early", urgent: false }), false, "past the latest day");
  assert.equal(slotReady(rules, { date: "2026-12-30", window: "noon", urgent: false }), false, "not a window");
  assert.equal(slotReady(rules, { date: "2026-12-30", window: "late", urgent: false }), true);
  assert.equal(slotReady(rules, { date: null, window: null, urgent: true }), true);
});

test("the request body carries a slot or an urgent request, never both", () => {
  assert.deepEqual(slotBody({ date: "2026-12-30", window: "late", urgent: false }), { scheduled_date: "2026-12-30", delivery_window: "late" });
  assert.deepEqual(slotBody({ date: "2026-12-30", window: "late", urgent: true }), { urgent_delivery: true });
  assert.deepEqual(slotBody({ date: null, window: "late", urgent: false }), {});
});

test("hours and days read the way the customer reads them", () => {
  assert.deepEqual([0, 10, 12, 15, 18, 21].map(hourLabel), ["12am", "10am", "12pm", "3pm", "6pm", "9pm"]);
  assert.equal(dayLabelFor("2026-12-13"), "Sun 13 Dec");
  assert.equal(dayLabelFor("tomorrow"), "tomorrow");
});

test("the assistant is told a delivery still needs its day and time", () => {
  const withDelivery = [{ id: 1, name: "Medicines & Pharmacy", description: null, needs_delivery: true }, ...services.slice(1)];
  const filled = resolveFill(base, withDelivery, family);
  assert.equal(filled.ok && filled.reply, DELIVERY_REPLY);
  const visit = resolveFill({ ...base, service_name: "eldercare visits" }, withDelivery, family);
  assert.equal(visit.ok && visit.reply, FILLED_REPLY);
  const context = assistantContext("Ayesha", withDelivery, family, false);
  assert.match(context, /Delivery services \(booked for a day and a time from the next day, never instant[^\n]*: Medicines & Pharmacy$/m);
});

test("every language has the delivery wording", () => {
  for (const lang of ["en", "ur", "ro"] as const) {
    const t = strings[lang];
    for (const key of ["deliveryTitle", "deliveryNote", "deliveryChoose", "urgentDelivery", "urgentDeliveryHint", "rescheduleHint"] as const) {
      assert.ok(t[key].length > 0, lang + "." + key);
    }
    assert.match(t.deliveryNote, /\{cutoff\}/);
    assert.match(t.rescheduleHint, /\{cutoff\}/);
  }
  assert.notEqual(strings.ur.deliveryNote, strings.en.deliveryNote);
  assert.notEqual(strings.ro.deliveryNote, strings.en.deliveryNote);
});
