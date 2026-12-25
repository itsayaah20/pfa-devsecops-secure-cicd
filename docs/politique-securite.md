# Politique de sécurité du pipeline CI/CD

**Projet TaskApp — PFA Sujet 21 (livrable 5)**

| | |
|---|---|
| Version | 1.1 — 25 décembre 2026 |
| Statut | Mode **enforce** (phase 5) |
| Propriétaire | Aya Belkhaouad (`@itsayaah20`) |
| Fichiers appliquant cette politique | [`security/policy.json`](../security/policy.json), [`security/exceptions.json`](../security/exceptions.json), [`scripts/gate.py`](../scripts/gate.py) |
| Validation | Délais de correction à valider avec l'encadrant |

## 1. Objet et périmètre

Cette politique fixe **quand une livraison est bloquée**, **qui peut accorder une exception** et **en combien de
temps une vulnérabilité doit être corrigée**. Elle s'applique à toute modification du dépôt
`itsayaah20/pfa-devsecops-secure-cicd` : code de l'application, Dockerfile, manifestes Kubernetes, Terraform et
workflows GitHub Actions.

La politique est du **code** : les seuils sont dans `security/policy.json`, les exceptions dans
`security/exceptions.json`, et c'est `scripts/gate.py` qui les applique. Toute modification de ces fichiers passe
par une pull request (CODEOWNERS sur `/security/`) et reste tracée dans l'historique Git. Tant que `main` n'est pas
protégée, GitHub n'impose ni la pull request ni la revue.

## 2. Principes

| Principe | Application |
|---|---|
| **Détecter au plus tôt** (*shift left*) | Hooks pre-commit sur le poste, puis scans à chaque pull request |
| **Une décision unique** | Le job `gate` est le seul check obligatoire. Il agrège tous les rapports. |
| **Fail-closed** | Un rapport attendu mais absent ou illisible **bloque**, comme une faille |
| **Audit d'abord** | Les seuils sont d'abord observés sans bloquer, le temps d'éliminer les faux positifs |
| **Exceptions tracées et temporaires** | Toute exception est justifiée, approuvée et datée ; elle expire seule |
| **Moindre privilège** | Le pipeline n'a que les droits nécessaires, job par job, et aucun accès à la production |

## 3. Sévérités et décisions

| Sévérité | Exemples | Décision du gate | Délai de correction* |
|---|---|---|---|
| **Secret détecté** | Jeton GitHub, clé privée, mot de passe | **Blocage**, quelle que soit la sévérité ; **révocation** du secret | 24 h |
| **CRITICAL** | RCE dans une dépendance, port d'administration ouvert à Internet | **Blocage** | 48 h |
| **HIGH** | Injection SQL, image exécutée en root | **Blocage** | 7 jours |
| **MEDIUM** | En-tête de sécurité manquant, règle IaC non respectée | Alerte, suivi | 30 jours |
| **LOW / INFO** | Bonne pratique non suivie | Suivi | Au fil de l'eau |

\* Délais proposés, à valider avec l'encadrant. Ils serviront au calcul du MTTR (temps moyen de correction) dans
DefectDojo, qui n'est pas installé à ce jour.

Le délai court à partir de la **première détection** de la vulnérabilité, que ce soit dans une PR, sur `main` ou
dans une analyse planifiée.

## 4. Les quality gates

### 4.1 Gate principal (job `gate`, sur chaque PR et sur `main`)

Le gate échoue si **l'une** de ces conditions est vraie :

1. Un job précédent a échoué : tests, couverture < 80 %, lint Ruff, Hadolint, construction de l'image.
2. Un des sept rapports attendus est absent ou illisible : `gitleaks`, `bandit`, `semgrep`, `trivy-fs`,
   `trivy-config`, `checkov`, `trivy-image`.
3. Un résultat non couvert par une exception est de sévérité **CRITICAL ou HIGH**, ou provient de **Gitleaks**.

En mode `audit`, les conditions 2 et 3 sont **affichées** dans le résumé du job (`Résultat : KO — mode audit`)
mais ne bloquent pas. En mode `enforce`, elles bloquent la fusion. La condition 1 bloque dans les deux modes.

### 4.2 Gate DAST (job `promote`, après le déploiement en staging)

