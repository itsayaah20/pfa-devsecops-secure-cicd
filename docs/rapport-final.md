# Mise en place d'une chaîne CI/CD sécurisée (DevSecOps)

**Rapport final de projet de fin d'année, sujet 21**

| | |
|---|---|
| Autrice | Aya Belkhaouad |
| Filière | CIR, 5e année, 2026-2027 |
| École | *[À COMPLÉTER]* |
| Encadrant | *[À COMPLÉTER]* |
| Dépôt | `itsayaah20/pfa-devsecops-secure-cicd` (GitHub, privé) |

## Résumé

Ce projet construit une chaîne CI/CD qui analyse, signe et déploie une petite application web, et qui bloque les
livraisons non conformes. Les contrôles couvrent les secrets, le code, les dépendances, l'image, l'infrastructure
et l'application en fonctionnement. Une décision unique, le *quality gate*, les agrège selon une politique versionnée.

Sur un même code contenant 5 failles introduites volontairement, un pipeline limité au build et aux tests reste vert,
alors que la chaîne complète détecte les 5 et bloque. Elle ajoute environ 1 min 40 s à une pull request. La
production est configurée en GitOps sur la VM locale ; son fonctionnement reste à vérifier, et le déploiement Azure
prévu n'a pas été réalisé.

## Sommaire

1. Contexte, problématique et objectifs
2. État de l'art
3. Architecture et choix techniques
4. L'application
5. Le pipeline et le quality gate
6. Conteneurs, infrastructure et protection de la chaîne
7. Déploiement
8. Résultats
9. Difficultés rencontrées
10. Limites et perspectives
11. Conclusion

Annexes : preuves, état des livrables.

---

## 1. Contexte, problématique et objectifs

Les équipes livrent aujourd'hui plusieurs fois par jour. Quand la sécurité n'intervient qu'à la fin, les failles sont
découvertes tard, coûtent cher à corriger et arrivent en production. La chaîne de livraison est elle-même devenue une
cible : elle détient des secrets, exécute du code tiers et a le droit de déployer.

**Problématique.** Comment concevoir une chaîne CI/CD qui détecte automatiquement les vulnérabilités, bloque les
livraisons non conformes et se protège elle-même, sans ralentir le développement ?

**Objectifs.** Appliquer les principes DevSecOps ; construire une chaîne complète pour une application de
démonstration ; contrôler chaque étape ; définir des critères bloquants et une gestion des exceptions ; sécuriser la
chaîne ; mesurer le résultat. Le détail des exigences figure dans le
[cahier des charges](cahier-des-charges.md).

## 2. État de l'art

L'état de l'art complet est dans la partie B du [cahier des charges](cahier-des-charges.md). L'essentiel :

**DevSecOps et *shift left*.** La sécurité devient une responsabilité partagée et automatisée. Plus une faille est
détectée tôt, moins elle coûte : dans la pull request, son auteur la corrige avec le contexte en tête. Certaines
faiblesses n'apparaissent qu'à l'exécution, ce qui impose aussi des contrôles après déploiement.

**Des familles de tests complémentaires.**

| Famille | Ce qu'elle voit | Ce qu'elle ne voit pas | Outils retenus |
|---|---|---|---|
| Secrets | jetons et clés dans l'historique Git | les failles du code | Gitleaks |
| SAST | motifs dangereux dans le code source | la configuration d'exécution | Bandit, Semgrep |
| SCA | dépendances avec CVE connues | les failles non publiées | Trivy, Dependabot |
| Image et IaC | paquets système, mauvaises configurations | les modifications faites à la main | Trivy, Checkov, Hadolint |
| DAST | comportement de l'application attaquée | la ligne fautive, les pages non découvertes | OWASP ZAP |

