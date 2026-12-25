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


# Chaque outil a son format. Ces fonctions le ramènent à (sévérité, règle, endroit).


def gitleaks(report):
    for leak in report or []:
        yield "CRITICAL", leak["RuleID"], f"{leak['File']}:{leak['StartLine']}"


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
        )


def trivy(report):
    for target in report.get("Results") or []:
        name = target["Target"]
        for vuln in target.get("Vulnerabilities") or []:
            where = f"{name}: {vuln['PkgName']} {vuln['InstalledVersion']}"
            yield vuln["Severity"], vuln["VulnerabilityID"], where
        for issue in target.get("Misconfigurations") or []:
            if issue.get("Status", "FAIL") == "FAIL":
                yield issue["Severity"], issue["ID"], name
        for secret in target.get("Secrets") or []:
            yield secret["Severity"], secret["RuleID"], name


def zap(report):
    levels = {"3": "HIGH", "2": "MEDIUM", "1": "LOW", "0": "INFO"}
    for site in report["site"]:
        for alert in site["alerts"]:
            yield levels[alert["riskcode"]], alert["pluginid"], alert["alert"]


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
        e["tool"] == tool
        and e["id"] == rule
        and e.get("path", "") in where
        and e["expires"] >= today
        for e in exceptions
    )


def main():
    folder = pathlib.Path(sys.argv[1])
    policy = load_json(ROOT / "security/policy.json")
    exceptions = load_json(ROOT / "security/exceptions.json")
    for e in exceptions:
        if not all(
            e.get(key) for key in ("tool", "id", "reason", "approved_by", "expires")
        ):
            sys.exit(f"Exception incomplète : {e}")

    table = [
        "| Rapport | " + " | ".join(SEVERITIES) + " | Acceptés |",
        "|---" * 7 + "|",
    ]
    problems = []

    for tool, read in REPORTS.items():
        try:
            findings = list(read(load_json(folder / f"{tool}.json")))
        except (OSError, ValueError, KeyError, TypeError) as error:
            problems.append(
                f"{tool} : rapport absent ou illisible ({type(error).__name__})"
            )
            continue

        count = dict.fromkeys(SEVERITIES, 0)
        accepted = 0
        for severity, rule, where in findings:
            severity = severity.upper() if severity.upper() in SEVERITIES else "INFO"
            # Certaines règles sont plus graves pour nous que ce qu'en dit l'outil
            if severity != "CRITICAL" and rule in policy["escalate_to_high"].get(
                tool, []
            ):
                severity = "HIGH"
            if is_accepted(tool, rule, where, exceptions):
                accepted += 1
                continue
            count[severity] += 1
            if severity in policy["block"]:
                problems.append(f"{severity} · {tool} · {rule} · {where}")

        table.append(
            f"| {tool} | "
            + " | ".join(str(count[s]) for s in SEVERITIES)
            + f" | {accepted} |"
        )

    if problems:
        verdict = f"❌ Bloqué : {len(problems)} problème(s) à corriger"
    else:
        verdict = "✅ Rien de bloquant"
    summary = "\n".join(
        [f"## {verdict}", "", *table, "", *[f"- {p}" for p in problems[:50]]]
    )

    print(summary)
    if path := os.getenv("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as file:
            file.write(summary + "\n")

    # En mode "audit" on affiche seulement ; en mode "enforce" on bloque
    sys.exit(1 if problems and policy["mode"] == "enforce" else 0)


if __name__ == "__main__":
    main()
