# Phase 5 — Sécurisation de la chaîne : contrôles appliqués et preuves

**Projet TaskApp — PFA Sujet 21**

Ce document répond au résultat attendu de la phase 5 du sujet : *« liste de contrôles CI/CD appliqués + preuves
(captures, configuration) »*. Il suit les dix risques de l'**OWASP Top 10 CI/CD Security Risks**. Pour chaque
contrôle, il indique où il est configuré dans le dépôt et quelle preuve capturer pour le rapport.

Légende de l'état : ✅ en place et vérifié · 🟡 en place dans le code, preuve à capturer · ⏳ action manuelle à faire

État au **25 décembre 2026**. La production Azure n'est pas déployée : la production est configurée dans le namespace
`prod` de la VM locale. Les contrôles propres à Azure sont écrits mais **non appliqués**.

## 1. Synthèse

| Risque OWASP | Contrôle principal | État |
|---|---|---|
| CICD-SEC-1 Contrôle de flux insuffisant | Protection de `main`, check `gate` obligatoire, PR de promotion | ⏳ |
| CICD-SEC-2 Gestion des identités et des accès | 2FA, identités managées Azure, rôles limités | ⏳ |
| CICD-SEC-3 Abus de la chaîne de dépendances | Versions figées, Trivy, Dependabot | 🟡 |
| CICD-SEC-4 Exécution de pipeline empoisonné | Dépôt privé, runner jamais utilisé sur PR | ✅ |
| CICD-SEC-5 Contrôle d'accès du pipeline | `permissions` minimales, job par job | ✅ |
| CICD-SEC-6 Hygiène des identifiants | OIDC, Key Vault, Gitleaks, aucun secret cloud | 🟡 |
| CICD-SEC-7 Configuration système non sécurisée | Runner non root, hors groupe `docker`, limité à `staging` | ⏳ |
| CICD-SEC-8 Usage non maîtrisé de services tiers | Actions épinglées par SHA, binaires vérifiés | ✅ |
| CICD-SEC-9 Validation d'intégrité des artefacts | Cosign sans clé, SBOM attesté, Kyverno, déploiement par empreinte | 🟡 |
| CICD-SEC-10 Journalisation et visibilité | Résumé du gate, rapports 30 jours, DefectDojo, notification | 🟡 |

## 2. Détail par risque

### CICD-SEC-1 — Contrôle de flux insuffisant

*Risque : du code atteint la production sans revue ni contrôle.*

| Contrôle | Configuration | Preuve à capturer |
|---|---|---|
| PR obligatoire sur `main`, push direct et force push interdits | [`.github/rulesets/protection-main.json`](../.github/rulesets/protection-main.json) | Page *Settings → Rules* ; refus d'un `git push origin main` |
| Check `gate` obligatoire, émis uniquement par GitHub Actions (`integration_id` 15368) | Même fichier | Bouton *Merge* grisé sur une PR dont le gate est rouge |
| Branche à jour avec `main` avant fusion (`strict`) | Même fichier | Message « This branch is out-of-date » |
| Règles appliquées aux administrateurs (aucun contournement) | `bypass_actors: []` | Même refus avec le compte propriétaire |
| Production modifiée uniquement par une **PR de promotion** relue | Job `promote` de [`pipeline.yml`](../.github/workflows/pipeline.yml) | PR « Promotion prod … » ouverte par `github-actions[bot]` |
| Gate en mode **enforce** | [`security/policy.json`](../security/policy.json) | Résumé du gate : `Résultat : KO — mode enforce` sur une branche `demo/...` |

**État :** non activable à ce jour. L'API des règles répond `403 Upgrade to GitHub Pro` : les quatre premières lignes
sont préparées mais non appliquées, et une PR rouge peut être fusionnée. Le mode `enforce` et les PR de promotion
sont en place.

### CICD-SEC-2 — Gestion des identités et des accès

| Contrôle | Configuration | Preuve à capturer |
|---|---|---|
| Authentification à deux facteurs sur le compte GitHub | *Settings → Password and authentication* | Capture de la page (sans codes de secours) |
| Le pipeline s'authentifie sur Azure par une **identité managée** limitée à un groupe de ressources | [`scripts/azure-bootstrap.sh`](../scripts/azure-bootstrap.sh) | `az role assignment list --all --assignee <clientId de id-github> -o table` |
| Confiance OIDC restreinte à la branche `main` | Credential fédéré `…:ref:refs/heads/main` | `az identity federated-credential list --identity-name id-github -g rg-taskapp-state -o table` |
| La VM de production lit **un seul** secret (rôle *Key Vault Secrets User*) | `azure-bootstrap.sh` | Même commande pour `id-vm-prod` |
| Argo CD lit le dépôt avec une clé de déploiement **en lecture seule** | Guide, étape 7.5 | *Settings → Deploy keys* (« Read-only ») |

