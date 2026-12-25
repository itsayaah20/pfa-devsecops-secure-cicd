# Cahier des charges et état de l'art

**Projet de fin d'année — Sujet 21 : mise en place d'une chaîne CI/CD sécurisée (DevSecOps)**

| | |
|---|---|
| Filière | PFA – CIR, 5e année, année universitaire 2026-2027 |
| Auteur | Aya Belkhaouad |
| Encadrant | Dr. Hatim Jaadouni |
| Dépôt | `itsayaah20/pfa-devsecops-secure-cicd` (GitHub, privé) |
| Version | 1.0 — décembre 2026 |

> Ce document décrit ce qui était **prévu** au départ. Ce qui a réellement été fait, et les écarts (quatre outils au
> lieu de sept, production sur la VM locale), sont dans le [rapport final](rapport-final.md).

## Sommaire

**Partie A — Cahier des charges**

1. Contexte et problématique
2. Objectifs
3. Périmètre
4. Exigences fonctionnelles
5. Exigences non fonctionnelles
6. Contraintes
7. Architecture cible
8. Choix techniques
9. Politique de sécurité (résumé)
10. Planning et livrables
11. Risques du projet
12. Critères d'acceptation

**Partie B — État de l'art**

13. Du DevOps au DevSecOps
14. Le cycle de développement sécurisé et le *shift left*
15. Référentiels
16. Les familles de tests de sécurité
17. Mesurer et prioriser une vulnérabilité
18. Les attaques sur la chaîne d'approvisionnement logicielle
19. Sécuriser les artefacts : SBOM, signature, provenance
20. Panorama et comparaison des outils
21. Synthèse

Sources

---

# Partie A — Cahier des charges

## 1. Contexte et problématique

Les équipes de développement livrent aujourd'hui plusieurs fois par jour grâce à l'intégration et au déploiement
continus (CI/CD). Quand la sécurité n'intervient qu'en fin de cycle, sous forme d'audit ou de test d'intrusion
avant la mise en production, les vulnérabilités sont découvertes tard, coûtent cher à corriger et finissent
souvent par être livrées.

La chaîne CI/CD est par ailleurs devenue une cible à part entière. Elle concentre les secrets (jetons de
registre, accès cloud), exécute du code tiers (actions, dépendances, images de base) et dispose des droits
nécessaires pour déployer en production. Compromettre la chaîne revient à compromettre tout ce qu'elle produit.
Les attaques SolarWinds (2020), Codecov (2021) et, plus récemment, la compromission de `trivy-action` en mars
2026 l'ont montré (voir section 18).

**Problématique.** Comment concevoir et mettre en œuvre une chaîne CI/CD qui détecte automatiquement les
vulnérabilités, bloque les livraisons non conformes et se protège elle-même, sans ralentir les équipes de
développement ?

## 2. Objectifs

| # | Objectif | Indicateur de réussite |
|---|---|---|
| O1 | Comprendre et appliquer les principes DevOps / DevSecOps | État de l'art (partie B), choix justifiés |
| O2 | Mettre en place une chaîne CI/CD complète pour une application de démonstration | Du commit à la production sans action manuelle autre que l'approbation |
| O3 | Intégrer un contrôle de sécurité à chaque étape : secrets, SAST, SCA, conteneurs, IaC, DAST | Un rapport par outil à chaque exécution |
| O4 | Définir des *quality gates* et une politique de gestion des vulnérabilités | `security/policy.json`, `security/exceptions.json`, décision unique `gate` |
| O5 | Sécuriser la chaîne elle-même : runners, secrets, signature, SBOM | Checklist OWASP Top 10 CI/CD avec preuves |
| O6 | Centraliser les résultats et mesurer l'efficacité | Tableau de bord, comparaison avant / après |

## 3. Périmètre

**Inclus**

- Une application web de démonstration, **TaskApp** : page web, API JSON et base PostgreSQL.
- Un pipeline as code GitHub Actions couvrant les phases 1 à 6 du sujet.
- Un environnement de **préproduction (staging)** sur une VM VMware locale avec k3s.
- Un environnement de **production** sur une VM Azure avec k3s, déployé en GitOps par Argo CD.
- L'infrastructure décrite par code (Terraform, Kustomize, Helm via k3s).
- La centralisation des vulnérabilités (DefectDojo) et la supervision (Prometheus, Grafana).

**Exclus**

- Haute disponibilité et sauvegarde de la base (un seul nœud par environnement).
- Authentification des utilisateurs de TaskApp : l'application sert de cible de démonstration, pas de produit.
- Tests IAST et RASP (voir section 16).
- Conformité réglementaire formelle (ISO 27001, SOC 2) et revendication d'un niveau SLSA précis.

## 4. Exigences fonctionnelles

