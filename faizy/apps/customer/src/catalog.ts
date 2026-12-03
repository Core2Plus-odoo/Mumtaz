// The ERP sends service, category and status names in English. The app shows
// them in the customer's language from this table and falls back to the ERP's
// own text for anything not listed (a service added later still appears).
// Requests are always sent by id, never by a translated name.
// Urdu and Roman Urdu wording is a draft pending Mashood's review.
import type { Lang } from "./i18n";

const names: Record<string, { ur: string; ro: string }> = {
  "Daily Life": { ur: "روزمرہ کے کام", ro: "Rozmarra ke kaam" },
  "Medicines & Pharmacy": { ur: "دوائیں اور فارمیسی", ro: "Dawaiyan aur pharmacy" },
  "Bills & Utilities": { ur: "بل اور یوٹیلیٹیز", ro: "Bills aur utilities" },
  "Grocery & Daily": { ur: "گروسری اور روزمرہ سامان", ro: "Grocery aur rozmarra saman" },
  "Maid & Cleaning": { ur: "ماسی اور صفائی", ro: "Maid aur safai" },
  "Family Care": { ur: "خاندان کی دیکھ بھال", ro: "Family ki dekh bhaal" },
  "Eldercare Visits": { ur: "بزرگوں کی خبر گیری", ro: "Buzurgon ki khabar geeri" },
  "Hospital Escort": { ur: "ہسپتال ساتھ جانا", ro: "Hospital saath jana" },
  "School Matters": { ur: "اسکول کے کام", ro: "School ke kaam" },
  "Companionship": { ur: "ساتھ اور بات چیت", ro: "Saath aur baat cheet" },
  "Documents": { ur: "دستاویزات", ro: "Documents" },
  "NADRA Renewal": { ur: "نادرا تجدید", ro: "NADRA renewal" },
  "Passport Services": { ur: "پاسپورٹ کے کام", ro: "Passport ke kaam" },
  "Attestation": { ur: "تصدیق (اٹیسٹیشن)", ro: "Attestation" },
  "FBR & Tax Filing": { ur: "ایف بی آر اور ٹیکس فائلنگ", ro: "FBR aur tax filing" },
  "Occasions": { ur: "خاص مواقع", ro: "Khaas mauqe" },
  "Eid Groceries & Hampers": { ur: "عید کا سامان اور تحائف", ro: "Eid ka saman aur hampers" },
  "Qurbani Arrangements": { ur: "قربانی کا انتظام", ro: "Qurbani ka intezam" },
  "Wedding Support": { ur: "شادی میں مدد", ro: "Shaadi mein madad" },
  "Gifts to Relatives": { ur: "رشتہ داروں کو تحائف", ro: "Rishtedaron ko tohfe" },
  "Property & Errands": { ur: "جائیداد اور دیگر کام", ro: "Property aur deegar kaam" },
  "Property Visits": { ur: "جائیداد کا معائنہ", ro: "Property ka muaina" },
  "Court & Legal Visits": { ur: "عدالت اور قانونی کام", ro: "Adalat aur qanooni kaam" },
  "Repairs & Vendors": { ur: "مرمت اور کاریگر", ro: "Marammat aur karigar" },
  "Pickup & Drop": { ur: "سامان لانا اور پہنچانا", ro: "Pickup aur drop" },
  "Karachi Favourites": { ur: "کراچی کی پسندیدہ دکانیں", ro: "Karachi ki pasandeeda dukanein" },
  "Famous Karachi Food": { ur: "کراچی کے مشہور کھانے", ro: "Karachi ke mashhoor khane" },
  "Mithai & Sweets": { ur: "مٹھائی", ro: "Mithai" },
  "Bakery & Cakes": { ur: "بیکری اور کیک", ro: "Bakery aur cake" },
  "Nimco & Dry Fruits": { ur: "نمکو اور خشک میوے", ro: "Nimco aur khushk mewe" },
  "Brands & Shopping": { ur: "برانڈز اور خریداری", ro: "Brands aur shopping" },
  "Flowers & Bouquets": { ur: "پھول اور گلدستے", ro: "Phool aur guldaste" },
  "Eid": { ur: "عید", ro: "Eid" },
  "Winter": { ur: "سردیاں", ro: "Sardiyan" },
  "Weddings": { ur: "شادیاں", ro: "Shaadiyan" },
  "Birthdays & Gifts": { ur: "سالگرہ اور تحائف", ro: "Saalgirah aur tohfe" },
  "Business & Money": { ur: "کاروبار اور مالی معاملات", ro: "Karobar aur maali muamlaat" },
  "Company Registration": { ur: "کمپنی رجسٹریشن", ro: "Company registration" },
  "NTN & Business Tax Registration": { ur: "این ٹی این اور ٹیکس رجسٹریشن", ro: "NTN aur tax registration" },
  "Bank & Account Errands": { ur: "بینک اور اکاؤنٹ کے کام", ro: "Bank aur account ke kaam" },
  "Power of Attorney": { ur: "مختار نامہ", ro: "Mukhtar nama (power of attorney)" },
  "Succession & Inheritance Papers": { ur: "وراثت کے کاغذات", ro: "Virasat ke kaghzaat" },
  "Property Purchase & Sale Papers": { ur: "جائیداد کی خرید و فروخت کے کاغذات", ro: "Property khareed o farokht ke kaghzaat" },
  "Investment Paperwork": { ur: "سرمایہ کاری کے کاغذات", ro: "Sarmaya kari ke kaghzaat" },
  "Other": { ur: "دیگر", ro: "Deegar" },
  "Emergency Response": { ur: "ہنگامی مدد", ro: "Emergency madad" },
  "Product Finder": { ur: "چیز ڈھونڈنا", ro: "Cheez dhoondna" },
};

const states: Record<string, { en: string; ur: string; ro: string }> = {
  pending: { en: "Received", ur: "موصول ہو گئی", ro: "Mil gayi" },
  assigned: { en: "Helper assigned", ur: "ہیلپر مقرر", ro: "Helper muqarrar" },
  scheduled: { en: "Scheduled", ur: "وقت طے", ro: "Waqt tay" },
  in_progress: { en: "In progress", ur: "جاری ہے", ro: "Jaari hai" },
  completed: { en: "Completed", ur: "مکمل", ro: "Mukammal" },
  cancelled: { en: "Cancelled", ur: "منسوخ", ro: "Mansookh" },
};

/** A service or category name in the customer's language. */
export function nameLabel(lang: Lang, name: string): string {
  if (lang === "en") return name;
  return names[name]?.[lang] ?? name;
}

/** An order status in the customer's language; the ERP's label if unknown. */
export function stateLabel(lang: Lang, state: string, fallback?: string | null): string {
  return states[state]?.[lang] ?? fallback ?? state;
}
