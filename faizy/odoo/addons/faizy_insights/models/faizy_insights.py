from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError

PERIODS = (7, 30, 90, 365)
WEEKS = 12
OPEN_STATES = ("pending", "assigned", "scheduled", "in_progress")


class FaizyInsights(models.AbstractModel):
    """Numbers for the management dashboard (decision §54).

    Read-only. Everything is counted from Faizy Core's own records, sample
    records left out, and only Faizy / Manager may ask. Each block also
    carries the domain behind it, so a number can be opened as a list.
    """

    _name = "faizy.insights"
    _description = "Faizy management insights"

    @api.model
    def get_data(self, days=30):
        if not self.env.user.has_group("faizy_core.group_faizy_manager"):
            raise AccessError(self.env._("Only Faizy managers can open Insights."))
        days = days if days in PERIODS else 30
        now = fields.Datetime.now()
        start = now - timedelta(days=days)
        before = start - timedelta(days=days)

        Partner = self.env["res.partner"]
        Order = self.env["faizy.order"]
        customers = [("is_faizy_customer", "=", True), ("is_sample", "=", False)]
        orders = [("is_sample", "=", False)]
        in_period = [("create_date", ">=", start)]
        previous = [("create_date", ">=", before), ("create_date", "<", start)]

        def count(model, domain):
            return model.search_count(domain)

        completed = orders + [("state", "=", "completed"), ("date_completed", ">=", start)]
        closed = orders + in_period + [("state", "in", ("completed", "cancelled"))]
        done_in_period = count(Order, orders + in_period + [("state", "=", "completed")])
        closed_in_period = count(Order, closed)
        ratings = Order._read_group(
            orders + [("rating", "!=", False), ("date_completed", ">=", start)], ["rating"], ["__count"])
        rated = sum(n for _rating, n in ratings)
        rating_avg = round(sum(int(r) * n for r, n in ratings) / rated, 1) if rated else None

        logins = [("faizy_household_id", "!=", False)]
        Member = self.env["faizy.family.member"]
        Sub = self.env["faizy.subscription"]
        Wish = self.env["faizy.service.wish"]
        members = [("is_sample", "=", False)]
        active_subs = [("state", "in", ("trial", "active")), ("is_sample", "=", False)]
        open_wishes = [("state", "in", ("new", "reviewing"))]

        kpis = [
            self._kpi("customers", self.env._("Customers"), count(Partner, customers),
                      "res.partner", customers),
            self._kpi("new_customers", self.env._("New customers"), count(Partner, customers + in_period),
                      "res.partner", customers + in_period, previous=count(Partner, customers + previous)),
            self._kpi("members", self.env._("Family members"), count(Member, members), "faizy.family.member", members),
            self._kpi("logins", self.env._("Family sign-ins"), count(Partner, logins), "res.partner", logins),
            self._kpi("subscriptions", self.env._("Active plans"), count(Sub, active_subs),
                      "faizy.subscription", active_subs),
            self._kpi("requests", self.env._("Requests"), count(Order, orders + in_period),
                      "faizy.order", orders + in_period, previous=count(Order, orders + previous)),
            self._kpi("completed", self.env._("Completed"), count(Order, completed), "faizy.order", completed),
            self._kpi("open", self.env._("Open now"), count(Order, orders + [("state", "in", OPEN_STATES)]),
                      "faizy.order", orders + [("state", "in", OPEN_STATES)]),
            self._kpi("completion", self.env._("Completion rate"),
                      round(100 * done_in_period / closed_in_period) if closed_in_period else None,
                      "faizy.order", closed, unit="%"),
            self._kpi("rating", self.env._("Average rating"), rating_avg, "faizy.order",
                      orders + [("rating", "!=", False), ("date_completed", ">=", start)], unit="/ 5"),
            self._kpi("profiles", self.env._("Profiles completed"),
                      count(Partner, customers + [("faizy_profile_rewarded", "=", True)]),
                      "res.partner", customers + [("faizy_profile_rewarded", "=", True)]),
            self._kpi("wishes", self.env._("Open wishes"), count(Wish, open_wishes),
                      "faizy.service.wish", open_wishes),
        ]

        state_labels = dict(Order._fields["state"]._description_selection(self.env))
        profession_labels = dict(Partner._fields["faizy_profession"]._description_selection(self.env))
        none = self.env._("Not given")

        return {
            "days": days,
            "periods": list(PERIODS),
            "generated": fields.Datetime.to_string(now),
            "kpis": kpis,
            "charts": {
                "customers_by_country": self._grouped(
                    Partner, customers, "country_id", none, self.env._("Customers by country")),
                "customers_by_profession": self._grouped(
                    Partner, customers, "faizy_profession", none, self.env._("Customers by profession"),
                    labels=profession_labels),
                "customers_by_plan": self._grouped(
                    Sub, active_subs, "plan_id", none, self.env._("Active plans")),
                "signups": self._weekly(Partner, customers, self.env._("New customers per week")),
                "requests_weekly": self._weekly(Order, orders, self.env._("Requests per week")),
                "requests_by_service": self._grouped(
                    Order, orders + in_period, "service_id", none, self.env._("Requests by service")),
                "requests_by_state": self._grouped(
                    Order, orders + in_period, "state", none, self.env._("Requests by status"),
                    labels=state_labels),
                "requests_by_city": self._grouped(
                    Order, orders + in_period, "city", none, self.env._("Requests by city")),
                "cares_for": self._options("cares_for", customers, self.env._("Who customers care for")),
                "interests": self._options("interest", customers, self.env._("What matters to customers")),
            },
            "top_customers": self._top_customers(orders + in_period),
            "unused_services": self._unused_services(orders + in_period),
            "wishes": [
                {"id": w.id, "name": w.name, "customer": w.partner_id.name, "city": w.city or "",
                 "date": fields.Date.to_string(w.create_date.date())}
                for w in Wish.search(open_wishes, limit=8)
            ],
        }

    @staticmethod
    def _kpi(key, label, value, model, domain, previous=None, unit=""):
        return {"key": key, "label": label, "value": value, "previous": previous, "unit": unit,
                "model": model, "domain": domain}

    def _grouped(self, model, domain, field, none, title, labels=None, limit=10):
        rows = []
        for value, number in model._read_group(domain, [field], ["__count"]):
            if hasattr(value, "display_name"):
                label, key = (value.display_name, value.id) if value else (none, False)
            else:
                label, key = ((labels or {}).get(value, value), value) if value else (none, False)
            rows.append({"label": label, "value": number, "domain": domain + [(field, "=", key)]})
        rows.sort(key=lambda row: -row["value"])
        return {"title": title, "model": model._name, "rows": rows[:limit], "more": max(len(rows) - limit, 0)}

    def _weekly(self, model, domain, title):
        today = fields.Date.context_today(self)
        monday = today - timedelta(days=today.weekday())
        first = monday - timedelta(weeks=WEEKS - 1)
        counts = dict.fromkeys((first + timedelta(weeks=n) for n in range(WEEKS)), 0)
        found = model._read_group(
            domain + [("create_date", ">=", fields.Datetime.to_datetime(first))], ["create_date:day"], ["__count"])
        # Grouped by day and gathered into Monday weeks here: a week grouping
        # in the database starts on the language's own first day.
        for moment, number in found:
            day = moment.date() if hasattr(moment, "date") else moment
            day -= timedelta(days=day.weekday())
            if day in counts:
                counts[day] += number
        return {"title": title, "rows": [
            {"label": day.strftime("%d %b"), "value": number} for day, number in counts.items()]}

    def _options(self, question, customers, title):
        field = "faizy_cares_for_ids" if question == "cares_for" else "faizy_interest_ids"
        Partner = self.env["res.partner"]
        rows = []
        for option in self.env["faizy.profile.option"].search([("question", "=", question)]):
            domain = customers + [(field, "in", option.ids)]
            number = Partner.search_count(domain)
            if number:
                rows.append({"label": option.name, "value": number, "domain": domain})
        rows.sort(key=lambda row: -row["value"])
        return {"title": title, "model": "res.partner", "rows": rows, "more": 0}

    def _top_customers(self, domain, limit=10):
        Order = self.env["faizy.order"]
        found = Order._read_group(
            domain, ["partner_id"], ["__count", "create_date:max"], order="__count desc", limit=limit)
        rows = []
        for partner, number, last in found:
            plan = partner.faizy_subscription_id.plan_id.name if partner.faizy_subscription_id else ""
            rows.append({
                "id": partner.id, "name": partner.name, "country": partner.country_id.name or "",
                "city": partner.faizy_live_city or "", "plan": plan or "", "requests": number,
                "members": len(partner.family_member_ids),
                "last": fields.Date.to_string(last.date()) if last else "",
            })
        return rows

    def _unused_services(self, domain):
        used = [service.id for service, _n in self.env["faizy.order"]._read_group(domain, ["service_id"], ["__count"])]
        return self.env["faizy.service"].search([("id", "not in", used)], order="name").mapped("name")
