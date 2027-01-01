"""The vendor portal (decision §77): /vendor.

Vendors are ordinary portal users. What makes this safe is not an access rule
on a model: portal users have no access to `faizy.vendor.job` at all. Every
read goes through `_job()`, which finds the job only inside the signed-in
vendor's own jobs, and every screen is built from `_vendor_view()`, a list of
plain values that has no customer in it. A vendor is never handed an order.
"""
import base64
import json

from odoo import fields, http
from odoo.exceptions import UserError
from odoo.http import request

from .vendor_words import LANGS, RTL, words

# The background worker for phone alerts (decision §84). It only shows what the
# office sent and opens the portal when the alert is tapped. It keeps no pages
# offline, so a vendor never sees an old job list.
VENDOR_WORKER = """
self.addEventListener('install', function (event) { self.skipWaiting(); });
self.addEventListener('activate', function (event) { event.waitUntil(self.clients.claim()); });
self.addEventListener('push', function (event) {
    var alert = {};
    try { alert = event.data ? event.data.json() : {}; } catch (error) { alert = {}; }
    var url = typeof alert.url === 'string' && alert.url.indexOf('/vendor') === 0 ? alert.url : '/vendor';
    event.waitUntil(self.registration.showNotification(alert.title || 'Faizy Partner', {
        body: alert.body || '',
        tag: alert.tag || 'fz-partner',
        icon: '/faizy_website/static/src/img/icon-192.png',
        badge: '/faizy_website/static/src/img/icon-192.png',
        data: { url: url }
    }));
});
self.addEventListener('notificationclick', function (event) {
    event.notification.close();
    var url = (event.notification.data && event.notification.data.url) || '/vendor';
    event.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(function (open) {
        for (var i = 0; i < open.length; i++) {
            if (open[i].url.indexOf('/vendor') !== -1 && 'focus' in open[i]) {
                open[i].navigate(url);
                return open[i].focus();
            }
        }
        return self.clients.openWindow(url);
    }));
});
"""
MAX_ENDPOINT = 2048

VENDOR_STATES = ("offered", "quoted", "approved", "done", "verified", "declined", "expired", "cancelled")
MAX_EVIDENCE_BYTES = 8 * 1024 * 1024
IMAGE_SIGNATURES = (b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"RIFF")
LANG_KEY = "fz_vendor_lang"


class VendorProblem(Exception):
    """A refusal the portal can word in the vendor's language: carries a wording key."""


