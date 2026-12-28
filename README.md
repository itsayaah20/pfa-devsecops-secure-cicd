# TaskApp : une chaîne CI/CD qui vérifie la sécurité toute seule

Projet de fin d'année (CIR, 2026-2027, sujet 21).

TaskApp est une petite liste de tâches (FastAPI + PostgreSQL). Le vrai sujet n'est pas l'application, c'est la chaîne
autour : à chaque pull request elle cherche les failles, et si elle en trouve une grave, elle bloque.

## Quatre outils

| La question | L'outil |
|---|---|
| Ai-je laissé un mot de passe ou un jeton dans le code ? | **Gitleaks** |
| Mon code a-t-il une faille, comme une injection SQL ? (SAST) | **Semgrep** |
| Mes dépendances, mon image ou ma configuration ont-elles un problème connu ? | **Trivy** |
| Que se passe-t-il si on attaque l'application qui tourne ? (DAST) | **OWASP ZAP** |

## Comment ça se passe

```mermaid
flowchart LR
  PR["pull request"] --> T["tests"] & S["Gitleaks, Semgrep, Trivy"] & I["image + Trivy"] & D["OWASP ZAP"]
  T & S & I & D --> G{"gate"}
  G -->|"rouge"| X["on corrige"]
  G -->|"vert, puis fusion"| P["image signée et déployée"]
```

Le **gate** ([`scripts/gate.py`](scripts/gate.py)) lit tous les rapports et répond oui ou non :

- un problème **CRITICAL** ou **HIGH** : non ;
- un secret : non ;
- un rapport manquant : non ;
- sinon : oui.

Le détail est dans la [politique de sécurité](docs/politique-securite.md).

## Lancer l'application

Il faut Docker.

```bash
echo "POSTGRES_PASSWORD=$(openssl rand -hex 16)" > .env
docker compose up -d --build
```

Puis ouvrir <http://localhost:8000>. Pour tout arrêter : `docker compose down -v`.

## Développer

```bash
python -m venv .venv && . .venv/bin/activate      # Windows : .venv\Scripts\activate
pip install -r app/requirements-dev.txt pre-commit
pre-commit install

cd app && ruff check . && pytest --cov=main --cov-fail-under=80
```

On travaille sur une branche, on ouvre une pull request, on fusionne quand `gate` est vert.

> GitHub n'oblige pas à attendre le `gate` : il faudrait GitHub Pro pour protéger `main` sur un dépôt privé.

## Le gate est rouge, je fais quoi ?

1. Ouvrir le run dans GitHub, onglet **Summary**. Chaque job y affiche ses résultats : tests, constats avec leur fichier,
   image, déploiement. Le bloc du `gate` liste ce qui bloque.
2. Corriger (mettre à jour la dépendance, paramétrer la requête, etc.).
3. Si c'est une fausse alerte : ajouter une exception dans `security/exceptions.json`, avec la raison et une date de fin.

## Après la fusion

L'image part sur GitHub Container Registry, signée avec Cosign, puis elle est déployée en staging sur une VM locale
(k3s). Une pull request propose ensuite de la passer en production, où Argo CD l'applique. Kyverno refuse toute image
qui n'a pas été signée par ce pipeline.

La VM doit être allumée pour que le déploiement se fasse, sinon GitHub annule le job au bout de 24 heures. La production tourne sur cette même VM (vérifiée le
25 décembre) : le code Terraform pour Azure est écrit (`infra/`) mais n'a jamais été appliqué.

## Où est quoi

```text
app/                       l'application, ses tests, son Dockerfile
.github/workflows/         le pipeline
scripts/gate.py            la décision
scripts/resume.py          les résultats affichés dans chaque run
security/                  les seuils et les exceptions
k8s/, gitops/, policies/   le déploiement
docs/                      cahier des charges, politique, rapports
```

## Pour aller plus loin

- [Rapport final](docs/rapport-final.md)
- [Rapport avant / après](docs/rapport-tests.md)
- [Checklist OWASP CI/CD](docs/checklist-owasp-cicd.md)
- [Cahier des charges et état de l'art](docs/cahier-des-charges.md) (ce qui était prévu au départ)
