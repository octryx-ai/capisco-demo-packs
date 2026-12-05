# Contributing

Contributions are welcome: fixes, better pages for an existing pack, or a new pack.

## Rules for every pack

- **Public or synthetic data only.** Public datasets are downloaded by the user from their original source with a
  checksum; nothing is committed or redistributed from here.
- **Licence gate.** Each external dataset is listed in `datasets/sources.yaml`, starts as
  `license_status: pending_verification`, and is documented in `DATA-LICENSES.md` with source, version, retrieval
  date, licence and attribution before any script may read it.
- **No real persons or organisations** in synthetic data, and no synthetic accusation against anyone real.
- **Designed fresh.** Pages, names and texts are your own; nothing is copied from an existing product.
- **No changes to the Capisco core for a pack.** If Capisco is missing something, open an issue there.

## Code style

- Files around 300 lines, never more than 500.
- Comments are at most two sentences.
- Names say what a thing does; English only.
- Every pack has tests that run without a database, and database tests that skip when none is running.

## Before a pull request

Run the pack's tests (`make test`) and its quickstart, and describe in the pull request what changed and how you
checked it.
