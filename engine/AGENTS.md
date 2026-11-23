# Detector engine

Read the Phase 0 plan in docs/plans before changing the Quick path.

- engine owns scoring. Keep model and artifact versions identical on Metal and CUDA. eval imports engine for training and reports.
- Run the engine tests with the relevant hardware extra to exercise numerical parity. The held-out report determines release eligibility.
