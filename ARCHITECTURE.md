# Architecture — Bulk IT Offboarding Automation

## Component overview

```
offboarding/
  offboard_bulk.py      CLI entry point + orchestration
    ├── load_tickets()  parse + validate CSV input
    ├── load_config()   parse YAML config (safe_load)
    ├── process_ticket() dispatch to handlers per target
    │     ├── disable_active_directory()   PowerShell Disable-ADAccount
    │     ├── run_powershell_script()      custom .ps1 (tech-agent supplied)
    │     └── disable_via_rest_api()       HTTP PATCH/POST with auth
    ├── write_report()  CSV audit report
    └── print_summary() console summary table

  offboard_config.yaml  target definitions (domains + applications)
  tickets_template.csv  input CSV schema
  offboarding_logs/     auto-created, one log + report per run
```

## Execution flow

```
CLI: python offboard_bulk.py tickets.csv [--dry-run]
  └─► load_config()         parse YAML → domains list + applications list
        └─► load_tickets()  parse CSV → list[Ticket] (validates email + username)
              └─► for each Ticket:
                    └─► process_ticket()
                          └─► for each target in domains + applications:
                                └─► handler(ticket, cfg, dry_run)
                                      └─► ActionResult(status, message)
              └─► write_report() → offboarding_logs/offboard_report_*.csv
              └─► print_summary() → console
```

## Handler dispatch

```
target.type == "active_directory"  →  disable_active_directory()
                                        PowerShell: Get-ADUser + Disable-ADAccount
target.type == "custom_powershell" →  run_powershell_script()
                                        subprocess: powershell -File script.ps1
target.type == "rest_api"          →  disable_via_rest_api()
                                        requests.patch/post with basic/bearer/apikey
```

## Security design

| Control | Implementation |
|---|---|
| Input validation | `_EMAIL_RE` and `_USER_RE` regex on every CSV row before any action |
| No credentials in config | All passwords/tokens read from env vars (`_env_creds()`, `_env_token()`) |
| PowerShell injection prevention | Email already regex-validated before interpolation into PS filter |
| Dry-run mode | `--dry-run` flag short-circuits all handlers — logs intent only |
| Audit trail | Every action logged with ticket number, target, status, and timestamp |
| Exit codes | `0` = all ok, `2` = partial failure — safe for CI/ITSM pipelines |

## Credential naming convention

```
Domain / app name (uppercased, spaces → underscores):
  basic auth:  <NAME>_USER  /  <NAME>_PASS
  bearer:      <NAME>_TOKEN
  API key:     <NAME>_TOKEN  (header name from apikey_header in config)

Examples:
  SERVICENOW_USER, SERVICENOW_PASS
  OKTA_TOKEN
  MYAPP_TOKEN
```
