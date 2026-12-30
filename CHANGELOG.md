# Changelog

All notable changes to `ha-modern-milkman` are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.1.1] - 2026-12-30

### Added
- Automatic Lovelace storage resource registration and SHA-256 cache-busting URL sync on Home Assistant startup (`_async_sync_lovelace_resource`), so future card updates automatically refresh browser and Companion App caches without manual resource edits.

## [1.1.0] - 2026-12-29

### Added
- **Product catalog & one-time add-ons:** `extract_catalog` normalizes `GET /api/category?hubId=...` (including HTTPS thumbnails), powering new `add_item` HA service, `modern_milkman/add_item` WS command, MCP `mm_search_products` / `mm_add_item`, and the card's **Shop** tab.
- **Edit repeat subscription quantities:** New `update_quantity` HA service, `modern_milkman/update_quantity` WS command, MCP `mm_update_quantity`, and `−`/`+` quantity steppers on the Next Delivery tab.
- **Invoices & spend breakdown:** Rolling 7-day, 30-day, and this-month spend calculation plus `last_invoice_amount`, `spend_last_30_days`, and `spend_this_month` HA sensors, card spend summary strip, and MCP `mm_invoices`.
- **Date-aware editability:** Added `binary_sensor.*_next_delivery_editable` so automations cleanly distinguish a future round from tomorrow's daily `20:00` cutoff.
- **Lovelace card visual editor & polish:** Added `modern-milkman-card-editor` (`getConfigElement`), product thumbnails, and per-item Skip/Donate/Resume actions directly inside expanded Schedule rounds.
- **Home Assistant automation blueprints:** Added `cutoff_reminder.yaml`, `bottles_out_reminder.yaml`, `moved_delivery_alert.yaml`, and `holiday_auto_pause.yaml` under `blueprints/automation/modern_milkman/`.

### Fixed
- Card cutoff pill is now date-aware instead of displaying daily cutoff status for deliveries more than 1 day away.
- Merge `GET /api/auth` (`auth.user`) with `user/state` so `customerId`, `hubId`, `areaId`, and `availableDays` always resolve.
- Enrich product titles and prices from `GET /api/category?hubId=...` when `products/titles` or `products/price` omit items.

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
