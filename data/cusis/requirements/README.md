# Pilot programme rules

The 2025–26 and 2026–27 directories each pin a revision of Computer Science, Artificial Intelligence, Chinese Language and Literature, the common University Core, New Asia College GE, and the term-load policy. The programme files carry their own discipline English and designated University GE areas. The University Core file also verifies the 123-unit total against a separate, distinct-course tally.

Each rule identifies its CUHK source and page or section. These are drafts with empty `verifiedBy` and `verifiedAt` fields. The production loader rejects them until a reviewer records both fields on every rule. The Chinese Language and Literature draft awaits the programme reviewer. The Computer Science and Artificial Intelligence elective rules record the published unit requirements and flag the eligible-course lists and stream conditions for review in the intake Study Scheme.

The pilot uses the standard four-year admission route. Placement requirements, exemptions, special arrangements, New Asia substitutions, and attendance decisions require individual evidence. New Asia is the initial college for fixture students. Its assembly rule asks for attendance review even if all six course credits are present.

Rules can express required courses, explicit alternatives, nested choices, course- or level-based unit pools, caps, exclusions, bucket minima, and distinct-term minima. The audit allocates each completed or planned course to at most one mandatory requirement. Only an explicit overlay, such as the graduation unit total, can reuse that credit. Tests load drafts through `loadPilotRequirements(input, "draft")`.

See the [AutoCUSIS architecture and pilot scope](../../../docs/rfcs/008-autocusis-architecture.md).
