"""Words for the vendor portal in English, Urdu and Roman Urdu (decision §79).

Plain dictionaries rather than Odoo translations: the portal has to read the
same whatever languages the database has installed, and Roman Urdu is not a
language Odoo knows. The Urdu and Roman Urdu are a draft for Mashood to check.
"""

LANGS = (("en", "English"), ("ur", "اردو"), ("ro", "Roman Urdu"))
RTL = ("ur",)

EN = {
    "brand": "Faizy Partner", "jobs": "Jobs", "earnings": "Earnings", "sign_out": "Sign out",
    "no_access_title": "This account is not an active partner account",
    "no_access_body": "Partner access is given by the Faizy office after approval. "
                      "If you are a Faizy partner and see this, please contact the office.",
    "your_jobs": "Your jobs", "new_offers": "New offers", "no_new": "No new offers right now.",
    "go_ahead": "Approved: go ahead", "waiting": "Waiting for the office to approve your price",
    "checking": "Evidence being checked", "earlier": "Earlier jobs", "needed": "Needed",
    "what_needed": "What is needed", "needed_on": "Needed on", "area": "Area", "deliver_to": "Deliver to",
    "answer_by": "Answer by",
    "no_contact": "Faizy handles all contact with the customer. Please do not contact them directly.",
    "from_office": "From the office:", "you_reported": "You reported a problem:",
    "price_title": "Your price and when it will be ready", "price_sent": "Price sent, waiting for approval",
    "approved_price": "Approved price",
    "price_change": "If the price has to change, send the new price below. The job then waits for approval again.",
    "price": "Price", "when_ready": "When can it be ready?", "when_hint": "For example: ready by 12 noon on the day",
    "note_office": "Note for the office (optional)", "send_price": "Send price", "send_changed": "Send changed price",
    "mark_done": "Mark as complete", "photo": "Photo of the packed order or the bill", "note": "Note (optional)",
    "send_evidence": "Send evidence", "evidence_sent": "Evidence sent. The office is checking it.",
    "done_checked": "Completed and checked", "commission": "Faizy commission", "payable": "Payable to you",
    "payment": "Payment", "paid": "Paid", "unpaid": "Not paid yet",
    "you_declined": "You declined this job.", "offer_closed": "This offer closed without an answer.",
    "office_cancelled": "The office cancelled this job", "cannot": "Cannot do this job?", "reason": "Reason",
    "reason_hint": "For example: item out of stock", "decline": "Decline this job",
    "report": "Report a problem", "what_wrong": "What went wrong?", "send_office": "Send to the office",
    "back": "Back to jobs", "weekly": "Payments are made weekly by the Faizy office for jobs that are completed and checked.",
    "no_done": "No completed jobs yet.", "language": "Language",
    "st_offered": "New offer", "st_quoted": "Price to approve", "st_approved": "Approved",
    "st_done": "Evidence to check", "st_verified": "Completed", "st_declined": "Declined",
    "st_expired": "Offer expired", "st_cancelled": "Cancelled",
    "n_quote": "Price sent. The office will approve it before you start.", "n_decline": "Job declined.",
    "n_complete": "Sent. The office will check the evidence.", "n_problem": "Problem reported. The office will contact you.",
    "e_price_number": "Enter the price as a number.", "e_photo": "Add a photo as evidence.",
    "e_photo_big": "That photo is too large. Send one under 8 MB.", "e_photo_type": "That file is not a photo. Send a JPG or PNG.",
    "e_generic": "That could not be done. Please check and try again.",
}

