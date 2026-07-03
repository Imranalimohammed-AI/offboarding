<div align="center">

# Employee Offboarding Automation

**Automated offboarding workflow for IT teams — account suspension, access revocation, and audit trail**

[![Python](https://img.shields.io/badge/Python-3.14-3776ab?style=flat-square&logo=python&logoColor=white)](https://python.org)
[![License: MIT](https://img.shields.io/badge/License-MIT-22c55e?style=flat-square)](LICENSE)
[![Branch](https://img.shields.io/badge/branch-main-3b82f6?style=flat-square&logo=git&logoColor=white)](https://github.com/Imranalimohammed-AI/offboarding)

*Cotiviti IT Engineering · Internal Operations Tool*

</div>

---

## Overview

A Python automation tool that streamlines the employee offboarding process for IT teams. Upload a CSV of employees to offboard, review the preview, and execute — the tool handles account suspension, access revocation, and generates an append-only audit trail.

---

## Features

- CSV upload with preview before execution
- Configurable via `offboard_config.yaml`
- Tkinter UI for guided workflow
- Append-only offboarding log
- Bulk processing with per-step result tracking

---

## Files

| File | Purpose |
|------|---------|
| `offboard_bulk.py` | Main automation script |
| `offboard_config.yaml` | Tech agents update this to add/remove targets |
| `offboard_ui.py` | Optional Tkinter GUI wrapper |
| `tickets_template.csv` | CSV input template — copy and fill for each batch |
| `.env.example` | Credentials template — copy to `.env` |
| `requirements.txt` | Python dependencies |

---

## Branch Strategy

```
main          ← production, protected (PR-only)
  └── develop ← integration, all PRs target here
        ├── feature/<name>
        ├── fix/<name>
        └── hotfix/<name>
```

---

## Quick Start

```powershell
# Clone
git clone git@github.com:Imranalimohammed-AI/offboarding.git
cd offboarding

# Create virtual environment
uv venv .venv
.\.venv\Scripts\Activate.ps1

# Install dependencies
uv pip install -r requirements.txt

# Configure
copy .env.example .env
# Edit .env with your credentials

# Run
python offboard_ui.py
```

---

## CSV Format

| Column | Required | Description |
|--------|----------|-------------|
| `email` | Yes | Employee email (unique identifier) |
| `employee_id` | No | Reference ID |
| `reason` | No | Resignation · Termination · Contract end |
| `notes` | No | Notes for the audit log |

Use `tickets_template.csv` as a starting point.

---

## Security

| Control | Implementation |
|---------|---------------|
| Credentials | Environment variables or config file only |
| Employee PII | In-memory only; minimal persistence |
| Audit log | Append-only — never modified after write |
| CSV input | Validated and sanitised before processing |

See [SECURITY.md](SECURITY.md) for the full policy.

---

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for branching strategy and PR guidelines.

## License

MIT © 2026 Imranali Mohammed — see [LICENSE](LICENSE)