**État :** la clé de déploiement `argocd-prod-vm` est bien en lecture seule. La 2FA reste à capturer ; les identités
Azure ne sont pas créées.

### CICD-SEC-3 — Abus de la chaîne de dépendances

| Contrôle | Configuration | Preuve à capturer |
|---|---|---|
| Dépendances Python épinglées (`==`) | [`app/requirements.txt`](../app/requirements.txt) | Extrait du fichier |
| Images de base épinglées par empreinte (`@sha256:`) | [`app/Dockerfile`](../app/Dockerfile), [`k8s/base/db.yaml`](../k8s/base/db.yaml), ZAP dans `pipeline.yml` | Extraits |
| Analyse des dépendances à chaque PR (Trivy `fs`) et de l'image (Trivy `image`) | Jobs `code-scan`, `image-scan` | Résumé du gate |
| Mises à jour proposées chaque semaine (pip, Docker, actions, Terraform) | [`.github/dependabot.yml`](../.github/dependabot.yml) | Une PR Dependabot passée par le gate |
| SBOM CycloneDX de chaque image, attesté | Job `publish` | `cosign verify-attestation --type cyclonedx …` |

**État :** le blocage d'une dépendance vulnérable est démontré (run 50637683493). Dependabot est configuré mais
**aucune PR n'a été reçue** à ce jour : vérifier *Settings → Code security*.

### CICD-SEC-4 — Exécution de pipeline empoisonné (PPE)

*Risque : une PR modifie le pipeline ou le code pour exécuter des commandes avec les droits du pipeline.*

| Contrôle | Configuration | Preuve à capturer |
|---|---|---|
| Dépôt **privé** : aucune PR externe ne peut atteindre le runner auto-hébergé | *Settings → General* | Mention « Private » |
| Le job `staging` (runner sur la VM) ne tourne **jamais** sur une PR | Condition sur `publish` : `github.ref == 'refs/heads/main' && github.event_name == 'push'` | Job `staging` « Skipped » sur une PR |
| Aucun secret de déploiement exposé aux jobs de PR | `code-scan`, `image-scan` et `gate` n'utilisent aucun secret. Seule exception : `SONAR_TOKEN` dans `test` si SonarQube Cloud est activé (option, jeton d'analyse uniquement) | Extrait du workflow |
| Propriétaire désigné pour le workflow et la politique | [`.github/CODEOWNERS`](../.github/CODEOWNERS) : `/.github/`, `/security/` | Extrait du fichier. La revue CODEOWNERS devient **bloquante** dès qu'un second relecteur existe (`require_code_owner_review`) |

### CICD-SEC-5 — Contrôle d'accès du pipeline insuffisant

| Contrôle | Configuration | Preuve |
|---|---|---|
| `permissions: contents: read` au niveau du workflow | `pipeline.yml`, ligne `permissions:` en tête | ✅ Extrait du workflow |
| Droits d'écriture accordés **job par job** : `packages` + `id-token` pour `publish`, `contents` + `pull-requests` pour `promote` | `pipeline.yml` | ✅ Extrait |
| `persist-credentials: false` sur chaque `checkout` (sauf `promote`, qui doit pousser) | `pipeline.yml` | ✅ Extrait |
| Le compte du runner n'a que le rôle `edit` dans le namespace `staging` | [`scripts/setup-vm.sh`](../scripts/setup-vm.sh) | `sudo -u runner kubectl auth can-i create pods -n prod` → `no` |
| Le pipeline n'a **aucun accès** au cluster de production (GitOps, mode pull) | Architecture | Aucun kubeconfig de prod dans GitHub |

### CICD-SEC-6 — Hygiène des identifiants

