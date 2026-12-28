# Mise en place d'une chaîne CI/CD sécurisée (DevSecOps)

**Rapport final de projet de fin d'année, sujet 21**

| | |
|---|---|
| Autrice | Aya Belkhaouad |
| Filière | CIR, 5e année, 2026-2027 |
| École | EMSI-RABAT |
| Encadrant | Dr. Hatim Jaadouni |
| Dépôt | `itsayaah20/pfa-devsecops-secure-cicd` (GitHub, privé) |

## Résumé

Ce projet construit une chaîne qui vérifie la sécurité d'une application à chaque modification, et qui bloque quand
elle trouve un problème grave. Elle utilise quatre outils : Gitleaks, Semgrep, Trivy et OWASP ZAP.

Pour la tester, on a mis exprès 5 failles dans le code. Un pipeline classique (lint et tests) reste vert. La chaîne
de sécurité voit les 5 et bloque. Elle coûte environ 3 minutes de plus par pull request.

La production tourne sur une VM locale. Il reste à rendre le blocage obligatoire sur GitHub.

## 1. Le problème

Aujourd'hui on livre du code très souvent. Si on ne s'occupe de la sécurité qu'à la fin, on découvre les failles
tard, elles coûtent cher et elles finissent en production. La chaîne de livraison est elle-même une cible : elle a
des secrets et le droit de déployer.

**Comment construire une chaîne CI/CD qui détecte les failles automatiquement, bloque ce qui n'est pas conforme et
se protège elle-même, sans ralentir le développeur ?**

## 2. L'idée du DevSecOps

On ne laisse pas la sécurité à la fin : on la vérifie à chaque étape, automatiquement. Plus une faille est vue tôt,
plus elle est facile à corriger, car son auteur a encore le code en tête.

Aucun outil ne voit tout, d'où plusieurs familles de tests :

| Famille | La question | Outil |
|---|---|---|
| Secrets | Un mot de passe traîne-t-il dans le dépôt ? | Gitleaks |
| SAST | Le code contient-il un motif dangereux ? | Semgrep |
| SCA | Une bibliothèque a-t-elle une faille connue ? | Trivy |
| Image et IaC | L'image ou la configuration est-elle mal réglée ? | Trivy |
| DAST | Peut-on attaquer l'application qui tourne ? | OWASP ZAP |

La chaîne d'approvisionnement compte aussi. En mars 2026, des versions de l'action GitHub de Trivy ont été
remplacées par un voleur de secrets (CVE-2026-33634). Depuis, toutes les actions du projet sont fixées par leur
empreinte exacte, pas par un numéro de version.

L'état de l'art complet est dans le [cahier des charges](cahier-des-charges.md).

## 3. L'application

**TaskApp** est une petite liste de tâches : une page web et une API, écrites avec FastAPI, sur PostgreSQL. Elle est
volontairement simple, le sujet du projet est la chaîne autour.

Elle utilise des requêtes SQL paramétrées, échappe le texte affiché et envoie les en-têtes de sécurité du navigateur.
La liste s'exporte en CSV ; un titre qui ressemble à une formule de tableur est neutralisé (injection CSV).
Sept tests couvrent la recherche, la validation, l'injection SQL, le XSS, les en-têtes, l'export et l'octet nul.

## 4. Le pipeline

```mermaid
flowchart LR
  PR["pull request"] --> T["tests"] & S["Gitleaks, Semgrep, Trivy"] & I["image + Trivy"] & D["OWASP ZAP"]
  T & S & I & D --> G{"gate"}
  G -->|"rouge"| X["on corrige"]
  G -->|"vert, sur main"| P["image signée"]
  P --> ST["staging (VM)"]
  ST --> MR["PR de promotion"]
  MR -->|"Argo CD"| PROD["production (VM)"]
```

| Job | Sur une PR | Sur `main` | Ce qu'il fait |
|---|---|---|---|
| `test` | oui | oui | lint et tests, au moins 80 % de couverture |
| `code-scan` | oui | oui | Gitleaks, Semgrep, Trivy (dépendances et configuration) |
| `image-scan` | oui | oui | construit l'image, Trivy, inventaire SBOM |
| `dast` | oui | oui | démarre l'application avec Docker Compose, ZAP l'attaque |
| `gate` | oui | oui | lit tous les rapports et décide |
| `publish` | non | oui | envoie l'image sur GitHub et la signe avec Cosign |
| `staging` | non | oui | déploie sur la VM, revient en arrière si ça échoue |
| `promote` | non | oui | propose la mise en production par une pull request |