### 4.1 Application de démonstration

| Id | Exigence |
|---|---|
| EF-A1 | Créer et lister des tâches par une page web et par une API JSON (`GET`/`POST /api/tasks`). |
| EF-A2 | Rechercher des tâches par titre. |
| EF-A3 | Exposer des sondes de vie (`/healthz`) et de disponibilité (`/readyz`, qui vérifie la base). |
| EF-A4 | Être livrée sous forme d'image conteneur construite par un Dockerfile versionné. |

### 4.2 Chaîne CI/CD

| Id | Exigence | Phase du sujet |
|---|---|---|
| EF-C1 | Détecter les secrets avant le commit (hook pre-commit) et dans tout l'historique Git (CI). | 2 |
| EF-C2 | Exécuter lint, tests unitaires et mesure de couverture à chaque pull request. | 1 |
| EF-C3 | Analyser le code source (SAST) et les dépendances (SCA) à chaque pull request. | 2 |
| EF-C4 | Analyser le Dockerfile, l'image produite et les fichiers d'infrastructure (IaC). | 3 |
| EF-C5 | Produire un SBOM au format CycloneDX pour chaque image. | 3 |
| EF-C6 | Signer chaque image publiée et attester son SBOM, sans clé privée stockée. | 3 |
| EF-C7 | Refuser à l'admission Kubernetes toute image non signée par le pipeline ou provenant d'un registre non autorisé. | 3 |
| EF-C8 | Déployer automatiquement en staging après chaque fusion dans `main`, avec retour arrière en cas d'échec. | 4 |
| EF-C9 | Attaquer l'application déployée en staging (DAST) et intégrer le rapport au pipeline. | 4 |
| EF-C10 | Promouvoir en production uniquement par une pull request approuvée, appliquée par GitOps. | 4 |
| EF-C11 | Prendre une **décision unique** (*quality gate*) à partir de tous les rapports, selon une politique versionnée. | 2 à 4 |
| EF-C12 | Notifier l'équipe en cas de blocage sur `main`. | 6 |
| EF-C13 | Centraliser les résultats dans un outil de gestion des vulnérabilités et produire des métriques. | 6 |

## 5. Exigences non fonctionnelles

| Id | Catégorie | Exigence |
|---|---|---|
| ENF-1 | Sécurité | **Fail-closed** : un rapport absent ou illisible bloque la livraison. |
| ENF-2 | Sécurité | Moindre privilège : `permissions: contents: read` par défaut, droits supplémentaires accordés job par job. |
| ENF-3 | Sécurité | Aucune action ni image référencée par un tag modifiable : épinglage par SHA de commit ou par empreinte `sha256`. |
| ENF-4 | Sécurité | Aucun secret dans le dépôt ; authentification au cloud par OIDC plutôt que par clé statique. |
| ENF-5 | Sécurité | Conteneurs non root, système de fichiers en lecture seule, capacités Linux supprimées, Pod Security `restricted`. |
| ENF-6 | Intégrité | L'image déployée est exactement celle qui a été scannée : pas de reconstruction, déploiement par empreinte. |
| ENF-7 | Performance | Le pipeline d'une pull request doit rester assez court pour ne pas être contourné ; objectif proposé : moins de 10 minutes, mesuré et comparé avant / après. |
| ENF-8 | Qualité | Couverture de tests de l'application ≥ 80 %. |
| ENF-9 | Adoptabilité | Démarrage en mode **audit** (alerte), puis passage en mode **bloquant** pour les sévérités CRITICAL et HIGH. |
| ENF-10 | Traçabilité | Rapports conservés 30 jours en artefacts ; chaque exception justifiée, approuvée et datée. |
| ENF-11 | Coût | Rester dans le crédit Azure for Students : VM désallouée en fin de séance. |

## 6. Contraintes

| Contrainte | Conséquence sur la conception |
|---|---|
| VM VMware de **6 Go de RAM, 3 vCPU** | Pas de GitLab, Jenkins, Harbor ni SonarQube Server sur la VM. ZAP et DefectDojo ne tournent **jamais** en même temps. |
| Abonnement **Azure for Students** | Régions et tailles de VM limitées (`Standard_B2als_v2`), pas d'AKS. |
| Dépôt **privé** | Obligatoire avec un runner auto-hébergé : une PR externe pourrait sinon exécuter du code sur la VM. La protection de branche sur dépôt privé requiert GitHub Pro (Student Developer Pack). |
| Projet individuel sur environ 10 semaines | Une brique à la fois, outils open source ou gratuits, réutilisation maximale de Trivy. |
| Point hebdomadaire avec l'encadrant | Une preuve (capture, rapport) par contrôle mis en place. |

## 7. Architecture cible

