# Known limitations

- The demo's categories and confidence estimates are learned from synthetic English complaints. Accuracy on translated complaints, highly ambiguous wording, and out-of-distribution data is lower and must be measured separately.
- Primary triage is automatic only when confidence and an approved, unambiguous destination permit it. Central staff can route cases manually across all supported sectors.
- Partial document or manual PII removal cannot remove every personal name or contextual identifier from a synthetic or real dataset. Use only demo complaints. Automated retention and deletion tooling is not implemented.
- Gated AI4Bharat resources cannot be accessed anonymously. NLLB permits noncommercial use. Lingua and Kannada script detection cover the default detection route, and IndicLID fastText weights can be configured explicitly. IndicXlit support is optional and unverified in this environment.
- The application stores AI suggestions and answers as plain text. Captured amounts and reference IDs get lexical checks. Those checks cannot prove grammatical or factual equivalence across languages.
- The included authored benchmark is small and independently unreviewed. In the absence of an appropriate utility dataset, CityPower supports manual classification and routing.
- The MongoDB standalone configuration has no transaction spanning receipts, jobs, messages and audit writes. Receipt reconciliation and scoped optimistic changes cover the tested failure paths. Production use would require stronger guarantees, a retention policy, and an operations review.
