# Rapport de tests : avant / après

Projet TaskApp, PFA « chaîne CI/CD sécurisée ». Tous les chiffres viennent des exécutions GitHub Actions du dépôt,
mises à jour le 28 décembre 2026.

## La question

**Sur le même code, qu'est-ce que la chaîne de sécurité voit qu'un pipeline classique ne voit pas ?**

On a mis exprès 5 failles dans l'application, puis on a lancé deux pipelines dessus :

| | Avant | Après |
|---|---|---|
| Ce que fait le pipeline | lint et tests | tests, Gitleaks, Semgrep, Trivy, OWASP ZAP, puis le gate |
| Pull request (fermée sans fusion) | [#23](https://github.com/itsayaah20/pfa-devsecops-secure-cicd/pull/23) | [#27](https://github.com/itsayaah20/pfa-devsecops-secure-cicd/pull/27) |
| Exécution | [50798289834](https://github.com/itsayaah20/pfa-devsecops-secure-cicd/actions/runs/50798289834) | [51768576003](https://github.com/itsayaah20/pfa-devsecops-secure-cicd/actions/runs/51768576003) |

Le test unitaire d'injection SQL a été désactivé dans les deux cas. S'il était actif, le pipeline « avant » aurait
échoué lui aussi, mais seulement sur cette faille : les quatre autres n'ont aucun test.

## Le résultat

| Faille ajoutée | Fichier | Avant | Après |
|---|---|---|---|
| Faux jeton GitHub écrit dans le code | `app/demo_secret.py` | rien vu | Gitleaks |
| Injection SQL | `app/main.py` | rien vu | Semgrep, et ZAP qui l'a exploitée |
| Dépendance vulnérable (`python-multipart` 0.0.6) | `app/requirements.txt` | rien vu | Trivy, 5 CVE |
| Conteneur lancé en root | `app/Dockerfile` | rien vu | Semgrep et Trivy |
| Escalade de privilèges Kubernetes | `k8s/base/app.yaml` | rien vu | Trivy (règle `KSV-0001`) |
| **Bilan** | | **0 sur 5, vert** | **5 sur 5, bloqué** |

Les CVE : CVE-2024-24762, CVE-2024-53981, CVE-2026-24486, CVE-2026-42561, CVE-2026-53539.

### Ce que le gate a affiché

| Rapport | CRITICAL | HIGH | MEDIUM | LOW | INFO | Acceptés |
|---|---|---|---|---|---|---|
| gitleaks | 1 | 0 | 0 | 0 | 0 | 0 |
| semgrep | 0 | 2 | 0 | 0 | 0 | 0 |
| trivy-fs | 0 | 5 | 1 | 3 | 0 | 0 |
| trivy-config | 0 | 2 | 5 | 8 | 0 | 1 |
| trivy-image | 0 | 5 | 1 | 3 | 0 | 0 |
| zap | 0 | 1 | 0 | 4 | 3 | 0 |

Cela fait **16 lignes bloquantes pour 5 failles**, parce que certaines sont vues deux fois : les 5 CVE apparaissent
dans les dépendances puis dans l'image, et l'injection SQL est vue dans le code puis dans l'application en marche.

Deux points intéressants :

- **ZAP confirme Semgrep.** Semgrep dit que la requête est dangereuse ; ZAP prouve qu'on peut vraiment l'injecter.
- **L'escalade de privilèges ne bloque que grâce à notre règle.** Trivy la classe `MEDIUM` ; on l'a remontée en
  `HIGH` dans `security/policy.json`.

## Les durées

| Mesure | Durée | Exécution |
|---|---|---|
| Avant, code avec failles | 29 s | 50798289834 |
| Après, code avec failles | 3 min 22 s | 51768576003 |
| Après, code propre | 3 min 13 s | 51767936925 |

La sécurité ajoute donc environ **3 minutes** par pull request. L'étape la plus longue est ZAP (environ 3 minutes) ;
les autres tournent en même temps. L'objectif du cahier des charges (moins de 10 minutes) est respecté.

Ces durées viennent d'une seule exécution chacune : ce sont des ordres de grandeur, pas des moyennes.

## Sur le code livré

Exécution [51767936925](https://github.com/itsayaah20/pfa-devsecops-secure-cicd/actions/runs/51767936925) :

- **aucune faille CRITICAL ou HIGH** ;
- restent 5 `MEDIUM` et 8 `LOW` de configuration, et 4 `LOW` et 3 `INFO` vus par ZAP : affichés, non bloquants ;
- une exception : Trivy `AZU-0047` (ports 80 et 443 ouverts exprès pour un site public), valable jusqu'au 30/06/2027.

Les 5 tests de cette version passent et couvrent 100 % de l'application (mesure locale du 25/12). Deux tests ont été
ajoutés depuis : l'export CSV et l'octet nul.

## Un défaut que la chaîne n'a pas vu

Le 28 décembre, un essai à la main avec PostgreSQL a montré qu'un octet nul (`%00`) dans un titre ou une recherche
faisait répondre 500 à l'application, sur quatre points d'entrée. Le gate était pourtant vert : le code n'a pas de motif
dangereux pour Semgrep, et les tests tournent sur SQLite, qui accepte ce caractère alors que PostgreSQL le refuse.

L'application répond maintenant 422, et un test le vérifie (PR #41). Ce n'est pas une fuite de données, mais une erreur
que n'importe quel visiteur pouvait provoquer. À retenir : tester avec la même base qu'en production.

## La première version

La première chaîne utilisait sept rapports (avec Bandit, Checkov et Hadolint en plus). Elle détectait aussi les 5
failles, en 128 s par pull request, avec ZAP lancé après la fusion sur la VM (5 à 27 minutes).

On l'a simplifiée pour garder quatre outils faciles à expliquer. Ce qu'on y gagne et ce qu'on y perd :

| Gain | Perte |
|---|---|
| ZAP attaque l'application sur chaque pull request, sans la VM | les pull requests sont plus longues (environ 3 min au lieu de 2) |
| 1 exception au lieu de 6 | moins de règles de durcissement Kubernetes, car Checkov n'est plus là |
| un seul gate au lieu de deux | le SAST repose sur Semgrep seul, sans Bandit |

Une correction avait aussi été chronométrée avec cette première version : injection poussée à 13:59, corrigée et gate
vert à 14:18 le 20/12 (runs 50634454918 et 50636479680). Ce n'est pas un temps moyen de correction : c'est une
démonstration.

## Les limites

- La fusion d'une pull request rouge reste possible : protéger `main` demande GitHub Pro.
- Les failles sont des cas d'école. Elles montrent que les contrôles fonctionnent, pas que tout serait détecté.
- Le projet est mené seul, sans relecture par une autre personne.
- Les tests unitaires utilisent SQLite, pas PostgreSQL.
- Les résultats ne sont pas centralisés ni suivis dans le temps.

## Refaire les mesures

```bash
gh run view 50798289834                       # avant
gh run view 51768576003 --log | grep gate     # après : le tableau du gate
cd app && pytest --cov=main
```

Les rapports détaillés sont gardés **30 jours** sur GitHub : les télécharger avant le 19 janvier 2027 (avant) et le
24 janvier 2027 (après).