```mermaid
flowchart LR
  DEV["Poste développeur<br/>pre-commit : Gitleaks, Ruff, Bandit"] -->|"pull request"| GH

  subgraph GH["GitHub Actions : runners hébergés"]
    T["Tests + couverture"]
    S["Secrets, SAST, SCA, IaC"]
    I["Build image + scan + SBOM"]
    G{"Quality gate"}
    P["Push GHCR<br/>signature Cosign"]
    T --> G
    S --> G
    I --> G
    G -->|"OK, branche main"| P
  end

  G -->|"KO"| N["Blocage + notification"]

  subgraph VM["VM VMware : staging"]
    R["Runner auto-hébergé"] --> K1["k3s + Kyverno<br/>TaskApp + PostgreSQL"]
    Z["OWASP ZAP"] --> K1
    D["DefectDojo"]
  end

  P --> R
  K1 --> G2{"Gate DAST"}
  G2 -->|"OK"| PR["PR de promotion<br/>approbation humaine"]

  subgraph AZ["Azure : production"]
    A["Argo CD"] --> K2["k3s + Kyverno<br/>TaskApp + PostgreSQL"]
    KV["Key Vault"] --> K2
  end

  PR -->|"merge dans main"| A
  TF["Terraform via OIDC"] --> AZ
```

Cette architecture reprend le schéma du sujet (pre-commit → build → SAST/SCA/secrets → image, scan et signature →
staging → DAST → quality gate → production → supervision) avec deux choix structurants :

- **Staging en mode push.** Le runner auto-hébergé applique les manifestes puis lance ZAP : le DAST doit savoir
  exactement quand le déploiement est terminé.
- **Production en mode pull (GitOps).** Argo CD, installé dans le cluster Azure, lit l'état désiré dans Git. Le
  pipeline ne détient **aucun accès** au cluster de production, et toute modification manuelle est annulée
  automatiquement.

### Correspondance avec les composants demandés

| Composant du sujet | Choix |
|---|---|
| Dépôt de code | GitHub (protection de `main`, revue obligatoire, CODEOWNERS, commits signés) |
| Orchestrateur CI/CD | GitHub Actions |
| Registre d'images | GitHub Container Registry (GHCR) |
| Cible de déploiement | Kubernetes k3s (VM VMware pour le staging, VM Azure pour la production) |
| Gestion des secrets | OIDC GitHub → Azure, Azure Key Vault, secrets Kubernetes ; HashiCorp Vault en option |
| Tableau de bord sécurité | DefectDojo, Grafana ; SonarQube Cloud en option |

## 8. Choix techniques

| Domaine | Choix | Justification |
|---|---|---|
| Orchestrateur | **GitHub Actions** | Build et scans s'exécutent sur l'infrastructure GitHub. GitLab ou Jenkins auto-hébergés consommeraient la RAM de la VM. |
| Application | **TaskApp** : FastAPI, Jinja2, SQLAlchemy Core, PostgreSQL | Petite et saine au départ ; on y injecte des failles précises sur des branches de démonstration. |
| Image | `python:3.13-alpine`, multi-stage, utilisateur 10001, sans `pip` | Surface d'attaque réduite ; aucune vulnérabilité HIGH/CRITICAL corrigeable au moment de l'écriture. |
| Secrets | **Gitleaks** (pre-commit + CI) | Rapide, sans dépendance, analyse tout l'historique Git. |
| SAST | **Bandit** + **Semgrep** | Bandit est spécialisé Python ; Semgrep apporte les règles OWASP Top 10. |
| SCA, image, IaC, SBOM | **Trivy** | Un seul outil pour quatre usages, et successeur officiel de tfsec. |
| IaC (second avis) | **Checkov** | Couvre Kubernetes, Dockerfile, Terraform et GitHub Actions. |
| Dockerfile | **Hadolint** | Bonnes pratiques Dockerfile. |
| Signature | **Cosign sans clé** (Sigstore) | Aucune clé privée durable à voler : certificat éphémère lié à l'identité OIDC du workflow. |
| Admission | **Kyverno** | Vérifie nativement les signatures Cosign et les registres autorisés. |
| DAST | **OWASP ZAP** (full scan) | Référence open source, rapport JSON exploitable par le gate. |
| GitOps | **Argo CD** | Déploiement déclaratif, auto-réparation. |
| IaC cloud | **Terraform** + cloud-init | Standard du marché ; état distant dans Azure. |
| Vulnérabilités | **DefectDojo** | Import natif des rapports de tous les outils retenus, calcul du MTTR. |
| Supervision | **Prometheus + Grafana** | Métriques et tableaux de bord. |

### Outils proposés par le sujet et écartés

