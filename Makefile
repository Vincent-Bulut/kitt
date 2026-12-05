.PHONY: deploy api docs docs-live

deploy:
	docker compose down
	docker compose build api webapp
	docker compose up -d

# Local API: dev Postgres (localhost:5433) + migrations + uvicorn with reload
api:
	docker compose -f docker-compose.dev.yml up -d
	uv run --project backend --env-file backend/.env python -m backend.migrate
	uv run --project backend --env-file backend/.env uvicorn backend.api.main:api --reload

# Backend documentation (Sphinx), warnings treated as errors as in CI
docs:
	uv run --project backend --group docs sphinx-build -W --keep-going backend/docs backend/docs/_build/html

# Build the documentation and serve it on http://localhost:8001
docs-live: docs
	python3 -m http.server 8001 --directory backend/docs/_build/html
