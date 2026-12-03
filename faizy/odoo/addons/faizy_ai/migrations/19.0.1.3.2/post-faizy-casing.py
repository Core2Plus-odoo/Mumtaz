"""19.0.1.3.2: the brand is written "Faizy", not "FAIZY" (decision §44).

Code and views pick the new spelling up on upgrade. This covers text stored
in records that an upgrade leaves alone (noupdate data and renamed rows).
Only the whole word FAIZY is changed; identifiers and everything else stay.
"""

TARGETS = [
    ("mail_activity_type", "name"), ("mail_activity_type", "summary"),
    ("ir_cron", "cron_name"), ("ir_act_server", "name"),
]


def migrate(cr, version):
    for table, column in TARGETS:
        cr.execute(
            "SELECT data_type FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = %s AND column_name = %s",
            (table, column),
        )
        row = cr.fetchone()
        if not row:
            continue
        cast = "::jsonb" if row[0] == "jsonb" else ""
        cr.execute(
            'UPDATE "{t}" SET "{c}" = regexp_replace("{c}"::text, %s, %s, %s){cast} '
            'WHERE "{c}"::text ~ %s'.format(t=table, c=column, cast=cast),
            (r"\mFAIZY\M", "Faizy", "g", r"\mFAIZY\M"),
        )