| Outil | Raison |
|---|---|
| tfsec | Son moteur a été intégré à Trivy ; `trivy config` le remplace. |
| Syft, Grype | Redondants avec Trivy (SBOM, scan). Pourront servir à **comparer** deux scanners dans le rapport. |
| OWASP Dependency-Check | Redondant avec Trivy et plus lent (téléchargement de la base NVD). |
| Harbor | Trop de conteneurs pour 6 Go de RAM ; GHCR + Trivy + Kyverno couvrent le besoin. |
| OPA Gatekeeper | Kyverno couvre le besoin et vérifie les signatures nativement. |
| Ansible | Terraform + cloud-init côté Azure et un script côté VM suffisent. |
| SonarQube Server | Demande au moins 4 Go de RAM ; remplacé par SonarQube Cloud (gratuit), en option. |
| Nuclei, TruffleHog | Extensions possibles si le temps le permet. |

## 9. Politique de sécurité (résumé)

La politique détaillée fera l'objet du livrable 5. Ses principes :

| Sévérité | Décision | Délai de correction proposé* |
|---|---|---|
| Secret détecté | Blocage immédiat et **révocation** du secret | 24 h |
| CRITICAL | Blocage | 48 h |
| HIGH | Blocage | 7 jours |
| MEDIUM | Alerte | 30 jours |
| LOW / INFO | Suivi | Au fil de l'eau |

\* Délais à valider avec l'encadrant.

- **Fail-closed** : rapport absent ou illisible = blocage.
- **Audit d'abord**, puis **enforce** (phase 5).
- **Escalade** : certaines règles Bandit classées MEDIUM par l'outil (injection SQL `B608`, `shell=True`…) sont
  remontées en HIGH.
- **Exceptions tracées** dans `security/exceptions.json` : outil, identifiant, raison, approbateur et date
  d'expiration obligatoires. À expiration, le blocage revient automatiquement.
- **Vulnérabilités sans correctif disponible** : non bloquantes, suivies à part.

## 10. Planning et livrables

| Semaine | Phase | Réalisation | Résultat attendu |
|---|---|---|---|
| 1 | 0 | Cadrage, cahier des charges, état de l'art | Ce document |
| 2 | 1 | TaskApp, Docker, tests | Application conteneurisée |
| 3 | 1 | Pipeline de base | Pipeline vert, **mesures « avant »** |
| 4 | 2 | Gitleaks, Bandit, Semgrep, Trivy, gate en audit | Rapports à chaque commit |
| 5 | 3 | SBOM, Cosign, Kyverno | Pod non signé refusé |
| 6 | 4 | Runner, staging, ZAP | Rapport DAST |
| 7 | 4 | Azure, Terraform, Argo CD | Production en HTTPS |
| 8 | 5 | Protection de branche, mode `enforce` | Checklist OWASP CI/CD + preuves |
| 9 | 6 | DefectDojo, Grafana, mesures « après » | Tableau de bord |
| 10 | 6 | Rapport, vidéo, répétition | Rapport final + soutenance |

| Livrable du sujet | Emplacement |
|---|---|
| 1. Cahier des charges et état de l'art | `docs/cahier-des-charges.md` (ce document) |
| 2. Application + Dockerfile | `app/` |
| 3. Pipeline as code | `.github/workflows/pipeline.yml` |
| 4. Infrastructure as code | `infra/terraform/`, `k8s/`, `gitops/` |
| 5. Politique de sécurité | `security/` + document dédié |
| 6. Rapport avant / après | À produire en phase 6 |
| 7. Documentation | `README.md`, `docs/` |
| 8. Rapport final, présentation, démonstration | À produire en phase 6 |

## 11. Risques du projet

| Risque | Probabilité | Impact | Mesure |
|---|---|---|---|
| Mémoire insuffisante sur la VM (ZAP + DefectDojo) | Élevée | Moyen | Bascule exclusive avec `scripts/mode.sh`, swap de 4 Go |
| Dépassement du crédit Azure | Moyenne | Élevé | `az vm deallocate` après chaque séance, une seule petite VM |
| Faux positifs bloquant les développeurs | Moyenne | Moyen | Mode audit d'abord, exceptions tracées et datées |
| Pipeline trop lent | Moyenne | Moyen | Jobs parallèles, DAST uniquement après fusion, mesure de la durée |
| Compromission d'une action tierce | Faible | Élevé | Épinglage par SHA, permissions minimales, versions d'outils fixées |
| Panne du poste de travail ou du disque | Moyenne | Élevé | Dépôt GitHub comme référence, push fréquent, instantanés VMware |
| Outil ou version non testé en conditions réelles | Moyenne | Moyen | Une brique à la fois, vérification de chaque version avant usage |

## 12. Critères d'acceptation

