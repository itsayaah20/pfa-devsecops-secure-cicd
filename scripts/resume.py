#!/usr/bin/env python3
"""Écrit les résultats d'un job dans son résumé GitHub (onglet « Summary » du run).

    python3 scripts/resume.py tests app
    python3 scripts/resume.py rapports reports gitleaks semgrep
    python3 scripts/resume.py image reports sbom.cdx.json

Les rapports sont lus par les fonctions du gate : le résumé d'un job et la décision
finale montrent donc toujours la même chose. Ce script n'a aucun effet sur la décision.
"""

import os
import pathlib
import sys
import xml.etree.ElementTree as ET

from gate import ROOT, SEVERITIES, analyse, load_json

TOOLS = {
    "gitleaks": ("Secrets", "Gitleaks, tout l'historique Git"),
    "semgrep": ("Code", "Semgrep"),
    "trivy-fs": ("Dépendances Python", "Trivy"),
    "trivy-config": ("Dockerfile, Kubernetes, Terraform", "Trivy"),
    "trivy-image": ("Paquets de l'image", "Trivy"),
    "zap": ("Application en marche", "OWASP ZAP"),
}
MAX_LINES = 40


def cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


def tests(folder):
    suite = ET.parse(folder / "junit.xml").getroot().find("testsuite")
    cases = suite.findall("testcase")
    failed = [c for c in cases if c.find("failure") is not None or c.find("error") is not None]
    skipped = [c for c in cases if c.find("skipped") is not None]
    passed = len(cases) - len(failed) - len(skipped)
    yield f"## Tests : {passed} réussis, {len(failed)} en échec, {len(skipped)} ignorés"
    yield ""
    coverage = folder / "coverage.xml"
    if coverage.exists():
        root = ET.parse(coverage).getroot()
        rate = 100 * float(root.get("line-rate"))
        yield f"Couverture : **{rate:.0f} %** des lignes ({root.get('lines-covered')} sur {root.get('lines-valid')}), minimum exigé 80 %."
        yield ""
    yield "| Test | Résultat | Durée |"
    yield "|---|---|---|"
    for case in cases:
        state = "échec" if case in failed else "ignoré" if case in skipped else "réussi"
        yield f"| `{case.get('name')}` | {state} | {1000 * float(case.get('time')):.0f} ms |"


def reports(folder, names):
    policy = load_json(ROOT / "security/policy.json")
    exceptions = load_json(ROOT / "security/exceptions.json")
    for tool in names:
        subject, scanner = TOOLS[tool]
        yield f"## {subject} ({scanner})"
        yield ""
        try:
            findings = list(analyse(tool, folder, policy, exceptions))
        except (OSError, ValueError, KeyError, TypeError) as error:
            yield f"Rapport absent ou illisible ({type(error).__name__}) : le gate bloquera."
            yield ""
            continue
        if not findings:
            yield "Aucun constat."
            yield ""
            continue

        # Une même règle peut toucher plusieurs fichiers : une ligne par règle
        grouped = {}
        for severity, rule, where, title, accepted in findings:
            places = grouped.setdefault((accepted, severity, rule, title), [])
            if where not in places:
                places.append(where)
        order = sorted(grouped.items(), key=lambda g: (g[0][0], SEVERITIES.index(g[0][1]), g[0][2]))
        yield "| Gravité | Règle | Constat | Où | Effet |"
        yield "|---|---|---|---|---|"
        for (accepted, severity, rule, title), places in order[:MAX_LINES]:
            effect = "accepté" if accepted else "**bloque**" if severity in policy["block"] else "signalé"
            quote = "" if tool == "zap" else "`"
            where = "<br>".join(f"{quote}{cell(p)}{quote}" for p in places[:4])
            if len(places) > 4:
                where += f"<br>et {len(places) - 4} autres"
            yield f"| {severity} | `{cell(rule)}` | {cell(title)[:160]} | {where} | {effect} |"
        if len(order) > MAX_LINES:
            yield ""
            yield f"{len(order) - MAX_LINES} autres règles dans le rapport complet (artefact du run)."
        yield ""


def image(folder, sbom):
    meta = load_json(folder / "trivy-image.json")["Metadata"]
    config = meta["ImageConfig"].get("config", {})
    env = dict(e.split("=", 1) for e in config.get("Env", []) if "=" in e)
    components = load_json(sbom).get("components", [])
    libraries = sum(c.get("type") == "library" for c in components)
    yield "## Image construite"
    yield ""
    yield "| | |"
    yield "|---|---|"
    yield f"| Système | {meta['OS']['Family']} {meta['OS']['Name']} |"
    yield f"| Python | {env.get('PYTHON_VERSION', 'inconnu')} |"
    yield f"| Utilisateur | {config.get('User') or '**root**'} |"
    yield f"| Taille | {meta['Size'] / 1e6:.0f} Mo |"
    yield f"| Inventaire (SBOM) | {libraries} paquets et bibliothèques |"
    yield ""


def main():
    command, folder, *rest = sys.argv[1:]
    folder = pathlib.Path(folder)
    try:
        if command == "tests":
            lines = list(tests(folder))
        elif command == "rapports":
            lines = list(reports(folder, rest))
        else:
            lines = list(image(folder, pathlib.Path(rest[0])))
    except (OSError, ET.ParseError, AttributeError, KeyError, ValueError) as error:
        # Une étape précédente a échoué : le job est déjà rouge, on le dit sans masquer sa cause
        lines = [f"Pas de résultat à afficher : {type(error).__name__}. Voir le journal du job."]
    text = "\n".join(lines) + "\n"
    print(text)
    if path := os.getenv("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as file:
            file.write(text + "\n")


if __name__ == "__main__":
    main()