UR = {
    "brand": "فیضی پارٹنر", "jobs": "کام", "earnings": "کمائی", "sign_out": "سائن آؤٹ",
    "no_access_title": "یہ اکاؤنٹ فعال پارٹنر اکاؤنٹ نہیں ہے",
    "no_access_body": "پارٹنر رسائی فیضی دفتر منظوری کے بعد دیتا ہے۔ اگر آپ فیضی کے پارٹنر ہیں اور یہ دیکھ رہے ہیں تو دفتر سے رابطہ کریں۔",
    "your_jobs": "آپ کے کام", "new_offers": "نئی پیشکشیں", "no_new": "ابھی کوئی نئی پیشکش نہیں۔",
    "go_ahead": "منظور: کام شروع کریں", "waiting": "دفتر آپ کی قیمت منظور کر رہا ہے",
    "checking": "ثبوت چیک ہو رہا ہے", "earlier": "پچھلے کام", "needed": "درکار",
    "what_needed": "کیا چاہیے", "needed_on": "کب چاہیے", "area": "علاقہ", "deliver_to": "پہنچانے کا پتا",
    "answer_by": "جواب کی آخری مہلت",
    "no_contact": "کسٹمر سے ہر رابطہ فیضی خود کرتا ہے۔ براہ کرم ان سے براہ راست رابطہ نہ کریں۔",
    "from_office": "دفتر کی طرف سے:", "you_reported": "آپ نے مسئلہ بتایا:",
    "price_title": "آپ کی قیمت اور کب تک تیار ہوگا", "price_sent": "قیمت بھیج دی گئی، منظوری کا انتظار ہے",
    "approved_price": "منظور شدہ قیمت",
    "price_change": "اگر قیمت بدلنی ہو تو نئی قیمت نیچے بھیجیں۔ پھر کام دوبارہ منظوری کا انتظار کرے گا۔",
    "price": "قیمت", "when_ready": "کب تک تیار ہو سکتا ہے؟", "when_hint": "مثلاً: اسی دن دوپہر 12 بجے تک تیار",
    "note_office": "دفتر کے لیے نوٹ (اختیاری)", "send_price": "قیمت بھیجیں", "send_changed": "بدلی ہوئی قیمت بھیجیں",
    "mark_done": "کام مکمل کریں", "photo": "پیک شدہ آرڈر یا بل کی تصویر", "note": "نوٹ (اختیاری)",
    "send_evidence": "ثبوت بھیجیں", "evidence_sent": "ثبوت بھیج دیا گیا۔ دفتر چیک کر رہا ہے۔",
    "done_checked": "مکمل اور چیک شدہ", "commission": "فیضی کمیشن", "payable": "آپ کو ملنے والی رقم",
    "payment": "ادائیگی", "paid": "ادا ہو گئی", "unpaid": "ابھی ادا نہیں ہوئی",
    "you_declined": "آپ نے یہ کام لینے سے انکار کیا۔", "offer_closed": "یہ پیشکش جواب کے بغیر بند ہو گئی۔",
    "office_cancelled": "دفتر نے یہ کام منسوخ کر دیا", "cannot": "یہ کام نہیں کر سکتے؟", "reason": "وجہ",
    "reason_hint": "مثلاً: چیز اسٹاک میں نہیں", "decline": "یہ کام نہ لیں",
    "report": "مسئلہ بتائیں", "what_wrong": "کیا مسئلہ ہوا؟", "send_office": "دفتر کو بھیجیں",
    "back": "کاموں پر واپس", "weekly": "مکمل اور چیک شدہ کاموں کی ادائیگی فیضی دفتر ہر ہفتے کرتا ہے۔",
    "no_done": "ابھی کوئی کام مکمل نہیں ہوا۔", "language": "زبان",
    "st_offered": "نئی پیشکش", "st_quoted": "قیمت منظوری میں", "st_approved": "منظور",
    "st_done": "ثبوت چیک میں", "st_verified": "مکمل", "st_declined": "انکار",
    "st_expired": "پیشکش ختم", "st_cancelled": "منسوخ",
    "n_quote": "قیمت بھیج دی گئی۔ دفتر کی منظوری کے بعد کام شروع کریں۔", "n_decline": "کام سے انکار درج ہو گیا۔",
    "n_complete": "بھیج دیا گیا۔ دفتر ثبوت چیک کرے گا۔", "n_problem": "مسئلہ درج ہو گیا۔ دفتر آپ سے رابطہ کرے گا۔",
    "e_price_number": "قیمت ہندسوں میں لکھیں۔", "e_photo": "ثبوت کے لیے تصویر لگائیں۔",
    "e_photo_big": "تصویر بہت بڑی ہے۔ 8 ایم بی سے چھوٹی بھیجیں۔", "e_photo_type": "یہ فائل تصویر نہیں ہے۔ JPG یا PNG بھیجیں۔",
    "e_generic": "یہ نہیں ہو سکا۔ براہ کرم دیکھ کر دوبارہ کوشش کریں۔",
}

