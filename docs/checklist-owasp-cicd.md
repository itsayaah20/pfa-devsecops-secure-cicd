# Checklist OWASP Top 10 CI/CD : ce qui protège la chaîne

Projet TaskApp, PFA sujet 21, phase 5. État au **28 décembre 2026**.

✅ en place et vérifié · 🟡 en place, preuve à capturer · ⏳ pas encore fait

| Risque | En deux mots | Ce qu'on a fait | État |
|---|---|---|---|
| SEC-1 Contrôle de flux | du code arrive sans contrôle | pull request, gate, promotion par PR ; **`main` non protégée** | ⏳ |
| SEC-2 Identités et accès | des comptes trop puissants | clé de déploiement en lecture seule ; 2FA à capturer | 🟡 |
| SEC-3 Dépendances | un paquet piégé ou vulnérable | versions figées, Trivy, Dependabot actif | ✅ |
| SEC-4 Pipeline empoisonné | une PR détourne le pipeline | dépôt privé, VM jamais utilisée sur une PR | ✅ |
| SEC-5 Droits du pipeline | le pipeline peut trop de choses | lecture seule par défaut, droits job par job | ✅ |
| SEC-6 Identifiants | des secrets qui traînent | Gitleaks, aucun secret de cloud stocké | ✅ |
| SEC-7 Configuration | des machines mal réglées | runner et conteneurs non root, réseau fermé | 🟡 |
| SEC-8 Services tiers | une action GitHub piégée | actions fixées par empreinte | ✅ |
| SEC-9 Intégrité | l'image est remplacée | image signée, SBOM, Kyverno | ✅ |
| SEC-10 Visibilité | on ne voit pas l'attaque | résultats de chaque job dans le résumé du run, rapports gardés 30 jours | 🟡 |

## Les preuves, risque par risque

| Risque | Où c'est réglé | Comment le prouver |
|---|---|---|
| SEC-1 | [`protection-main.json`](../.github/rulesets/protection-main.json), [`policy.json`](../security/policy.json) | gate rouge sur la PR #27 ; la règle de protection n'est pas appliquée |
| SEC-2 | clé `argocd-vm-20261228` | *Settings → Deploy keys* (« Read-only ») ; page de la 2FA, sans les codes de secours |
| SEC-3 | [`requirements.txt`](../app/requirements.txt), [`dependabot.yml`](../.github/dependabot.yml) | les 5 CVE bloquées sur la PR #27. PR Dependabot #34 à #37 reçues le 25 décembre |
| SEC-4 | [`pipeline.yml`](../.github/workflows/pipeline.yml) | jobs `publish`, `staging` et `promote` sautés sur une PR (run 51768576003) |
| SEC-5 | `pipeline.yml` (`permissions:`) | extrait du fichier ; sur la VM : `sudo -u runner kubectl auth can-i create pods -n prod` doit répondre `no` |
| SEC-6 | [`.gitignore`](../.gitignore), Gitleaks | faux jeton bloqué (PR #27) ; *Settings → Secrets* vide |
| SEC-7 | [`setup-vm.sh`](../scripts/setup-vm.sh), [`k8s/base/`](../k8s/base/) | sur la VM : `id runner`, `kubectl get ns staging --show-labels` |
| SEC-8 | `pipeline.yml`, `infra.yml` | `grep -n "uses:" .github/workflows/*.yml` |
| SEC-9 | job `publish`, [`signed-images.yaml`](../policies/signed-images.yaml) | résumé « Image publiée et signée » (run 51768207088) ; les deux tests Kyverno ci-dessous sont **refusés** |
| SEC-10 | [`gate.py`](../scripts/gate.py) | résumé d'un run et liste de ses artefacts |

Tester Kyverno sur la VM (fait les 25 et 28 décembre, les deux pods ont été refusés). Chaque pod respecte les règles de
Kubernetes (non root, droits retirés), seule son image pose problème : le refus vient donc bien de Kyverno.
`--dry-run=server` ne crée rien.

Image hors de la liste, réponse « Image hors liste » :

```bash
sudo k3s kubectl -n prod apply --dry-run=server -f - <<'EOF'
apiVersion: v1
kind: Pod
metadata: {name: test-liste}
spec:
  securityContext: {runAsNonRoot: true, runAsUser: 10001, seccompProfile: {type: RuntimeDefault}}
  containers:
    - name: test
      image: docker.io/library/nginx:alpine
      securityContext: {allowPrivilegeEscalation: false, capabilities: {drop: [ALL]}}
EOF
```

Objet non signé de notre registre (ici l'index des signatures lui-même), réponse « no signatures found » :

```bash
sudo k3s kubectl -n prod apply --dry-run=server -f - <<'EOF'
apiVersion: v1
kind: Pod
metadata: {name: test-signature}
spec:
  securityContext: {runAsNonRoot: true, runAsUser: 10001, seccompProfile: {type: RuntimeDefault}}
  containers:
    - name: test
      image: ghcr.io/itsayaah20/taskapp@sha256:5459e57d983cf6bc263ed8d2453cc88f7b6c0b5732698c84cefee2406163888c
      securityContext: {allowPrivilegeEscalation: false, capabilities: {drop: [ALL]}}
EOF
```

Vérifier la signature d'une image, avec **Cosign 3** (la version 2 ne lit pas ce format et répond « no signatures
found »). Vérifié le 28 décembre sur l'image du 25, `sha256:864298f5…` :

```bash
cosign verify "ghcr.io/itsayaah20/taskapp@sha256:<empreinte>" \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  --certificate-identity "https://github.com/itsayaah20/pfa-devsecops-secure-cicd/.github/workflows/pipeline.yml@refs/heads/main"
```

## Protéger `main` (à faire)

Sur un dépôt privé, il faut **GitHub Pro** (inclus dans le GitHub Student Developer Pack). Ensuite :

```bash
gh api -X POST repos/itsayaah20/pfa-devsecops-secure-cicd/rulesets --input .github/rulesets/protection-main.json
```

La règle demande une pull request, le check `gate` vert et des commits signés, et interdit le push forcé. Elle
n'exige aucune approbation, car GitHub ne permet pas d'approuver sa propre PR.

Les commits de promotion créés par le robot ne sont pas signés : fusionner ces PR en « squash ».

## Ce qu'on n'a pas fait

| Manque | Pourquoi |
|---|---|
| Runner jetable (un job puis effacé) | la VM a peu de ressources |
| Rotation automatique des secrets (Vault) | hors du temps disponible |
| Provenance SLSA | seuls la signature et le SBOM sont produits |
| Relecture par une deuxième personne | projet individuel |
| Tableau de bord des failles (DefectDojo) | hors du temps disponible |
