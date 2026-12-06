# Data licences: retail-intelligence pack

None of these datasets is in this repository. Each one is either downloaded by the owner from its source or
generated locally. `redistribution: disabled` applies to all of them. Never commit, attach or re-host the files.
Never publish derived files (CSV extracts, database dumps, staging ZIPs with rows) from here.

| Dataset | Source | Licence | Status | Acquisition |
|---|---|---|---|---|
| Online Retail II | https://archive.ics.uci.edu/dataset/502/online+retail+ii | CC BY 4.0 | verified | external_download |
| Synthetic retail operations | `pipelines/generate.py` and the modules it calls (seed 42) | Apache-2.0 generator; output made locally | not_applicable | generated |

## Online Retail II

- Licence: Creative Commons Attribution 4.0 International (CC BY 4.0), as stated on the UCI dataset page.
- Attribution (also in this pack's `NOTICE`): Chen, D. (2012). Online Retail II [Dataset]. UCI Machine Learning
  Repository. https://doi.org/10.24432/C5CG6D
- Content: all invoice lines of a UK-based, registered non-store online retailer of gifts between 1 December 2009
  and 9 December 2011, in two sheets (`Year 2009-2010`, `Year 2010-2011`) with the columns Invoice, StockCode,
  Description, Quantity, InvoiceDate, Price, Customer ID and Country. Invoices starting with C are cancellations.
- Changes made by this pack:
  - The second sheet starts on 1 December 2010, but the first sheet also holds 1-9 December 2010. Those 22,523 rows
    of the first sheet are skipped (rule `sheet-overlap/v1`), so each invoice is read once: 1,044,848 lines.
  - Each line gets a line number within its invoice and a line kind (rule `line-kind/v1`: goods, postage, discount,
    manual, fee, adjustment, voucher, test, write-off). Values are not altered.
  - Each product gets a category from its description (rule `product-category/v1`, keywords in
    `pipelines/catalog.py`); each country name gets an ISO code and a region (`pipelines/countries.py`).
  - Each cancellation invoice with a customer and a positive amount becomes one synthetic refund request (rule
    `refund-per-cancellation/v1`); reasons, channels and decisions are the pack's own.
- File checked by `generate.py` and `load.py` before use: `online_retail_II.xlsx`, sha256
  `bcbe73b35f5b7babf197fb0cb983a11f5d9ff929078d4aa53d171b1f2df2e980`. Archive downloaded from
  https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip, sha256
  `572e36277c2390fbfde10664750731e0a86f55e33470d91919085f0408e67bfb`, retrieved 2026-12-05T17:14:48Z.
- Location: `ONLINE_RETAIL_XLSX`, otherwise `local_path_default` in `datasets/sources.yaml`, resolved against the
  repository root (`data/external/online-retail-ii/online_retail_II.xlsx`, created by `make fetch-data`). The file
  is never copied into the repository; `generate.py` writes the lines it read into the git-ignored `data/`.
- CC BY 4.0 would allow sharing with attribution, but `redistribution` stays disabled. Publishing derived data
  needs a separate decision by the owner.

## Verifying a licence (owner)

1. Open the licence at the original source (dataset page, repository LICENSE file, terms of use).
2. Record below: licence name and version, URL, date read, attribution text required, whether derived data may be
   shared, and anything that rules out a public demo.
3. Set `license_status: verified` for that dataset in `datasets/sources.yaml` and in `manifest.yaml`. For
   downloaded files, also record the file's sha256; the scripts refuse any file that differs.

## Boundaries

- The customer ids are the dataset's own numbers. The pack adds no name, address or other personal detail, and no
  synthetic accusation: a rule alert says that a figure crossed a declared limit, nothing about intent.
- Online Retail II has no categories, warehouses, stock, campaigns or refund decisions. Everything of that kind is
  added by the declared rules or the seeded generators below and marked `source = 'synthetic'`.
- Revenue figures are goods revenue as recorded (quantity × price); they are not audited accounts.

## Synthetic data (all generated, seed 42)

Everything in this list is invented by the pack's own code. None of it comes from Online Retail II or another
dataset, and none of it is copied from a product or a real company.

| Data | Table | Made by | How |
|---|---|---|---|
| Hubs and suppliers | `warehouses`, `suppliers` | `stock_simulation.py` | Three hubs and eight suppliers; names are syllable words |
| Weekly stock and purchase orders | `stock_levels`, `replenishment_orders` | `stock_simulation.py` | Rule `reorder-point/v1` around the real units sold of the 200 best sellers; demand above stock becomes a backorder, no sale is removed |
| Campaigns | `campaigns` | `campaigns.py` | Ten campaign types per year with seeded dates and budgets; their effect is not simulated |
| Customer care staff | `staff` | `refunds.py` | Two team leads and nine agents; names are two syllable words (`is_fictional = true`) |
| Refund reasons, channels and decisions | `refund_requests`, `refund_decisions` | `refunds.py` | Seeded per request; manual requests of the last 10 days stay open |
| Fallback invoice lines | `order_lines` with `source = 'synthetic'` | `synthetic_sales.py` | Same columns as Online Retail II; used only without the workbook |

Staff, hub and supplier names are checked by a test: every name splits completely into the generator's syllables.

## Verification log

| Dataset | Licence read | URL | Date | Attribution | Derived data shareable | By |
|---|---|---|---|---|---|---|
| online-retail-ii | CC BY 4.0 ("Creative Commons Attribution 4.0 International" on the UCI page) | https://archive.ics.uci.edu/dataset/502/online+retail+ii | 2026-12-05 | Chen, D. (2012). Online Retail II [Dataset]. UCI Machine Learning Repository. https://doi.org/10.24432/C5CG6D | allowed by CC BY 4.0 with attribution; kept disabled here | owner |
