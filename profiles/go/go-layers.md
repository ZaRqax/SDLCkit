---
description: Clean-architecture layering rules for Go service code; loads when touching internal/**
paths:
  - "**/internal/**/*.go"
  - "**/cmd/**/*.go"
---

# Go layering rules (loaded only when editing Go service files)

The dependency direction is one-way: **domain → repository → service → transport(grpc)**.

- **`internal/domain/`** — pure entities. No imports of repository/service/transport, no gRPC, no SQL.
- **`internal/repository/`** — interfaces live here; Postgres impl under `repository/postgres/`
  (SQLC-generated under `repository/postgres/sqlc/` — never hand-edit), mocks under `repository/mocks/`.
- **`internal/service/`** — orchestration + business rules; the only layer that calls repositories;
  publishes Kafka events here.
- **`internal/transport/grpc/`** — handlers + proto↔domain mappers. **Never** import or call a
  repository. Always go through a service.

Checklist when you touch this layer:
- [ ] Did transport call only services (not repositories)?
- [ ] Did you define the interface/domain type before its implementation?
- [ ] Did you avoid a partial `domain.X{}` literal (fill all fields or use `optional.T[...]`)?
- [ ] If you changed an interface or SQL, did you regenerate (`task mocks` / `task sqlc`) instead of
      editing generated files?
- [ ] Factory pattern preserved for product-type-specific repository behavior?

## Local enforcement

These rules are checked mechanically on staged content, not only by review:

```bash
python3 tools/sdlc/guardrails/check.py staged --repo .
```

`.githooks/pre-commit` runs the same check. DOM001 reports a domain literal missing required fields
(fill them or declare an `optional.T` field); ARCH001 reports transport importing or calling a
repository (move the access into a service); GEN001 reports generated output that does not reproduce
from its registered input (regenerate and re-stage, never hand-edit). For contract-driven features,
`python3 tools/sdlc/verify.py gate --feature-dir <dir> --context <json> --evidence <json>` compares
recorded evidence with the approved contract; local results carry `authority: local` and never
authorize merge.
