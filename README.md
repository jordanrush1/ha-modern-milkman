# ha-modern-milkman

Full-featured **Home Assistant** custom integration (HACS / Marketplace), interactive **Lovelace card** (`custom:modern-milkman-card`), and self-hosted **Streamable HTTP MCP server** for [The Modern Milkman](https://themodernmilkman.co.uk/).

## Highlights

- **Canonical API & Isolated Auth:** Talks directly to `https://themodernmilkman.co.uk/api` using a dedicated `aiohttp` session cookie jar with single-flight `auth/refresh` + automatic re-login, plus full Home Assistant **Re-authenticate**, **Reconfigure**, and **Options** flows.
- **Rich Sensor Coverage:**
  - Next Delivery (`DATE`), Days Until Delivery, Next Basket Cost (`GBP`), Next Delivery Items
  - Dynamic Product Sensors (`Product 1..N`, no item cap)
  - Bottles Saved (`TOTAL_INCREASING`), Account Balance (`GBP`), Active Subscriptions, Paused Items
  - Hub Cutoff Time, Last Delivery (`DATE`), Next Parcel Collection (`DATE`)
- **Binary Sensors:** Delivery Today, Delivery Tomorrow, Order Cutoff Passed, On Holiday, Moved Delivery Upcoming.
- **Live Multi-Week Calendar:** Projects recurring weekly/fortnightly milkrounds using the verified weekday bitmask & `cadenceAnchor` rules, overlays bank-holiday moved deliveries and pause/donate windows, includes past deliveries, and uses proper exclusive all-day `CalendarEvent` end dates. Always reads live from the coordinator (no stale `__init__` cache).
- **Safe Deduplicated External Calendar Sync:** Optional sync to any writable `local_calendar` entity with availability watching and lock-guarded deduplication.
- **Full Actions & Buttons:** `refresh_data`, `skip_delivery` (with `donate`), `pause_holiday` (with `donate`), `resume_day`, and `resume_items` — plus Refresh, Skip Next Delivery, Resume Next Delivery, and per-product Skip buttons.
- **Interactive Lovelace Card (`custom:modern-milkman-card`):** Zero-build ES module over Home Assistant's WebSocket API (works seamlessly via Nabu Casa) featuring:
  - Countdown hero, live hub cutoff pill, and bank-holiday moved-delivery banner
  - KPI strip (Bottles Saved, Next Basket £, Balance £, Active Subscriptions)
  - **Next Delivery** tab (itemized basket, Skip/Donate per item or entire round with inline confirmation)
  - **Schedule** tab (multi-week expandable rounds, Skip/Resume day, past deliveries)
  - **Holiday Pause** tab (date range picker, item checklist, Donate toggle, active pauses list)
- **Companion Streamable HTTP MCP Server (`mcp_server/`):** Matches self-hosted Docker/GHCR conventions with `/healthz`, optional `MODERN_MILKMAN_MCP_API_TOKEN` bearer auth, DNS-rebinding host allowlist, and dry-run (`confirm=False`) protection on every mutating tool.

## Home Assistant Installation (HACS / Marketplace)

1. Open **HACS / Marketplace → ⋮ → Custom repositories**.
2. Add `https://github.com/jordanrush1/ha-modern-milkman` as category **Integration**.
3. Install **Modern Milkman**.
4. Go to **Settings → Devices & Services → Add Integration → Modern Milkman** and sign in.

## Lovelace Card

The card script is automatically registered at `/modern_milkman/frontend/modern-milkman-card.js` with SHA-256 content-hash cache busting:

```yaml
type: custom:modern-milkman-card
title: Modern Milkman
theme: auto # auto | milkman-dark | milkman-light
show_kpis: true
default_tab: next # next | schedule | pause
```

## Companion MCP Server (Docker / GHCR)

GitHub Actions builds and publishes `ghcr.io/jordanrush1/ha-modern-milkman:latest` on every push to `main` (and semver tags `v*`).

Example `docker-compose.yml` snippet:

```yaml
services:
  mcp-modern-milkman:
    image: ghcr.io/jordanrush1/ha-modern-milkman:latest
    container_name: mcp-modern-milkman
    restart: unless-stopped
    environment:
      MODERN_MILKMAN_USERNAME: ${MODERN_MILKMAN_USERNAME}
      MODERN_MILKMAN_PASSWORD: ${MODERN_MILKMAN_PASSWORD}
      MODERN_MILKMAN_MCP_API_TOKEN: ${MODERN_MILKMAN_MCP_API_TOKEN}
      MODERN_MILKMAN_MCP_ALLOWED_HOSTS: "127.0.0.1:*,localhost:*,mcp-modern-milkman:*"
    volumes:
      - ./modern-milkman:/data
    ports:
      - "127.0.0.1:8104:8104"
```

### MCP Tools

| Tool | Type | Description |
| :--- | :--- | :--- |
| `mm_status` | Read | Auth status, account overview, cutoff, eco stats, next delivery summary |
| `mm_next_delivery` | Read | Next delivery date, itemized basket, estimated cost, moved deliveries |
| `mm_schedule` | Read | Projected multi-week schedule + past history |
| `mm_subscriptions` | Read | Active recurring subscriptions and paused/holiday windows |
| `mm_previous_deliveries` | Read | Historical deliveries and estimated spend |
| `mm_wastage` | Read | Bottles and wheelie bins saved |
| `mm_account_balance` | Read | Claims balance, recent invoice count, next parcel collection |
| `mm_skip_delivery` | Write (`confirm=True`) | Skip or donate items / whole round for a date |
| `mm_pause_holiday` | Write (`confirm=True`) | Pause or donate subscriptions over an inclusive date range |
| `mm_resume_day` | Write (`confirm=True`) | Resume all paused items on a delivery date |
| `mm_resume_items` | Write (`confirm=True`) | Resume specific paused items from a date |
| `mm_configure_credentials` | Write (`confirm=True`) | Save credentials to `/data/credentials.json` (`0600`) |

## Development & Tests

```bash
python3 -m unittest discover -s tests -v
python3 -m py_compile custom_components/modern_milkman/*.py mcp_server/src/modern_milkman_mcp/*.py scripts/*.py tests/*.py
node --check custom_components/modern_milkman/frontend/modern-milkman-card.js
```

## License

MIT — see [LICENSE](LICENSE).