RO = {
    "brand": "Faizy Partner", "jobs": "Kaam", "earnings": "Kamai", "sign_out": "Sign out",
    "no_access_title": "Yeh account active partner account nahi hai",
    "no_access_body": "Partner access Faizy office manzoori ke baad deta hai. Agar aap Faizy ke partner hain aur yeh dekh rahe hain to office se rabta karein.",
    "your_jobs": "Aap ke kaam", "new_offers": "Nayi offers", "no_new": "Abhi koi nayi offer nahi.",
    "go_ahead": "Manzoor: kaam shuru karein", "waiting": "Office aap ki qeemat manzoor kar raha hai",
    "checking": "Saboot check ho raha hai", "earlier": "Pichhle kaam", "needed": "Chahiye",
    "what_needed": "Kya chahiye", "needed_on": "Kab chahiye", "area": "Ilaqa", "deliver_to": "Pohnchane ka pata",
    "answer_by": "Jawab ki aakhri mohlat",
    "no_contact": "Customer se har rabta Faizy khud karta hai. Meharbani kar ke un se seedha rabta na karein.",
    "from_office": "Office ki taraf se:", "you_reported": "Aap ne masla bataya:",
    "price_title": "Aap ki qeemat aur kab tak tayyar hoga", "price_sent": "Qeemat bhej di gayi, manzoori ka intezar hai",
    "approved_price": "Manzoor shuda qeemat",
    "price_change": "Agar qeemat badalni ho to nayi qeemat neeche bhejein. Phir kaam dobara manzoori ka intezar karega.",
    "price": "Qeemat", "when_ready": "Kab tak tayyar ho sakta hai?", "when_hint": "Maslan: usi din dopahar 12 baje tak tayyar",
    "note_office": "Office ke liye note (ikhtiyari)", "send_price": "Qeemat bhejein", "send_changed": "Badli hui qeemat bhejein",
    "mark_done": "Kaam mukammal karein", "photo": "Pack shuda order ya bill ki tasveer", "note": "Note (ikhtiyari)",
    "send_evidence": "Saboot bhejein", "evidence_sent": "Saboot bhej diya gaya. Office check kar raha hai.",
    "done_checked": "Mukammal aur check shuda", "commission": "Faizy commission", "payable": "Aap ko milne wali raqam",
    "payment": "Adaigi", "paid": "Ada ho gayi", "unpaid": "Abhi ada nahi hui",
    "you_declined": "Aap ne yeh kaam lene se inkar kiya.", "offer_closed": "Yeh offer jawab ke baghair band ho gayi.",
    "office_cancelled": "Office ne yeh kaam cancel kar diya", "cannot": "Yeh kaam nahi kar sakte?", "reason": "Wajah",
    "reason_hint": "Maslan: cheez stock mein nahi", "decline": "Yeh kaam na lein",
    "report": "Masla batayein", "what_wrong": "Kya masla hua?", "send_office": "Office ko bhejein",
    "back": "Kaamon par wapas", "weekly": "Mukammal aur check shuda kaamon ki adaigi Faizy office har hafte karta hai.",
    "no_done": "Abhi koi kaam mukammal nahi hua.", "language": "Zaban",
    "st_offered": "Nayi offer", "st_quoted": "Qeemat manzoori mein", "st_approved": "Manzoor",
    "st_done": "Saboot check mein", "st_verified": "Mukammal", "st_declined": "Inkar",
    "st_expired": "Offer khatam", "st_cancelled": "Cancel",
    "n_quote": "Qeemat bhej di gayi. Office ki manzoori ke baad kaam shuru karein.", "n_decline": "Kaam se inkar darj ho gaya.",
    "n_complete": "Bhej diya gaya. Office saboot check karega.", "n_problem": "Masla darj ho gaya. Office aap se rabta karega.",
    "e_price_number": "Qeemat hindson mein likhein.", "e_photo": "Saboot ke liye tasveer lagayein.",
    "e_photo_big": "Tasveer bohat bari hai. 8 MB se chhoti bhejein.", "e_photo_type": "Yeh file tasveer nahi hai. JPG ya PNG bhejein.",
    "e_generic": "Yeh nahi ho saka. Meharbani kar ke dekh kar dobara koshish karein.",
}

WORDS = {"en": EN, "ur": UR, "ro": RO}


def words(lang):
    return WORDS.get(lang, EN)
