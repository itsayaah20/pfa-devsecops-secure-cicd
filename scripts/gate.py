#!/usr/bin/env python3
"""Le gate : il lit les rapports des scanners et décide si on peut livrer.

    python3 scripts/gate.py reports

La règle est simple :
- on bloque dès qu'il y a un résultat CRITICAL ou HIGH (un secret est toujours CRITICAL) ;
- un rapport manquant bloque aussi : pas de rapport, pas de livraison ;
- on peut accepter un risque dans security/exceptions.json, avec une raison et une date de fin.
"""

import datetime as dt
import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SEVERITIES = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"]


# Chaque outil a son format. Ces fonctions le ramènent à (sévérité, règle, endroit, titre).


def gitleaks(report):
    for leak in report or []:
        where = f"{leak['File']}:{leak['StartLine']}"
        yield "CRITICAL", leak["RuleID"], where, leak.get("Description", "")


def semgrep(report):
    levels = {
        "CRITICAL": "CRITICAL",
        "ERROR": "HIGH",
        "HIGH": "HIGH",
        "WARNING": "MEDIUM",
        "MEDIUM": "MEDIUM",
    }
    for result in report["results"]:
        severity = levels.get(result["extra"]["severity"], "LOW")
        yield (
            severity,
            result["check_id"],
            f"{result['path']}:{result['start']['line']}",
            result["extra"].get("message", ""),
        )


def trivy(report):
    for target in report.get("Results") or []:
        name = target["Target"]
        for vuln in target.get("Vulnerabilities") or []:
            where = f"{name}: {vuln['PkgName']} {vuln['InstalledVersion']}"
            title = vuln.get("Title", "")
            yield vuln["Severity"], vuln["VulnerabilityID"], where, title
        for issue in target.get("Misconfigurations") or []:
            if issue.get("Status", "FAIL") == "FAIL":
                yield issue["Severity"], issue["ID"], name, issue.get("Title", "")
        for secret in target.get("Secrets") or []:
            title = secret.get("Title", "")
            yield secret["Severity"], secret["RuleID"], name, title


def zap(report):
    levels = {"3": "HIGH", "2": "MEDIUM", "1": "LOW", "0": "INFO"}
    for site in report["site"]:
        for alert in site["alerts"]:
            count = len(alert.get("instances") or [])
            pages = f"{count} adresse{'s' if count > 1 else ''}"
            yield levels[alert["riskcode"]], alert["pluginid"], pages, alert["alert"]


# Les rapports attendus : nom du fichier -> comment le lire
REPORTS = {
    "gitleaks": gitleaks,  # secrets
    "semgrep": semgrep,  # SAST
    "trivy-fs": trivy,  # dépendances
    "trivy-config": trivy,  # Dockerfile, Kubernetes, Terraform
    "trivy-image": trivy,  # image Docker
    "zap": zap,  # DAST
}


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def is_accepted(tool, rule, where, exceptions):
    today = dt.date.today().isoformat()
    return any(
        e["tool"] == tool and e["id"] == rule and e.get("path", "") in where and e["expires"] >= today
        for e in exceptions
    )


def analyse(tool, folder, policy, exceptions):
    """Lit un rapport et applique la politique : (sévérité, règle, endroit, titre, accepté)."""
    for severity, rule, where, title in REPORTS[tool](load_json(folder / f"{tool}.json")):
        severity = severity.upper() if severity.upper() in SEVERITIES else "INFO"
        # Certaines règles sont plus graves pour nous que ce qu'en dit l'outil
        escalated = rule in policy["escalate_to_high"].get(tool, [])
        if escalated and severity != "CRITICAL":
            severity = "HIGH"
        accepted = is_accepted(tool, rule, where, exceptions)
        yield severity, rule, where, " ".join((title or "").split()), accepted


def main():
    folder = pathlib.Path(sys.argv[1])
    policy = load_json(ROOT / "security/policy.json")
    exceptions = load_json(ROOT / "security/exceptions.json")
    for e in exceptions:
        if not all(e.get(key) for key in ("tool", "id", "reason", "approved_by", "expires")):
            sys.exit(f"Exception incomplète : {e}")

    table = [
        "| Rapport | " + " | ".join(SEVERITIES) + " | Acceptés |",
        "|---" * 7 + "|",
    ]
    problems = []

    for tool in REPORTS:
        try:
            findings = list(analyse(tool, folder, policy, exceptions))
        except (OSError, ValueError, KeyError, TypeError) as error:
            problems.append(f"{tool} : rapport absent ou illisible ({type(error).__name__})")
            continue

        count = dict.fromkeys(SEVERITIES, 0)
        accepted = 0
        for severity, rule, where, title, is_ok in findings:
            if is_ok:
                accepted += 1
                continue
            count[severity] += 1
            if severity in policy["block"]:
                detail = f" · {title[:120]}" if title else ""
                problems.append(f"{severity} · {tool} · {rule} · {where}{detail}")

        table.append(f"| {tool} | " + " | ".join(str(count[s]) for s in SEVERITIES) + f" | {accepted} |")

    if problems:
        verdict = f"❌ Bloqué : {len(problems)} problème(s) à corriger"
    else:
        verdict = "✅ Rien de bloquant"
    summary = "\n".join([f"## {verdict}", "", *table, "", *[f"- {p}" for p in problems[:50]]])

    print(summary)
    if path := os.getenv("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as file:
            file.write(summary + "\n")

    # En mode "audit" on affiche seulement ; en mode "enforce" on bloque
    sys.exit(1 if problems and policy["mode"] == "enforce" else 0)


if __name__ == "__main__":
    main()