### La règle du gate

- un résultat **CRITICAL** ou **HIGH** bloque ;
- un secret bloque toujours ;
- un rapport manquant bloque : pas de rapport ne veut pas dire pas de faille ;
- une faille sans correctif disponible ne bloque pas ;
- une exception est possible, mais écrite, justifiée et datée.

Chaque job écrit ses résultats dans le résumé du run : tests et couverture, constats avec leur fichier, contenu de
l'image, pages attaquées, version déployée. Ils sont lus par les mêmes fonctions que le gate, donc un résumé ne peut pas
contredire la décision.

La règle tient dans un script court, [`gate.py`](../scripts/gate.py). On a commencé en mode « on affiche », puis on
est passé en mode « on bloque ». Le détail est dans la [politique de sécurité](politique-securite.md).

## 5. La sécurité de l'image et de la chaîne

- L'image est petite (Alpine), ne tourne pas en root et ne contient plus `pip`.
- Sur Kubernetes : pas de root, disque en lecture seule, droits Linux retirés, réseau fermé par défaut.
- L'image publiée est exactement celle qui a été scannée, et elle est signée.
- Kyverno refuse dans le cluster les images qui ne sont pas signées par ce pipeline.
- Le pipeline n'a que les droits de lecture, sauf les jobs qui ont besoin d'écrire.
- Le runner de la VM ne s'exécute jamais sur une pull request.
- Les commits sont signés depuis le 20 décembre 2026.

Le détail, risque par risque, est dans la [checklist OWASP CI/CD](checklist-owasp-cicd.md).

## 6. Le déploiement

