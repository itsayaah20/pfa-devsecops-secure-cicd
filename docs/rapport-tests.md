# Rapport de tests : comparaison avant / après DevSecOps

Projet TaskApp, PFA « chaîne CI/CD sécurisée ». Rapport établi le 25 décembre 2026 à partir des exécutions GitHub
Actions du dépôt. Chaque chiffre renvoie à sa source.

## 1. Question posée et méthode

**Qu'apporte la chaîne DevSecOps par rapport à un pipeline CI classique, sur le même code ?**

| | Avant | Après |
|---|---|---|
| Pipeline | build et tests (lint, pytest) seulement | tests, Gitleaks, Bandit, Semgrep, Trivy (dépendances, configuration, image), Checkov, gate unique en mode `enforce` |
| Code analysé | 5 failles introduites volontairement | le même, à l'identique |
| Pull request | [#23](https://github.com/itsayaah20/pfa-devsecops-secure-cicd/pull/23), run [50798289834](https://github.com/itsayaah20/pfa-devsecops-secure-cicd/actions/runs/50798289834) | [#24](https://github.com/itsayaah20/pfa-devsecops-secure-cicd/pull/24), run [50798305250](https://github.com/itsayaah20/pfa-devsecops-secure-cicd/actions/runs/50798305250) |

Les deux PR ont été fermées sans fusion et leurs branches supprimées. La seule différence entre elles est le fichier
`.github/workflows/pipeline.yml`.

**Point important.** Le test unitaire d'injection SQL est désactivé dans les deux PR, pour que le gate aille jusqu'à
son tableau. S'il était actif, le pipeline « avant » échouerait aussi sur cette faille, comme le montre le run
[50634454918](https://github.com/itsayaah20/pfa-devsecops-secure-cicd/actions/runs/50634454918). Les tests écrits
par le développeur ne couvrent cependant que ce qu'il a prévu de tester : les quatre autres failles n'en ont aucun.

## 2. Résultats : détection des 5 failles

| Faille introduite | Fichier | Avant | Après : outil et règle |
|---|---|---|---|
| Faux jeton GitHub écrit en dur | `app/demo_secret.py` | non détectée | Gitleaks `github-pat` (CRITICAL) |
| Injection SQL (requête construite par concaténation) | `app/main.py` | non détectée (test désactivé) | Bandit `B608`, Semgrep `avoid-sqlalchemy-text` (HIGH) |
| Dépendance vulnérable `python-multipart==0.0.6` | `app/requirements.txt` | non détectée | Trivy dépendances et image : 5 CVE HIGH |
| Image exécutée en root (`USER` supprimé) | `app/Dockerfile` | non détectée | Semgrep `missing-user`, Trivy `DS-0002`, Checkov `CKV_DOCKER_3` (HIGH) |
| Escalade de privilèges autorisée dans Kubernetes | `k8s/base/app.yaml` | non détectée | Checkov `CKV_K8S_20` (HIGH) |
| **Bilan** | | **0 sur 5, pipeline vert** | **5 sur 5, gate rouge** |

Les cinq CVE : CVE-2024-24762, CVE-2024-53981, CVE-2026-24486, CVE-2026-42561, CVE-2026-53539.

### Tableau du gate « après » (run 50798305250)

| Outil | CRITICAL | HIGH | MEDIUM | LOW | Exceptions |
|---|---|---|---|---|---|
| gitleaks | 2 | 0 | 0 | 0 | 0 |
| bandit | 0 | 1 | 0 | 1 | 0 |
| semgrep | 0 | 2 | 0 | 0 | 0 |
| trivy-fs | 0 | 5 | 1 | 3 | 0 |
| trivy-config | 0 | 1 | 6 | 8 | 1 |
| checkov | 0 | 2 | 0 | 0 | 9 |
| trivy-image | 0 | 5 | 1 | 3 | 0 |

Résultat affiché : `KO — mode enforce`. Le gate liste **18 lignes bloquantes pour 5 failles** : plusieurs outils voient
la même faille, et les 5 CVE sont comptées dans les dépendances puis dans l'image.

Les 2 lignes Gitleaks désignent le même fichier et la même ligne. Gitleaks analyse l'historique de toutes les
branches récupérées, et les branches « avant » et « après » existaient en même temps : il faut compter **un seul
secret**.

**La complémentarité des outils se voit sur la dernière faille.** Seul Checkov la bloque : Trivy la classe au mieux
`MEDIUM` (6 résultats `MEDIUM` au lieu de 5 sur `main`), sous le seuil de blocage.

## 3. Métriques avant / après

| Métrique | Avant | Après | Source |
|---|---|---|---|
| Failles introduites détectées | 0 sur 5 | 5 sur 5 | runs 50798289834 et 50798305250 |
| Moment de détection | aucun | sur la PR, avant fusion | run 50798305250 |
| Durée du pipeline sur cette PR | 29 s | 128 s | mêmes runs |
| Durée médiane d'une PR avec le pipeline complet | — | 120 s (22 runs, de 102 à 141 s) | `gh run list` |
| Couverture des tests | seuil 80 %, 1 test désactivé | 100 % sur `main` (49 instructions), seuil 80 % en CI | mesure locale du 25/12, Python 3.12 |
| Faux positifs | non mesurable | aucun identifié, 6 exceptions justifiées (section 6) | `security/exceptions.json` |
| Temps de correction | non mesurable | environ 21 min sur la démonstration (section 4) | runs 50634454918 et 50636479680 |

Le pipeline complet ajoute environ **1 min 40 s** par PR.

Le DAST ne s'exécute pas sur les PR mais sur `main`, après le déploiement en staging. Le scan ZAP a duré de 5 à
27 minutes sur quatre runs (50625130098, 50627392062, 50628731939, 50630628903) : c'est l'étape la plus longue.

## 4. Blocage puis correction

| Heure (20/12, UTC) | Événement | Run |
|---|---|---|
| 13:59 | injection SQL poussée : le test échoue, gate rouge | 50634454918 |
| 14:06 | test désactivé : Bandit et Semgrep bloquent | 50635168500 |
| 14:18 | correction (`git revert`) : gate vert | 50636479680 |

Les 21 minutes incluent les manipulations de la démonstration. Ce n'est **pas un MTTR** d'exploitation : le projet
n'a pas assez de failles réelles corrigées pour en calculer un.

Chaque contrôle a aussi été éprouvé séparément :

| Scénario | Ce qui a bloqué | Run |
|---|---|---|
| Dépendance vulnérable | Trivy dépendances et image | 50637683493 |
| Image en root | Semgrep, Trivy, Checkov | 50653690152 |
| Privilèges Kubernetes | Checkov | 50653763920 |
| Faux secret | Gitleaks | 50663767739 |

## 5. État du code livré sur `main`

Run [50630628903](https://github.com/itsayaah20/pfa-devsecops-secure-cicd/actions/runs/50630628903) :

- **0 vulnérabilité CRITICAL et 0 HIGH** dans les secrets, le code, les dépendances, la configuration et l'image.
- Restent 5 `MEDIUM` et 8 `LOW` signalés par Trivy sur la configuration, visibles mais non bloquants.
- ZAP : 0 échec, 141 règles passées, 2 avertissements (en-têtes `Permissions-Policy` et
  `Cross-Origin-Resource-Policy` absents). Le gate DAST compte 4 `LOW` et 3 `INFO`.
- Image publiée par empreinte, signée avec Cosign, SBOM CycloneDX attesté.

**Amélioration réelle mesurée sur Checkov.** Au départ, 24 résultats étaient classés `MEDIUM` et ne pouvaient jamais
bloquer (run 50393646504). Après correction et justification (PR
[#14](https://github.com/itsayaah20/pfa-devsecops-secure-cicd/pull/14)), il ne reste aucun résultat hors exception,
et les règles importantes sont bloquantes.

## 6. Exceptions et faux positifs

Six exceptions, toutes datées et expirant le 30 juin 2027. Ce sont des risques acceptés, pas des erreurs des outils.

| Outil et règle | Justification |
|---|---|
| Trivy `AZU-0047` | Site web public : ports 80 et 443 ouverts, SSH limité à une adresse |
| Checkov `CKV_AZURE_160` | Port 80 utilisé seulement pour rediriger vers HTTPS |
| Checkov `CKV_AZURE_119` | La VM qui héberge le site public a besoin d'une adresse publique |
| Checkov `CKV_GHA_7` | Entrée de workflow limitée à une liste fermée, lancement manuel |
| Checkov `CKV_K8S_35` | Mot de passe lu par variable d'environnement ; montage en fichier à prévoir |
| Checkov `CKV_K8S_40` | UID 70 imposé par l'image officielle PostgreSQL |

## 7. Limites

- **La fusion n'est pas techniquement bloquée.** La protection de `main` exige GitHub Pro sur un dépôt privé. Le gate
  affiche un échec, mais le bouton de fusion reste actif. Le ruleset est prêt
  (`.github/rulesets/protection-main.json`).
- Une seule exécution « avant » et une seule « après » : la comparaison porte sur la détection, pas sur des
  statistiques.
- Les failles sont des cas d'école choisis pour chaque outil. Elles montrent que les contrôles fonctionnent, pas que
  toute faille serait détectée.
- Un projet mené seul : pas de revue de code par un tiers.
- Azure n'est pas déployé : les exceptions Azure portent sur du code Terraform jamais appliqué.
- Pas de DefectDojo : les résultats ne sont pas centralisés ni suivis dans le temps.

## 8. Reproduire les mesures

```bash
gh run view 50798289834                     # avant
gh run view 50798305250 --log | grep gate   # après : tableau du gate
gh run list --workflow pipeline.yml --limit 60 --json event,createdAt,updatedAt,conclusion
cd app && pytest --cov=main
```

Les rapports bruts des outils sont des artefacts des runs, conservés **30 jours** : les télécharger avant le
19 janvier 2027 pour les joindre au rapport final. La démonstration se rejoue avec `demo/DEROULE.md`.
