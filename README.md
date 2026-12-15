# Chaîne DevOps pour une API Flask

[![CI/CD](https://github.com/mehdbenguiza/devops-project-backend/actions/workflows/ci-cd.yml/badge.svg)](https://github.com/mehdbenguiza/devops-project-backend/actions/workflows/ci-cd.yml)

Une petite API REST, volontairement simple, qui sert de support à une chaîne DevOps complète : tests, analyse de sécurité, image Docker, déploiement Kubernetes et observabilité.

> **In English:** a minimal Flask API used to demonstrate a full DevOps pipeline: CI/CD, SAST and DAST scans, Docker, Kubernetes (Minikube) and observability.

## La chaîne

```mermaid
flowchart LR
    P[Push sur main] --> T[Tests unitaires]
    T --> B[Analyse Bandit]
    B --> D[Image Docker]
    D --> H[Docker Hub]
    H -. kubectl apply .-> K[Kubernetes<br/>Minikube]
```

Les étapes jusqu'à Docker Hub sont automatiques. Le déploiement sur Minikube se fait à la main.

## Technologies

| Domaine | Outils |
|---|---|
| API | Python 3.12, Flask |
| CI/CD | GitHub Actions |
| Conteneurs | Docker, Kubernetes (Minikube) |
| Observabilité | métriques Prometheus, logs, traces OpenTelemetry (affichées dans la console) |
| Sécurité | Bandit (SAST), OWASP ZAP (DAST) |

## Points d'accès de l'API

| Méthode | Chemin | Rôle |
|---|---|---|
| `GET` | `/health` | état du service |
| `POST` | `/counter` | augmente un compteur gardé en mémoire |
| `GET` | `/metrics` | métriques au format Prometheus |

## Lancer en local

```bash
git clone https://github.com/mehdbenguiza/devops-project-backend.git
cd devops-project-backend
python3 -m venv venv
source venv/bin/activate        # Windows : venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Dans un autre terminal :

```bash
curl http://localhost:5000/health
# {"status":"healthy"}

curl -X POST http://localhost:5000/counter -H "Content-Type: application/json" -d '{"increment": 5}'
# {"counter":5}

curl http://localhost:5000/metrics
```

Lancer les tests :

```bash
python -m unittest test_app.py
```

## Avec Docker

```bash
docker build -t my-backend-api:latest .
docker run -d -p 5000:5000 --name backend-container my-backend-api:latest
curl http://localhost:5000/health
```

Pour arrêter : `docker stop backend-container && docker rm backend-container`

## Sur Kubernetes (Minikube)

```bash
minikube start --driver=docker
kubectl apply -f k8s/deployment.yaml
kubectl apply -f k8s/service.yaml
kubectl get pods
minikube service backend-api-service --url
```

La dernière commande affiche l'adresse de l'API. Le déploiement limite le processeur et la mémoire du conteneur.

## Sécurité

- **Bandit** analyse le code à chaque passage de la CI. Le rapport est joint à l'exécution et ne bloque pas la chaîne.
- **OWASP ZAP** a été lancé à la main le 13 janvier 2026 sur l'API locale ([rapport complet](security/zap/zap-report.html)).

| Niveau | Alertes ZAP | Détail |
|---|---|---|
| Élevé | 0 | |
| Moyen | 1 | en-tête `Content-Security-Policy` absent |
| Faible | 2 | en-tête `Permissions-Policy` absent, version du serveur visible |
| Information | 1 | contenu pouvant être mis en cache |

Ce scan n'a exploré que l'adresse racine. Il ne couvre pas `/health`, `/counter` et `/metrics`.

## Pistes d'amélioration

- Ajouter les deux en-têtes de sécurité signalés par ZAP.
- Scanner tous les points d'accès de l'API.
- Envoyer les traces vers un collecteur comme Jaeger et afficher les métriques dans Grafana.

## Auteur

Mehdi Benguiza · [GitHub](https://github.com/mehdbenguiza)