class FaizyVendorPortal(http.Controller):

    # ── who is asking ────────────────────────────────────────────────────

    @staticmethod
    def _vendor():
        return request.env.user.partner_id._faizy_portal_vendor()

    @staticmethod
    def _jobs(vendor):
        return request.env["faizy.vendor.job"].sudo().search(
            [("vendor_id", "=", vendor.id), ("state", "in", VENDOR_STATES)], order="id desc", limit=200)

    @staticmethod
    def _job(vendor, job_id):
        """The job, only if it is this vendor's and has been sent to them."""
        return request.env["faizy.vendor.job"].sudo().search(
            [("id", "=", job_id), ("vendor_id", "=", vendor.id), ("state", "in", VENDOR_STATES)], limit=1)

    @staticmethod
    def _lang():
        lang = request.session.get(LANG_KEY)
        return lang if lang in dict(LANGS) else "en"

    def _language(self):
        lang = self._lang()
        # "vlang", not "lang": the website layout sets its own "lang" and would hide ours.
        return {"L": words(lang), "lang": lang, "vlang": lang, "rtl": lang in RTL, "langs": LANGS,
                "fz_manifest": "/vendor/manifest.webmanifest",
                "push_key": request.env["faizy.vendor.push.device"].sudo()._public_key()}

    def _no_access(self):
        return request.render("faizy_website.vendor_no_access", self._language(), status=403)

    def _page(self, template, vendor, values):
        # One-time message from the last action. Kept in the session, never in
        # the address, so a crafted link cannot put words on the vendor's screen.
        kind, text = request.session.pop("fz_vendor_flash", None) or ("", "")
        values.update(self._language())
        text = values["L"].get(text, text)
        lang = values["lang"]
        values.update({
            # Every screen of the shell reads these; a screen sets its own on top.
            "nav": values.get("nav", "jobs"), "back": False, "eyebrow": "",
            "lang_short": {"en": "EN", "ur": "اردو", "ro": "RO"}.get(lang, "EN"),
            "vendor_name": vendor.name,
            "notice": text if kind == "notice" else "",
            "problem": text if kind == "problem" else "",
        })
        return request.render(template, values)

    def _act(self, job_id, action):
        """Run one vendor action on one of the vendor's own jobs."""
        vendor = self._vendor()
        if not vendor:
            return self._no_access()
        job = self._job(vendor, job_id)
        if not job:
            return request.not_found()
        try:
            notice = action(job)
        except VendorProblem as problem:
            request.session["fz_vendor_flash"] = ("problem", problem.args[0])
        except UserError as error:
            # The model words its refusals in English; other languages get the general line.
            request.session["fz_vendor_flash"] = (
                "problem", str(error.args[0]) if self._lang() == "en" else "e_generic")
        else:
            request.session["fz_vendor_flash"] = ("notice", notice)
        return request.redirect("/vendor/job/%d" % job.id)

    # ── screens ──────────────────────────────────────────────────────────

    @http.route("/vendor", type="http", auth="user", website=True, sitemap=False)
    def vendor_home(self, **kw):
        vendor = self._vendor()
        if not vendor:
            return self._no_access()
        jobs = [job._vendor_view() for job in self._jobs(vendor)]
        L = words(self._lang())
        now = fields.Datetime.now()
        for job in jobs:
            # How long the vendor has left to answer, as the offer card's chip.
            left = job["expires_at"] - now if job["state"] == "offered" and job["expires_at"] else None
            if left and left.total_seconds() > 0:
                minutes = int(left.total_seconds() // 60)
                job["answer_in"] = L["answer_in"] % ("%d%s %d%s" % (minutes // 60, L["u_h"], minutes % 60, L["u_m"]))

        def of(*states):
            return [j for j in jobs if j["state"] in states]
        new, closed = of("offered"), of("verified", "declined", "expired", "cancelled")
        hand = [("go_ahead", of("approved")), ("waiting", of("quoted")), ("checking", of("done"))]
        tab = kw.get("tab") if kw.get("tab") in ("new", "hand", "done") else "new"
        groups = {"new": [("", new)], "hand": hand, "done": [("", closed[:20])]}[tab]
        return self._page("faizy_website.vendor_home", vendor, {
            "tab": tab,
            "counts": {"new": len(new), "hand": sum(len(g[1]) for g in hand), "done": len(closed)},
            "groups": groups,
            "empty": "" if any(g[1] for g in groups) else {"new": "no_new", "hand": "no_hand", "done": "no_earlier"}[tab],
        })

    @http.route("/vendor/job/<int:job_id>", type="http", auth="user", website=True, sitemap=False)
    def vendor_job(self, job_id, **kw):
        vendor = self._vendor()
        if not vendor:
            return self._no_access()
        job = self._job(vendor, job_id)
        if not job:
            return request.not_found()
        view = job._vendor_view()
        # Where the job stands on the five steps; none for a job that ended another way.
        reached = {"offered": 1, "quoted": 2, "approved": 3, "done": 4, "verified": 5}.get(view["state"])
        steps = [(name, "done" if number <= reached else "now" if number == reached + 1 else "todo")
                 for number, name in enumerate(("s_offer", "s_price", "s_approved", "s_done", "s_checked"), 1)
                 ] if reached else []
        return self._page("faizy_website.vendor_job", vendor, {"job": view, "steps": steps})

    @http.route("/vendor/earnings", type="http", auth="user", website=True, sitemap=False)
    def vendor_earnings(self, **kw):
        vendor = self._vendor()
        if not vendor:
            return self._no_access()
        done = [job._vendor_view() for job in self._jobs(vendor) if job.state == "verified"]
        unpaid = [j for j in done if not j["paid"]]
        return self._page("faizy_website.vendor_earnings", vendor, {
            "nav": "earnings",
            "jobs": done,
            "unpaid_total": sum(j["net_payable"] for j in unpaid),
            "paid_total": sum(j["net_payable"] for j in done if j["paid"]),
            "currency": done[0]["currency"] if done else "",
        })

    @http.route("/vendor/account", type="http", auth="user", website=True, sitemap=False)
    def vendor_account(self, **kw):
        """Who is signed in, the language, phone alerts and the way out."""
        vendor = self._vendor()
        if not vendor:
            return self._no_access()
        letters = [word[0] for word in (vendor.name or "").split() if word[:1].isalnum()]
        return self._page("faizy_website.vendor_account", vendor, {
            "nav": "account",
            "person_name": request.env.user.name,
            "initials": "".join(letters[:2]).upper() or "F",
        })

    @http.route("/vendor/job/<int:job_id>/evidence", type="http", auth="user", sitemap=False)
    def vendor_evidence(self, job_id, **kw):
        """The vendor's own photo, back to the vendor."""
        vendor = self._vendor()
        job = self._job(vendor, job_id) if vendor else None
        if not job or not job.evidence_image:
            return request.not_found()
        data = base64.b64decode(job.evidence_image)
        kind = "image/png" if data.startswith(b"\x89PNG") else "image/jpeg"
        return request.make_response(data, headers=[("Content-Type", kind), ("Cache-Control", "private, no-store")])

    # ── actions ──────────────────────────────────────────────────────────

    @http.route("/vendor/job/<int:job_id>/quote", type="http", auth="user", methods=["POST"], website=True)
    def vendor_quote(self, job_id, **post):
        def action(job):
            try:
                price = float((post.get("price") or "").replace(",", "").strip())
            except ValueError:
                raise VendorProblem("e_price_number") from None
            job._vendor_quote(price, post.get("availability"), post.get("note"), request.env.user)
            return "n_quote"
        return self._act(job_id, action)

    @http.route("/vendor/job/<int:job_id>/decline", type="http", auth="user", methods=["POST"], website=True)
    def vendor_decline(self, job_id, **post):
        def action(job):
            job._vendor_decline(post.get("reason"), request.env.user)
            return "n_decline"
        return self._act(job_id, action)

    @http.route("/vendor/job/<int:job_id>/complete", type="http", auth="user", methods=["POST"], website=True)
    def vendor_complete(self, job_id, **post):
        def action(job):
            upload = post.get("photo")
            data = upload.read(MAX_EVIDENCE_BYTES + 1) if upload and getattr(upload, "filename", "") else b""
            if not data:
                raise VendorProblem("e_photo")
            if len(data) > MAX_EVIDENCE_BYTES:
                raise VendorProblem("e_photo_big")
            if not data.startswith(IMAGE_SIGNATURES):
                raise VendorProblem("e_photo_type")
            job._vendor_complete(base64.b64encode(data), post.get("note"), request.env.user)
            return "n_complete"
        return self._act(job_id, action)

    @http.route("/vendor/job/<int:job_id>/problem", type="http", auth="user", methods=["POST"], website=True)
    def vendor_problem(self, job_id, **post):
        def action(job):
            job._vendor_dispute(post.get("reason"), request.env.user)
            return "n_problem"
        return self._act(job_id, action)

    @http.route("/vendor/lang/<string:code>", type="http", auth="user", website=True, sitemap=False)
    def vendor_lang(self, code, **kw):
        """Remember the vendor's language for this sign-in."""
        if code in dict(LANGS):
            request.session[LANG_KEY] = code
        return request.redirect("/vendor/account" if kw.get("next") == "account" else "/vendor")

    # ── phone alerts (decision §84) ──────────────────────────────────────

    @http.route("/vendor/sw.js", type="http", auth="public", sitemap=False)
    def vendor_worker(self, **kw):
        return request.make_response(VENDOR_WORKER, headers=[
            ("Content-Type", "text/javascript; charset=utf-8"),
            ("Service-Worker-Allowed", "/vendor"),
            ("Cache-Control", "no-cache"),
        ])

    @http.route("/vendor/push/on", type="http", auth="user", methods=["POST"], website=True, sitemap=False)
    def vendor_push_on(self, endpoint="", p256dh="", auth="", **kw):
        """This phone wants alerts. Only an active vendor's own sign-in can ask."""
        if not self._vendor():
            return request.make_json_response({"ok": False}, status=403)
        endpoint, p256dh, auth = endpoint.strip(), p256dh.strip(), auth.strip()
        if (not endpoint.startswith("https://") or len(endpoint) > MAX_ENDPOINT
                or not p256dh or not auth or len(p256dh) > 200 or len(auth) > 100):
            return request.make_json_response({"ok": False}, status=400)
        request.env["faizy.vendor.push.device"]._keep_phone(
            request.env.user, endpoint, {"p256dh": p256dh, "auth": auth}, self._lang())
        return request.make_json_response({"ok": True})

    @http.route("/vendor/push/off", type="http", auth="user", methods=["POST"], website=True, sitemap=False)
    def vendor_push_off(self, endpoint="", **kw):
        request.env["faizy.vendor.push.device"].sudo().search(
            [("endpoint", "=", endpoint.strip()), ("user_id", "=", request.env.user.id)]).unlink()
        return request.make_json_response({"ok": True})

    # ── installable ──────────────────────────────────────────────────────

    @http.route("/vendor/manifest.webmanifest", type="http", auth="public", website=True, sitemap=False)
    def vendor_manifest(self, **kw):
        manifest = {
            "name": "Faizy Partner",
            "short_name": "Faizy Partner",
            "start_url": "/vendor",
            "scope": "/",
            "display": "standalone",
            "orientation": "portrait",
            "background_color": "#f2f0f1",
            "theme_color": "#1e2842",
            "icons": [
                {"src": "/faizy_website/static/src/img/icon-192.png", "sizes": "192x192", "type": "image/png",
                 "purpose": "any"},
                {"src": "/faizy_website/static/src/img/icon-512.png", "sizes": "512x512", "type": "image/png",
                 "purpose": "any"},
            ],
        }
        return request.make_response(
            json.dumps(manifest), headers=[("Content-Type", "application/manifest+json")])
