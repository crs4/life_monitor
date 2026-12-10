[![main workflow](https://github.com/crs4/life_monitor/actions/workflows/main.yaml/badge.svg)](https://github.com/crs4/life_monitor/actions/workflows/main.yaml)
[![docs workflow](https://github.com/crs4/life_monitor/actions/workflows/docs.yaml/badge.svg)](https://github.com/crs4/life_monitor/actions/workflows/docs.yaml)


<div align="center" style="text-align: center; margin-top: 50px;">
<img src="/docs/life_monitor_logo.png" alt="Life-Monitor logo"
     width="300px" style="margin-top: 50px;" align="center" />
</div>

<br/>
<br/>

LifeMonitor is a testing and monitoring service for computational
workflows. Head over to the [LifeMonitor web
site](https://crs4.github.io/life_monitor) for more information and instructions.


## Getting Started (Docker Compose)

You can set up a ready-to-use LifeMonitor instance using the Docker Compose v2 deployment distributed with this repository. A `Makefile` wraps certificate generation, image builds, and service lifecycle management. Run `make help` to list all available targets.

### Quick Start

1. **Start the main LifeMonitor services** (Production mode):
   ```bash
   make start
   ```
   This automatically generates TLS certificates, builds the required Docker images (pass `SKIP_BUILD=1` to reuse existing local images), sets up the Docker network and log directory, and starts all core services (PostgreSQL, Redis, backend, workers, WebSocket server, NGINX, and Prometheus).

   For **Development mode**, run `make start-dev` instead.

2. **Optional: start auxiliary testing services** (WorkflowHub/SEEK and Jenkins):
   ```bash
   make start-aux-services
   ```
   To register the local WorkflowHub instance with LifeMonitor, run:
   ```bash
   docker compose -f docker-compose.yml exec lm /bin/bash -c "flask registry add seek seek ehukdECYQNmXxgJslBqNaJ2J4lPtoX_GADmLNztE8MI DuKar5qYdteOrB-eTN4F5qYSp-YrgvAJbz1yMyoVGrk https://seek:3000 --redirect-uris https://seek:3000"
   ```

### Endpoints & Management

* **LifeMonitor API & Account UI**: `https://localhost:8443` (also reachable via `https://<host-ip>:8443` or `https://<host-ip>.nip.io:8443`)
* **Prometheus**: `http://localhost:9090`
* **WorkflowHub** *(auxiliary)*: `https://seek:3000`
* **Jenkins** *(auxiliary)*: `http://localhost:8080`

Common lifecycle commands:
```bash
make ps      # show container status
make logs    # follow Compose service logs
make stop    # stop production services
make down    # stop and remove containers
make clean   # full cleanup (containers, volumes, certs, temp files)
```

For additional information, please refer to the [LifeMonitor administration
guide](https://crs4.github.io/life_monitor/lm_admin_guide).

## Kubernetes (Helm) Deployment

The Helm chart under `k8s/` (v0.15.0) provides a self-contained, zero-configuration default deployment using official Docker Hub images for PostgreSQL (`postgres:13-alpine`) and Redis (`redis:7-alpine`), a dedicated NGINX reverse proxy, and Traefik Ingress routing:

* **Default API Ingress host**: `api.lm.<node-ip>.nip.io` (auto-detected from the Kubernetes node IP via `k8s/Makefile`).
* **Default replicas**: 1 replica for backend, workers, and auxiliary services.
* **Persistent storage**: Configurable via `global.storageClass` (defaults to `longhorn` in `k8s/Makefile`).

Manage the deployment from `k8s/` with `make`:

```bash
cd k8s
make import-images   # optional: import local crs4/lifemonitor and nginx images into k3s
make deploy          # install or upgrade release lm-api in namespace lifemonitor
make status          # inspect pods, services, and ingress
make logs            # follow backend pod logs
make clean           # uninstall release and delete namespace
```

Run `make help` inside `k8s/` to see all available overrides (`NAMESPACE`, `RELEASE`, `IMAGE_TAG`, `INGRESS_CLASS`, `STORAGE_CLASS`).


<br><br><br>
<div align="center" style="text-align: center;">
  <div><b style="font-size: larger">Acknowledgements</b></div>
  <div>
    Life Monitor is being developed as part of the <a href="https://www.eosc-life.eu/">EOSC-Life project</a>.
  </div>
  <img alt="EOSC-Life, CRS4, BBMRI-ERIC Logos"
       src="https://github.com/crs4/life_monitor/raw/master/docs/footer-logo.svg"
	   width="350" align="center"/>
</div>
