# AGENTS.md – Abwesenheitsplanung

## Project context

Read `README.md` before working. It contains the project goal, confirmed requirements, open business decisions, architecture and roadmap. Treat open decisions as unresolved, not as permission to invent production rules. Keep the current milestone narrow; start with v0.2 unless instructed otherwise.

Use the existing `AP-Backend` (FastAPI) and `AP-Frontend` (Vite, vanilla TypeScript and Tailwind CSS) projects. Keep the frontend framework-free.

## Working conventions

- Communicate with the maintainer in German (Swiss spelling, ss). Write code, identifiers, comments and commit messages in English; user-facing UI in German (de-CH).
- Inspect the repository, existing changes and available tools before editing. Preserve existing user changes, the legacy Excel prototype and Git history. Default integration branch is `master`.
- Prefer small, reviewable changes and a modular monolith. Avoid unnecessary dependencies or architecture. Keep business rules, validation and authorization server-side.
- Use Windows/Git Bash compatible commands; do not assume administrator rights, Docker or a local PostgreSQL server. Do not alter system settings or install system-level tools without approval.
- For multi-step work, describe the implementation plan first. Implement only the requested scope; do not add production integrations or silently change business rules. Document material assumptions and decisions.

## Safety and data integrity

- Use only synthetic data during local development. Bind development servers to loopback. Never read or modify production workbooks, network shares, HR systems or live Beekeeper data without explicit approval.
- Never commit secrets, `.env` files, local configs, databases, employee information, exports or real Excel files. Keep example configuration free of internal paths and credentials. No external sharing, push, merge, release tag or destructive Git command without explicit authorization.
- Do not invent external API endpoints, payloads or import formats. Consult provided API references or ask for the missing specification when needed.
- Never silently overwrite existing absences or undo manual corrections. Validate identifiers, dates and states; block conflicting changes. Design for idempotency, concurrency, transactions and traceable audit events.
- Enforce access on the server. Do not expose sensitive absence reasons outside authorized scope, including API payloads, exports, logs and history.

## Verification and handover

- Add focused tests for changed behaviour; run relevant tests, lint/type checks and build where available. Do not claim tests passed unless actually executed successfully.
- Report changed file paths, commands run, test results, blockers and assumptions. Provide exact local reproduction/verification steps; when the maintainer must paste a file manually, provide the complete file with its path.
- Update README or relevant docs if setup, behaviour or decisions change. Do not mark roadmap items complete before verification.
