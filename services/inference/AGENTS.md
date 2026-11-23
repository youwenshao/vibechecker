# Detector inference

Read the Phase 0 plan in docs/plans before changing the Quick path.

- services/inference owns admission, signatures and NDJSON. Every success, refusal and error path must keep essay contents out of server-side persistence and logs.