Le projet est considéré comme réussi si la démonstration suivante fonctionne de bout en bout :

1. Un commit introduisant une injection SQL est **bloqué** par le pipeline (test et Bandit `B608` en HIGH).
2. Un faux secret est refusé par pre-commit, puis par Gitleaks en CI.
3. Après correction, le pipeline est **vert**, l'image est publiée, **signée** et son SBOM attesté.
4. Un pod utilisant une image non autorisée est **refusé** à l'admission.
5. Le staging est déployé automatiquement et un **rapport ZAP** est produit.
6. Une PR de promotion approuvée met à jour la **production**, et Argo CD rétablit l'état décrit dans Git après
   une modification manuelle.
7. Le tableau avant / après montre les vulnérabilités détectées, le moment de détection et la durée du pipeline.

---

# Partie B — État de l'art

## 13. Du DevOps au DevSecOps

Le **DevOps** rapproche développement et exploitation pour livrer plus souvent et plus sûrement. Il repose sur
l'automatisation (intégration continue, déploiement continu, infrastructure décrite par code), la mesure et le
partage des responsabilités. Les métriques DORA (fréquence de déploiement, délai de mise en production, taux
d'échec des changements, temps de rétablissement) en sont la mesure la plus connue.

Le DevOps a accéléré les livraisons sans que la sécurité suive le même rythme : un audit manuel de plusieurs jours
est incompatible avec plusieurs déploiements quotidiens. Le **DevSecOps** répond à ce décalage en faisant de la
sécurité une responsabilité partagée et automatisée :

| | Sécurité traditionnelle | DevSecOps |
|---|---|---|
| Moment | En fin de cycle, avant la mise en production | À chaque étape, dès le poste du développeur |
| Forme | Audit ou test d'intrusion manuel | Contrôles automatisés dans le pipeline |
| Responsable | Équipe sécurité séparée | Partagée : développeurs, exploitation, sécurité |
| Retour au développeur | Jours ou semaines | Minutes, dans la pull request |
| Décision | Avis d'expert | Politique versionnée (*policy as code*) et *quality gates* |

Le DevSecOps ne supprime pas l'expertise humaine (revue de code, modélisation des menaces, tests d'intrusion
ponctuels). Il la réserve aux sujets que l'automatisation ne couvre pas.

## 14. Le cycle de développement sécurisé et le *shift left*

Le *shift left* consiste à déplacer les contrôles vers la gauche de la frise du cycle de vie, c'est-à-dire plus
tôt. Une vulnérabilité détectée pendant l'écriture du code se corrige en quelques minutes par son auteur, qui a
encore le contexte en tête. La même faille découverte en production impose une analyse d'impact, un correctif en
urgence, un redéploiement, et parfois une notification aux utilisateurs.

Un SDLC sécurisé place un contrôle à chaque étape :

| Étape | Contrôle | Dans ce projet |
|---|---|---|
| Conception | Exigences de sécurité, modélisation des menaces | Ce cahier des charges, OWASP Top 10 CI/CD |
| Écriture du code | Hooks pre-commit, linters | Gitleaks, Ruff, Bandit |
| Revue | Pull request, CODEOWNERS | Protection de `main` |
| Build | SAST, SCA, secrets, IaC | Bandit, Semgrep, Trivy, Checkov |
| Packaging | Scan d'image, SBOM, signature | Trivy, Cosign |
| Déploiement | Politiques d'admission | Kyverno, Pod Security Standards |
| Test | DAST | OWASP ZAP |
| Exploitation | Supervision, gestion des vulnérabilités | Grafana, DefectDojo, Dependabot |

Le *shift left* a une limite : tout ne peut pas être détecté à gauche. Une mauvaise configuration du serveur ou un
en-tête de sécurité manquant n'apparaît qu'à l'exécution, d'où la nécessité de garder aussi des contrôles « à
droite » (DAST, supervision). On parle parfois de *shift everywhere*.

## 15. Référentiels

| Référentiel | Éditeur | Contenu | Usage dans le projet |
|---|---|---|---|
| **OWASP SAMM** v2 | OWASP | Modèle de maturité : 5 fonctions métier (Gouvernance, Conception, Implémentation, Vérification, Opérations), 3 niveaux chacune | Positionner la maturité atteinte en fin de projet |
| **OWASP DevSecOps Guideline** | OWASP | Étapes d'un pipeline sécurisé et outils associés | Structure du pipeline |
| **NIST SSDF** (SP 800-218) | NIST | Pratiques regroupées en 4 familles : préparer l'organisation (PO), protéger le logiciel (PS), produire un logiciel sûr (PW), répondre aux vulnérabilités (RV) | Justifier les contrôles (signature = PS, scans = PW, DefectDojo = RV) |
| **SLSA** v1 | OpenSSF | Niveaux d'intégrité de la chaîne de build, fondés sur la provenance des artefacts | Perspective : aucune provenance SLSA formelle n'est produite ici |
| **OWASP Top 10 CI/CD Security Risks** | OWASP | 10 risques propres aux chaînes CI/CD (CICD-SEC-1 à 10) | Checklist de la phase 5 |
| **OWASP Top 10** (applications web) | OWASP | Risques applicatifs les plus fréquents | Règles Semgrep, cibles du DAST |
| **CIS Benchmarks** Docker / Kubernetes | CIS | Recommandations de configuration | Durcissement de l'image et des pods |

