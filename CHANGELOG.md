# Changelog

All notable changes to `ha-modern-milkman` are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.0] - 2026-12-29

### Added
- Full-featured Home Assistant custom integration (`custom_components/modern_milkman`) using the canonical `https://themodernmilkman.co.uk/api` endpoint with a dedicated cookie-isolated `aiohttp` session, single-flight `auth/refresh` + auto-relogin recovery, full `reauth` / `reconfigure` / `options` flows.
- Core sensors (`next_delivery`, `days_until_delivery`, `next_basket_cost`, `next_delivery_items`, `bottles_saved`, `account_balance`, `active_subscriptions`, `paused_items`, `hub_cutoff_time`, `last_delivery`, `next_parcel_collection`) plus dynamic per-product sensors `1..N`.
- Binary sensors (`delivery_today`, `delivery_tomorrow`, `cutoff_passed`, `on_holiday`, `moved_delivery_upcoming`).
- Live multi-week `calendar` entity projecting recurring deliveries (exact weekday bitmask + `cadenceAnchor` + `frequencyWeeks`), bank-holiday moved deliveries, pause/donate windows, past deliveries, and proper exclusive all-day `end` dates — plus deduplicated optional external `local_calendar` sync.
- Buttons (`refresh`, `skip_next_delivery`, `resume_next_delivery`, dynamic `skip_product_1..N`) and domain services (`refresh_data`, `skip_delivery`, `pause_holiday`, `resume_day`, `resume_items`).
- Zero-build interactive Lovelace card (`custom:modern-milkman-card`) communicating strictly over Home Assistant WebSocket API (`modern_milkman/*`) with SHA-256 cache-busting, dark/light/auto themes, Next Delivery skip/donate actions, expandable Schedule view, and Holiday Pause manager.
- Self-hosted Streamable HTTP MCP server (`mcp_server/`) packaged with `Dockerfile` and GitHub Actions workflow publishing to `ghcr.io`, with optional bearer-token auth middleware and dry-run-by-default (`confirm=False`) mutating tools.
- Stdlib brand icon generator (`scripts/generate_brand_icons.py`) and full unit test suite (`tests/`).