| Contrôle | Configuration | Preuve à capturer |
|---|---|---|
| Secrets détectés avant le commit | [`.pre-commit-config.yaml`](../.pre-commit-config.yaml) (Gitleaks, `detect-private-key`) | Commit refusé avec un **faux** jeton (branche `demo/...`) |
| Secrets détectés dans tout l'historique en CI | Gitleaks dans `code-scan`, toujours bloquant | Résumé du gate |
| Aucun secret cloud statique : Cosign et Azure passent par **OIDC** | `publish`, [`infra.yml`](../.github/workflows/infra.yml) | *Settings → Secrets and variables → Actions* : onglet *Secrets* vide ou presque, onglet *Variables* non sensibles |
| Mot de passe de la base : Secret Kubernetes sur la VM ; **Key Vault** prévu pour Azure (non appliqué) | [`infra/terraform/cloud-init.yaml`](../infra/terraform/cloud-init.yaml) | `sudo kubectl -n prod get secret taskapp-db` (sans afficher sa valeur) |
| Fichiers sensibles ignorés par Git (`.env`, `*.tfstate*`, `*.pem`) | [`.gitignore`](../.gitignore) | Extrait |

### CICD-SEC-7 — Configuration système non sécurisée

| Contrôle | Configuration | Preuve à capturer |
|---|---|---|
| Le runner tourne sous un utilisateur dédié **non root**, hors groupe `docker` | `setup-vm.sh`, [`setup-runner.sh`](../scripts/setup-runner.sh) | `id runner` (aucun groupe `sudo` ni `docker`) |
| ZAP tourne en **Podman rootless** | Job `staging` | `ps -o user= -C java` pendant un scan |
| Binaire du runner vérifié par somme de contrôle SHA-256 | `setup-runner.sh` | Ligne `r.tgz: OK` à l'installation |
| Pods durcis : non root, système de fichiers en lecture seule, `drop ALL`, seccomp, limites | [`k8s/base/`](../k8s/base/) | `kubectl -n staging get pod -o yaml` (extrait `securityContext`) |
| Namespaces en Pod Security `restricted`, NetworkPolicy « tout interdit par défaut » | [`policies/namespaces.yaml`](../policies/namespaces.yaml), [`k8s/base/network.yaml`](../k8s/base/network.yaml) | `kubectl get ns staging --show-labels` |
| SSH vers la production Azure limité à une seule IP (**non appliqué**) | Variable `admin_cidr` validée par Terraform | Règle `ssh-admin` du NSG, après un éventuel déploiement |

### CICD-SEC-8 — Usage non maîtrisé de services tiers

| Contrôle | Configuration | Preuve |
|---|---|---|
| Toutes les actions épinglées par **SHA de commit**, version en commentaire | `pipeline.yml`, `infra.yml` | ✅ `grep -n "uses:" .github/workflows/*.yml` |
| Versions d'outils fixées (Trivy 0.77.0, Gitleaks 8.30.1, Semgrep 1.189.0…) | `pipeline.yml` | ✅ Extrait |
| Binaire Gitleaks vérifié par somme de contrôle avant exécution | Job `code-scan` | ✅ Journal du job : `gitleaks_…tar.gz: OK` |
| Mises à jour des actions par Dependabot, relues avant fusion | `dependabot.yml` | PR Dependabot |

Cas réel : en mars 2026, des tags de `trivy-action` ont été redirigés vers un voleur de secrets
(`CVE-2026-33634`). Un pipeline épinglé par SHA n'aurait pas exécuté le code piégé.

### CICD-SEC-9 — Validation d'intégrité des artefacts insuffisante

| Contrôle | Configuration | Preuve à capturer |
|---|---|---|
| L'image publiée est **exactement** celle qui a été scannée (artefact `docker save`, aucune reconstruction) | Jobs `image-scan` → `publish` | Journal de `publish` : `docker load` de l'artefact, aucune commande `docker build` |
| Signature **Cosign sans clé**, liée à l'identité du workflow | Job `publish` | Résumé du job : « Image publiée et signée » |
| Vérification de la signature et de l'attestation SBOM | Job `publish` + commande ci-dessous | Sortie de `cosign verify` |
| Déploiement par **empreinte** `@sha256:`, jamais par tag | `k8s/staging`, `gitops/prod` | Extrait de `kustomization.yaml` |
| Kyverno refuse une image hors registre autorisé ou non signée | [`policies/signed-images.yaml`](../policies/signed-images.yaml) | `kubectl run test --image=nginx -n staging` **refusé** |

```bash
cosign verify "ghcr.io/itsayaah20/taskapp@sha256:<empreinte>" \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  --certificate-identity "https://github.com/itsayaah20/pfa-devsecops-secure-cicd/.github/workflows/pipeline.yml@refs/heads/main"
```