### Les dix risques OWASP Top 10 CI/CD

| Risque | Résumé | Réponse prévue |
|---|---|---|
| CICD-SEC-1 Mécanismes de contrôle de flux insuffisants | Du code peut atteindre la production sans revue | PR obligatoire, gate requis, PR de promotion |
| CICD-SEC-2 Gestion des identités et des accès | Comptes trop nombreux ou trop puissants | 2FA, identité managée, rôles limités |
| CICD-SEC-3 Abus de la chaîne de dépendances | Paquet malveillant ou confusion de dépendances | Versions figées, Trivy, Dependabot |
| CICD-SEC-4 Exécution de pipeline empoisonné (PPE) | Une PR modifie le pipeline pour exécuter du code | Dépôt privé, runner jamais utilisé sur PR |
| CICD-SEC-5 Contrôle d'accès du pipeline insuffisant | Le pipeline a plus de droits que nécessaire | `permissions` minimales, job par job |
| CICD-SEC-6 Hygiène des identifiants | Secrets en clair, durables, partagés | OIDC, Key Vault, Gitleaks |
| CICD-SEC-7 Configuration système non sécurisée | Runners et outils mal durcis | Runner non root, hors groupe docker |
| CICD-SEC-8 Usage non maîtrisé de services tiers | Actions et intégrations non contrôlées | Actions épinglées par SHA |
| CICD-SEC-9 Validation d'intégrité des artefacts insuffisante | Artefact remplacé entre build et déploiement | Cosign + Kyverno, déploiement par empreinte |
| CICD-SEC-10 Journalisation et visibilité insuffisantes | Attaque non détectée | Rapports conservés, DefectDojo, notifications |

## 16. Les familles de tests de sécurité

| Type | Principe | Forces | Limites | Outils retenus |
|---|---|---|---|---|
| **Secrets** | Recherche de motifs (clés AWS, jetons GitHub…) et de chaînes à forte entropie | Très rapide, bloque une fuite avant qu'elle ne soit poussée | Faux positifs sur les données aléatoires ; un secret poussé reste dans l'historique | Gitleaks |
| **SAST** | Analyse du code source sans l'exécuter | Tôt dans le cycle, pointe la ligne exacte | Faux positifs, ignore la configuration d'exécution | Bandit, Semgrep |
| **SCA** | Comparaison des dépendances avec les bases de CVE | Couvre le code tiers (souvent la majorité du logiciel) | Ne voit que les failles déjà publiées | Trivy (`fs`), Dependabot |
| **Scan de conteneur** | Analyse des paquets système et bibliothèques de l'image | Détecte les failles de l'image de base | Même limite que la SCA | Trivy (`image`), Hadolint |
| **Scan d'IaC** | Analyse des fichiers Terraform, Kubernetes, Dockerfile | Corrige une mauvaise configuration avant son déploiement | Ne voit pas les modifications faites à la main | Trivy (`config`), Checkov |
| **DAST** | Attaque de l'application en cours d'exécution, en boîte noire | Trouve les failles de configuration et d'exécution (en-têtes, XSS réfléchi) | Lent, couverture limitée aux pages découvertes, n'indique pas la ligne fautive | OWASP ZAP |
| **IAST** | Agent instrumentant l'application pendant les tests | Précis, peu de faux positifs | Dépend du langage, souvent commercial, alourdit l'exécution | Non retenu |

Ces familles sont **complémentaires** : le SAST lit le code, la SCA vérifie les dépendances, le DAST attaque
l'application déployée. Aucune ne remplace les autres.

## 17. Mesurer et prioriser une vulnérabilité

- **CVE** (*Common Vulnerabilities and Exposures*) : identifiant unique d'une vulnérabilité publique,
  par exemple `CVE-2021-44228` pour Log4Shell.
- **NVD** (*National Vulnerability Database*, NIST) : base qui enrichit les CVE (score, produits concernés).
  D'autres bases (GitHub Advisory Database, bases des distributions Linux) sont utilisées par Trivy.
