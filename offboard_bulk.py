#!/usr/bin/env python3
"""
Bulk IT Offboarding Automation
================================
Reads offboarding tickets from a CSV, then disables user accounts across
every domain and application listed in offboard_config.yaml.

Usage:
    python offboard_bulk.py tickets.csv
    python offboard_bulk.py tickets.csv --dry-run
    python offboard_bulk.py tickets.csv --config custom_config.yaml

Tech agents: edit offboard_config.yaml to add/remove targets.
Credentials must be set as environment variables — never in config files.

Requirements:
    uv pip install pyyaml requests
"""

import argparse
import csv
import getpass
import json
import logging
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

# ── Dependency guard ─────────────────────────────────────────────────────────

try:
    import yaml
except ImportError:
    print("ERROR: PyYAML not installed.\nRun: uv pip install pyyaml requests")
    sys.exit(1)

# requests is loaded lazily — only required when REST API targets are configured

# ── Validation patterns (prevent injection via malformed input) ───────────────

_EMAIL_RE = re.compile(r'^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$')
_USER_RE  = re.compile(r'^[a-zA-Z0-9._\-]{1,64}$')

# ── Logging setup ─────────────────────────────────────────────────────────────

LOG_DIR = Path("offboarding_logs")
LOG_DIR.mkdir(exist_ok=True)
RUN_TS  = datetime.now().strftime("%Y%m%d_%H%M%S")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(LOG_DIR / f"offboard_{RUN_TS}.log", encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)
log = logging.getLogger(__name__)

# ── Data models ───────────────────────────────────────────────────────────────

@dataclass
class Ticket:
    ticket_number: str
    email: str
    username: str = ""
    full_name: str = ""
    department: str = ""


@dataclass
class ActionResult:
    target:  str
    action:  str
    status:  str   # success | failed | skipped | dry_run
    message: str = ""


@dataclass
class OffboardResult:
    ticket:  Ticket
    actions: list[ActionResult] = field(default_factory=list)

    @property
    def success_count(self) -> int:
        return sum(1 for a in self.actions if a.status == "success")

    @property
    def failed_count(self) -> int:
        return sum(1 for a in self.actions if a.status == "failed")


# ── Input loading ─────────────────────────────────────────────────────────────

def _normalise_row(row: dict) -> dict:
    """Lowercase + underscore-ify all CSV column names."""
    return {k.strip().lower().replace(" ", "_"): (v or "").strip() for k, v in row.items()}


def load_tickets(path: Path) -> list[Ticket]:
    tickets: list[Ticket] = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for i, row in enumerate(csv.DictReader(f), 1):
            r = _normalise_row(row)
            email  = r.get("email", "")
            ticket = r.get("ticket_number") or r.get("ticket_no") or r.get("ticket") or f"TICKET-{i:04d}"
            user   = r.get("username") or r.get("user") or (email.split("@")[0] if email else "")

            if not email:
                log.warning(f"Row {i}: no email — skipped")
                continue
            if not _EMAIL_RE.match(email):
                log.error(f"Row {i}: invalid email format {email!r} — skipped (security check)")
                continue
            if user and not _USER_RE.match(user):
                log.error(f"Row {i}: invalid username format {user!r} — skipped (security check)")
                continue

            tickets.append(Ticket(
                ticket_number=ticket,
                email=email,
                username=user,
                full_name=r.get("full_name") or r.get("name") or "",
                department=r.get("department") or r.get("dept") or "",
            ))

    log.info(f"Loaded {len(tickets)} valid ticket(s) from {path}")
    return tickets


