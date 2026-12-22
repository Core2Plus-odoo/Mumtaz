{
    "name": "Faizy Insights",
    "version": "19.0.1.0.0",
    "category": "Services",
    "summary": "Management dashboard: customers, where they live, what they use, and how requests are going",
    "description": """
Faizy Insights
==============
One screen for the people running Faizy (decision §54). Read-only: it counts
what is already in Faizy Core and writes nothing.

* Customers: total, new in the period, by country, by plan, by profession, sign-ups over time.
* Requests: volume over time, by service, by status, by city, completion rate, rating.
* What customers told us: who they care for, what matters to them, service wishes.
* Top customers with country, plan and requests; every number opens the records behind it.

Faizy / Manager only. Sample records are left out.
""",
    "author": "C2P Consultants",
    "license": "LGPL-3",
    "depends": ["faizy_core"],
    "data": [
        "views/faizy_insights_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "faizy_insights/static/src/insights.scss",
            "faizy_insights/static/src/insights.js",
            "faizy_insights/static/src/insights.xml",
        ],
    },
    "installable": True,
    "application": False,
}
