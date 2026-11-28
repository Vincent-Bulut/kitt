.PHONY: deploy api

deploy:
	docker compose down
	docker compose build api webapp
	docker compose up -d

# Local API: dev Postgres (localhost:5433) + migrations + uvicorn with reload
api:
	docker compose -f docker-compose.dev.yml up -d
	uv run --project backend --env-file backend/.env python -m backend.migrate
	uv run --project backend --env-file backend/.env uvicorn backend.api.main:api --reload
