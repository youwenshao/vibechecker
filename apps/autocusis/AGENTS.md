# AutoCUSIS

Read RFC 007 and RFC 008 in docs/rfcs before changing this product.

- Keep AutoCUSIS on its own origin, with product-specific cookies and secrets. Use Supabase Auth and the `cusis` schema for planner data.
- Require sign-in, Turnstile admission and versioned consent before using DeepSeek. Redact identifiers on the outbound path. Keep message content out of logs and telemetry.
- Use deterministic catalog, requirement and solver results for facts and feasibility. Require student approval for planner writes. Keep CUSIS credentials and enrolment actions outside the product.
- Run `pnpm verify` from the repository root. The browser and launch gates are in RFC 008.
