# Contributing

Thank you for improving Citizen Karen. Changes should make civic filing clearer, safer, or more accessible without overstating an agency integration.

1. Open or reference an issue that describes the citizen outcome and privacy implications.
2. Branch from `main` and keep the change focused.
3. Use synthetic data only. Never commit complaint content, personal information, tracking IDs, credentials, or local databases.
4. Run the complete verification suite in the root README.
5. Update tests, API contracts, and documentation with behavior changes.
6. Open a pull request using the repository template.

Pull requests must pass the repository gates before landing: backend lint, formatting,
typing, coverage and dependency audit; frontend lint, tests, build, browser smoke and
dependency audit; Compose validation; Postgres/Redis service integration; CodeQL;
secret scanning; container builds and high/critical image scans; SBOM generation; and
the strict documentation build. The service integration gate exercises the synthetic
submit, track, retry, evidence and delete workflow. Do not replace it with mocks.

New agency automation requires legal-risk, consent, data-minimization, accessibility, connector-failure, and fallback review. A directory link to an official site is preferred until those checks are complete.

Please follow the [Code of Conduct](CODE_OF_CONDUCT.md) and report vulnerabilities through [private security advisories](SECURITY.md).
