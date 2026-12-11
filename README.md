# n8n Site Monitor

Un workflow n8n qui contrôle chaque matin les 24 sites de mon portfolio et m'envoie un rapport sur mon téléphone.
Il tourne en production sur mon serveur (n8n 3.5, auto-hébergé avec Docker).

![Le workflow dans l'éditeur n8n, après une exécution](docs/workflow.png)

## Ce qu'il fait

- **Deux déclencheurs** : tous les jours à 8 h (heure de Paris), ou à la demande par un **webhook** `GET /webhook/site-report`.
- **Liste des sites** tenue dans un seul nœud, modifiable sans toucher au reste.
- **Un appel HTTP par site**, par lots de 4, avec redirections suivies, délai maximal de 15 s et une nouvelle tentative
  en cas d'échec. Un site en panne ne fait pas échouer le workflow : l'erreur est gardée et reportée.
- **Normalisation** de chaque résultat : nom, URL, code HTTP, message d'erreur.
- **Rapport** : un nœud Code (JavaScript) agrège les 24 résultats en un message lisible, avec la liste des sites
  en panne et la cause (code HTTP ou erreur réseau).
- **Branchement** :
  - appelé par le webhook, il **répond en JSON** (utile pour un tableau de bord ou un autre outil) ;
  - lancé par la planification, il envoie une **notification push** par [ntfy](https://ntfy.sh). Elle est silencieuse
    si tout va bien et prioritaire si un site tombe.
- **Workflow d'erreur** : si le workflow lui-même échoue, un second workflow envoie une alerte avec le nœud en
  cause et le message d'erreur.

Exemple de réponse du webhook :

```json
{
  "checkedAt": "11/12/2026 17:33",
  "total": 24,
  "up": 24,
  "down": [],
  "title": "24/24 sites up",
  "message": "All 24 sites answer."
}
```

## Contenu du dépôt

| Fichier | Rôle |
| --- | --- |
| `workflows/daily-site-report.json` | le workflow principal, à importer dans n8n |
| `workflows/alert-on-failure.json` | le workflow d'erreur |
| `sites.json` | la liste des sites contrôlés |
| `build.py` | génère les deux workflows à partir de `sites.json` (le sujet ntfy n'est jamais versionné) |
| `compose.example.yml` | n8n 3.5 avec Docker Compose, derrière un proxy HTTPS |

## L'installer

```sh
cp compose.example.yml compose.yml        # remplacer n8n.example.com par votre domaine
echo "N8N_ENCRYPTION_KEY=$(openssl rand -hex 32)" > .env
docker compose up -d

python3 build.py MON_SUJET_NTFY build/
docker exec -i -u node n8n sh -c 'cat > /tmp/wf.json && n8n import:workflow --input=/tmp/wf.json' < build/alert-on-failure.json
docker exec -i -u node n8n sh -c 'cat > /tmp/wf.json && n8n import:workflow --input=/tmp/wf.json' < build/daily-site-report.json
docker exec -u node n8n n8n publish:workflow --id=SiteMonitorOnError
docker exec -u node n8n n8n publish:workflow --id=SiteMonitorDaily
```

## Choix techniques

- **Pas de secret dans les workflows versionnés** : le sujet ntfy est injecté au moment de l'import.
- **Les erreurs d'un site sont des données, pas des pannes du workflow** (`onError: continueRegularOutput`,
  `neverError`) : on veut un rapport complet même quand trois sites sont tombés.
- **Éditeur non exposé à Internet** : n8n n'écoute que sur `127.0.0.1`, et l'éditeur n'est accessible que par un
  réseau privé (Tailscale).
- **Version épinglée** (`n8nio/n8n:3.5.6`) : une mise à jour est un choix, pas une surprise.

Auteur : [Nazim Bourabaine](https://nazimbo.com)