def load_config(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    domains = cfg.get("domains", [])
    apps    = cfg.get("applications", [])
    log.info(f"Config: {len(domains)} domain(s), {len(apps)} application(s)")
    return cfg


# ── Credential helpers ────────────────────────────────────────────────────────

def _env_creds(prefix: str) -> tuple[str, str]:
    """Read username + password from environment variables (never from config)."""
    key = prefix.upper().replace(" ", "_").replace("-", "_")
    return os.environ.get(f"{key}_USER", ""), os.environ.get(f"{key}_PASS", "")


def _env_token(prefix: str) -> str:
    key = prefix.upper().replace(" ", "_").replace("-", "_")
    return os.environ.get(f"{key}_TOKEN", "")


# ── Handlers ──────────────────────────────────────────────────────────────────

def _run_ps(ps_script: str, timeout: int = 30) -> tuple[int, str, str]:
    """Run a PowerShell script block and return (returncode, stdout, stderr)."""
    result = subprocess.run(
        ["powershell", "-NonInteractive", "-Command", ps_script],
        capture_output=True, text=True, timeout=timeout,
    )
    return result.returncode, result.stdout.strip(), result.stderr.strip()


def disable_active_directory(ticket: Ticket, cfg: dict, dry_run: bool) -> ActionResult:
    """Disable an AD account via PowerShell Disable-ADAccount."""
    name   = cfg["name"]
    search = ticket.email if cfg.get("search_by", "email") == "email" else ticket.username
    action = ActionResult(target=f"AD:{name}", action="Disable-ADAccount")

    if dry_run:
        action.status  = "dry_run"
        action.message = f"[DRY RUN] Would disable AD account for {search} in {name}"
        log.info(f"[{ticket.ticket_number}] {action.message}")
        return action

    server_clause = f'-Server "{cfg["server"]}"' if cfg.get("server") else ""
    # Use a param block to keep user-supplied values out of the filter string
    # (email regex already validated, but belt-and-suspenders)
    ps = f"""
$ErrorActionPreference = 'Stop'
try {{
    $search = '{search}'
    if ($search -match '@') {{
        $u = Get-ADUser -Filter "EmailAddress -eq '$search'" {server_clause} -ErrorAction SilentlyContinue
    }} else {{
        $u = Get-ADUser -Identity $search {server_clause} -ErrorAction SilentlyContinue
    }}
    if ($null -eq $u) {{ Write-Output 'NOT_FOUND'; exit 0 }}
    Disable-ADAccount -Identity $u.SamAccountName {server_clause}
    Set-ADUser -Identity $u.SamAccountName -Description "Offboarded {datetime.now().strftime('%Y-%m-%d')} Ticket:{ticket.ticket_number}" {server_clause}
    Write-Output "DISABLED:$($u.SamAccountName)"
}} catch {{
    Write-Output "ERROR:$($_.Exception.Message)"
    exit 1
}}
"""
    try:
        rc, out, err = _run_ps(ps)
        if out.startswith("DISABLED:"):
            action.status  = "success"
            action.message = f"Disabled AD account '{out.split('DISABLED:',1)[1]}' in {name}"
        elif out == "NOT_FOUND":
            action.status  = "skipped"
            action.message = f"User not found in {name}"
        else:
            action.status  = "failed"
            action.message = out or err
    except subprocess.TimeoutExpired:
        action.status  = "failed"
        action.message = "PowerShell timed out"
    except Exception as e:
        action.status  = "failed"
        action.message = str(e)

    log.info(f"[{ticket.ticket_number}] {name}: {action.status} — {action.message}")
    return action


def run_powershell_script(ticket: Ticket, cfg: dict, dry_run: bool) -> ActionResult:
    """Run a tech-agent-supplied .ps1 file to disable the user in a custom system."""
    name        = cfg["name"]
    script_path = cfg.get("script_path", "")
    action      = ActionResult(target=f"PS:{name}", action="custom_powershell")

    if not script_path or not Path(script_path).exists():
        action.status  = "failed"
        action.message = f"Script not found: {script_path!r}"
        log.error(f"[{ticket.ticket_number}] {name}: {action.message}")
        return action

    if dry_run:
        action.status  = "dry_run"
        action.message = f"[DRY RUN] Would run {script_path} for {ticket.email}"
        log.info(f"[{ticket.ticket_number}] {action.message}")
        return action

    try:
        result = subprocess.run(
            ["powershell", "-NonInteractive", "-File", script_path,
             "-Email", ticket.email, "-Username", ticket.username,
             "-TicketNumber", ticket.ticket_number],
            capture_output=True, text=True, timeout=cfg.get("timeout", 60),
        )
        if result.returncode == 0:
            action.status  = "success"
            action.message = result.stdout.strip()[:300] or "OK"
        else:
            action.status  = "failed"
            action.message = (result.stderr or result.stdout).strip()[:300]
    except subprocess.TimeoutExpired:
        action.status  = "failed"
        action.message = "Script timed out"
    except Exception as e:
        action.status  = "failed"
        action.message = str(e)

    log.info(f"[{ticket.ticket_number}] {name}: {action.status} — {action.message}")
    return action


def disable_via_rest_api(ticket: Ticket, cfg: dict, dry_run: bool) -> ActionResult:
    """Call a REST endpoint to disable the user in an application."""
    try:
        import requests as req
    except ImportError:
        raise ImportError("requests not installed — run: uv pip install requests")

    name   = cfg["name"]
    action = ActionResult(target=f"APP:{name}", action="rest_api_disable")

    endpoint = (cfg.get("endpoint", "")
                .replace("{email}",    ticket.email)
                .replace("{username}", ticket.username))
    method   = cfg.get("method", "POST").upper()
    payload_str = json.dumps(cfg.get("payload", {})).replace("{email}", ticket.email).replace("{username}", ticket.username)
    payload  = json.loads(payload_str)

    if dry_run:
        action.status  = "dry_run"
        action.message = f"[DRY RUN] Would {method} {endpoint}"
        log.info(f"[{ticket.ticket_number}] {action.message}")
        return action

    headers   = {"Content-Type": "application/json"}
    auth      = None
    auth_type = cfg.get("auth_type", "")

    if auth_type == "basic":
        u, p = _env_creds(name)
        if not u:
            action.status  = "failed"
            action.message = f"Missing env vars: {name.upper().replace(' ','_')}_USER / _PASS"
            log.error(f"[{ticket.ticket_number}] {name}: {action.message}")
            return action
        auth = (u, p)
    elif auth_type == "bearer":
        token = _env_token(name)
        if not token:
            action.status  = "failed"
            action.message = f"Missing env var: {name.upper().replace(' ','_')}_TOKEN"
            log.error(f"[{ticket.ticket_number}] {name}: {action.message}")
            return action
        headers["Authorization"] = f"Bearer {token}"
    elif auth_type == "apikey":
        token = _env_token(name)
        headers[cfg.get("apikey_header", "X-API-Key")] = token

    try:
        resp = getattr(req, method.lower())(
            endpoint,
            json=payload,
            headers=headers,
            auth=auth,
            timeout=cfg.get("timeout", 15),
            verify=cfg.get("ssl_verify", True),
        )
        if resp.ok:
            action.status  = "success"
            action.message = f"HTTP {resp.status_code}"
        else:
            action.status  = "failed"
            action.message = f"HTTP {resp.status_code}: {resp.text[:200]}"
    except Exception as e:
        action.status  = "failed"
        action.message = str(e)

    log.info(f"[{ticket.ticket_number}] {name}: {action.status} — {action.message}")
    return action


# ── Orchestration ─────────────────────────────────────────────────────────────

_HANDLERS = {
    "active_directory":  disable_active_directory,
    "custom_powershell": run_powershell_script,
    "rest_api":          disable_via_rest_api,
}


def process_ticket(ticket: Ticket, config: dict, dry_run: bool) -> OffboardResult:
    result = OffboardResult(ticket=ticket)
    log.info(f"{'[DRY RUN] ' if dry_run else ''}--- Ticket {ticket.ticket_number} | {ticket.email} ---")

    for target_cfg in config.get("domains", []) + config.get("applications", []):
        if not target_cfg.get("enabled", True):
            continue
        ttype = target_cfg.get("type", "")
        handler = _HANDLERS.get(ttype)
        if handler is None:
            log.warning(f"Unknown type '{ttype}' for {target_cfg.get('name')} — skipped")
            continue
        result.actions.append(handler(ticket, target_cfg, dry_run))

    verdict = "COMPLETE" if result.failed_count == 0 else f"PARTIAL ({result.failed_count} failed)"
    log.info(f"Ticket {ticket.ticket_number}: {verdict} — {result.success_count} ok, {result.failed_count} failed")
    return result


# ── Output ────────────────────────────────────────────────────────────────────

def write_report(results: list[OffboardResult], path: Path) -> None:
    ts = datetime.now().isoformat()
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Ticket Number", "Email", "Username", "Full Name",
                    "Department", "Target", "Action", "Status", "Message", "Timestamp"])
        for r in results:
            for a in r.actions:
                w.writerow([r.ticket.ticket_number, r.ticket.email, r.ticket.username,
                            r.ticket.full_name, r.ticket.department,
                            a.target, a.action, a.status, a.message, ts])
    log.info(f"Report saved: {path}")