**Chaîne d'approvisionnement.** SolarWinds (2020) montre qu'une signature ne vaut que si le build est intègre ;
Codecov (2021), qu'un script tiers exécuté dans la CI peut voler des secrets ; la compromission de `trivy-action`
(mars 2026, CVE-2026-33634), qu'un *tag* d'action peut être redirigé. Ce dernier incident explique deux règles du
projet : actions épinglées par SHA de commit et binaires vérifiés par somme de contrôle.

**Référentiels.** OWASP Top 10 CI/CD (checklist de la chaîne), NIST SSDF (justification des contrôles), SLSA
(perspective), CIS Benchmarks (perspective).

## 3. Architecture et choix techniques

```mermaid
flowchart LR
  DEV["Poste développeur<br/>pre-commit"] -->|"pull request"| CI

  subgraph CI["GitHub Actions, runners hébergés"]
    T["test"] --> G{"gate"}
    S["code-scan"] --> G
    I["image-scan"] --> G
    G -->|"OK, main"| P["publish<br/>GHCR + Cosign"]
  end

  G -->|"KO"| N["Blocage"]

  subgraph VM["VM locale : k3s + Kyverno"]
    ST["namespace staging"]
    PR["namespace prod"]
  end

  P -->|"runner auto-hébergé"| ST
  ST -->|"OWASP ZAP"| Q{"gate DAST"}
  Q -->|"OK"| MR["PR de promotion<br/>gitops/prod"]
  MR -->|"fusion, puis Argo CD (mode pull)"| PR
```

Deux modes de déploiement sont volontairement différents. Le **staging** est en mode *push* : un runner sur la VM
déploie puis lance ZAP, ce qui suppose de savoir quand le déploiement est terminé. La **production** est en mode
*pull* : Argo CD lit l'état désiré dans Git, et le pipeline n'a aucun droit sur le namespace `prod`.

| Besoin | Choix | Raison |
|---|---|---|
| Dépôt et orchestrateur | GitHub, GitHub Actions | pas de serveur à maintenir, identité OIDC native |
| Registre | GitHub Container Registry | intégré, sans ressource locale |
| Scan dépendances, image, IaC, SBOM | Trivy | un seul outil pour quatre usages |
| Second avis IaC | Checkov | règles Kubernetes et Dockerfile complémentaires |
| Signature | Cosign sans clé | aucune clé privée durable à voler |
| Admission | Kyverno | vérifie les signatures Cosign |
| Orchestration | k3s | léger, adapté à une VM |

GitLab, Jenkins, Harbor et SonarQube Server ont été écartés pour leur consommation de mémoire ; tfsec parce que
Trivy reprend son moteur ; Syft et Grype parce que Trivy couvre le besoin.

## 4. L'application

**TaskApp** est une application volontairement petite : une page web et une API JSON de gestion de tâches, écrites
avec FastAPI, Jinja2 et SQLAlchemy Core, sur PostgreSQL. Elle sert de support aux contrôles.

| Route | Rôle |
|---|---|
| `GET /` | liste, recherche et ajout de tâches |
| `GET /api/tasks?q=` | liste filtrée en JSON |
| `POST /api/tasks` | création (titre de 1 à 120 caractères) |
| `GET /healthz`, `GET /readyz` | sondes de vie et de disponibilité |

Mesures intégrées : requêtes SQL paramétrées, échappement automatique des gabarits, en-têtes CSP,
`X-Frame-Options`, `X-Content-Type-Options` et `Referrer-Policy`, documentation d'API désactivée. Cinq tests
couvrent la recherche, la validation, l'injection SQL, le XSS et les en-têtes, avec une couverture de 100 %
(49 instructions, mesure locale) et un seuil de 80 % imposé en CI.

## 5. Le pipeline et le quality gate

Fichier : [`pipeline.yml`](../.github/workflows/pipeline.yml).

