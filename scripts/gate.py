#!/usr/bin/env python3
"""Quality gate : lit les rapports JSON, applique la politique, bloque ou alerte.

Usage : gate.py <dossier_rapports> <outil1,outil2,...>
Un rapport attendu mais absent ou illisible bloque (fail-closed).
"""

import datetime as dt
import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
ORDER = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"]


def gitleaks(data):
    for f in data or []:
        yield f["RuleID"], "CRITICAL", f"{f['File']}:{f['StartLine']}"


def bandit(data):
    for r in data["results"]:
        yield r["test_id"], r["issue_severity"], f"{r['filename']}:{r['line_number']}"


def semgrep(data):
    levels = {
        "CRITICAL": "CRITICAL",
        "ERROR": "HIGH",
        "HIGH": "HIGH",
        "WARNING": "MEDIUM",
        "MEDIUM": "MEDIUM",
    }
    for r in data["results"]:
        yield (
            r["check_id"],
            levels.get(r["extra"]["severity"], "LOW"),
            f"{r['path']}:{r['start']['line']}",
        )


def trivy(data):
    for res in data.get("Results") or []:
        for v in res.get("Vulnerabilities") or []:
            yield (
                v["VulnerabilityID"],
                v["Severity"],
                f"{res['Target']}:{v['PkgName']}@{v['InstalledVersion']}",
            )
        for m in res.get("Misconfigurations") or []:
            if m.get("Status", "FAIL") == "FAIL":
                yield m["ID"], m["Severity"], res["Target"]
        for s in res.get("Secrets") or []:
            yield s["RuleID"], s["Severity"], res["Target"]


def checkov(data):
    for block in data if isinstance(data, list) else [data]:
        for c in block.get("results", {}).get("failed_checks", []):
            # Sans clé API, Checkov ne fournit pas de sévérité : MEDIUM par défaut
            yield (
                c["check_id"],
                c.get("severity") or "MEDIUM",
                f"{c['file_path']}:{c['resource']}",
            )


def zap(data):
    levels = {"3": "HIGH", "2": "MEDIUM", "1": "LOW", "0": "INFO"}
    for site in data["site"]:
        for a in site["alerts"]:
            yield a["pluginid"], levels[a["riskcode"]], a["alert"]


PARSERS = {
    "gitleaks": gitleaks,
    "bandit": bandit,
    "semgrep": semgrep,
    "checkov": checkov,
    "zap": zap,
    "trivy-fs": trivy,
    "trivy-config": trivy,
    "trivy-image": trivy,
}


def is_excepted(tool, rule, where, exceptions):
    today = dt.date.today().isoformat()
    return any(
        e["tool"] == tool
        and e["id"] == rule
        and e.get("path", "") in where
        and e["expires"] >= today
        for e in exceptions
    )


def main():
    reports, expected = pathlib.Path(sys.argv[1]), sys.argv[2].split(",")
    policy = json.loads((ROOT / "security/policy.json").read_text())
    exceptions = json.loads((ROOT / "security/exceptions.json").read_text())
    for e in exceptions:
        if not all(
            e.get(k) for k in ("tool", "id", "reason", "approved_by", "expires")
        ):
            sys.exit(f"Exception incomplète : {e}")

    blocking, errors = [], []
    lines = [
        "## Quality gate",
        "",
        "| Outil | " + " | ".join(ORDER) + " | Exceptions |",
        "|---" * 7 + "|",
    ]
    for tool in expected:
        try:
            data = json.loads((reports / f"{tool}.json").read_text())
            findings = list(PARSERS[tool](data))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            errors.append(
                f"{tool} : rapport absent ou illisible ({type(exc).__name__})"
            )
            continue
        count, ignored = dict.fromkeys(ORDER, 0), 0
        for rule, severity, where in findings:
            severity = severity.upper() if severity.upper() in ORDER else "INFO"
            if (
                rule in policy["escalate_to_high"].get(tool, [])
                and severity != "CRITICAL"
            ):
                severity = "HIGH"
            if is_excepted(tool, rule, where, exceptions):
                ignored += 1
                continue
            count[severity] += 1
            if severity in policy["block"] or tool in policy["always_block_tools"]:
                blocking.append(f"{severity} | {tool} | {rule} | {where}")
        lines.append(
            f"| {tool} | "
            + " | ".join(str(count[s]) for s in ORDER)
            + f" | {ignored} |"
        )

    lines += [""] + [f"- ❌ {e}" for e in errors] + [f"- ❌ {b}" for b in blocking[:50]]
    failed = bool(blocking or errors)
    enforce = policy["mode"] == "enforce"
    lines.append(f"\n**Résultat : {'KO' if failed else 'OK'} — mode {policy['mode']}**")
    print("\n".join(lines))
    if summary := os.getenv("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    sys.exit(1 if failed and enforce else 0)


if __name__ == "__main__":
    main()
