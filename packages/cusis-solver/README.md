# AutoCUSIS solver

The functions take validated catalog and rule data. Each result is deterministic for the same inputs.

| Function | Input and result |
| --- | --- |
| `solveTerm` | Select one section per component within a cohort. Reject real-date and time conflicts, enforce blocked periods, days off, daily teaching minutes and optional open-seat constraints. Return ranked distinct timetables or an inclusion-minimal conflict over course requests and hard constraints. Uncertain times, pairings or enrolment rules can require manual review. |
| `planDegree` | Schedule required requests and outstanding audited coursework across supplied chronological terms. The planner favours courses with scarce offerings and reserves earlier slots for prerequisites. Published terms have checked timetables. Future offerings use the latest earlier observation for the same session and carry their source term and an estimated label. |
| `auditProgress` | Evaluate completed and planned course credit against the rules. Each item includes the CUHK citation and its allocation. Planned credit and external evidence receive an at-risk status. |

The term solver orders courses by the number of available component combinations and prunes using the weighted penalty. Penalties combine distinct teaching weekdays with minutes outside the preferred start and end times. An explicit search-limit result or an incomplete search flag identifies a run that used its search allowance.

The degree planner uses a deterministic priority order and can return a partial sequence with unresolved requests. Its calendar covers regular terms and summer, with enforced maxima for each term and academic year. The input's committed units cover already selected coursework outside the proposed assignments. Use blocked periods for its occupied time. The planner flags a regular term below the sourced minimum. Future estimates indicate offering evidence and need timetable verification once sections are published. A supplied elective pool can fill the overall credit requirement with courses the student has chosen.

Run `pnpm --filter @vibechecker/cusis-solver test` for the fixture and property cases. Run `pnpm cusis:bench` from the repository root for both latency gates on the pinned catalog. The benchmark fetches the catalog once and times only the solver calls.