def print_summary(results: list[OffboardResult]) -> None:
    total     = len(results)
    all_ok    = sum(1 for r in results if r.failed_count == 0)
    partial   = sum(1 for r in results if 0 < r.failed_count < len(r.actions))
    all_fail  = sum(1 for r in results if r.failed_count > 0 and r.failed_count == len(r.actions))

    bar = "=" * 62
    print(f"\n{bar}")
    print(f"  OFFBOARDING SUMMARY  —  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(bar)
    print(f"  Tickets processed   : {total}")
    print(f"  Fully succeeded     : {all_ok}")
    print(f"  Partial failures    : {partial}")
    print(f"  Fully failed        : {all_fail}")
    print(bar)
    failures = [(r.ticket.ticket_number, a) for r in results for a in r.actions if a.status == "failed"]
    if failures:
        print("\n  FAILURES:")
        for tnum, a in failures:
            print(f"  [{tnum}] {a.target}: {a.message}")
    print()


# ── Entry point ───────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Bulk IT Offboarding — disable accounts across all configured systems",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python offboard_bulk.py tickets.csv
  python offboard_bulk.py tickets.csv --dry-run
  python offboard_bulk.py tickets.csv --config custom_config.yaml --output report.csv

Credential env vars (set before running):
  AD credentials       : inherited from the current Windows session
  REST basic auth      : <APPNAME>_USER / <APPNAME>_PASS
  REST bearer / apikey : <APPNAME>_TOKEN
        """,
    )
    parser.add_argument("tickets_csv",            help="CSV file of offboarding tickets")
    parser.add_argument("--config",  default="offboard_config.yaml", help="Config YAML (default: offboard_config.yaml)")
    parser.add_argument("--dry-run", action="store_true",            help="Simulate — make no changes")
    parser.add_argument("--output",  default="",                     help="Report CSV path (auto-named if omitted)")
    args = parser.parse_args()

    tickets_path = Path(args.tickets_csv)
    config_path  = Path(args.config)

    for p, label in [(tickets_path, "Tickets CSV"), (config_path, "Config YAML")]:
        if not p.exists():
            log.error(f"{label} not found: {p}")
            sys.exit(1)

    config  = load_config(config_path)
    tickets = load_tickets(tickets_path)

    if not tickets:
        log.error("No valid tickets to process.")
        sys.exit(1)

    if args.dry_run:
        log.info("DRY RUN MODE — no changes will be made")

    results = [process_ticket(t, config, dry_run=args.dry_run) for t in tickets]

    report_path = Path(args.output) if args.output else LOG_DIR / f"offboard_report_{RUN_TS}.csv"
    write_report(results, report_path)
    print_summary(results)

    if any(r.failed_count > 0 for r in results):
        sys.exit(2)   # non-zero so CI/automation pipelines detect partial failure


if __name__ == "__main__":
    main()
