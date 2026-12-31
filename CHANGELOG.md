# Changelog

## 1.10.0 — work-in-progress checkpoint

Partial code published for continued development. Known issues: STATUS.md.

## 1.9.1 — incremental checkpoint

### Fixed
- **Custom provider headers now sent to provider API**: Modified `server/routes/chat.py` `chat_completions` function to decrypt API keys and construct request headers including `Authorization: Bearer` token and custom headers (e.g., `x-opencode-session` for OpenCode Go). Previously, custom headers from API keys were loaded but never sent to the provider, causing chat completions to fail for custom OpenAI-compatible providers. The fix makes actual httpx requests to the provider's `/v1/chat/completions` endpoint with proper headers, with fallback to mock response on provider errors.

## 1.9.0 — work-in-progress checkpoint

Partial code published for continued development. Known issues: STATUS.md.

### Added
- Provider and APIKey database models with SQLAlchemy + aiosqlite
- Health check service with concurrent /models endpoint validation
- Background health check scheduler (APScheduler)
- Provider management API (CRUD + health check triggers)
- Chat completions endpoint with provider routing
- Configuration management with Pydantic Settings

### Fixed
- Critical bug fix: API key health checks now work correctly. Changed API key storage from one-way SHA256 hashing to reversible Fernet encryption, allowing health checks to decrypt and authenticate with the actual API key.
- Added `server/services/encryption.py` with Fernet-based encryption/decryption service.
- Added `encryption_key` configuration setting (requires `ENCRYPTION_KEY` environment variable).
- Added `cryptography` dependency.

### Added
- Provider and APIKey database models with SQLAlchemy + aiosqlite
- Health check service with concurrent /models endpoint validation
- Background health check scheduler (APScheduler)
- Provider management API (CRUD + health check triggers)
- Chat completions endpoint with provider routing
- Configuration management with Pydantic Settings

### Changed
- Chat completions now routes to healthy providers when available
- Database auto-initialization on startup via FastAPI lifespan

### Infrastructure
- Added sqlalchemy, aiosqlite, apscheduler dependencies
- Test infrastructure with pytest-asyncio and httpx

---

Alan Vo · [alanvo.net](https://alanvo.net) · [X: @alanvoasi](https://x.com/alanvoasi)
