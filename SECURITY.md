# Security Policy

## Supported Versions
| Version | Supported |
|---------|-----------|
| `main` | ✅ |
| `develop` | ✅ |
| Older | ❌ |

## Reporting
**Do not open public issues for security vulnerabilities.**
Email: imranali.mohammed@cotiviti.com
Response within 48 hours, fix timeline within 7 days.

## Security Controls
| Control | Implementation |
|---------|---------------|
| Credentials | Environment variables or config file only — never hardcoded |
| Employee data | PII handled in-memory; not written to logs beyond audit requirements |
| Audit log | Append-only; never modified after write |
| Config | `offboard_config.yaml` excluded from version control if it contains secrets |
| CSV input | Validated and sanitised before processing |
