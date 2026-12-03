// node --test scripts/logic-test.ts
import assert from "node:assert/strict";
import { test } from "node:test";

import { assistantContext, FILLED_REPLY, resolveFill, showableLine } from "../src/assistantLogic.ts";
import { nameLabel, stateLabel } from "../src/catalog.ts";
import { mapsLink, PAKISTAN, startFor, validPin } from "../src/geo.ts";
import { errorText, strings } from "../src/i18n.ts";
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
