# Workflows

The approval of manual refund requests lives in Capisco: workflow "Approve refund"
(`capisco/authoring/workflow_refund.py`, exported in `capisco/retail-intelligence.zip`). It continues only while a
request is `requested`, waits for a person's decision and writes `approved` (with `approver`) or `rejected` through a
role that may change nothing else. See [../capisco/README.md](../capisco/README.md).