Le rapport OWASP ZAP est soumis à la même politique avant l'ouverture de la PR de promotion vers la production.
Une alerte ZAP de risque élevé (*High*) bloque la promotion en mode `enforce`.

### 4.3 Contrôle à l'admission (Kyverno, staging et production)

Indépendamment du pipeline, le cluster **refuse** tout pod dont l'image :

- ne provient pas de `ghcr.io/itsayaah20/` (référencée par empreinte `@sha256:`) ou de l'image PostgreSQL officielle ;
- n'est pas signée par le workflow `pipeline.yml` de la branche `main` (signature Cosign sans clé).

Ce contrôle ne connaît pas d'exception : une image non signée ne peut pas être déployée.

## 5. Correspondance des sévérités par outil

Chaque outil a sa propre échelle. `gate.py` les ramène à l'échelle commune CRITICAL / HIGH / MEDIUM / LOW / INFO :

| Outil | Ce qu'il analyse | Règle de sévérité |
|---|---|---|
| Gitleaks | Secrets dans tout l'historique Git | Toujours **CRITICAL**, et toujours bloquant |
| Bandit | Code Python (SAST) | Sévérité de l'outil, avec **escalade** (voir ci-dessous) |
| Semgrep | Code (SAST, règles OWASP Top 10) | `ERROR` → HIGH, `WARNING` → MEDIUM, autres → LOW |
| Trivy `fs` | Dépendances Python (SCA) | Sévérité CVSS fournie par Trivy |
| Trivy `config` | Dockerfile, Kubernetes, Terraform | Sévérité de la règle |
| Trivy `image` | Paquets de l'image et secrets embarqués | Sévérité CVSS fournie par Trivy |
| Checkov | IaC (second avis) | MEDIUM par défaut (sans clé API, pas de sévérité), avec **escalade** (voir ci-dessous) |
| OWASP ZAP | Application déployée (DAST) | Risque 3 → HIGH, 2 → MEDIUM, 1 → LOW, 0 → INFO |

### Escalade Bandit

Bandit classe certaines failles graves en MEDIUM. La politique les remonte en **HIGH** pour qu'elles bloquent :

| Règle | Faille | Pourquoi l'escalader |
|---|---|---|
| `B608` | Requête SQL construite par concaténation | Injection SQL (OWASP A03) |
| `B602` | `subprocess` avec `shell=True` | Injection de commande |
| `B605` | `os.system` / lancement via le shell | Injection de commande |
| `B307` | `eval()` | Exécution de code arbitraire |
| `B301` | `pickle` | Désérialisation non sûre, exécution de code |
| `B506` | `yaml.load` sans chargeur sûr | Désérialisation non sûre |

### Escalade Checkov

Sans sévérité fournie par l'outil, aucun résultat Checkov ne pourrait bloquer. La politique remonte donc 38 règles en
**HIGH** ; la liste exacte est dans `security/policy.json`.

| Famille | Nombre | Objet |
|---|---|---|
| `CKV_K8S_*` | 24 | Durcissement des pods : privilèges, root, capacités, limites, sondes, secrets |
| `CKV_AZURE_*` | 7 | Exposition réseau et configuration de la VM Azure |
| `CKV_DOCKER_*` | 4 | Dockerfile : utilisateur, ports, `HEALTHCHECK` |
| `CKV_GHA_*`, `CKV2_GHA_1` | 3 | Workflows GitHub Actions : commandes non sûres, droits trop larges |

Les autres règles Checkov restent en MEDIUM : elles sont affichées sans bloquer.

### Vulnérabilités sans correctif

Les scans de dépendances et d'image utilisent `ignore-unfixed` : une vulnérabilité pour laquelle **aucune version
corrigée n'existe** ne bloque pas, car le développeur ne peut rien y faire. Elle n'apparaît pas dans les rapports du gate (son
suivi est prévu dans DefectDojo, non installé) et redevient bloquante dès qu'un correctif paraît.

## 6. Exceptions et faux positifs

### 6.1 Format

Une exception est une entrée de `security/exceptions.json`. Les cinq premiers champs sont **obligatoires** : le gate
refuse de s'exécuter si l'un d'eux manque.