| Job | Sur PR | Sur `main` | Rôle |
|---|---|---|---|
| `test` | oui | oui | Ruff, pytest, couverture |
| `code-scan` | oui | oui | Gitleaks, Bandit, Semgrep, Trivy (dépendances et configuration), Checkov |
| `image-scan` | oui | oui | Hadolint, construction, Trivy image, SBOM CycloneDX |
| `gate` | oui | oui | décision unique |
| `publish` | non | oui | publication, signature, attestation, vérification |
| `staging` | non | oui | déploiement par empreinte, retour arrière, test de fumée, ZAP |
| `promote` | non | oui | gate DAST puis PR de promotion |
| `notify` | non | en cas d'échec | alerte Telegram, si elle est configurée |

### La politique de sécurité

- Blocage sur les sévérités **CRITICAL** et **HIGH** ; tout résultat Gitleaks bloque.
- Certaines règles classées plus bas par l'outil sont **remontées en HIGH** (injection SQL Bandit `B608`,
  règles Checkov sur le durcissement Kubernetes, Docker et Azure).
- **Fail-closed** : un rapport attendu mais absent bloque.
- Les vulnérabilités **sans correctif disponible** ne bloquent pas.
- Chaque **exception** précise l'outil, la règle, la raison, l'approbateur et une date d'expiration
  ([`exceptions.json`](../security/exceptions.json), 6 exceptions valables jusqu'au 30 juin 2027).

Le gate a d'abord fonctionné en mode *audit*, puis est passé en mode *enforce*. La logique tient dans un script
court, [`gate.py`](../scripts/gate.py), facile à expliquer et à relire.

## 6. Conteneurs, infrastructure et protection de la chaîne

**Image.** Construction en plusieurs étapes, base `python:3.13-alpine` épinglée par empreinte, utilisateur 10001,
`pip` retiré de l'image finale, `HEALTHCHECK`. L'image publiée est exactement celle qui a été scannée.

**Kubernetes.** Namespaces en Pod Security `restricted`, conteneurs non root avec système de fichiers en lecture
seule, capacités supprimées, profil seccomp, limites de ressources, jeton de service non monté, politique réseau
« tout interdit par défaut ».

**Admission.** Deux politiques Kyverno s'appliquent à `staging` et `prod` : seuls le registre du projet (par
empreinte) et l'image PostgreSQL officielle sont autorisés ; les images du projet doivent être signées par
`pipeline.yml` sur la branche `main`.

**Signature et inventaire.** Chaque image publiée est signée avec Cosign sans clé, et son SBOM CycloneDX est
attesté. Le pipeline vérifie ensuite les deux.

### Protection de la chaîne (OWASP Top 10 CI/CD)

| Risque | Mesure en place | Limite |
|---|---|---|
| SEC-1 contrôle de flux | PR, gate en `enforce`, PR de promotion | **`main` non protégée** (GitHub Pro requis) |
| SEC-2 identités | compte unique, clé de déploiement en lecture seule | pas de second relecteur |
| SEC-3 dépendances | versions épinglées, Trivy, Dependabot configuré | aucune PR Dependabot reçue ; pas d'empreintes sur les paquets Python |
| SEC-4 pipeline empoisonné | dépôt privé, runner jamais utilisé sur une PR | |
| SEC-5 droits du pipeline | `contents: read` par défaut, droits job par job | |
| SEC-6 identifiants | aucun secret de cloud stocké, Gitleaks | |
| SEC-7 configuration | runner non root, sans `sudo` ni groupe `docker` | runner persistant |
| SEC-8 services tiers | actions épinglées par SHA | pas de liste d'actions autorisées dans les réglages |
| SEC-9 intégrité | signature, SBOM attesté, déploiement par empreinte | pas de provenance SLSA |
| SEC-10 visibilité | tableau du gate, rapports conservés 30 jours | pas de tableau de bord central |

Les commits sont signés avec une clé SSH depuis le 20 décembre 2026. Le détail figure dans la
[checklist OWASP CI/CD](checklist-owasp-cicd.md).

## 7. Déploiement

### Staging

