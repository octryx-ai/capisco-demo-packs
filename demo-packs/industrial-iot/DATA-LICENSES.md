# Data licences: industrial-iot pack

None of these datasets is in this repository. Each one is either downloaded by the owner from its source
or generated locally. `redistribution: disabled` applies to all of them. Never commit, attach or re-host
the files. Never publish derived files (CSV extracts, database dumps, staging ZIPs with rows) from here.

| Dataset | Source | Licence | Status | Acquisition |
|---|---|---|---|---|
| AI4I 2020 Predictive Maintenance Dataset | https://archive.ics.uci.edu/dataset/601/ai4i+2020+predictive+maintenance+dataset | CC BY 4.0 | verified | external_download |
| AssetOpsBench (optional, not used yet) | https://github.com/IBM/AssetOpsBench | Apache-2.0 expected | pending_verification | external_download |
| Synthetic plant and operations | `pipelines/generate.py`, `pipelines/operations.py` (seed 42) | Apache-2.0 generator; output made locally | not_applicable | generated |

## AI4I 2020

- Licence: Creative Commons Attribution 4.0 International (CC BY 4.0), as stated on the UCI dataset page.
- Attribution (also in this pack's `NOTICE`): S. Matzka, "Explainable Artificial Intelligence for
  Predictive Maintenance Applications", 2020. AI4I 2020 Predictive Maintenance Dataset, UCI Machine
  Learning Repository.
- Changes made by this pack: each row is placed on a fictional machine and time by a declared synthetic
  mapping and split into five sensor measurements. Values and failure flags are not altered. Each row with
  failure flags also opens a synthetic repair (work order, maintenance event and downtime) by the declared
  rule `repair-per-failure-record/v1`; the repair data is the pack's own, not part of AI4I.
- File checked by `load.py` and `generate.py` before use: `ai4i2020.csv`, 10,000 rows, sha256
  `dc6630cd9b1f0f853922fad78a1b6436570d3f1ec863f1dd5c4340ac56bc8a8e`. Archive downloaded from
  https://archive.ics.uci.edu/static/public/601/ai4i+2020+predictive+maintenance+dataset.zip, sha256
  `f601f14294bcf190f9d720676b7f0aea46a26cde9ab8ebc7b4f8174d9d26b252`, retrieved 2026-12-04T21:55:21Z.
- Location: `AI4I_CSV`, otherwise `local_path_default` in `datasets/sources.yaml`, which is resolved
  against the repository root (`data/external/ai4i-2020/ai4i2020.csv`, created by `make fetch-data`). The file is never
  copied into the repository.
- CC BY 4.0 would allow sharing with attribution, but `redistribution` stays disabled. Publishing
  derived data needs a separate decision by the owner.

## Verifying a licence (owner)

1. Open the licence at the original source (dataset page, repository LICENSE file, terms of use).
2. Record below: licence name and version, URL, date read, attribution text required, whether derived
   data may be shared, and anything that rules out a public demo.
3. Set `license_status: verified` for that dataset in `datasets/sources.yaml` and in `manifest.yaml`.
   For downloaded files, also record the file's sha256; the scripts refuse any file that differs.

## Boundaries

- AI4I is a synthetic dataset describing one milling process. It has no timestamps and no machine ids,
  and it does not depict the fictional plant of this pack.
- AI4I rows reach plant machines only through the declared synthetic mapping table `asset_mapping`
  (rule `round-robin-by-type/v1`; every row has `is_synthetic_mapping = true`). Machine and time come
  from the mapping, never from the dataset.
- AI4I, AssetOpsBench and the synthetic plant do not depict the same plant. Any link between them needs
  its own declared mapping table.
- Work orders and maintenance events are synthetic. Only repairs and their follow-up checks depend on AI4I
  failure flags, through the declared repair rule; inspections and calibrations ignore the labels.
- Site, line and machine names are built from syllables and refer to no real plant or company.

## Synthetic operations data (all generated, seed 42)

Everything in this list is invented by the pack's own code. None of it comes from AI4I or any other dataset,
and none of it is copied from a product or a real plant.

| Data | Table | Made by | How |
|---|---|---|---|
| Shifts | `shifts` | `shift_calendar.py` | Early 06-14, late 14-22, night 22-06 on a UTC plant clock; one 30-minute break per shift |
| Technicians and shift leads | `people`, `site_assignments` | `people.py` | Four crews per site, one lead and two or three technicians each; names are two syllable words (`is_fictional = true`) |
| Roster | `shift_roster` | `people.py` | Crew (day + shift + 1) mod 4 works; one crew is off each day |
| Repairs | `work_orders`, `maintenance_events` | `maintenance_history.py` | Rule `repair-per-failure-record/v1` (see the pack README) |
| Decisions on rule-made orders | `work_order_decisions` | `work_order_decisions.py` | Seeded per order; proposals of the last 4 days stay open |
| Changeovers and idle stops | `downtime_events` | `downtime_plan.py` | Seeded per machine and shift |
| Produced, rejected, scrapped units | `production_hours` | `hourly_production.py` | Ideal rate per machine type times a seeded performance factor; worn tools and near failures lower output and raise rejects |

Person names are checked by a test: every name splits completely into the generator's syllables.

## Verification log

| Dataset | Licence read | URL | Date | Attribution | Derived data shareable | By |
|---|---|---|---|---|---|---|
| ai4i-2020 | CC BY 4.0 ("Creative Commons Attribution 4.0 International" on the UCI page) | https://archive.ics.uci.edu/dataset/601/ai4i+2020+predictive+maintenance+dataset | 2026-12-04 | S. Matzka, "Explainable Artificial Intelligence for Predictive Maintenance Applications", 2020; UCI Machine Learning Repository | allowed by CC BY 4.0 with attribution; kept disabled here | owner |
| assetopsbench | — | — | — | — | — | — |
