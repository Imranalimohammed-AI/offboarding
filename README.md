# Bulk IT Offboarding Automation

Processes IT offboarding tickets in bulk — reads a CSV of departing employees and disables their accounts across every configured domain and application.

## Files

| File | Purpose |
|---|---|
| `offboard_bulk.py` | Main automation script |
| `offboard_config.yaml` | Tech agents update this to add/remove targets |
| `offboard_ui.py` | Optional Tkinter GUI wrapper |
| `tickets_template.csv` | CSV input template — copy and fill for each batch |
| `.env.example` | Credentials template — copy to `.env` |
| `requirements.txt` | Python dependencies |
| `requirements.in` | Source dependencies |
| `ARCHITECTURE.md` | Architecture and design reference |

## Quick start

```powershell
# 1. Install dependencies
cd AI-Vibecoding
.\.venv\Scripts\Activate.ps1
uv pip install pyyaml requests

# 2. Copy and fill the tickets CSV
Copy-Item offboarding\tickets_template.csv offboarding\my_batch.csv
# Edit my_batch.csv — add ticket_number and email for each departing employee

# 3. Dry-run first (no changes made)
python offboarding\offboard_bulk.py offboarding\my_batch.csv --dry-run

# 4. Run for real
python offboarding\offboard_bulk.py offboarding\my_batch.csv
```

## CSV format

Required columns: `ticket_number`, `email`
Optional columns: `username`, `full_name`, `department`

```csv
ticket_number,email,username,full_name,department
INC-2026-001,jane.doe@cotiviti.com,jdoe,Jane Doe,Engineering
```

## Setting credentials

Credentials are **never** stored in config files — use environment variables:

```powershell
# Active Directory — uses current Windows session (no vars needed for CORP domain)

# ServiceNow
$env:SERVICENOW_USER = "svc_offboard"
$env:SERVICENOW_PASS = "your-password"

# Okta
$env:OKTA_TOKEN = "your-api-token"

# Generic bearer auth app
$env:MYAPP_TOKEN = "your-token"
```

## Configuring targets

Edit `offboard_config.yaml` — flip `enabled: true` and set the correct server or endpoint for each target. Three handler types are supported:

| Type | What it does |
|---|---|
| `active_directory` | Runs `Disable-ADAccount` via PowerShell, stamps description with ticket number |
| `rest_api` | Calls any REST endpoint (basic / bearer / API key auth) |
| `custom_powershell` | Runs a `.ps1` script — receives `-Email`, `-Username`, `-TicketNumber` |

## Output

Every run produces two files in `offboarding_logs/`:

- `offboard_YYYYMMDD_HHMMSS.log` — full timestamped audit trail
- `offboard_report_YYYYMMDD_HHMMSS.csv` — one row per action, per ticket

Exit codes: `0` = all succeeded, `2` = at least one failure (CI/ITSM safe).
