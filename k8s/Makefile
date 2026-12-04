SHELL := /bin/bash

NAMESPACE      ?= lifemonitor
RELEASE        ?= lm-api
CHART_DIR      := .
IMAGE_REPO     ?= crs4/lifemonitor
IMAGE_TAG      ?= 0.21.0
PULL_POLICY    ?= IfNotPresent
NGINX_REPO     ?= crs4/lifemonitor-web-base
NGINX_TAG      ?= 1.31.9.1
INGRESS_CLASS  ?= traefik
STORAGE_CLASS  ?= longhorn
TIMEOUT        ?= 180s
KUBECONFIG     ?= /etc/rancher/k3s/k3s.yaml

export KUBECONFIG

K8S_NODE_IP    ?= $(shell kubectl get nodes -o jsonpath='{.items[0].status.addresses[?(@.type=="InternalIP")].address}' 2>/dev/null)
API_HOST       ?= $(if $(K8S_NODE_IP),api.lm.$(K8S_NODE_IP).nip.io,localhost)

bold  := $(shell tput bold 2>/dev/null || true)
reset := $(shell tput sgr0 2>/dev/null || true)
green := $(shell tput setaf 2 2>/dev/null || true)
done  := $(shell echo "$(green)DONE$(reset)")

.DEFAULT_GOAL := help

deps: ## Update Helm chart dependencies (if any)
	@printf "\n$(bold)Updating Helm dependencies...$(reset)\n"
	@helm dependency update $(CHART_DIR)
	@printf "$(done)\n"

import-images: ## Import local Docker images into k3s containerd
	@printf "\n$(bold)Importing $(IMAGE_REPO):$(IMAGE_TAG) and $(NGINX_REPO):$(NGINX_TAG) into k3s...$(reset)\n"
	@docker save $(IMAGE_REPO):$(IMAGE_TAG) $(NGINX_REPO):$(NGINX_TAG) | sudo k3s ctr images import -
	@printf "$(done)\n"

lint: ## Lint the backend Helm chart
	@helm lint $(CHART_DIR)

template: ## Render Helm templates locally
	@helm template $(RELEASE) $(CHART_DIR) \
		--namespace $(NAMESPACE) \
		--set lifemonitor.image=$(IMAGE_REPO):$(IMAGE_TAG) \
		--set lifemonitor.imagePullPolicy=$(PULL_POLICY) \
		--set nginx.image.repository=$(NGINX_REPO) \
		--set nginx.image.tag=$(NGINX_TAG) \
		--set externalServerName=$(API_HOST) \
		--set ingress.enabled=true \
		--set ingress.className=$(INGRESS_CLASS) \
		--set ingress.hosts[0].host=$(API_HOST) \
		--set ingress.hosts[0].paths[0]=/ \
		--set ingress.tls[0].hosts[0]=$(API_HOST) \
		--set global.storageClass=$(STORAGE_CLASS) \
		--set global.readWriteOnceStorageClass=$(STORAGE_CLASS) \
		--set global.readWriteManyStorageClass=$(STORAGE_CLASS)

deploy: ## Deploy or upgrade LifeMonitor backend on k8s (Ingress: api.lm.<node-ip>.nip.io)
	@printf "\n$(bold)Deploying $(RELEASE) to namespace $(NAMESPACE) (host: $(API_HOST))...$(reset)\n"
	@helm upgrade --install $(RELEASE) $(CHART_DIR) \
		--namespace $(NAMESPACE) --create-namespace \
		--set lifemonitor.image=$(IMAGE_REPO):$(IMAGE_TAG) \
		--set lifemonitor.imagePullPolicy=$(PULL_POLICY) \
		--set nginx.image.repository=$(NGINX_REPO) \
		--set nginx.image.tag=$(NGINX_TAG) \
		--set externalServerName=$(API_HOST) \
		--set ingress.enabled=true \
		--set ingress.className=$(INGRESS_CLASS) \
		--set ingress.hosts[0].host=$(API_HOST) \
		--set ingress.hosts[0].paths[0]=/ \
		--set ingress.tls[0].hosts[0]=$(API_HOST) \
		--set global.storageClass=$(STORAGE_CLASS) \
		--set global.readWriteOnceStorageClass=$(STORAGE_CLASS) \
		--set global.readWriteManyStorageClass=$(STORAGE_CLASS)
	@kubectl -n $(NAMESPACE) rollout status statefulset/$(RELEASE)-backend --timeout=$(TIMEOUT)
	@printf "$(done)\n"
	@echo "Backend Ingress URL: https://$(API_HOST)/ (or http://$(API_HOST)/)"

undeploy: ## Uninstall the backend Helm release
	@helm uninstall $(RELEASE) --namespace $(NAMESPACE) || true

status: ## Show pods, services, and ingresses in $(NAMESPACE)
	@kubectl -n $(NAMESPACE) get pods,svc,ingress

logs: ## Follow backend pod logs
	@kubectl -n $(NAMESPACE) logs -l app.kubernetes.io/instance=$(RELEASE),app.kubernetes.io/component=backend -f

clean: undeploy ## Uninstall release and delete namespace $(NAMESPACE)
	@kubectl delete namespace $(NAMESPACE) --ignore-not-found

help: ## Show help
	@awk 'BEGIN {FS = ":.*?## "} /^[a-zA-Z_-]+:.*?## / {printf "\033[36m%-18s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

.PHONY: deps import-images lint template deploy undeploy status logs clean help