- **CVSS** (*Common Vulnerability Scoring System*, FIRST) : score de **gravité** de 0 à 10, découpé en
  sévérités LOW, MEDIUM, HIGH, CRITICAL. La version 4.0 est parue fin 2023.
- **EPSS** (*Exploit Prediction Scoring System*, FIRST) : **probabilité** qu'une vulnérabilité soit exploitée
  dans les 30 prochains jours.
- **CISA KEV** : catalogue des vulnérabilités dont l'exploitation est avérée.

Le CVSS seul conduit à traiter des centaines de failles « HIGH » jamais exploitées. Combiner gravité (CVSS),
probabilité (EPSS, KEV) et exposition réelle (le composant est-il atteignable ? un correctif existe-t-il ?) permet
de prioriser. Dans ce projet, le gate bloque les sévérités CRITICAL et HIGH **corrigeables**. Les autres sont
suivies dans DefectDojo.

## 18. Les attaques sur la chaîne d'approvisionnement logicielle

| Attaque | Année | Vecteur | Ce qu'elle enseigne |
|---|---|---|---|
| **event-stream** | 2018 | Un paquet npm très utilisé est cédé par son mainteneur à un inconnu, qui ajoute une dépendance malveillante visant un portefeuille de cryptomonnaie. | Une dépendance indirecte peut changer de propriétaire. Il faut figer les versions et surveiller les mises à jour. |
| **SolarWinds (SUNBURST)** | 2020 | Le système de build de l'éditeur est compromis ; une porte dérobée est insérée dans des mises à jour **signées** d'Orion, distribuées à des milliers de clients. | Une signature ne vaut que si le build est intègre. Il faut protéger la chaîne de build elle-même (SLSA). |
| **Codecov** | 2021 | Le script d'envoi de couverture, téléchargé et exécuté par des milliers de pipelines CI, est modifié pour exfiltrer les variables d'environnement, donc les secrets. | Ne jamais exécuter un script distant sans vérifier son empreinte ; limiter les secrets exposés au pipeline. |
| **Log4Shell** (`CVE-2021-44228`) | 2021 | Exécution de code à distance dans Log4j 2, bibliothèque présente dans d'innombrables applications Java, souvent en dépendance indirecte. | Sans inventaire (SBOM), impossible de savoir rapidement si l'on est touché. |
| **xz-utils** (`CVE-2024-3094`) | 2024 | Un contributeur gagne la confiance du projet pendant deux ans, puis insère une porte dérobée dans les archives publiées. | Les mainteneurs de projets critiques sont une cible ; la vigilance doit porter aussi sur les artefacts publiés. |
| **trivy-action** (`CVE-2026-33634`) | 2026 | Une version piégée de Trivy est publiée et la quasi-totalité des tags de l'action GitHub `trivy-action` est redirigée vers un voleur de secrets. Les pipelines qui référençaient un **tag** l'ont exécuté. | Épingler chaque action par **SHA de commit**, fixer la version des outils et vérifier les binaires téléchargés. |

Ce dernier incident est directement à l'origine de deux règles du projet : toutes les actions GitHub sont
épinglées par SHA de commit, et chaque binaire téléchargé (Gitleaks, runner) est vérifié par somme de contrôle.

## 19. Sécuriser les artefacts : SBOM, signature, provenance

**SBOM** (*Software Bill of Materials*) : inventaire de tous les composants d'un logiciel et de leurs versions.
Deux formats dominent : **CycloneDX** (OWASP, orienté sécurité) et **SPDX** (Linux Foundation, norme ISO/IEC
5962, historiquement orienté licences). Le projet produit un SBOM CycloneDX par image avec Trivy, ce qui permet de
répondre en quelques minutes à la question « sommes-nous touchés par la prochaine Log4Shell ? ».

**Signature d'images** : prouve qu'une image provient bien du pipeline et n'a pas été remplacée dans le registre.
Le scan dit « l'image ne contient pas de faille connue » ; la signature dit « c'est bien l'image qui a été
scannée ». **Sigstore** rend la signature accessible :

- **Cosign** signe et vérifie les images et les attestations (par exemple un SBOM) ;
- **Fulcio** délivre un certificat de courte durée lié à une identité OIDC (ici, le workflow GitHub) ;
- **Rekor** est un journal public de transparence où chaque signature est inscrite.

En mode **sans clé** (*keyless*), il n'existe aucune clé privée durable à protéger ou à voler. La politique
d'admission vérifie l'identité exacte du signataire : `pipeline.yml` sur la branche `main` de notre dépôt.

**Provenance (SLSA)** : document signé qui décrit *comment* et *où* un artefact a été construit. Le projet couvre
une partie des exigences (build sur une plateforme hébergée, signature) sans produire de provenance SLSA formelle.
C'est une perspective d'amélioration.

