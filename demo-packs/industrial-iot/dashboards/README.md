# Dashboards

The pages are Capisco pages in the "Industrial Intelligence" workspace, in menu order: Plant cockpit (start page,
tabs Cockpit, Health, Failures, Rule quality, Maintenance, Segments), Machine 360, Plant overview, Alerts, Work
orders and Rule quality. Their definitions are in `capisco/authoring/` (`page_cockpit*.py`, `page_machine360.py`,
`pages.py`, `pages_lists.py`; the SQL in `cockpit_sql*.py` and `machine_sql.py`); the exported form is in
`capisco/industrial-intelligence.zip` and `capisco/content/`. See [../capisco/README.md](../capisco/README.md).

The former Asset detail page is retired: Machine 360 shows everything it showed. The installer removes it from
installations that still have it.