```json
{
  "tool": "trivy-config",
  "id": "AZU-0047",
  "path": "infra/terraform/main.tf",
  "reason": "Site web public : 80/443 ouverts à Internet. SSH reste limité à admin_cidr (validation Terraform).",
  "approved_by": "itsayaah20",
  "expires": "2027-06-30"
}
```

| Champ | Rôle |
|---|---|
| `tool` | Outil concerné, tel que nommé par le gate (`bandit`, `trivy-image`…) |
| `id` | Identifiant de la règle ou de la vulnérabilité (`B608`, `CVE-…`, `AZU-0047`) |
| `reason` | Justification compréhensible par un relecteur |
| `approved_by` | Personne qui accepte le risque |
| `expires` | Date d'expiration (AAAA-MM-JJ). Le lendemain, le blocage revient **automatiquement**. |
| `path` | *Recommandé.* Limite l'exception au fichier ou à la ressource indiqués. **Sans `path`, l'exception vaut pour tout le dépôt.** |

### 6.2 Règles

- Une exception porte sur **une** règle dans **un** emplacement. Pas d'exception globale sans raison écrite.
- Durée maximale proposée : **6 mois**. Au-delà, l'exception est réexaminée et renouvelée par une nouvelle PR.
- Une exception n'est **jamais** accordée pour un **secret** : un secret exposé se révoque (voir section 7).
- Les exceptions en vigueur sont comptées dans la colonne « Exceptions » du résumé du gate : elles restent
  visibles à chaque exécution.

### 6.3 Procédure de traitement d'un faux positif

```mermaid
flowchart LR
  A["Résultat signalé<br/>par le gate"] --> B["Reproduire<br/>et analyser"]
  B --> C{"Vraie faille ?"}
  C -->|"Oui"| D["Corriger<br/>dans la PR"]
  C -->|"Non, ou risque accepté"| E["Confirmer à deux<br/>(relecteur)"]
  E --> F["PR sur<br/>exceptions.json"]
  F --> G["Revue CODEOWNERS<br/>et fusion"]
  G --> H["Réexamen<br/>à l'expiration"]
```

1. **Reproduire** : télécharger l'artefact `report-code` ou `report-image` du run et lire le résultat complet.
2. **Analyser** : la règle s'applique-t-elle vraiment ? Le code ou le composant est-il atteignable ?
3. **Confirmer à deux** : un second avis (relecteur ou encadrant) évite les exceptions de complaisance.
4. **Ouvrir une PR** sur `security/exceptions.json`, séparée de la PR fonctionnelle, avec la justification.
5. **Revue** par le propriétaire de `/security/` (CODEOWNERS), puis fusion.
6. **Expiration** : à la date prévue, le résultat bloque de nouveau ; on corrige ou on renouvelle.

Le **taux de faux positifs** (exceptions validées comme faux positifs / résultats signalés) est l'une des métriques
du rapport avant / après.

### 6.4 Exceptions en vigueur

| Outil | Règle | Emplacement | Raison | Expiration |
|---|---|---|---|---|
| trivy-config | AZU-0047 | `infra/terraform/main.tf` | Site public : 80/443 ouverts à Internet, voulu. SSH limité à `admin_cidr`. | 2027-06-30 |
| checkov | CKV_AZURE_160 | `infra/terraform/main.tf` | Même cas : le port 80 ne sert qu'à rediriger vers HTTPS. | 2027-06-30 |
| checkov | CKV_AZURE_119 | `infra/terraform/main.tf` | VM unique hébergeant le site public : IP publique nécessaire. | 2027-06-30 |
| checkov | CKV_GHA_7 | `.github/workflows/infra.yml` | Entrée à liste fermée (`plan`, `apply`, `destroy`), jamais insérée dans une commande. | 2027-06-30 |
| checkov | CKV_K8S_35 | `taskapp` | Mot de passe lu par variable d'environnement depuis un Secret ; montage en fichier prévu. | 2027-06-30 |
| checkov | CKV_K8S_40 | `.taskapp-db` | UID 70 imposé par l'image officielle PostgreSQL ; conteneur non root, sans capacité. | 2027-06-30 |

Ces six exceptions ont été approuvées par la seule autrice du projet : le second avis prévu en 6.3 reste à obtenir.

## 7. Secrets

