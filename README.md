# TaskApp — chaîne CI/CD sécurisée (DevSecOps)

Projet de fin d'année (PFA, CIR, 2026-2027), sujet 21 : **mise en place d'une chaîne CI/CD sécurisée**.

TaskApp est une petite application web (FastAPI + PostgreSQL) qui sert de support. L'objet du projet est la chaîne
qui la construit, l'analyse, la signe et la déploie : chaque modification passe par des contrôles de sécurité
automatiques, et une seule décision (`gate`) autorise ou bloque la livraison.

| Document | Contenu |
|---|---|
| [Cahier des charges et état de l'art](docs/cahier-des-charges.md) | Besoins, architecture, choix techniques, référentiels |
| [Politique de sécurité du pipeline](docs/politique-securite.md) | Seuils, exceptions, faux positifs, délais de correction |
| [Checklist OWASP CI/CD](docs/checklist-owasp-cicd.md) | Protection de la chaîne, preuves |
| [Rapport avant / après](docs/rapport-tests.md) | Failles détectées, durées |
| [Rapport final](docs/rapport-final.md) | Synthèse du projet, limites |
| Guide de réalisation (document de travail, hors dépôt) | Installation pas à pas, annexes ; les étapes citées ci-dessous y renvoient |

## Architecture

```mermaid
flowchart LR
  DEV["Poste développeur<br/>pre-commit"] -->|"pull request"| CI

  subgraph CI["GitHub Actions"]
    T["test"] --> G{"gate"}
    S["code-scan"] --> G
    I["image-scan"] --> G
    G -->|"OK, main"| P["publish<br/>GHCR + Cosign"]
  end

  G -->|"KO"| N["Blocage + notify"]
  P --> ST["staging<br/>VM VMware : k3s, Kyverno, ZAP"]
  ST --> PR["promote<br/>gate DAST + PR GitOps"]
  PR -->|"merge"| ARGO["Argo CD<br/>production : namespace prod de la VM"]
```

- **Staging (mode push)** : un runner auto-hébergé sur une VM VMware déploie sur k3s puis lance OWASP ZAP.
- **Production (mode pull, GitOps)** : Argo CD applique ce qui est fusionné dans `gitops/prod`, dans le namespace
  `prod` de la même VM. Le compte du runner n'a aucun droit sur ce namespace.
- **Azure** : le déploiement prévu (Terraform, `cloud-init`) est écrit mais **n'a pas été appliqué**, faute de temps et
  de crédit.

## L'application

| Route | Rôle |
|---|---|
| `GET /` | Page web : liste, recherche et ajout de tâches |
| `GET /api/tasks?q=` | Liste des tâches en JSON, filtrée par titre |
| `POST /api/tasks` | Création d'une tâche (`{"title": "..."}`, 1 à 120 caractères) |
| `GET /healthz` | Sonde de vie |
| `GET /readyz` | Sonde de disponibilité (vérifie la base) |

Mesures de sécurité intégrées : requêtes SQL paramétrées (SQLAlchemy Core), échappement automatique Jinja2,
en-têtes CSP, `X-Frame-Options`, `X-Content-Type-Options` et `Referrer-Policy`, documentation d'API désactivée,
image non root (`USER 10001`) sans `pip`, base épinglée par empreinte.

## Démarrage rapide

Prérequis : Docker, Python 3.13, Git.

```bash
# 1. Lancer l'application et sa base (le mot de passe reste local, .env est ignoré par Git)
echo "POSTGRES_PASSWORD=$(openssl rand -hex 16)" > .env
docker compose up -d --build
curl http://127.0.0.1:8000/readyz          # {"status":"ready"}
# Ouvrir http://localhost:8000
docker compose down -v                     # arrêt et suppression de la base locale
```

```bash
# 2. Environnement de développement
python3 -m venv .venv && . .venv/bin/activate      # Windows : .venv\Scripts\activate
pip install -r app/requirements-dev.txt pre-commit
pre-commit install                                  # Gitleaks, Ruff, Bandit avant chaque commit
```

## Guide du développeur

### Avant de pousser

```bash
cd app
ruff check . && ruff format --check .
pytest --cov=main --cov-fail-under=80
```

Les hooks pre-commit refusent un commit qui contient un secret, une clé privée, du code mal formaté ou une
faille détectée par Bandit. **Ne contournez pas** les hooks avec `--no-verify` : Gitleaks bloquera de toute façon
en CI, et un secret poussé reste dans l'historique Git (il faut alors le **révoquer**, pas seulement le supprimer).

### Cycle d'une modification

1. Créer une branche depuis `main` (`feat/...`, `fix/...`, `docs/...`).
2. Commits au format **Conventional Commits** : `feat:`, `fix:`, `ci:`, `docs:`, `refactor:`, `test:`.
3. Ouvrir une pull request. Le pipeline lance `test`, `code-scan`, `image-scan` puis `gate`.
4. Lire le **résumé du job `gate`** (onglet *Summary* du run) : un tableau par outil et par sévérité.
5. Fusionner quand `gate` est vert. Les jobs `publish`, `staging` et `promote` ne tournent qu'après la fusion
   dans `main`, jamais sur une PR.

### Le gate bloque ma PR : que faire ?

1. Ouvrir le résumé du job `gate` et repérer les lignes `❌` (outil, règle, fichier).
2. Télécharger les rapports détaillés : artefacts `report-code` et `report-image` du run.
3. **Corriger** dans la grande majorité des cas : mettre à jour la dépendance, paramétrer la requête,
   corriger la configuration.
4. S'il s'agit d'un **faux positif** ou d'un risque accepté, suivre la procédure d'exception de la
   [politique de sécurité](docs/politique-securite.md#6-exceptions-et-faux-positifs). Une exception est une PR
   sur `security/exceptions.json`, relue, justifiée et datée.

### Règles à respecter

- **Aucun secret** dans le dépôt, même pour un test. Les scénarios de démonstration utilisent de faux secrets,
  sur une branche `demo/...` supprimée aussitôt après.
- Dépendances Python épinglées avec `==`. Une montée de version passe par une PR (Dependabot en propose chaque
  semaine).
- Actions GitHub épinglées par **SHA de commit**, avec la version en commentaire : `uses: owner/action@<sha> # vX.Y.Z`.
- SQL uniquement via SQLAlchemy Core paramétré ; jamais de f-string dans une requête.
- Ne jamais injecter de HTML depuis JavaScript (`textContent`, pas `innerHTML`).
- Pas de style ni de script en ligne : la CSP `default-src 'self'` les bloque. Les fichiers vont dans `app/static/`.

## Le pipeline

Fichier : [`.github/workflows/pipeline.yml`](.github/workflows/pipeline.yml).

| Job | Où | Sur PR | Sur `main` | Rôle |
|---|---|---|---|---|
| `test` | GitHub | ✅ | ✅ | Ruff, pytest, couverture ≥ 80 % |
| `code-scan` | GitHub | ✅ | ✅ | Gitleaks (tout l'historique), Bandit, Semgrep, Trivy (dépendances et IaC), Checkov |
| `image-scan` | GitHub | ✅ | ✅ | Hadolint, build, Trivy image, SBOM CycloneDX |
| `gate` | GitHub | ✅ | ✅ | **Décision unique** (voir la remarque ci-dessous) |
| `publish` | GitHub | – | ✅ | Push GHCR, signature Cosign sans clé, attestation du SBOM, vérification |
| `staging` | VM | – | ✅ | Déploiement par empreinte, retour arrière si échec, smoke test, ZAP |
| `promote` | GitHub | – | ✅ | Gate DAST, puis PR de promotion vers `gitops/prod` |
| `notify` | GitHub | – | si échec | Alerte Telegram (si configurée) |

> Le check `gate` n'est pas encore rendu obligatoire : la protection de `main` demande GitHub Pro sur un dépôt privé.
> Ne pas fusionner une PR dont le gate est rouge.

Infrastructure Azure : [`.github/workflows/infra.yml`](.github/workflows/infra.yml), lancé à la main
(`plan`, `apply`, `destroy`), authentifié par OIDC, sans secret stocké.

### Outils et versions

| Contrôle | Outil | Version |
|---|---|---|
| Secrets | Gitleaks | 8.30.1 |
| SAST | Bandit / Semgrep | 1.9.4 / 1.189.0 |
| SCA, image, IaC, SBOM | Trivy | 0.77.0 |
| IaC (second avis) | Checkov | 3.4.15 |
| Dockerfile | Hadolint | 2.16.1 |
| Signature | Cosign (Sigstore, sans clé) | 3.x |
| Admission | Kyverno | 1.20.0 |
| DAST | OWASP ZAP | stable, épinglé par empreinte |
| Kubernetes | k3s | v1.36.7+k3s1 |
| GitOps | Argo CD | 3.6.6 |
| Infrastructure | Terraform / azurerm | 1.17.3 / 5.16 |

## Arborescence

```text
.github/          workflows/pipeline.yml, workflows/infra.yml, dependabot.yml, CODEOWNERS
app/              main.py, templates/, static/, tests/, Dockerfile, requirements*.txt, pyproject.toml
k8s/              base/ (app, db, network), staging/
gitops/           prod/ (lu par Argo CD), argocd/
policies/         namespaces.yaml, signed-images.yaml (Kyverno)
infra/terraform/  main.tf, variables.tf, cloud-init.yaml
security/         policy.json, exceptions.json
scripts/          gate.py, setup-vm.sh, setup-runner.sh, azure-bootstrap.sh, mode.sh
docs/             cahier des charges, politique, checklist OWASP, rapports
```

## Mise en place des environnements

Le détail pas à pas est dans le guide de réalisation (section 5, document de travail hors dépôt) ; les scripts ci-dessous sont autosuffisants.

| Environnement | Commande principale | Guide |
|---|---|---|
| VM de staging (Ubuntu Server 24.04, k3s, Kyverno) | `sudo bash scripts/setup-vm.sh` | Étapes 2 et 4 |
| Runner auto-hébergé | `sudo bash scripts/setup-runner.sh <url> <jeton>` | Étape 5 |
| Socle Azure, non appliqué (état, identités, OIDC, Key Vault) | `bash scripts/azure-bootstrap.sh itsayaah20/pfa-devsecops-secure-cicd` | Étape 7.3 |
| Production Azure, non appliquée | workflow `infra` : `plan`, puis `apply` | Étape 7.4 |

### Production sur la VM locale

À faire sur la VM, après `setup-vm.sh`. Cette suite de commandes est reprise du guide (étape 7.5) et **n'a pas été
rejouée telle quelle**.

```bash
# 1. Argo CD : copier le bloc HelmChart « argocd » de infra/terraform/cloud-init.yaml dans
#    /var/lib/rancher/k3s/server/manifests/argocd.yaml, puis attendre les pods
sudo kubectl -n argocd get pods

# 2. Mot de passe de la base de production (setup-vm.sh ne le crée que pour staging)
sudo kubectl -n prod get secret taskapp-db ||
  sudo kubectl -n prod create secret generic taskapp-db --from-literal=password="$(openssl rand -hex 24)"

# 3. Accès au dépôt privé avec une clé de déploiement en lecture seule (~/argocd, à supprimer ensuite)
sudo kubectl -n argocd create secret generic repo --from-literal=type=git \
  --from-literal=url=git@github.com:itsayaah20/pfa-devsecops-secure-cicd.git --from-file=sshPrivateKey="$HOME/argocd"
sudo kubectl -n argocd label secret repo argocd.argoproj.io/secret-type=repository

# 4. Application Argo CD
sudo kubectl apply -f gitops/argocd/taskapp.yaml
sudo kubectl -n argocd get application taskapp   # attendu : Synced, Healthy
```

L'application répond alors sur `http://prod.192.168.237.128.nip.io` (HTTP sur l'IP privée, à adapter dans
`gitops/prod/kustomization.yaml` si l'IP de la VM change).

> ⚠️ Toujours désallouer la VM Azure en fin de séance : `az vm deallocate -g rg-taskapp-prod -n vm-prod`.

## Sécurité de la chaîne

- Dépôt **privé** : obligatoire avec un runner auto-hébergé.
- `permissions: contents: read` par défaut ; droits d'écriture accordés job par job.
- Aucun secret Azure dans GitHub : identités managées et OIDC.
- Image publiée = image scannée (aucune reconstruction), déployée par empreinte `@sha256:`.
- Kyverno refuse toute image hors `ghcr.io/itsayaah20/` ou non signée par `pipeline.yml` sur `main`.
- Namespaces `staging` et `prod` en Pod Security `restricted`, NetworkPolicy « tout interdit par défaut ».

## Licence et usage

Projet pédagogique. Les failles de démonstration ne sont introduites que sur des branches `demo/...`, jamais sur
`main`.