Un runner auto-hébergé tourne sur une VM Ubuntu avec k3s et Kyverno, sous un compte dédié dont les droits
Kubernetes se limitent au namespace `staging`. Le déploiement se fait par empreinte, avec retour arrière si le
déploiement échoue, puis test de fumée et scan ZAP. Ce parcours a réussi sur `main`
(run [50630628903](https://github.com/itsayaah20/pfa-devsecops-secure-cicd/actions/runs/50630628903)).

### Production

La production devait tourner sur une VM Azure. Faute de temps et de crédit, elle est **configurée dans le namespace
`prod` de la VM locale** : Argo CD doit appliquer `gitops/prod`, mis à jour par les PR de promotion
(PR [#22](https://github.com/itsayaah20/pfa-devsecops-secure-cicd/pull/22)). L'accès se fait en HTTP sur l'IP privée,
sans TLS.

*[À COMPLÉTER APRÈS VÉRIFICATION : état `Synced Healthy` d'Argo CD, refus d'une image non signée, annulation d'une
modification manuelle. Tant que ces trois captures manquent, la production est configurée mais non prouvée.]*

### Infrastructure Azure

Le code Terraform (réseau, règles de filtrage, VM), analysé par Trivy et Checkov, et le script `cloud-init` (k3s,
Kyverno, Argo CD, lecture du secret dans Key Vault) sont versionnés. **Ils n'ont pas été appliqués.**

## 8. Résultats

### Avant / après

Méthode et détail dans le [rapport de tests](rapport-tests.md).

| | Build et tests seuls | Chaîne complète |
|---|---|---|
| Failles détectées (sur 5) | 0 | 5 |
| Décision | vert | bloqué |
| Durée sur la pull request | 29 s | 128 s |

Le test d'injection SQL était désactivé dans les deux cas pour que le gate affiche son tableau. Actif, il aurait fait
échouer aussi le pipeline de base sur cette seule faille.

L'escalade de privilèges Kubernetes n'est bloquée que par Checkov : Trivy la classe sous le seuil. Ce cas justifie
la présence de deux outils d'analyse d'infrastructure.

### Contrôles éprouvés un par un

| Scénario | Ce qui a bloqué | Run |
|---|---|---|
| Injection SQL | test, puis Bandit et Semgrep ; vert après correction | 50634454918, 50635168500, 50636479680 |
| Dépendance vulnérable | Trivy, 5 CVE HIGH | 50637683493 |
| Image en root | Semgrep, Trivy, Checkov | 50653690152 |
| Privilèges Kubernetes | Checkov | 50653763920 |
| Faux secret | Gitleaks | 50663767739 |

### État du code livré

0 vulnérabilité CRITICAL ou HIGH ; 5 MEDIUM et 8 LOW de configuration restent visibles. ZAP : 0 échec, 141 règles
passées, 2 avertissements sur des en-têtes absents (`Permissions-Policy`, `Cross-Origin-Resource-Policy`).

### Performance

La durée médiane d'une PR est de 120 secondes sur 22 runs, bien sous l'objectif de 10 minutes. Le scan ZAP, exécuté
seulement après fusion, a duré de 5 à 27 minutes : c'est le principal poste à optimiser.

## 9. Difficultés rencontrées

| Difficulté | Solution ou conséquence |
|---|---|
| `pip` dans l'image apportait des bibliothèques avec des CVE HIGH | `pip` retiré de l'image finale |
| Checkov ne fournit pas de sévérité : 24 résultats ne pouvaient jamais bloquer | analyse des manifestes réellement déployés, liste de règles remontées en HIGH, exceptions justifiées |
| Image ZAP volumineuse | récupération séparée du scan et conservation en cache sur le runner |
| Les PR ouvertes par le bot ne lancent pas le gate d'elles-mêmes | relance manuelle avant fusion |
| Gitleaks analyse toutes les branches récupérées | une branche de démonstration avec un faux secret doit être supprimée aussitôt |
| Windows bloque la construction du hook pre-commit Gitleaks | hook sauté sur ce poste ; Gitleaks reste appliqué en CI |
| Protection de branche indisponible sur un dépôt privé gratuit | ruleset préparé, non appliqué |
| Temps et crédit insuffisants pour Azure | production repliée sur la VM locale |

## 10. Limites et perspectives

**Limites.** La fusion d'une PR rouge reste possible. La production n'est pas prouvée en fonctionnement, sans TLS, et
partage la VM du staging. Il n'y a ni haute disponibilité ni sauvegarde de la base. Les résultats ne sont pas
centralisés et le temps moyen de correction n'est pas mesuré. Les failles de démonstration sont des cas connus des
outils. Le refus d'une image non signée par Kyverno n'a pas fait l'objet d'une capture.

**Perspectives, par priorité.**

1. Activer la protection de `main` (GitHub Pro) pour rendre le gate obligatoire.
2. Vérifier la production et prouver le contrôle d'admission.
3. Déployer sur Azure avec Terraform, avec TLS.
4. Centraliser les résultats dans DefectDojo et suivre le temps de correction.
5. Tester sur PostgreSQL et scanner l'API avec une description OpenAPI.
6. Figer les dépendances Python avec leurs empreintes et produire une provenance SLSA.
7. Exécuter les benchmarks CIS et analyser les licences.

## 11. Conclusion

La chaîne répond à la problématique sur trois points : elle **détecte** les failles dès la pull request, elle
**décide** de façon automatique et explicable, et elle **se protège** par des actions épinglées, des droits réduits
et des images signées, en environ deux minutes par PR. Le principal enseignement est qu'un outil installé
ne suffit pas : Checkov s'exécutait sans pouvoir bloquer quoi que ce soit, et seule la tentative de le faire échouer
permet de le savoir.

Deux conditions manquent pour parler d'une chaîne aboutie : rendre le gate obligatoire sur `main` et prouver la
production.

---

## Annexe A : preuves

| Preuve | Emplacement |
|---|---|
| Avant / après | PR #23 (run 50798289834), PR #24 (run 50798305250) |
| Démonstration de blocage | PR #16, #17, #19, #20, #21 |
| Pipeline complet sur `main` | run 50630628903 |
| Scénarios rejouables | `demo/DEROULE.md` |

Captures à insérer (dossier `Screen/`, sauf `1.png` à la racine) : installation de la VM et refus d'un pod non
conforme (`1.png`), installation du runner (`2.png`), injection bloquée (`demo-2b-ci-bloque.png`, `demo-2c-tableau-gate.png`), correction
(`demo-2d-corrige-vert.png`), dépendance (`scenario3.png`), conteneur root (`Conteneur en root (PR 19).png`),
privilèges (`Privilèges Kubernetes (PR 20).png`), faux secret (`3.png`, `4.png`).

Les artefacts de rapports GitHub expirent 30 jours après chaque run : les télécharger avant le 19 janvier 2027.

## Annexe B : état des livrables

| Livrable du sujet | État | Emplacement |
|---|---|---|
| 1. Cahier des charges et état de l'art | fait | `docs/cahier-des-charges.md` |
| 2. Application et Dockerfile | fait | `app/` |
| 3. Pipeline as code | fait | `.github/workflows/pipeline.yml` |
| 4. Infrastructure par code | partiel : Kubernetes appliqué, Terraform non appliqué | `k8s/`, `gitops/`, `infra/` |
| 5. Politique de sécurité | fait | `docs/politique-securite.md`, `security/` |
| 6. Rapport avant / après | fait | `docs/rapport-tests.md` |
| 7. Documentation | fait | `README.md`, `docs/` |
| 8. Rapport, présentation, démonstration | rapport rédigé, démonstration jouée, présentation à faire | `docs/rapport-final.md` |