### CICD-SEC-10 — Journalisation et visibilité insuffisantes

| Contrôle | Configuration | Preuve à capturer |
|---|---|---|
| Tableau du gate dans le résumé de chaque run | `scripts/gate.py` (`GITHUB_STEP_SUMMARY`) | Capture du résumé |
| Rapports bruts conservés **30 jours** | Artefacts `report-code`, `report-image`, `report-dast` | Liste des artefacts d'un run |
| Alerte en cas d'échec sur `main` | Job `notify` (Telegram) | Message reçu (si configuré) |
| Centralisation et suivi des vulnérabilités | DefectDojo (phase 6) | Tableau de bord |
| Journal public des signatures | Rekor (Sigstore) | Entrée Rekor de l'image |

## 3. Mise en œuvre de la phase 5

### 3.1 Signer ses commits (avant d'exiger les signatures)

```bash
git config --global gpg.format ssh
git config --global user.signingkey ~/.ssh/id_ed25519.pub
git config --global commit.gpgsign true
gh auth refresh -s admin:ssh_signing_key
gh ssh-key add ~/.ssh/id_ed25519.pub --type signing
```

Vérification : `git log --show-signature -1`, puis badge **Verified** sur GitHub.

Fait : les commits de l'autrice sont signés depuis le 20 décembre 2026. Les commits de promotion créés par le bot ne le
sont pas.

### 3.2 Activer la protection de `main` (à faire)

Le dépôt étant privé, les règles de branche exigent **GitHub Pro** (inclus dans le GitHub Student Developer Pack).
Depuis la racine du dépôt :

```bash
gh api -X POST repos/itsayaah20/pfa-devsecops-secure-cicd/rulesets --input .github/rulesets/protection-main.json
gh api repos/itsayaah20/pfa-devsecops-secure-cicd/rulesets --jq '.[] | [.id, .name, .enforcement] | @tsv'
```

Choix effectués :

| Réglage | Valeur | Raison |
|---|---|---|
| Approbations requises | **0** | Projet mené seul : GitHub n'autorise pas à approuver sa propre PR. Le check `gate` reste obligatoire. Passer à 1 avec un binôme ou l'encadrant. |
| Check obligatoire | `gate`, émis par GitHub Actions | La seule décision ; une autre application ne peut pas le simuler |
| Commits signés | Obligatoires | Authenticité de l'auteur |
| Force push, suppression | Interdits | Historique immuable |
| Contournement | Personne, administrateurs compris | Aucune exception silencieuse |

**Fusionner en _squash_** depuis l'interface GitHub : GitHub signe alors le commit résultant, ce qui permet de
fusionner aussi les PR de promotion, dont les commits créés par le bot ne sont pas signés.

### 3.3 Passer le gate en mode `enforce` (fait)

1. Vérifier que le dernier run sur `main` affiche `Résultat : OK` dans le résumé du gate (aucun résultat bloquant).
2. Fusionner la PR qui passe `security/policy.json` à `"mode": "enforce"`.
3. Démontrer le blocage sur une branche `demo/...` (injection SQL, scénario 2 du guide), puis supprimer la branche.

### 3.4 Points d'attention

- Une PR créée par `GITHUB_TOKEN` (PR de promotion) **ne déclenche pas** le pipeline : le check `gate` reste en
  attente. Fermer puis rouvrir la PR pour le lancer.
- Avec `strict`, une PR doit être à jour avec `main` avant fusion (bouton *Update branch*).

## 4. Perspectives (contrôles non mis en place)

| Contrôle | Pourquoi il n'est pas en place | Piste |
|---|---|---|
| Runner **éphémère** (un job, puis destruction) | Le runner de la VM est persistant, par manque de ressources | Option `--ephemeral` de `config.sh` et réinstallation par service |
| Secrets dynamiques avec rotation | Key Vault stocke un mot de passe statique | HashiCorp Vault (option du guide, section 8) ou rotation planifiée Key Vault |
| Provenance SLSA formelle | Seuls signature et SBOM sont produits | Attestation de provenance (`actions/attest-build-provenance`) |
| Score OpenSSF Scorecard | Outil conçu pour les dépôts publics | `scorecard --repo=github.com/itsayaah20/pfa-devsecops-secure-cicd` avec un jeton, en ponctuel |
| Revue obligatoire par un tiers | Projet individuel | Ajouter l'encadrant ou un binôme comme relecteur |
