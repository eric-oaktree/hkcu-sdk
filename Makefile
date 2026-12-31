DEV_DB_URL := postgresql://postgres:hegemon@localhost:5433/hegemon

.PHONY: dev-up dev-down dev-reset dev-migrate dev-seed dev-shell integration

dev-up:
	docker compose -f docker-compose.dev.yml up -d

dev-down:
	docker compose -f docker-compose.dev.yml down

dev-reset:
	docker compose -f docker-compose.dev.yml down -v
	docker compose -f docker-compose.dev.yml up -d

dev-migrate:
	DATABASE_URL=$(DEV_DB_URL) uv run python migrations/runner.py

dev-seed:
	DATABASE_URL=$(DEV_DB_URL) uv run python -m bot.game seed

dev-shell:
	docker compose -f docker-compose.dev.yml exec postgres-dev psql -U postgres hegemon

integration:
	DATABASE_URL=$(DEV_DB_URL) uv run pytest tests/integration/ -v