- **Aucun secret** dans le dépôt, même pour un test : un secret poussé reste dans l'historique Git.
- Détection à deux niveaux : hook pre-commit (Gitleaks, `detect-private-key`) sur le poste, puis Gitleaks sur
  **tout l'historique** en CI.
- Le pipeline n'utilise **aucun secret cloud statique** : Cosign, et Azure dans le workflow `infra`, s'authentifient
  par **OIDC**.
- Le mot de passe de la base est un **Secret Kubernetes** créé sur la VM, un par namespace. Sur Azure (non déployé),
  il serait lu dans **Key Vault** par l'identité managée de la VM.

**En cas de secret détecté :**

1. **Révoquer** le secret immédiatement auprès du service concerné (c'est la seule mesure efficace).
2. En créer un nouveau et le stocker au bon endroit (Key Vault, variable d'environnement locale ignorée par Git).
3. Supprimer le secret du code ; si la branche n'est pas fusionnée, la supprimer.
4. Consigner l'incident (date, secret concerné, durée d'exposition) dans une issue GitHub, ou dans DefectDojo une
   fois installé.

Les scénarios de démonstration n'utilisent que de **faux** secrets, sur une branche `demo/...` supprimée aussitôt
après : Gitleaks analyse toutes les branches récupérées, et une branche de démonstration oubliée bloquerait les
autres PR.

## 8. Sécurité de la chaîne elle-même

| Risque (OWASP Top 10 CI/CD) | Mesure appliquée |
|---|---|
| Contrôle de flux insuffisant (SEC-1) | PR, gate en `enforce`, promotion par PR. **Check `gate` non imposé** : la protection de `main` demande GitHub Pro |
| Exécution de pipeline empoisonné (SEC-4) | Dépôt privé ; le runner de staging ne s'exécute **jamais** sur une PR |
| Contrôle d'accès du pipeline (SEC-5) | `permissions: contents: read` par défaut, écriture accordée job par job |
| Hygiène des identifiants (SEC-6) | OIDC, Key Vault, Gitleaks |
| Configuration système (SEC-7) | Runner sous un utilisateur dédié, non root, hors groupe `docker`, limité au namespace `staging` |
| Services tiers (SEC-8) | Actions épinglées par **SHA de commit** ; binaires téléchargés vérifiés par somme de contrôle |
| Intégrité des artefacts (SEC-9) | Image publiée = image scannée ; signature Cosign ; SBOM attesté ; déploiement par empreinte ; Kyverno |
| Journalisation (SEC-10) | Rapports conservés 30 jours en artefacts, résumé du gate. DefectDojo non installé, notification Telegram non configurée |

L'épinglage par SHA répond directement à l'incident `trivy-action` de mars 2026 (`CVE-2026-33634`), où les tags de
l'action avaient été redirigés vers un voleur de secrets.

## 9. Rôles et responsabilités

| Rôle | Responsabilités |
|---|---|
| **Développeur** | Lancer les hooks pre-commit, corriger les résultats de sa PR, ne jamais contourner le gate |
| **Relecteur** | Relire les PR, donner le second avis sur un faux positif |
| **Propriétaire de la sécurité** (`@itsayaah20`, CODEOWNER de `/security/`) | Approuver les exceptions, faire évoluer la politique, suivre les délais |
| **Encadrant** | Valider les délais de correction et les exceptions de longue durée |

## 10. Calendrier d'application

| Phase | Mode | Ce qui bloque |
|---|---|---|
| Phases 2 à 4 | `audit` | Tests, couverture, lint, Hadolint, construction de l'image. Les résultats de sécurité sont affichés mais ne bloquent pas. |
| Phase 5 (**appliquée**) | `enforce` | En plus : tout CRITICAL/HIGH non couvert par une exception, tout secret, tout rapport manquant |

Le passage en `enforce` se fait par une PR qui change `"mode": "audit"` en `"mode": "enforce"` dans
`security/policy.json`, après avoir vérifié que `main` passe le gate sans résultat bloquant.

## 11. Révision de la politique

La politique est réexaminée à chaque phase du projet et à chaque fois qu'un outil est ajouté ou mis à jour. Toute
modification se fait par pull request, ce qui en garde l'historique complet.
