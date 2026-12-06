# Dashboards

The pages are Capisco pages in the "Industrial Intelligence" workspace, in menu order: Control room (start page),
Sites and lines, Machine 360, Maintenance plan, Reliability analysis (tabs Health, Failures, Segments), Alert triage,
Work orders and Rule quality. Their definitions are in `capisco/authoring/` (`page_control_room.py`, `pages.py`,
`page_machine360.py`, `page_maintenance.py`, `page_reliability.py`, `pages_lists.py`; the SQL in `cockpit_sql*.py`
and `machine_sql.py`); the exported form is in `capisco/industrial-intelligence.zip` and `capisco/content/`. See
[../capisco/README.md](../capisco/README.md).

The former Asset detail page is retired: Machine 360 shows everything it showed. The installer removes it from
installations that still have it.
