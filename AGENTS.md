# AGENTS.md

This file provides guidance to coding agents working in this repository.

## Project Overview

A web application for controlling an automated cat feeder. FastAPI backend communicates with hardware at a configured IP address and logs feeding times to SQLite.

## Commands

```bash
# Install dependencies
uv sync

# Run development server
uv run uvicorn catfeeder.app:app --reload

# Lint
uv run ruff check catfeeder/

# Format
uv run ruff format catfeeder/

# Type check
uv run ty check catfeeder/
```

## Architecture

```
catfeeder/app.py     FastAPI application with endpoints
catfeeder/secret.py  Configuration (ENDPOINT url, DB_FILE path)
static/              Frontend assets (HTML, CSS, JS)
```

**Endpoints:**
- `GET /` - Serves index.html
- `POST /feed` - Requires a UUID v4 Idempotency-Key, triggers hardware and logs completion
- `POST /log` - Logs a direct report from the configured device IP only
- `GET /times` - Returns all logged feed times (newest first)

**Data flow:** Frontend button → `/feed` endpoint → HTTP POST with the same key to hardware → write to SQLite → return success

**Database:** Single table `feeds` with `time` column storing ISO 8601 UTC timestamps. Created on app startup via lifespan context manager.
