---
description: Design a scoped solution using the actual target architecture
argument-hint: "<work-id, source, or request>"
---

Read the requirement, project instructions, effective configuration and actual affected code. Use the architect role in `roles/architect.md`. Verify named files, symbols and API signatures before referencing them.

For significant work write `plan.md` using `templates/plan-template.md`: approach, affected projects/contracts, dependency ordering, relevant risks and verification. For simple changes record the short approach with the checklist. Follow project architecture and command conventions. Respect plan-only requests and configured gates; do not impose a universal language or branch workflow.

For contract-driven features, include a verification design table: each required registered check from `config/verification/registry.json` with its oracle and a negative control that must fail.
