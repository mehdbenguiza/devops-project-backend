# Incident API · Flask, Docker et observabilité

[![Tests et image Docker](https://github.com/mehdbenguiza/devops-project-backend/actions/workflows/ci-cd.yml/badge.svg?branch=improve%2Fpersistent-api)](https://github.com/mehdbenguiza/devops-project-backend/actions/workflows/ci-cd.yml)

Une équipe constate un retard de traitement, ouvre un incident, mène une intervention et clôt le ticket. Cette API garde la trace de chaque étape et permet de suivre les requêtes, les erreurs et la latence dans Grafana.

**In English** — A Flask incident tracker with atomic status changes, durable history and a reproducible Docker smoke test. Prometheus and Grafana expose request volume, HTTP status codes and p95 latency.

![Tableau de bord Grafana alimenté par six incidents simulés](docs/grafana.png)

*Exécution locale sur données synthétiques. Les réponses 409 proviennent de tentatives volontaires de rouvrir un incident résolu. La latence de cet exemple dépend de la machine et du trafic.*

## Essayer en local

Prérequis — Docker Compose v2 et Python 3.12 pour le générateur de trafic. Le profil de supervision est facultatif.

```bash
git clone --branch improve/persistent-api https://github.com/mehdbenguiza/devops-project-backend.git
cd devops-project-backend
docker compose --profile monitoring up -d --build --wait
python scripts/demo.py
```

| Service | Adresse par défaut |
|---|---|
| API | [127.0.0.1:5000](http://127.0.0.1:5000/) |
| Grafana en lecture seule | [127.0.0.1:3000](http://127.0.0.1:3000/) |
| Cible Prometheus | [127.0.0.1:9090/targets](http://127.0.0.1:9090/targets) |

Le script crée six incidents et les résout en moins d’une minute sur une machine locale typique. Prometheus échantillonne toutes les cinq secondes. Relancer le script pour générer un nouveau trafic. Les graphiques de débit et de latence ont besoin de plusieurs mesures.

- API seule — `docker compose up -d --build --wait api`.
- Ports personnalisables via `API_PORT`, `GRAFANA_PORT` et `PROMETHEUS_PORT`. Conserver la même valeur de `API_PORT` dans le terminal du script.
- Arrêt — `docker compose --profile monitoring down`. Le volume SQLite est conservé. L’option `-v` supprimerait les données.
- L’API de démonstration n’a pas d’authentification. Grafana accepte les visiteurs en lecture seule. Compose limite les ports à la machine locale. Utiliser uniquement des données fictives.

## Cycle de vie d’un incident

```mermaid
stateDiagram-v2
    [*] --> open
    open --> investigating
    open --> resolved
    investigating --> resolved
    resolved --> [*]
```

Exemple dans un terminal Bash, avec une base vide. Remplacer `1` par l’identifiant renvoyé à la création.

```bash
curl -i http://127.0.0.1:5000/incidents -H 'Content-Type: application/json' -d '{"title":"Retard de traitement","severity":"high"}'
curl -X PATCH http://127.0.0.1:5000/incidents/1 -H 'Content-Type: application/json' -d '{"status":"investigating"}'
curl -X PATCH http://127.0.0.1:5000/incidents/1 -H 'Content-Type: application/json' -d '{"status":"resolved"}'
curl http://127.0.0.1:5000/incidents/1
```

| Route | Contrat |
|---|---|
| `POST /incidents` | Titre de 1 à 160 caractères et sévérité `low`, `medium` (par défaut) ou `high`. Renvoie 201 et un en-tête Location. |
| `GET /incidents?status=open&limit=20&offset=0` | Liste par identifiant décroissant. Filtre facultatif, 100 résultats maximum par page. |
| `GET /incidents/{id}` | État courant et historique horodaté en UTC. |
| `PATCH /incidents/{id}` | Changement d’état. Répéter le même état ne crée aucun événement. Retour en arrière refusé avec 409. |
| `GET /counter` et `POST /counter` | Lecture et addition atomique. Le corps JSON `{}` ajoute 1. Le champ `increment` accepte les entiers de −1 000 000 à 1 000 000. |
| `GET /health` et `GET /ready` | Disponibilité du processus et contrôle de lecture de la base. |
| `GET /metrics` | Métriques Prometheus par modèle de route, sans identifiants de tickets. |

Le corps des requêtes JSON est limité à 16 Kio. Les réponses distinguent notamment les entrées invalides (400), les ressources absentes (404), les conflits (409), les corps trop volumineux (413) et les formats non pris en charge (415).

## Choix techniques

- **Cohérence des données.** SQLite conserve l’incident et l’événement dans la même transaction. Une écriture d’historique échouée annule le changement. Chaque opération dispose de sa connexion.
- **Exécution.** Gunicorn utilise un processus et quatre threads. Ce choix conserve un registre Prometheus unique. Le conteneur s’exécute sous l’UID 10001 avec un système de fichiers en lecture seule dans Compose. Les écritures vont dans `/data` et `/tmp`.
- **Supervision.** Les mesures de durée couvrent le traitement Flask. La p95 est estimée sur deux minutes. L’option `TRACE_CONSOLE=1` active les traces OpenTelemetry dans les logs. Les mesures en mémoire repartent à zéro après redémarrage.
- **Limite.** Un seul réplica utilise le fichier SQLite. Pour plusieurs réplicas, prévoir une base partagée et revoir la collecte des métriques.

## Qualité et intégration continue

```bash
python -m venv .venv
# Linux et macOS
source .venv/bin/activate
# Sous PowerShell, utiliser .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
ruff check .
ruff format --check .
coverage run --branch --source=app,storage,telemetry -m unittest -v
coverage report --fail-under=90
bandit app.py storage.py telemetry.py wsgi.py
```

Les fichiers `.in` indiquent les dépendances directes. Les fichiers `.txt` sont les versions résolues pour Python 3.12. Pour les actualiser, utiliser `uv pip compile requirements.in -o requirements.txt`, puis `uv pip compile requirements-dev.in -o requirements-dev.txt`.

Les tests vérifient notamment 30 incréments concurrents, la validation JSON, la pagination, les transitions, l’annulation des écritures et le comportement en cas d’indisponibilité de la base.

La [CI](.github/workflows/ci-cd.yml) bloque en cas d’échec des tests, d’une couverture inférieure à 90 % ou d’un signalement Bandit. Le test Docker recrée le conteneur et vérifie les données relues. Seul un push sur `main` publie l’image testée sur Docker Hub, avec le SHA du commit et le tag `latest`.

Pour répéter le test de persistance dans un projet Docker jetable, dans un terminal Bash :

```bash
export COMPOSE_PROJECT_NAME=smoke-local API_PORT=15051
docker compose up -d --build --wait api
python scripts/smoke.py
docker compose down -v
unset COMPOSE_PROJECT_NAME API_PORT
```

Le [rapport ZAP historique](security/zap/zap-report.html) porte uniquement sur la racine de l’ancienne application. Il ne valide pas ces nouvelles routes.

## Minikube

Les manifestes utilisent un volume persistant, des sondes HTTP et un service interne. Le cluster doit disposer d’une classe de stockage par défaut.

```bash
minikube start --driver=docker
minikube image build -t incident-api:local .
kubectl apply -f k8s/
kubectl rollout status deployment/backend-api
kubectl port-forward service/backend-api-service 8080:80
```

Depuis un autre terminal, vérifier `curl http://127.0.0.1:8080/ready`. Le déploiement Kubernetes est manuel.

## Auteur

[Mehdi Benguiza](https://github.com/mehdbenguiza)
