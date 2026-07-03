# Contributing to Employee Offboarding Automation

## Branching Strategy

| Branch | Purpose |
|--------|---------|
| `main` | Production-ready, protected — PR-only |
| `develop` | Integration — all PRs target here |
| `feature/<name>` | New features from `develop` |
| `fix/<name>` | Bug fixes from `develop` |
| `hotfix/<name>` | Critical fixes from `main` |

## Workflow
1. `git checkout -b feature/your-feature develop`
2. Commit with clear messages
3. Open PR targeting `develop`

## Commit Format
```
type(scope): short description
Types: feat | fix | docs | style | refactor | test | chore | security
```

## Security Requirements
- Credentials must come from environment variables or `offboard_config.yaml` only
- Never log employee PII beyond what is required for audit purposes
- Offboarding logs must remain append-only
- See [SECURITY.md](SECURITY.md)
