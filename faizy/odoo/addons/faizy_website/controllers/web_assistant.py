# flake8: noqa: E501
# Line length is not checked in this file: the Urdu answers below read badly when broken mid-phrase.
import logging

import requests

from odoo import http
from odoo.http import request

from .main import whatsapp_url

_logger = logging.getLogger(__name__)

# Words a visitor may type for a service, in English, Roman Urdu and Urdu.
# Only services that are active in the ERP are ever offered.
SERVICE_WORDS = {
    "med": ["medicine", "medicines", "pharmacy", "dawa", "dawai", "dawaiyan", "tablet", "دوا", "دوائی", "ادویات"],
    "groc": ["grocery", "groceries", "ration", "rashan", "sabzi", "راشن", "گروسری", "سودا"],
    "bills": ["bill", "bills", "utility", "bijli", "gas", "بل", "بجلی"],
    "maid": ["maid", "cleaning", "safai", "صفائی", "ماسی"],
    "elder": ["elder", "eldercare", "parents", "walid", "walida", "والدین", "بزرگ"],
    "hosp": ["hospital", "doctor", "checkup", "appointment", "ہسپتال", "ڈاکٹر"],
    "school": ["school", "fees", "اسکول", "فیس"],
    "nad": ["nadra", "cnic", "شناختی", "نادرا"],
    "pass": ["passport", "پاسپورٹ"],
    "attest": ["attestation", "attest", "تصدیق"],
    "fbr": ["fbr", "tax", "ٹیکس"],
    "eid": ["eid", "hamper", "عید"],
    "qurb": ["qurbani", "قربانی"],
    "wed": ["wedding", "shaadi", "shadi", "شادی"],
    "gift": ["gift", "gifts", "tohfa", "تحفہ", "تحفے"],
    "food_famous": ["food", "nihari", "biryani", "haleem", "khana", "restaurant", "کھانا", "نہاری", "بریانی"],
    "food_sweets": ["mithai", "sweets", "sweet", "مٹھائی"],
    "food_bakery": ["cake", "bakery", "کیک", "بیکری"],
    "food_nimco": ["nimco", "dry fruit", "dry fruits", "نمکو", "میوہ"],
    "shopping": ["shopping", "clothes", "brand", "kapray", "کپڑے", "شاپنگ"],
    "grave_visit": ["grave", "qabar", "qabristan", "قبر", "قبرستان"],
    "flowers": ["flower", "flowers", "bouquet", "phool", "پھول", "گلدستہ"],
    "prop": ["property", "plot", "flat", "makan", "پراپرٹی", "مکان"],
    "court": ["court", "legal", "lawyer", "عدالت", "وکیل"],
    "repair": ["repair", "plumber", "electrician", "ac", "mistri", "مرمت", "پلمبر", "الیکٹریشن"],
    "pickup": ["pickup", "pick up", "drop", "parcel", "courier", "پارسل"],
}


