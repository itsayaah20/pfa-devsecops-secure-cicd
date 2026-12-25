# Politique de sécurité du pipeline

PFA sujet 21, livrable 5. Autrice : Aya Belkhaouad. Version 2.0, décembre 2026.

## En une phrase

On ne livre pas un code qui contient un secret ou une faille grave, et toute exception est écrite, justifiée et
limitée dans le temps.

## Ce qu'on vérifie

| Contrôle | Outil | Ce qu'il regarde |
|---|---|---|
| Secrets | Gitleaks | tout l'historique Git |
| Code (SAST) | Semgrep | le code, avec les règles Python et OWASP Top 10 |
| Dépendances (SCA) | Trivy | les bibliothèques Python |
| Configuration (IaC) | Trivy | Dockerfile, Kubernetes, Terraform |
| Image | Trivy | les paquets de l'image Docker, plus un inventaire (SBOM) |
| Application en marche (DAST) | OWASP ZAP | attaques sur l'application démarrée pendant le pipeline |

## Quand ça bloque

| Niveau | Décision | Délai pour corriger* |
|---|---|---|
| Secret | bloqué, et le secret est **révoqué** | 24 h |
| CRITICAL | bloqué | 48 h |
| HIGH | bloqué | 7 jours |
| MEDIUM | signalé | 30 jours |
| LOW, INFO | signalé | quand on peut |

\* Délais proposés, à valider avec l'encadrant.

Le gate bloque aussi quand :

- les tests échouent ou la couverture passe sous 80 % ;
- un rapport attendu manque : pas de rapport ne veut pas dire pas de faille.

Deux précisions :

- Trivy classe l'escalade de privilèges Kubernetes (`KSV-0001`) en MEDIUM. Nous la traitons comme HIGH.
- Une faille de dépendance qui n'a **pas encore de correctif** ne bloque pas : le développeur ne peut rien y faire.

Le projet a commencé en mode `audit` (on affiche sans bloquer), puis est passé en mode `enforce` (on bloque).

## Les exceptions et fausses alertes

1. Lire le rapport et vérifier si le problème est réel.
2. S'il l'est, on corrige.
3. Sinon, ou si on accepte le risque, on l'ajoute dans [`security/exceptions.json`](../security/exceptions.json) par
   une pull request, avec l'outil, la règle, la raison, qui approuve et une date de fin.

Passé la date, le blocage revient tout seul. Un secret n'a jamais d'exception.

Exception en cours :

| Règle | Fichier | Raison | Fin |
|---|---|---|---|
| Trivy `AZU-0047` | `infra/terraform/main.tf` | site web public : les ports 80 et 443 sont ouverts exprès | 30/06/2027 |

## Si un secret fuit

1. Le révoquer tout de suite auprès du service concerné. Le supprimer du code ne suffit pas, Git s'en souvient.
2. En créer un nouveau et le ranger hors du dépôt.
3. Noter ce qui s'est passé dans une issue GitHub.

Pour les démonstrations, on n'utilise que de faux secrets, sur une branche `demo/...` supprimée juste après.

## La chaîne elle-même

- Les actions GitHub et les images sont fixées par leur empreinte, pas par un numéro de version modifiable.
- Le pipeline ne peut que lire le dépôt ; un job reçoit un droit en plus seulement s'il en a besoin.
- Le runner de la VM ne s'exécute jamais sur une pull request.
- L'image est signée avec Cosign, et Kyverno refuse les images non signées.
- Limite connue : `main` n'est pas protégée (GitHub Pro requis), rien n'empêche donc de fusionner une PR rouge.

## Qui décide

Le projet est individuel : l'autrice corrige et approuve les exceptions. Idéalement, l'encadrant donne un second avis
avant d'en accepter une.