**Staging.** La VM locale (Ubuntu, k3s) reçoit l'image signée. Le parcours complet a réussi avec la version simplifiée
le 25 décembre : publication, signature, déploiement, test de fumée, puis pull request de promotion (run
[51768207088](https://github.com/itsayaah20/pfa-devsecops-secure-cicd/actions/runs/51768207088)). Le premier essai
avait échoué parce que k3s n'avait pas fini de démarrer après l'allumage de la VM ; la relance a réussi. Le job
attend désormais que k3s réponde avant de déployer (PR #41).

**Panne et reprise du 28 décembre.** Le disque externe qui porte la VM s'est déconnecté pendant qu'elle tournait. La base
de k3s a été tronquée et le cluster ne démarrait plus. On l'a recréé avec une base neuve, puis tout a été redéployé
depuis Git : environ 6 minutes pour k3s, Kyverno, les droits du runner et Argo CD, puis Argo CD a remis la production en
place seul. Le pipeline complet est ensuite repassé au vert (run
[52316468406](https://github.com/itsayaah20/pfa-devsecops-secure-cicd/actions/runs/52316468406)). Aucune tâche n'a
été perdue : les anciennes bases PostgreSQL ont été relues, intactes et vides. Une vraie application aurait besoin d'une
sauvegarde automatique, absente ici.

**Production.** Elle devait être sur Azure. Faute de temps et de crédit, elle tourne **sur la même VM**, dans un espace
séparé (`prod`). Argo CD y applique ce qui est fusionné dans `gitops/prod`, et le pipeline n'y a aucun accès. Le site
est en HTTP sur l'adresse privée de la VM.

Vérifications faites sur la VM le 25 décembre, puis refaites le 28 sur le cluster reconstruit :

| Essai | Résultat |
|---|---|
| État dans Argo CD | `Synced`, `Healthy` ; l'application et la base tournent |
| Lancer une image hors de la liste (`nginx`) | refusée par Kyverno : « Image hors liste » |
| Lancer un objet non signé de notre propre registre | refusé par Kyverno : « no signatures found » |
| Arrêter l'application à la main (0 copie) | Argo CD l'a relancée, en 9 secondes environ le 28 décembre |

La liaison d'Argo CD avec le dépôt (clé en lecture seule, projet, application) a été faite à la main sur la VM.

La version en production est celle du 28 décembre (promue par la PR #48).

**Azure.** Le code Terraform est écrit, accepté par `terraform validate` (1.17.3) et vérifié par Trivy, mais **il n'a
jamais été appliqué**.

## 7. Les résultats

Le détail est dans le [rapport de tests](rapport-tests.md).

| | Pipeline classique | Chaîne de sécurité |
|---|---|---|
| Failles vues (sur 5) | 0 | 5 |
| Décision | vert | bloqué |
| Durée | 29 s | 3 min 22 s |

| Faille | Vue par |
|---|---|
| Faux jeton dans le code | Gitleaks |
| Injection SQL | Semgrep, puis ZAP qui l'a exploitée |
| Bibliothèque vulnérable | Trivy (5 CVE) |
| Conteneur en root | Semgrep, Trivy |
| Privilèges Kubernetes | Trivy, avec une règle qu'on a renforcée |

Sur le code livré, il ne reste aucune faille CRITICAL ou HIGH.

## 8. Ce qui a été difficile, et ce qu'on a appris

| Difficulté | Ce qu'on a fait |
|---|---|
| `pip` dans l'image apportait des failles | on l'a retiré de l'image finale |
| La première version avait trop d'outils à expliquer | on est passé à quatre outils |
| Un outil peut voir une faille sans la bloquer | on a réglé la sévérité et vérifié en essayant de le faire échouer |
| ZAP était lent sur la VM (jusqu'à 27 min) | on le lance sur les machines de GitHub, environ 3 min |
| La VM est sur un disque externe lent, qui se déconnecte | sa mémoire n'est plus écrite sur ce disque ; le risque de déconnexion demeure |
| Windows bloque certains outils sur le poste | ils tournent dans le pipeline |
| Protéger `main` demande GitHub Pro | règle préparée, pas appliquée |
| Pas assez de temps ni de crédit pour Azure | production sur la VM locale |

La leçon principale : **installer un outil ne suffit pas**. Tant qu'on n'a pas essayé de le faire échouer, on ne sait
pas s'il protège quelque chose.

## 9. Les limites

- Rien n'empêche techniquement de fusionner une pull request rouge.
- La production n'a pas de HTTPS et partage la VM du staging : si la VM s'arrête, les deux tombent.
- La mise en place d'Argo CD sur la VM n'est pas automatisée par un script.
- ZAP attaque une copie de l'application lancée pendant le pipeline, pas le staging : la configuration réseau de
  Kubernetes n'est pas testée par le DAST.
- Les tests unitaires utilisent SQLite : ils ont laissé passer une erreur propre à PostgreSQL (voir le rapport de tests).
- En retirant Checkov et Bandit, on a moins de règles de durcissement et un seul outil pour le code.
- Les résultats ne sont pas rassemblés dans un tableau de bord (DefectDojo, Grafana non installés).
- Pas de haute disponibilité ni de sauvegarde de la base.

## 10. La suite

1. Protéger `main` pour rendre le gate obligatoire.
2. Déployer sur Azure avec HTTPS.
3. Suivre les failles et le temps de correction dans un tableau de bord.

## 11. Conclusion

La chaîne répond à la question : elle **détecte** les failles dès la pull request, elle **décide** avec une règle
simple que tout le monde peut lire, et elle **se protège** avec des actions figées, peu de droits et des images
signées. Le prix est d'environ 3 minutes par pull request. Il reste à rendre le blocage obligatoire et à déployer la
production sur un vrai serveur.

---

## Annexe A : les preuves

| Preuve | Où |
|---|---|
| Avant / après | PR #23 (run 50798289834), PR #27 (run 51768576003) |
| Gate vert sur le code livré | PR #26 (run 51767936925) |
| Parcours complet sur `main` : publication, signature, staging, promotion | run 51768207088, PR #29 |
| Parcours complet avec les résultats affichés par chaque job | run 52337160468, PR #48 |
| Production : Argo CD, refus de Kyverno, auto-réparation | terminal de la VM, 25 décembre (captures à joindre) |
| Démonstrations de la première version | PR #16, #17, #19, #20, #21, et le dossier `Screen/` |

À faire : une capture du tableau du gate des runs 51768576003 et 51767936925. Les rapports détaillés sont gardés 30
jours : les télécharger avant le 19 janvier 2027.

## Annexe B : les livrables du sujet

| Livrable | État | Où |
|---|---|---|
| 1. Cahier des charges et état de l'art | fait | `docs/cahier-des-charges.md` |
| 2. Application et Dockerfile | fait | `app/` |
| 3. Pipeline as code | fait | `.github/workflows/pipeline.yml` |
| 4. Infrastructure par code | en partie : Kubernetes écrit, Terraform non appliqué | `k8s/`, `gitops/`, `infra/` |
| 5. Politique de sécurité | fait | `docs/politique-securite.md`, `security/` |
| 6. Rapport avant / après | fait | `docs/rapport-tests.md` |
| 7. Documentation | fait | `README.md`, `docs/` |
| 8. Rapport, présentation, démonstration | rapport et présentation faits, démonstration à répéter | `docs/rapport-final.md` |
