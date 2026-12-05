# Workflows

The approval of proposed work orders lives in Capisco: workflow "Approve work order"
(`capisco/authoring/workflow_approve.py`, exported in `capisco/industrial-intelligence.zip`). It continues only
while an order is `proposed`, waits for a person's decision and writes `approved` (with `approved_by`) or
`rejected` through a role that may change nothing else. See [../capisco/README.md](../capisco/README.md).
