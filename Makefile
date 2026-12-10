# set the default interpreter
SHELL := /bin/bash

# set output colors (safe in non-TTY environments)
bold   := $(shell tput bold 2>/dev/null || true)
reset  := $(shell tput sgr0 2>/dev/null || true)
red    := $(shell tput setaf 1 2>/dev/null || true)
green  := $(shell tput setaf 2 2>/dev/null || true)
yellow := $(shell tput setaf 3 2>/dev/null || true)
done   := $(shell echo "$(green)DONE$(reset)")

USER_UID := $(shell id -u)
USER_GID := $(shell id -g)
LM_LOG_DIR ?= /tmp/lifemonitor-logs-$(USER_UID)
export USER_UID USER_GID LM_LOG_DIR

# utility function to prepare multi-valued CLI parameters
# Usage: get_opts <PARAM_NAME> <PARAM_VALUE>
#   - PARAM_NAME:  e.g., label, tag
#   - PARAM_VALUE: bash array of values, e.g., (v1 v2 v3)
define get_opts
	$(shell opts=""; values=($(2)); for (( i=0; i<$${#values[@]}; i++)); do opts="$$opts --$(1) '$${values[$$i]}'"; done; echo "$$opts")
endef

# render merged docker-compose.yml from base (if present) + given compose files
define render_compose
	@base=$$(if [[ -f "docker-compose.yml" ]]; then echo "-f docker-compose.yml"; fi); \
	$(docker_compose) $${base} $(1) config > docker-compose.yml.tmp && \
	mv docker-compose.yml.tmp docker-compose.yml
endef

# prefer Docker Compose v2 plugin, fall back to legacy docker-compose
log_level_opt :=
ifeq ($(shell docker compose version >/dev/null 2>&1 && echo ok),ok)
	docker_compose := docker compose
else
	docker_compose := docker-compose
	log_level_opt := --log-level ERROR
endif

# default Docker build options
build_kit :=
build_cmd := build
cache_from_opt :=
cache_to_opt :=
builder :=
ifeq ($(DOCKER_BUILDKIT),1)
	build_kit = DOCKER_BUILDKIT=1
	ifdef BUILDX_BUILDER
		builder_opt = --builder ${BUILDX_BUILDER}
	endif
	build_cmd = buildx build --output=type=docker ${builder_opt}
	ifdef CACHE_TO
		cache_to_opt = --cache-to=$(CACHE_TO)
	endif
endif

# set flag to skip build
skip_build_opt := 0
ifeq ($(SKIP_BUILD),1)
	skip_build_opt := 1
endif

# set the flag to skip reset compose
skip_reset_compose := 0
ifeq ($(SKIP_RESET_COMPOSE),1) 
	skip_reset_compose := 1
endif

# set the build number
sw_version_arg :=
ifdef SW_VERSION
	sw_version_arg := --build-arg SW_VERSION=$(SW_VERSION)
else
	sw_version_arg := --build-arg SW_VERSION=$$(python3 -c "import lifemonitor; print(lifemonitor.__version__)";)
endif

# set the build number
build_number_arg :=
ifdef BUILD_NUMBER
	build_number_arg := --build-arg BUILD_NUMBER=$(BUILD_NUMBER)
endif

# set cache param
ifdef CACHE_FROM
	cache_from_opt = --cache-from=$(CACHE_FROM)
endif

# handle extra labels
labels_opt :=
ifdef LABELS
	labels_opt := $(call get_opts,label,$(LABELS))
endif

# handle extra tags
tags_opt :=
ifdef TAGS
	tags_opt := $(call get_opts,tag,$(TAGS))
endif

# handle platform option
platforms_opt :=
ifdef PLATFORMS
	platforms_opt := $(call get_opts,platforms,$(PLATFORMS))
endif

# handle seek wait time
seek_final_wait_time := 0
ifdef SEEK_FINAL_WAIT_TIME
	seek_final_wait_time := $(SEEK_FINAL_WAIT_TIME)
endif

all: images

images: lifemonitor smeeio ## Build core Docker images (lifemonitor and smeeio)

compose-files: docker-compose.base.yml \
	docker-compose.dev.yml \
	docker-compose.extra.yml \
	docker-compose.test.yml \
	docker-compose.monitoring.yml \
	settings.conf

log_path:
	@printf "\n$(bold)Preparing log directory ($(LM_LOG_DIR))...$(reset)\n"
	@mkdir -p $(LM_LOG_DIR)
	@printf "$(done)\n"

prod:
	$(eval LM_MODE=prod)

dev:
	$(eval LM_MODE=dev)

certs: ## Generate TLS certificates and JWT keys and sync them to lifemonitor_certs volume
	@if ! [[ -f "certs/lm.key" && -f "certs/lifemonitor.ca.crt" ]]; then \
		printf "\n$(bold)Generating certificates...$(reset)\n" ; \
		mkdir -p certs && \
		./utils/certs/gencerts.sh && \
		cp utils/certs/data/ca.* certs/ && \
		cp utils/certs/data/lm/*.pem certs/ && \
		mv certs/ca.pem certs/lifemonitor.ca.crt && \
		mv certs/cert.pem certs/lm.crt && \
		mv certs/key.pem certs/lm.key && \
		chmod 644 certs/*.{key,crt} && \
		cp -a "$$(pwd)/certs/" "$$(pwd)/tests/config/registries/seek/certs" && \
		printf "$(done)\n" ; \
	else \
		printf "\n$(yellow)WARNING: Using existing certificates$(reset)\n" ; \
	fi
	@if ! [[ -f "certs/jwt-key" && -f "certs/jwt-key.pub" ]]; then \
		printf "\n$(bold)Generating JWT keys...$(reset)\n" ; \
		openssl genrsa -out certs/jwt-key 4096 && \
		openssl rsa -in certs/jwt-key -pubout > certs/jwt-key.pub && \
		printf "$(done)\n" ; \
	else \
		printf "\n$(yellow)WARNING: Using existing JWT keys$(reset)\n" ; \
	fi
	@printf "\n$(bold)Syncing certificates to lifemonitor_certs volume...$(reset)\n"
	@docker volume create lifemonitor_certs >/dev/null && \
	docker run --rm -v "$$(pwd)/certs:/src:ro" -v lifemonitor_certs:/dest alpine:3.20 sh -c "cp -a /src/. /dest/"
	@printf "$(done)\n"

lifemonitor: docker/lifemonitor.Dockerfile certs app.py gunicorn.conf.py ## Build LifeMonitor Docker image
	@if [[ $(skip_build_opt) == 1 ]]; then \
		printf "\n$(yellow)WARNING: $(bold)Skip build of LifeMonitor Docker image !!! $(reset)\n" ; \
	else \
		printf "\n$(bold)Building LifeMonitor Docker image...$(reset)\n" ; \
		$(build_kit) docker $(build_cmd) \
			--build-arg USER_ID=$$(id -u) --build-arg GROUP_ID=$$(id -g) \
			--build-arg PIP_CACHE_DIR=/tmp/.buildx-cache/pip --build-arg NPM_CONFIG_CACHE=/tmp/.buildx-cache/npm \
			$(cache_from_opt) $(cache_to_opt) \
			${sw_version_arg} ${build_number_arg} ${tags_opt} ${labels_opt} ${platforms_opt} \
			-f docker/lifemonitor.Dockerfile -t crs4/lifemonitor . && \
		printf "$(done)\n" ; \
	fi

smeeio:
	@printf "\n$(bold)Building smee.io Docker image...$(reset)\n" ; \
	$(build_kit) docker $(build_cmd) $(cache_from_opt) $(cache_to_opt) \
		  ${tags_opt} ${labels_opt} ${platforms_opt} \
		  -f docker/smee.io.Dockerfile -t crs4/smeeio . ;\
	printf "$(done)\n"

webserver:
	@printf "\n$(bold)Building LifeMonitor WebServer image...$(reset)\n" ; \
	$(build_kit) docker $(build_cmd) $(cache_from_opt) $(cache_to_opt) \
		  ${tags_opt} ${labels_opt} ${platforms_opt} \
		  -f ./tests/config/web/Dockerfile \
		  -t crs4/lifemonitor-tests:webserver \
		  ./tests/config/web ;\
	printf "$(done)\n"


ro_crates: interaction_experiments/data/crates
	@printf "\n$(bold)Preparing RO-Crate archives...$(reset)\n" ; \
	docker run --rm --user $$(id -u):$$(id -g) \
		       -v $$(pwd)/:/data \
			   --entrypoint /bin/bash crs4/lifemonitor -c \
			   "cd /data/tests/config/data && ls && python3 make-test-rocrates.py" ; \
	printf "$(done)\n"

permissions: certs
	@printf "\n$(bold)Configuring file and directory permissions...$(reset)\n"
	@chmod a+rx certs && \
	chmod a+r \
		certs/* \
		docker/nginx.dev.conf \
		docker/nginx.conf \
		prometheus.yml \
		prometheus.dev.yml \
		settings.conf \
		tests/config/registries/seek/nginx.conf \
		tests/config/registries/seek/doorkeeper.rb && \
	mkdir -p $(LM_LOG_DIR) && ([ ! -O $(LM_LOG_DIR) ] || chmod a+rwx $(LM_LOG_DIR))
	@printf "$(done)\n"

aux_images: tests/config/registries/seek/seek.Dockerfile certs
	@printf "\n$(bold)Building auxiliary Docker images...$(reset)\n" ; \
	# docker build -f tests/config/registries/seek/seek.Dockerfile \
	#        -t crs4/lifemonitor-tests:seek \
	#        tests/config/registries/seek/ ; \
	printf "$(done)\n"

start: images compose-files log_path prod reset_compose permissions ## Start LifeMonitor in Production mode
	@printf "\n$(bold)Starting production services...$(reset)\n"
	$(call render_compose,-f docker-compose.base.yml -f docker-compose.monitoring.yml)
	@cp {,.prod.}docker-compose.yml && \
	$(docker_compose) -f docker-compose.yml up -d redis db init lm worker ws_server nginx prometheus && \
	printf "$(done)\n"

start-dev: images compose-files dev log_path reset_compose permissions ## Start LifeMonitor in Development mode
	@printf "\n$(bold)Starting development services...$(reset)\n"
	$(call render_compose,-f docker-compose.base.yml -f docker-compose.monitoring.yml -f docker-compose.dev.yml)
	@cp {,.dev.}docker-compose.yml && \
	$(docker_compose) -f docker-compose.yml up -d redis db dev_proxy github_event_proxy init lm worker ws_server prometheus nginx && \
	printf "$(done)\n"

.start-testing: compose-files aux_images ro_crates log_path images reset_compose permissions
	$(call render_compose,-f docker-compose.extra.yml -f docker-compose.base.yml -f docker-compose.monitoring.yml -f docker-compose.dev.yml -f docker-compose.test.yml)
	@cp {,.test.}docker-compose.yml && \
	$(docker_compose) -f docker-compose.yml up -d db lmtests seek jenkins webserver worker ws_server && \
	$(docker_compose) -f ./docker-compose.yml \
		exec -T lmtests /bin/bash -c "SEEK_FINAL_WAIT_TIME=$(seek_final_wait_time) tests/wait-for-seek.sh 600" && \
	($(docker_compose) exec lmtests pytest tests/test_users.py::test_user1[RegistryType.SEEK] > /dev/null 2>&1 || echo "Testing environment initialized!") && \
	$(docker_compose) restart db lmtests && \
	printf "$(done)\n"

start-testing: ## Start LifeMonitor in Testing mode
	@printf "\n$(bold)Starting testing services...$(reset)\n"
	@if [ -f /tmp/.lifemonitor-testing-started ]; then \
		printf "$(yellow)WARNING: Testing environment already started, skipping...$(reset)\n" ; \
	else \
		$(MAKE) .start-testing && touch /tmp/.lifemonitor-testing-started ; \
	fi

start-maintenance: compose-files aux_images ro_crates log_path images reset_compose permissions ## Start LifeMonitor in Maintenance mode
	@printf "\n$(bold)Starting maintenance services...$(reset)\n"
	$(call render_compose,-f docker-compose.extra.yml -f docker-compose.base.yml -f docker-compose.monitoring.yml -f docker-compose.dev.yml -f docker-compose.maintenance.yml)
	@cp {,.maintenance.}docker-compose.yml && \
	$(docker_compose) -f docker-compose.yml up -d db redis lm ws_server nginx console && \
	printf "$(done)\n"

start-nginx: certs docker-compose.base.yml permissions ## Start nginx front-end proxy for LifeMonitor back-end
	@printf "\n$(bold)Starting nginx proxy...$(reset)\n"
	$(call render_compose,-f docker-compose.base.yml)
	@$(docker_compose) -f docker-compose.yml up -d nginx && \
	printf "$(done)\n"

start-aux-services: aux_images ro_crates docker-compose.extra.yml permissions ## Start auxiliary services (Jenkins, Seek)
	@printf "\n$(bold)Starting auxiliary services...$(reset)\n"
	$(call render_compose,-f docker-compose.extra.yml)
	@$(docker_compose) -f docker-compose.yml up -d seek jenkins && \
	printf "$(done)\n"

# start-jupyter: aux_images docker-compose.extra.yml ## Start jupyter service
# 	@printf "\n$(bold)Starting jupyter service...$(reset)\n" ; \
# 	base=$$(if [[ -f "docker-compose.yml" ]]; then echo "-f docker-compose.yml"; fi) ; \
# 	echo "$$(USER_UID=$$(id -u) USER_GID=$$(id -g) \
# 	      $(docker_compose) $${base} -f docker-compose.jupyter.yml config)" > docker-compose.yml \
# 	      && $(docker_compose) up -d jupyter ; \
# 	printf "$(done)\n"

run-tests: ## Run all tests in the Testing Environment
	@export SKIP_RESET_COMPOSE=1 ; \
	$(MAKE) start-testing ; \
	printf "\n$(bold)Running tests...$(reset)\n" ; \
	$(docker_compose) exec -T lmtests /bin/bash -c "pytest --durations=10 --color=yes tests"


tests: start-testing ## CI utility to setup, run tests and teardown a testing environment
	@printf "\n$(bold)Running tests...$(reset)\n" ; \
	$(docker_compose) -f ./docker-compose.yml \
		exec -T lmtests /bin/bash -c "pytest --reruns 2 --reruns-delay 5 --durations=10 --color=yes tests --order-dependencies"; \
	result=$$?; \
	printf "\n$(bold)Teardown services...$(reset)\n" ; \
	$(docker_compose) -f docker-compose.extra.yml \
			   -f docker-compose.base.yml \
			   -f docker-compose.monitoring.yml \
			   -f docker-compose.dev.yml \
			   -f docker-compose.test.yml \
			   down ; \
	printf "$(done)\n" ; \
	exit $$result

stop-aux-services: docker-compose.extra.yml ## Stop all auxiliary services (Jenkins, Seek)
	@printf "\n$(bold)Stopping auxiliary services...$(reset)\n"
	@$(docker_compose) -f docker-compose.extra.yml $(log_level_opt) stop && \
	printf "$(done)\n"

# stop-jupyter: docker-compose.jupyter.yml ## Stop jupyter service
# 	@printf "\n$(bold)Stopping auxiliary services...$(reset)\n"
# 	@$(docker_compose) -f docker-compose.jupyter.yml --log-level ERROR stop
# 	@printf "$(done)\n"

stop-nginx: docker-compose.yml ## Stop the nginx front-end proxy
	@printf "\n$(bold)Stopping nginx service...$(reset)\n"
	@$(docker_compose) -f docker-compose.yml stop nginx && \
	printf "$(done)\n"

stop-testing: compose-files ## Stop all services in Testing mode
	@printf "\n$(bold)Stopping testing services...$(reset)\n"
	@$(docker_compose) -f docker-compose.extra.yml \
				   -f docker-compose.base.yml \
				   -f docker-compose.monitoring.yml \
				   -f docker-compose.dev.yml \
				   -f docker-compose.test.yml \
				   $(log_level_opt) stop db lmtests seek jenkins webserver worker ws_server && \
	rm -f /tmp/.lifemonitor-testing-started && \
	printf "$(done)\n"

stop-dev: compose-files ## Stop all services in Development mode
	@printf "\n$(bold)Stopping development services...$(reset)\n"
	@$(docker_compose) -f docker-compose.base.yml \
				   -f docker-compose.dev.yml \
				   -f docker-compose.monitoring.yml \
				   stop init lm db github_event_proxy dev_proxy nginx redis worker ws_server prometheus && \
	printf "$(done)\n"

stop: compose-files ## Stop all services in Production mode
	@printf "\n$(bold)Stopping production services...$(reset)\n"
	@$(docker_compose) -f docker-compose.base.yml \
				   -f docker-compose.monitoring.yml \
				   $(log_level_opt) stop init nginx lm db prometheus redis worker ws_server && \
	printf "$(done)\n"

stop-all: ## Stop all running services
	@if [[ -f "docker-compose.yml" ]]; then \
		printf "\n$(bold)Stopping all services...$(reset)\n" ; \
		$(docker_compose) -f docker-compose.yml stop && \
		printf "$(done)\n" ; \
	else \
		printf "\n$(yellow)WARNING: nothing to stop. 'docker-compose.yml' file not found!$(reset)\n\n" ; \
	fi

logs: ## Follow Compose service logs
	@$(docker_compose) -f docker-compose.yml logs -f

ps: ## Show status of Compose containers
	@$(docker_compose) -f docker-compose.yml ps -a

reset_compose:
	@if [[ $${SKIP_RESET_COMPOSE} -eq 1 ]]; then \
		printf "\n$(bold)Skip reset of docker-compose services$(reset)\n" ; \
	elif [[ -f "docker-compose.yml" ]]; then \
		cmp -s docker-compose.yml .$(LM_MODE).docker-compose.yml ; \
		RETVAL=$$? ; \
		if [ $${RETVAL} -ne 0 ]; then \
			current_mode=$$(if [[ "${LM_MODE}" == "dev" ]]; then echo "production" ; else echo "development" ; fi) ; \
			printf "\n$(bold)Teardown $${current_mode} services...$(reset)\n" ; \
			$(docker_compose) down && \
			rm -f docker-compose.yml && \
			rm -rf /tmp/.lifemonitor-testing-started && \
			printf "$(done)\n" ; \
		fi \
	fi

down: ## Teardown all services
	@if [[ -f "docker-compose.yml" ]]; then \
		printf "\n$(bold)Teardown all services...$(reset)\n" ; \
		$(docker_compose) -f docker-compose.yml down && \
		rm -rf /tmp/.lifemonitor-testing-started && \
		printf "$(done)\n" ; \
	else \
		printf "\n$(yellow)WARNING: nothing to remove. 'docker-compose.yml' file not found!$(reset)\n\n" ; \
	fi

clean: ## Clean up environment (services, volumes, certs, and temp files)
	@if [[ -f "docker-compose.yml" ]]; then \
		printf "\n$(bold)Teardown all services...$(reset)\n" ; \
		$(docker_compose) -f docker-compose.yml down -v --remove-orphans && \
		printf "$(done)\n" ; \
	else \
		printf "\n$(yellow)WARNING: nothing to remove. 'docker-compose.yml' file not found!$(reset)\n" ; \
	fi
	@printf "\n$(bold)Removing certs and temp files...$(reset)\n"
	@rm -rf certs utils/certs/data tests/config/registries/seek/certs $(LM_LOG_DIR) /tmp/.lifemonitor-testing-started
	@rm -rf {,.prod.,.dev.,.test.,.maintenance.}docker-compose.yml
	@printf "$(done)\n"

.DEFAULT_GOAL := help

help: ## Show help
	@awk 'BEGIN {FS = ":.*?## "} /^[a-zA-Z_-]+:.*?## / {printf "\033[36m%-24s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

.PHONY: all images aux_images prod dev certs \
		lifemonitor smeeio ro_crates webserver \
		start start-dev start-testing .start-testing start-maintenance start-nginx start-aux-services \
		run-tests tests logs ps \
		stop-aux-services stop-nginx stop-testing \
		stop-dev stop stop-all down reset_compose clean help