class FaizyWebAssistant(http.Controller):
    """The Faizy assistant for website visitors (decisions §64 and §65).

    Ready answers come first and cost nothing: they are built here from the
    ERP and matched in the visitor's browser. An AI conversation starts only
    when the visitor asks for one, typed by default and by voice on request.
    The page never holds a key or an agent id: this route checks the daily
    limits and asks ElevenLabs for one short-lived signed address. Each agent
    refuses conversations without one and has its own daily limit.
    """

    KEY_PARAM = "faizy.elevenlabs_api_key"
    SIGNED_URL = "https://api.elevenlabs.io/v1/convai/conversation/get-signed-url"
    # mode: (agent setting, throttle name, per visitor a day, all visitors a day)
    MODES = {
        "voice": ("faizy.elevenlabs_web_agent_id", "web_assistant", 3, 10),
        "text": ("faizy.elevenlabs_web_text_agent_id", "web_assistant_text", 6, 40),
    }

    @staticmethod
    def _limit(params, name, default):
        try:
            return max(0, int(params.get_param(name) or default))
        except ValueError:
            return default

    @staticmethod
    def _services(env):
        """The live service list, as the assistant is told it."""
        services = env["faizy.service"].sudo().search([("active", "=", True)], order="sequence, id")
        return ", ".join(services.mapped("name"))[:1500]

    # ── Ready answers (no AI, no cost) ──────────────────────────────────

    @staticmethod
    def _cities(env):
        params = env["ir.config_parameter"].sudo()
        served = [c.strip() for c in (params.get_param("faizy.service_cities") or "Karachi").split(",") if c.strip()]
        soon = params.get_param("faizy.coming_soon_cities")
        soon = "Lahore, Islamabad" if soon is None or soon is False else soon
        soon = [c.strip() for c in soon.split(",") if c.strip() and c.strip().lower() not in {s.lower() for s in served}]
        return served or ["Karachi"], soon

    def _ready_answers(self, env):
        """Questions the page can answer by itself. Every fact is read from the
        ERP or is one the website already states."""
        categories = env["faizy.service.category"].sudo().search([], order="sequence")
        # Shown one area at a time: a single paragraph of 37 services was
        # unreadable on a phone (decision §70).
        groups = [
            {"name": c.name, "items": c.service_ids.filtered("active").mapped("name")}
            for c in categories if c.service_ids.filtered("active")
        ]
        served, soon = self._cities(env)
        city, cities = served[0], " and ".join(served)
        soon_en = " %s %s coming soon." % (" and ".join(soon), "is" if len(soon) == 1 else "are") if soon else ""
        soon_ur = " %s جلد آ رہے ہیں۔" % " اور ".join(soon) if soon else ""
        domain = [("published", "=", True), ("service_id.active", "=", True), ("city", "in", served)]
        places = env["faizy.place"].sudo().search_count(domain)
        answers = [
            {"id": "what", "chip": True,
             "q": {"en": "What is Faizy?", "ur": "فیضی کیا ہے؟"},
             "keys": ["what is", "who are", "about", "faizy kya", "kya hai", "کیا ہے", "تعارف", "بارے"],
             "a": {"en": "Faizy looks after your family's everyday needs in %s when you cannot be there. You tell us "
                         "what they need. A Faizy, a person from our team, does it in person and sends you the receipt "
                         "and a photo, so you see it was done." % city,
                   "ur": "جب آپ خود موجود نہ ہوں تو فیضی %s میں آپ کے گھر والوں کے روزمرہ کام سنبھالتا ہے۔ آپ بتاتے ہیں "
                         "کہ انہیں کیا چاہیے۔ فیضی ٹیم کا ایک فرد خود جا کر وہ کام کرتا ہے اور آپ کو رسید اور تصویر "
                         "بھیجتا ہے، تاکہ آپ دیکھ سکیں کہ کام ہو گیا۔" % city}},
            {"id": "how", "chip": True,
             "q": {"en": "How does it work?", "ur": "یہ کیسے کام کرتا ہے؟"},
             "keys": ["how", "work", "process", "steps", "kaise", "kese", "tareeqa", "کیسے", "طریقہ"],
             "a": {"en": "Three steps:", "ur": "تین قدم:"},
             "numbered": True,
             "points": {"en": ["Tell Faizy on WhatsApp what your family needs.",
                               "The team confirms the price with you first.",
                               "A Faizy does it in %s and sends you the receipt and a photo." % city],
                        "ur": ["واٹس ایپ پر فیضی کو بتائیں کہ گھر والوں کو کیا چاہیے۔",
                               "ٹیم پہلے آپ سے قیمت کنفرم کرتی ہے۔",
                               "ایک فیضی %s میں کام کر کے آپ کو رسید اور تصویر بھیجتا ہے۔" % city]}},
            {"id": "services", "chip": True,
             "q": {"en": "What can Faizy do?", "ur": "فیضی کیا کیا کر سکتا ہے؟"},
             "keys": ["services", "service", "what can", "kya kya", "kaam", "list", "خدمات", "کام", "سروس"],
             "a": {"en": "Faizy helps in %d areas. Pick one to see what is in it." % len(groups),
                   "ur": "فیضی %d شعبوں میں مدد کرتا ہے۔ کوئی ایک چنیں۔" % len(groups)},
             "groups": groups},
            {"id": "price", "chip": True,
             "q": {"en": "How much does it cost?", "ur": "کتنے پیسے لگتے ہیں؟"},
             "keys": ["price", "cost", "charges", "fee", "fees", "how much", "kitne", "kitna", "paisa", "paise",
                      "qeemat", "rate", "plan", "plans", "قیمت", "پیسے", "کتنے", "چارجز", "پلان"],
             "a": {"en": "The Faizy team confirms the price with you on WhatsApp before anything is bought, so there "
                         "are no surprises. The plans are on the Plans page of this website.",
                   "ur": "فیضی ٹیم کچھ بھی خریدنے سے پہلے واٹس ایپ پر آپ سے قیمت کنفرم کرتی ہے، تاکہ بعد میں کوئی حیرانی "
                         "نہ ہو۔ پلانز اس ویب سائٹ کے Plans صفحے پر ہیں۔"}},
            {"id": "start", "chip": True,
             "q": {"en": "How do I start?", "ur": "میں کیسے شروع کروں؟"},
             "keys": ["start", "sign up", "signup", "register", "join", "account", "shuru", "شروع", "رجسٹر", "اکاؤنٹ"],
             "a": {"en": "Two easy ways:", "ur": "دو آسان طریقے:"},
             "points": {"en": ["Press Open WhatsApp below and tell the team what your family needs.",
                               "Or press Get started at the top to sign up."],
                        "ur": ["نیچے Open WhatsApp دبائیں اور ٹیم کو بتائیں کہ گھر والوں کو کیا چاہیے۔",
                               "یا اوپر Get started دبا کر سائن اپ کریں۔"]}},
            {"id": "city", "chip": False,
             "q": {"en": "Which cities?", "ur": "کن شہروں میں؟"},
             "keys": ["city", "cities", "where", "lahore", "islamabad", "karachi", "shehar", "شہر", "لاہور",
                      "اسلام آباد", "کراچی"],
             "a": {"en": "Faizy works in %s today.%s" % (cities, soon_en),
                   "ur": "فیضی آج %s میں کام کرتا ہے۔%s" % (" اور ".join(served), soon_ur)}},
            {"id": "proof", "chip": False,
             "q": {"en": "How do I know it was done?", "ur": "مجھے کیسے پتا چلے گا کہ کام ہو گیا؟"},
             "keys": ["proof", "trust", "receipt", "photo", "sure", "bharosa", "yaqeen", "raseed", "tasveer",
                      "رسید", "تصویر", "بھروسہ", "یقین"],
             "a": {"en": "You get the receipt and a photo for every job.",
                   "ur": "ہر کام کی رسید اور تصویر آپ کو بھیجی جاتی ہے۔"}},
            {"id": "shops", "chip": False,
             "q": {"en": "Which shops?", "ur": "کن دکانوں سے؟"},
             "keys": ["shop", "shops", "dukan", "market", "favourites", "favorites", "دکان", "بازار"],
             "a": {"en": "The Karachi Favourites page lists %s food spots, sweet shops, bakeries, pharmacies, flower "
                         "shops and markets, by type and by area. Faizy buys from them like any customer; they are "
                         "not Faizy partners." % "{:,}".format(places),
                   "ur": "Karachi Favourites صفحے پر %s کھانے کی جگہیں، مٹھائی کی دکانیں، بیکریاں، فارمیسیاں، پھولوں کی "
                         "دکانیں اور بازار درج ہیں۔ فیضی وہاں سے عام گاہک کی طرح خریدتا ہے؛ یہ دکانیں فیضی کی پارٹنر "
                         "نہیں ہیں۔" % "{:,}".format(places)}},
            {"id": "abroad", "chip": False,
             "q": {"en": "I live abroad", "ur": "میں باہر رہتا ہوں"},
             "keys": ["abroad", "overseas", "dubai", "uae", "saudi", "uk", "usa", "canada", "australia", "bahar",
                      "pardes", "باہر", "پردیس", "دبئی", "سعودی"],
             "a": {"en": "Faizy is made for exactly that. You ask from wherever you live, and the job is done in %s. "
                         "The Living abroad page shows the time difference for your country. The Faizy team replies "
                         "on WhatsApp between 10 am and 9 pm Karachi time." % city,
                   "ur": "فیضی اسی کے لیے بنا ہے۔ آپ جہاں بھی رہتے ہوں وہاں سے بتائیں، کام %s میں ہو جاتا ہے۔ Living abroad "
                         "صفحے پر آپ کے ملک کا وقت کا فرق لکھا ہے۔ فیضی ٹیم واٹس ایپ پر کراچی کے وقت کے مطابق صبح 10 "
                         "سے رات 9 بجے تک جواب دیتی ہے۔" % city}},
            {"id": "human", "chip": False,
             "q": {"en": "Talk to a person", "ur": "کسی انسان سے بات"},
             "keys": ["human", "person", "agent", "call", "contact", "number", "insaan", "rabta", "انسان", "رابطہ",
                      "نمبر"],
             "a": {"en": "Of course. Press Open WhatsApp below to message the Faizy team. They reply between 10 am "
                         "and 9 pm Karachi time.",
                   "ur": "بالکل۔ نیچے Open WhatsApp دبا کر فیضی ٹیم کو پیغام بھیجیں۔ وہ کراچی کے وقت کے مطابق صبح 10 سے "
                         "رات 9 بجے تک جواب دیتے ہیں۔"}},
        ]
        for service in env["faizy.service"].sudo().search([("active", "=", True)], order="sequence, id"):
            words = SERVICE_WORDS.get(service.code)
            if not words:
                continue
            expert = service.code == "repair"
            answers.append({
                "id": "svc_%s" % service.code, "chip": False, "q": {"en": service.name, "ur": service.name},
                "keys": words,
                "a": {"en": ("Yes! Faizy can help with %s. Faizy arranges a verified expert and supervises the job."
                             if expert else "Yes! Faizy does %s.") % service.name,
                      "ur": ("جی ہاں! فیضی %s میں مدد کرتا ہے۔ فیضی تصدیق شدہ ماہر کا انتظام کرتا ہے اور کام کی نگرانی کرتا ہے۔"
                             if expert else "جی ہاں! فیضی یہ کام کرتا ہے: %s۔") % service.name},
                "numbered": True,
                "points": {"en": ["Tell the team on WhatsApp what you need and who it is for.",
                                  "They confirm the price with you first.",
                                  "A Faizy gets it done in %s and sends you the receipt and a photo." % city],
                           "ur": ["واٹس ایپ پر ٹیم کو بتائیں کہ کیا چاہیے اور کس کے لیے۔",
                                  "وہ پہلے آپ سے قیمت کنفرم کرتے ہیں۔",
                                  "ایک فیضی %s میں کام کر کے آپ کو رسید اور تصویر بھیجتا ہے۔" % city]},
            })
        return answers

    @http.route("/faizy/assistant/answers", type="http", auth="public", website=True, methods=["GET"])
    def faizy_assistant_answers(self, **kw):
        params = request.env["ir.config_parameter"].sudo()
        payload = {
            "answers": self._ready_answers(request.env),
            "whatsapp_url": whatsapp_url("Assalam o Alaikum! I'd like to know more about Faizy.") or "/whatsapp",
            "modes": [m for m, conf in self.MODES.items()
                      if params.get_param(self.KEY_PARAM) and params.get_param(conf[0])],
            "greeting": {
                "en": "Assalam o Alaikum! Welcome to Faizy. Being far from home is not easy. "
                      "Who in Karachi do you most want to look after?",
                "ur": "السلام علیکم! فیضی میں خوش آمدید۔ گھر سے دور رہنا آسان نہیں ہوتا۔ "
                      "کراچی میں آپ سب سے زیادہ کس کا خیال رکھنا چاہتے ہیں؟",
            },
        }
        response = request.make_json_response(payload)
        response.headers["Cache-Control"] = "public, max-age=600"
        return response

    # ── An AI conversation, only when asked for ─────────────────────────

    @http.route("/faizy/assistant/start", type="http", auth="public", website=True, methods=["POST"], csrf=False)
    def faizy_assistant_start(self, **kw):
        if request.httprequest.mimetype != "application/json":
            return request.make_json_response({"ok": False, "error": "json_only"}, status=415)
        mode = (request.get_json_data() or {}).get("mode")
        mode = mode if mode in self.MODES else "voice"
        agent_param, scope, per_visitor, all_visitors = self.MODES[mode]
        params = request.env["ir.config_parameter"].sudo()
        api_key = params.get_param(self.KEY_PARAM)
        agent_id = params.get_param(agent_param)
        if not api_key or not agent_id:
            return request.make_json_response({"ok": False, "error": "assistant_off"}, status=503)

        throttle = request.env["faizy.api.throttle"].sudo()
        address = request.httprequest.remote_addr or "unknown"
        within_own = throttle.allow(
            scope, address, self._limit(params, "faizy.%s_per_visitor" % scope, per_visitor), 24 * 60)
        within_all = throttle.allow(
            scope + "_all", "all", self._limit(params, "faizy.%s_all_visitors" % scope, all_visitors), 24 * 60)
        if not (within_own and within_all):
            return request.make_json_response({"ok": False, "error": "assistant_limit"}, status=429)

        try:
            response = requests.get(
                self.SIGNED_URL, params={"agent_id": agent_id}, headers={"xi-api-key": api_key}, timeout=10)
            response.raise_for_status()
            signed_url = response.json().get("signed_url")
        except (requests.RequestException, ValueError) as error:
            # The key is in the request headers, never in the message.
            _logger.warning("Faizy website assistant: start failed (%s)", type(error).__name__)
            signed_url = None
        if not signed_url or not str(signed_url).startswith("wss://"):
            return request.make_json_response({"ok": False, "error": "assistant_unavailable"}, status=502)
        return request.make_json_response({
            "ok": True, "mode": mode, "signed_url": signed_url,
            "variables": {"services": self._services(request.env)},
        })