**Contrôle à l'admission** : dans Kubernetes, un contrôleur d'admission (Kyverno, OPA Gatekeeper) refuse les pods
qui ne respectent pas la politique : registre non autorisé, image non signée, image référencée par un tag plutôt
que par une empreinte.

## 20. Panorama et comparaison des outils

| Besoin | Outils proposés par le sujet | Retenu | Raison principale |
|---|---|---|---|
| Orchestrateur | GitLab CI, GitHub Actions, Jenkins | GitHub Actions | Runners hébergés gratuits, OIDC natif, pas de serveur à maintenir |
| Secrets | Gitleaks, TruffleHog | Gitleaks | Léger, hook pre-commit officiel ; TruffleHog vérifie les secrets en ligne (extension possible) |
| SAST | SonarQube, Semgrep, Bandit | Bandit + Semgrep | Complémentaires et légers ; SonarQube Cloud en option |
| SCA | Dependency-Check, Trivy, Snyk, Dependabot | Trivy + Dependabot | Détection et correction automatique ; Snyk limité en gratuit |
| SBOM | Syft, Trivy | Trivy | Un seul outil pour scan et SBOM |
| Scan d'image | Trivy, Grype | Trivy | Base de vulnérabilités riche, intégration GitHub |
| IaC | Checkov, tfsec, KICS | Trivy config + Checkov | tfsec est intégré à Trivy ; Checkov apporte un second avis |
| Signature | Cosign | Cosign keyless | Standard de fait, sans gestion de clé |
| Admission | OPA Gatekeeper, Kyverno | Kyverno | Politiques en YAML/CEL, vérification de signature native |
| GitOps | Argo CD, Flux | Argo CD | Interface graphique utile en démonstration |
| DAST | OWASP ZAP, Nuclei | OWASP ZAP | Exploration et scan actif complets |
| Registre | Harbor, GitLab Registry, Docker Hub | GHCR | Intégré à GitHub, aucune ressource locale |
| Secrets d'exécution | HashiCorp Vault, secrets de plateforme | OIDC + Azure Key Vault | Aucun secret statique ; Vault en option |
| Tableau de bord | DefectDojo, SonarQube, Grafana | DefectDojo + Grafana | Gestion des vulnérabilités et métriques |

## 21. Synthèse

L'état de l'art fait ressortir trois idées qui guident la conception :

1. **Détecter tôt, mais aussi tard.** Les contrôles statiques (secrets, SAST, SCA, IaC) donnent un retour en
   quelques minutes dans la pull request ; le DAST et la supervision couvrent ce qui n'apparaît qu'à l'exécution.
2. **Décider de façon automatique et explicable.** Une politique versionnée, un gate unique et fail-closed, et des
   exceptions justifiées et datées évitent à la fois le laxisme et le blocage arbitraire. On démarre en mode
   audit pour ne pas ralentir l'équipe.
3. **Protéger la chaîne elle-même.** Les incidents SolarWinds, Codecov et trivy-action montrent que le pipeline
   est une cible. Épinglage par empreinte, moindre privilège, absence de secrets statiques, signature et contrôle
   à l'admission répondent directement aux risques OWASP Top 10 CI/CD.

La suite du projet met en œuvre ces principes brique par brique, en mesurant à chaque étape le gain de sécurité
et le coût en durée de pipeline, pour produire la comparaison avant / après demandée.

---

## Sources

- OWASP DevSecOps Guideline — https://owasp.org/www-project-devsecops-guideline/
- OWASP Top 10 CI/CD Security Risks — https://owasp.org/www-project-top-10-ci-cd-security-risks/
- OWASP SAMM — https://owaspsamm.org/
- OWASP Top 10 — https://owasp.org/www-project-top-ten/
- NIST SP 800-218, *Secure Software Development Framework* — https://csrc.nist.gov/pubs/sp/800/218/final
- SLSA — https://slsa.dev/
- OpenSSF — https://openssf.org/
- FIRST, CVSS — https://www.first.org/cvss/ ; EPSS — https://www.first.org/epss/
- NIST National Vulnerability Database — https://nvd.nist.gov/
- CISA, Known Exploited Vulnerabilities — https://www.cisa.gov/known-exploited-vulnerabilities-catalog
- CycloneDX — https://cyclonedx.org/ ; SPDX — https://spdx.dev/
- Sigstore (Cosign, Fulcio, Rekor) — https://www.sigstore.dev/
- CIS Benchmarks — https://www.cisecurity.org/cis-benchmarks
- Documentation officielle : GitHub Actions, Trivy, Semgrep, Bandit, Gitleaks, Checkov, Kyverno, Argo CD,
  OWASP ZAP, DefectDojo
- Guide de réalisation du projet : `PFA_Sujet21_Guide_DevSecOps.md`
