/**
 * Modern Milkman Lovelace Card & Visual Editor
 * Zero-build ES module talking solely over Home Assistant WebSocket API.
 */
const CARD_TAG = "modern-milkman-card";
const EDITOR_TAG = "modern-milkman-card-editor";

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function fmtMoney(val) {
  if (typeof val !== "number" || Number.isNaN(val)) return "—";
  return `£${val.toFixed(2)}`;
}

function fmtDate(iso) {
  if (!iso) return "—";
  try {
    const dt = new Date(`${iso}T12:00:00`);
    return dt.toLocaleDateString("en-GB", {
      weekday: "short",
      day: "numeric",
      month: "short",
    });
  } catch {
    return String(iso);
  }
}

function todayIso() {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function addDaysIso(days) {
  const dt = new Date();
  dt.setDate(dt.getDate() + days);
  const y = dt.getFullYear();
  const m = String(dt.getMonth() + 1).padStart(2, "0");
  const d = String(dt.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function renderThumb(url, name) {
  if (!url || !String(url).startsWith("https://")) return "";
  return `<img class="thumb" src="${escapeHtml(url)}" alt="${escapeHtml(name || "")}" loading="lazy" onerror="this.style.display='none'" />`;
}

class ModernMilkmanCardEditor extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {
      title: "Modern Milkman",
      theme: "auto",
      show_kpis: true,
      show_spend: true,
      default_tab: "next",
    };
  }

  setConfig(config) {
    this._config = {
      title: "Modern Milkman",
      theme: "auto",
      show_kpis: true,
      show_spend: true,
      default_tab: "next",
      ...(config || {}),
    };
    this._render();
  }

  _emitChange() {
    this.dispatchEvent(
      new CustomEvent("config-changed", {
        detail: { config: { ...this._config } },
        bubbles: true,
        composed: true,
      })
    );
  }

  _render() {
    if (!this.shadowRoot) return;
    const c = this._config;
    this.shadowRoot.innerHTML = `
      <style>
        .editor {
          display: flex;
          flex-direction: column;
          gap: 12px;
          padding: 4px 0;
          font-family: var(--paper-font-body1_-_font-family, system-ui, sans-serif);
        }
        label {
          display: flex;
          flex-direction: column;
          gap: 4px;
          font-size: 0.85rem;
          color: var(--primary-text-color);
        }
        input[type="text"], select {
          padding: 8px 10px;
          border-radius: 8px;
          border: 1px solid var(--divider-color, rgba(127,134,150,0.35));
          background: var(--card-background-color, #fff);
          color: var(--primary-text-color);
          font-size: 0.9rem;
        }
        .toggle {
          display: flex;
          flex-direction: row;
          align-items: center;
          gap: 8px;
          cursor: pointer;
        }
      </style>
      <div class="editor">
        <label>
          Card Title
          <input type="text" id="mm-title" value="${escapeHtml(c.title || "Modern Milkman")}" />
        </label>
        <label>
          Theme
          <select id="mm-theme">
            <option value="auto" ${c.theme === "auto" ? "selected" : ""}>Auto (Home Assistant)</option>
            <option value="milkman-dark" ${c.theme === "milkman-dark" ? "selected" : ""}>Milkman Dark</option>
            <option value="milkman-light" ${c.theme === "milkman-light" ? "selected" : ""}>Milkman Light</option>
          </select>
        </label>
        <label>
          Default Tab
          <select id="mm-tab">
            <option value="next" ${c.default_tab === "next" ? "selected" : ""}>Next Delivery</option>
            <option value="schedule" ${c.default_tab === "schedule" ? "selected" : ""}>Schedule</option>
            <option value="shop" ${c.default_tab === "shop" ? "selected" : ""}>Shop</option>
            <option value="pause" ${c.default_tab === "pause" ? "selected" : ""}>Holiday Pause</option>
          </select>
        </label>
        <label class="toggle">
          <input type="checkbox" id="mm-kpis" ${c.show_kpis !== false ? "checked" : ""} />
          <span>Show KPI tiles</span>
        </label>
        <label class="toggle">
          <input type="checkbox" id="mm-spend" ${c.show_spend !== false ? "checked" : ""} />
          <span>Show spend & invoice summary</span>
        </label>
      </div>
    `;
    const root = this.shadowRoot;
    root.getElementById("mm-title").addEventListener("change", (e) => {
      this._config = { ...this._config, title: e.target.value };
      this._emitChange();
    });
    root.getElementById("mm-theme").addEventListener("change", (e) => {
      this._config = { ...this._config, theme: e.target.value };
      this._emitChange();
    });
    root.getElementById("mm-tab").addEventListener("change", (e) => {
      this._config = { ...this._config, default_tab: e.target.value };
      this._emitChange();
    });
    root.getElementById("mm-kpis").addEventListener("change", (e) => {
      this._config = { ...this._config, show_kpis: Boolean(e.target.checked) };
      this._emitChange();
    });
    root.getElementById("mm-spend").addEventListener("change", (e) => {
      this._config = { ...this._config, show_spend: Boolean(e.target.checked) };
      this._emitChange();
    });
  }
}

class ModernMilkmanCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {
      title: "Modern Milkman",
      theme: "auto",
      show_kpis: true,
      show_spend: true,
      default_tab: "next",
    };
    this._hass = null;
    this._snapshot = null;
    this._entryId = null;
    this._loading = false;
    this._error = null;
    this._tab = "next";
    this._pendingAction = null;
    this._toast = null;
    this._lastFetchTs = 0;
    this._expandedDates = new Set();
    this._pauseFrom = addDaysIso(1);
    this._pauseTo = addDaysIso(7);
    this._pauseDonate = false;
    this._pauseSelected = new Set();
    this._initializedPauseSelection = false;
    this._shopQuery = "";
    this._shopCategory = "";
    this._shopDate = "";
  }

  static getConfigElement() {
    return document.createElement(EDITOR_TAG);
  }

  static getStubConfig() {
    return {
      title: "Modern Milkman",
      theme: "auto",
      show_kpis: true,
      show_spend: true,
      default_tab: "next",
    };
  }

  setConfig(config) {
    this._config = {
      title: "Modern Milkman",
      theme: "auto",
      show_kpis: true,
      show_spend: true,
      default_tab: "next",
      ...(config || {}),
    };
    this._tab = this._config.default_tab || "next";
    this._render();
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) {
      this._fetchSnapshot();
    } else if (Date.now() - this._lastFetchTs > 120000 && !this._loading) {
      this._fetchSnapshot();
    }
  }

  getCardSize() {
    return 6;
  }

  _showToast(message, isError = false) {
    this._toast = { message, isError };
    this._render();
    window.clearTimeout(this._toastTimer);
    this._toastTimer = window.setTimeout(() => {
      this._toast = null;
      this._render();
    }, 3500);
  }

  async _callWs(type, extra = {}) {
    if (!this._hass) throw new Error("Home Assistant connection unavailable");
    const payload = { type, ...extra };
    if (this._config.entry_id) payload.entry_id = this._config.entry_id;
    return this._hass.callWS(payload);
  }

  async _fetchSnapshot(refresh = false) {
    if (!this._hass) return;
    this._loading = true;
    this._error = null;
    this._render();
    try {
      const res = await this._callWs(
        refresh ? "modern_milkman/refresh" : "modern_milkman/snapshot"
      );
      this._entryId = res.entry_id || null;
      this._snapshot = res.snapshot || {};
      this._lastFetchTs = Date.now();
      if (!this._shopDate && this._snapshot.next_delivery_date) {
        this._shopDate = this._snapshot.next_delivery_date;
      }
      if (!this._initializedPauseSelection && Array.isArray(this._snapshot.active_subscriptions)) {
        for (const sub of this._snapshot.active_subscriptions) {
          if (sub && sub.subscriptionItemId != null) {
            this._pauseSelected.add(Number(sub.subscriptionItemId));
          }
        }
        this._initializedPauseSelection = true;
      }
      if (refresh) this._showToast("Milkround refreshed");
    } catch (err) {
      this._error = err?.message || "Failed to load Modern Milkman data";
    } finally {
      this._loading = false;
      this._render();
    }
  }

  async _executeConfirmedAction() {
    const act = this._pendingAction;
    if (!act) return;
    this._pendingAction = null;
    this._loading = true;
    this._render();
    try {
      const res = await this._callWs(act.wsType, act.payload);
      if (res && res.snapshot) this._snapshot = res.snapshot;
      this._lastFetchTs = Date.now();
      this._showToast(act.successMsg);
    } catch (err) {
      this._showToast(err?.message || "Action failed", true);
    } finally {
      this._loading = false;
      this._render();
    }
  }

  _styles() {
    const theme = this._config.theme || "auto";
    let tokens = `
      --mm-bg: var(--ha-card-background, var(--card-background-color, #ffffff));
      --mm-surface: var(--secondary-background-color, #f4f5f7);
      --mm-text: var(--primary-text-color, #1e2230);
      --mm-muted: var(--secondary-text-color, #5c6578);
      --mm-border: var(--divider-color, rgba(127, 134, 150, 0.22));
      --mm-accent: #5b4b8a;
      --mm-accent-soft: rgba(91, 75, 138, 0.14);
      --mm-green: #2e8b57;
      --mm-green-soft: rgba(46, 139, 87, 0.14);
      --mm-amber: #c97a10;
      --mm-amber-soft: rgba(201, 122, 16, 0.14);
      --mm-red: #c63636;
      --mm-red-soft: rgba(198, 54, 54, 0.14);
    `;
    if (theme === "milkman-dark") {
      tokens = `
        --mm-bg: #161822;
        --mm-surface: #1f2332;
        --mm-text: #eef0f7;
        --mm-muted: #9aa3ba;
        --mm-border: rgba(255, 255, 255, 0.09);
        --mm-accent: #9b87f5;
        --mm-accent-soft: rgba(155, 135, 245, 0.16);
        --mm-green: #4cc38a;
        --mm-green-soft: rgba(76, 195, 138, 0.16);
        --mm-amber: #f5b041;
        --mm-amber-soft: rgba(245, 176, 65, 0.16);
        --mm-red: #f1707a;
        --mm-red-soft: rgba(241, 112, 122, 0.16);
      `;
    } else if (theme === "milkman-light") {
      tokens = `
        --mm-bg: #ffffff;
        --mm-surface: #f5f3fa;
        --mm-text: #221d33;
        --mm-muted: #675f7e;
        --mm-border: rgba(34, 29, 51, 0.1);
        --mm-accent: #5e43a3;
        --mm-accent-soft: rgba(94, 67, 163, 0.11);
        --mm-green: #227a4d;
        --mm-green-soft: rgba(34, 122, 77, 0.12);
        --mm-amber: #b36b00;
        --mm-amber-soft: rgba(179, 107, 0, 0.12);
        --mm-red: #b42318;
        --mm-red-soft: rgba(180, 35, 24, 0.12);
      `;
    }
    return `
      :host {
        display: block;
        container-type: inline-size;
        ${tokens}
      }
      * { box-sizing: border-box; }
      ha-card, .card {
        background: var(--mm-bg);
        color: var(--mm-text);
        border: 1px solid var(--mm-border);
        border-radius: 16px;
        overflow: hidden;
        font-family: var(--paper-font-body1_-_font-family, system-ui, -apple-system, sans-serif);
        padding: 16px;
      }
      .header {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 12px;
        margin-bottom: 12px;
      }
      .title-wrap { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
      .title { font-size: 1.08rem; font-weight: 700; letter-spacing: -0.01em; }
      .subtitle { font-size: 0.8rem; color: var(--mm-muted); }
      .btn {
        border: 1px solid var(--mm-border);
        background: var(--mm-surface);
        color: var(--mm-text);
        border-radius: 10px;
        padding: 6px 10px;
        font-size: 0.78rem;
        font-weight: 600;
        cursor: pointer;
        transition: opacity 0.15s ease, transform 0.1s ease;
      }
      .btn-sm { padding: 4px 8px; font-size: 0.72rem; border-radius: 8px; }
      .btn:hover:not(:disabled) { opacity: 0.88; }
      .btn:disabled { opacity: 0.45; cursor: not-allowed; }
      .btn-accent { background: var(--mm-accent); color: #ffffff; border-color: transparent; }
      .btn-warn { background: var(--mm-amber-soft); color: var(--mm-amber); border-color: transparent; }
      .btn-green { background: var(--mm-green-soft); color: var(--mm-green); border-color: transparent; }
      .btn-danger { background: var(--mm-red-soft); color: var(--mm-red); border-color: transparent; }
      .hero {
        background: linear-gradient(135deg, var(--mm-accent-soft), var(--mm-surface));
        border: 1px solid var(--mm-border);
        border-radius: 14px;
        padding: 14px;
        display: flex;
        flex-wrap: wrap;
        justify-content: space-between;
        align-items: center;
        gap: 10px;
        margin-bottom: 12px;
      }
      .hero-date { font-size: 1.15rem; font-weight: 700; }
      .hero-meta { font-size: 0.82rem; color: var(--mm-muted); margin-top: 2px; }
      .pill {
        display: inline-flex;
        align-items: center;
        gap: 5px;
        padding: 4px 9px;
        border-radius: 999px;
        font-size: 0.74rem;
        font-weight: 700;
      }
      .pill-ok { background: var(--mm-green-soft); color: var(--mm-green); }
      .pill-warn { background: var(--mm-amber-soft); color: var(--mm-amber); }
      .pill-accent { background: var(--mm-accent-soft); color: var(--mm-accent); }
      .pill-red { background: var(--mm-red-soft); color: var(--mm-red); }
      .banner {
        border-radius: 10px;
        padding: 8px 11px;
        font-size: 0.8rem;
        margin-bottom: 12px;
        background: var(--mm-amber-soft);
        color: var(--mm-amber);
        border: 1px solid rgba(245, 176, 65, 0.28);
      }
      .banner-error {
        background: var(--mm-red-soft);
        color: var(--mm-red);
        border-color: rgba(241, 112, 122, 0.28);
      }
      .kpis {
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 8px;
        margin-bottom: 12px;
      }
      .kpis-3 {
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 8px;
        margin-bottom: 10px;
      }
      @container (max-width: 480px) {
        .kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); }
        .kpis-3 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      }
      .kpi {
        background: var(--mm-surface);
        border: 1px solid var(--mm-border);
        border-radius: 12px;
        padding: 9px 10px;
      }
      .kpi-label { font-size: 0.7rem; color: var(--mm-muted); text-transform: uppercase; letter-spacing: 0.04em; }
      .kpi-val { font-size: 1rem; font-weight: 700; margin-top: 2px; }
      .tabs {
        display: flex;
        gap: 4px;
        background: var(--mm-surface);
        border-radius: 12px;
        padding: 4px;
        margin-bottom: 12px;
        overflow-x: auto;
      }
      .tab {
        flex: 1;
        border: none;
        background: transparent;
        color: var(--mm-muted);
        border-radius: 9px;
        padding: 7px 6px;
        font-size: 0.77rem;
        font-weight: 600;
        cursor: pointer;
        white-space: nowrap;
      }
      .tab.active {
        background: var(--mm-bg);
        color: var(--mm-text);
        box-shadow: 0 1px 2px rgba(0,0,0,0.12);
      }
      .list { display: flex; flex-direction: column; gap: 8px; }
      .row {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 10px;
        padding: 10px 12px;
        border: 1px solid var(--mm-border);
        background: var(--mm-surface);
        border-radius: 12px;
      }
      .row-main {
        display: flex;
        align-items: center;
        gap: 10px;
        min-width: 0;
        flex: 1;
      }
      .thumb {
        width: 38px;
        height: 38px;
        border-radius: 9px;
        object-fit: cover;
        background: var(--mm-bg);
        border: 1px solid var(--mm-border);
        flex-shrink: 0;
      }
      .row-col { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
      .row-title { font-size: 0.87rem; font-weight: 600; word-break: break-word; }
      .row-sub { font-size: 0.74rem; color: var(--mm-muted); }
      .actions { display: flex; gap: 5px; flex-wrap: wrap; flex-shrink: 0; align-items: center; }
      .stepper {
        display: inline-flex;
        align-items: center;
        border: 1px solid var(--mm-border);
        border-radius: 8px;
        overflow: hidden;
        background: var(--mm-bg);
      }
      .stepper button {
        border: none;
        background: transparent;
        color: var(--mm-text);
        padding: 3px 7px;
        font-size: 0.82rem;
        font-weight: 700;
        cursor: pointer;
      }
      .stepper span {
        font-size: 0.76rem;
        font-weight: 600;
        padding: 0 5px;
      }
      .round-card {
        border: 1px solid var(--mm-border);
        background: var(--mm-surface);
        border-radius: 12px;
        overflow: hidden;
      }
      .round-head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        padding: 10px 12px;
        cursor: pointer;
      }
      .round-body {
        border-top: 1px solid var(--mm-border);
        padding: 8px 12px 10px;
        display: flex;
        flex-direction: column;
        gap: 7px;
        font-size: 0.8rem;
      }
      .sub-item {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        padding: 6px 8px;
        border-radius: 9px;
        background: var(--mm-bg);
        border: 1px solid var(--mm-border);
      }
      .form-grid {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 10px;
        margin-bottom: 10px;
      }
      label { display: flex; flex-direction: column; gap: 4px; font-size: 0.76rem; color: var(--mm-muted); }
      input[type="date"], input[type="search"], select {
        background: var(--mm-bg);
        color: var(--mm-text);
        border: 1px solid var(--mm-border);
        border-radius: 9px;
        padding: 7px 9px;
        font-size: 0.82rem;
      }
      .check-row {
        display: flex;
        align-items: center;
        gap: 8px;
        font-size: 0.82rem;
        padding: 6px 8px;
        background: var(--mm-surface);
        border: 1px solid var(--mm-border);
        border-radius: 9px;
      }
      .confirm-box {
        margin-top: 12px;
        border: 1px solid var(--mm-amber);
        background: var(--mm-amber-soft);
        border-radius: 12px;
        padding: 12px;
        display: flex;
        flex-direction: column;
        gap: 8px;
      }
      .section-label {
        font-size: 0.73rem;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        color: var(--mm-muted);
        margin: 12px 0 6px;
        font-weight: 700;
      }
      .toast {
        margin-top: 10px;
        padding: 8px 11px;
        border-radius: 9px;
        font-size: 0.8rem;
        font-weight: 600;
      }
      .empty { font-size: 0.84rem; color: var(--mm-muted); padding: 12px 0; text-align: center; }
    `;
  }

  _renderNextTab(snap) {
    const items = snap.next_items || [];
    const nextDate = snap.next_delivery_date;
    if (!nextDate || !items.length) {
      return `<div class="empty">No upcoming delivery items scheduled.</div>`;
    }
    const rows = items
      .map((item) => {
        const subId = item.subscriptionItemId;
        const qty = Number(item.quantity ?? 1);
        const price =
          typeof item.lineTotal === "number" ? ` · ${fmtMoney(item.lineTotal)}` : "";
        const typeTag = escapeHtml(item.orderType || "Repeat");
        const qtyStepper =
          subId != null
            ? `
              <div class="stepper">
                <button data-action="qty-change" data-id="${escapeHtml(subId)}" data-name="${escapeHtml(item.productName)}" data-qty="${Math.max(0, qty - 1)}">−</button>
                <span>${escapeHtml(qty)}</span>
                <button data-action="qty-change" data-id="${escapeHtml(subId)}" data-name="${escapeHtml(item.productName)}" data-qty="${qty + 1}">+</button>
              </div>
            `
            : "";
        const skipBtns =
          subId != null
            ? `
              <button class="btn btn-sm btn-warn" data-action="skip-item" data-id="${escapeHtml(subId)}" data-name="${escapeHtml(item.productName)}" data-donate="0">Skip</button>
              <button class="btn btn-sm btn-green" data-action="skip-item" data-id="${escapeHtml(subId)}" data-name="${escapeHtml(item.productName)}" data-donate="1">Donate</button>
            `
            : "";
        return `
          <div class="row">
            <div class="row-main">
              ${renderThumb(item.imageUrl, item.productName)}
              <div class="row-col">
                <div class="row-title">${escapeHtml(qty)}× ${escapeHtml(item.productName)}</div>
                <div class="row-sub">${typeTag}${price}</div>
              </div>
            </div>
            <div class="actions">${qtyStepper}${skipBtns}</div>
          </div>
        `;
      })
      .join("");

    return `
      <div class="list">${rows}</div>
      <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:10px;flex-wrap:wrap;">
        <button class="btn btn-danger" data-action="skip-all" data-donate="0">Skip Entire Round</button>
        <button class="btn btn-green" data-action="skip-all" data-donate="1">Donate Entire Round</button>
      </div>
    `;
  }

  _renderScheduleTab(snap) {
    const events = snap.calendar_events || [];
    const today = todayIso();
    const upcoming = events.filter((e) => e.start_date >= today);
    const past = (snap.previous_deliveries || []).slice(0, 6);

    const spendHtml =
      this._config.show_spend !== false &&
      (snap.last_invoice_amount != null ||
        snap.spend_last_30_days != null ||
        snap.spend_this_month != null)
        ? `
          <div class="section-label" style="margin-top:2px;">Spend & Invoices</div>
          <div class="kpis-3">
            <div class="kpi"><div class="kpi-label">Last Invoice</div><div class="kpi-val">${escapeHtml(fmtMoney(snap.last_invoice_amount))}</div></div>
            <div class="kpi"><div class="kpi-label">Last 30 Days</div><div class="kpi-val">${escapeHtml(fmtMoney(snap.spend_last_30_days))}</div></div>
            <div class="kpi"><div class="kpi-label">This Month</div><div class="kpi-val">${escapeHtml(fmtMoney(snap.spend_this_month))}</div></div>
          </div>
        `
        : "";

    const upHtml = upcoming.length
      ? upcoming
          .map((ev) => {
            const expanded = this._expandedDates.has(ev.start_date);
            const pillClass =
              ev.status === "paused"
                ? "pill-warn"
                : ev.status === "donated"
                  ? "pill-accent"
                  : ev.moved_from
                    ? "pill-warn"
                    : "pill-ok";
            const badge =
              ev.status === "paused"
                ? "Paused"
                : ev.status === "donated"
                  ? "Donated"
                  : ev.moved_from
                    ? `Moved from ${fmtDate(ev.moved_from)}`
                    : "Scheduled";
            const costStr =
              typeof ev.total_cost === "number" ? ` · ${fmtMoney(ev.total_cost)}` : "";
            const bodyItems = (ev.items || [])
              .map((i) => {
                const subId = i.subscriptionItemId;
                const itemBtns =
                  subId != null
                    ? i.paused || i.donated
                      ? `<button class="btn btn-sm btn-green" data-action="resume-item-date" data-id="${escapeHtml(subId)}" data-date="${escapeHtml(ev.start_date)}" data-name="${escapeHtml(i.productName)}">Resume</button>`
                      : `
                        <button class="btn btn-sm btn-warn" data-action="skip-item-date" data-id="${escapeHtml(subId)}" data-date="${escapeHtml(ev.start_date)}" data-name="${escapeHtml(i.productName)}" data-donate="0">Skip</button>
                        <button class="btn btn-sm btn-green" data-action="skip-item-date" data-id="${escapeHtml(subId)}" data-date="${escapeHtml(ev.start_date)}" data-name="${escapeHtml(i.productName)}" data-donate="1">Donate</button>
                      `
                    : "";
                return `
                  <div class="sub-item">
                    <div class="row-main">
                      ${renderThumb(i.imageUrl, i.productName)}
                      <div class="row-col">
                        <div style="font-weight:600;">${escapeHtml(i.quantity ?? 1)}× ${escapeHtml(i.productName)}${i.paused ? " (paused)" : i.donated ? " (donated)" : ""}</div>
                        <div class="row-sub">${typeof i.lineTotal === "number" ? fmtMoney(i.lineTotal) : escapeHtml(i.orderType || "Repeat")}</div>
                      </div>
                    </div>
                    <div class="actions">${itemBtns}</div>
                  </div>
                `;
              })
              .join("");
            const actionBtn =
              ev.status === "paused" || ev.status === "donated"
                ? `<button class="btn btn-sm btn-green" data-action="resume-day" data-date="${escapeHtml(ev.start_date)}">Resume Day</button>`
                : `<button class="btn btn-sm btn-warn" data-action="skip-day" data-date="${escapeHtml(ev.start_date)}">Skip Day</button>`;
            return `
              <div class="round-card">
                <div class="round-head" data-action="toggle-date" data-date="${escapeHtml(ev.start_date)}">
                  <div class="row-col">
                    <div class="row-title">${escapeHtml(fmtDate(ev.start_date))}</div>
                    <div class="row-sub">${escapeHtml(ev.item_count ?? 0)} item(s)${costStr}</div>
                  </div>
                  <div style="display:flex;align-items:center;gap:6px;">
                    <span class="pill ${pillClass}">${escapeHtml(badge)}</span>
                    <span style="color:var(--mm-muted);font-size:0.8rem;">${expanded ? "▲" : "▼"}</span>
                  </div>
                </div>
                ${
                  expanded
                    ? `<div class="round-body">${bodyItems}<div style="display:flex;justify-content:flex-end;margin-top:4px;">${actionBtn}</div></div>`
                    : ""
                }
              </div>
            `;
          })
          .join("")
      : `<div class="empty">No upcoming rounds projected.</div>`;

    const pastHtml = past.length
      ? past
          .map((p) => {
            const summary = (p.items || [])
              .map((i) => `${i.quantity}× ${i.productName}`)
              .join(", ");
            const costStr =
              typeof p.total_cost === "number" ? ` · ${fmtMoney(p.total_cost)}` : "";
            return `
              <div class="row">
                <div class="row-col">
                  <div class="row-title">${escapeHtml(fmtDate(p.date))}${costStr}</div>
                  <div class="row-sub">${escapeHtml(summary)}</div>
                </div>
                <span class="pill pill-accent">Delivered</span>
              </div>
            `;
          })
          .join("")
      : `<div class="empty">No recent delivery history available.</div>`;

    return `
      ${spendHtml}
      <div class="section-label" style="${spendHtml ? "" : "margin-top:2px;"}">Upcoming Milkrounds</div>
      <div class="list">${upHtml}</div>
      <div class="section-label">Recent Past Deliveries</div>
      <div class="list">${pastHtml}</div>
    `;
  }

  _renderShopTab(snap) {
    const catalog = snap.product_catalog || [];
    const categories = snap.catalog_categories || [];
    if (!catalog.length) {
      return `<div class="empty">No catalog products loaded yet. Refresh once your hub catalog is available.</div>`;
    }
    const q = this._shopQuery.trim().toLowerCase();
    const cat = this._shopCategory;
    const filtered = catalog
      .filter((p) => {
        if (cat && p.category !== cat) return false;
        if (q && !String(p.title || "").toLowerCase().includes(q) && !String(p.category || "").toLowerCase().includes(q)) return false;
        return true;
      })
      .slice(0, 20);

    const catOptions = [
      `<option value="">All categories</option>`,
      ...categories.map(
        (c) => `<option value="${escapeHtml(c)}" ${c === cat ? "selected" : ""}>${escapeHtml(c)}</option>`
      ),
    ].join("");

    const rows = filtered.length
      ? filtered
          .map((p) => {
            const meta = [p.category, p.unit, typeof p.price === "number" ? fmtMoney(p.price) : null]
              .filter(Boolean)
              .join(" · ");
            return `
              <div class="row">
                <div class="row-main">
                  ${renderThumb(p.imageUrl, p.title)}
                  <div class="row-col">
                    <div class="row-title">${escapeHtml(p.title)}</div>
                    <div class="row-sub">${escapeHtml(meta)}</div>
                  </div>
                </div>
                <div class="actions">
                  <button class="btn btn-sm btn-accent" data-action="add-item" data-id="${escapeHtml(p.productItemId)}" data-name="${escapeHtml(p.title)}" ${p.inStock === false ? "disabled" : ""}>${p.inStock === false ? "Out" : "+ Add"}</button>
                </div>
              </div>
            `;
          })
          .join("")
      : `<div class="empty">No matching products.</div>`;

    return `
      <div class="form-grid">
        <label>Search<input type="search" id="shop-search" placeholder="Milk, oat, eggs…" value="${escapeHtml(this._shopQuery)}" /></label>
        <label>Category<select id="shop-cat">${catOptions}</select></label>
      </div>
      <label style="margin-bottom:10px;">Add to delivery date<input type="date" id="shop-date" value="${escapeHtml(this._shopDate || snap.next_delivery_date || addDaysIso(1))}" /></label>
      <div class="list">${rows}</div>
    `;
  }

  _renderPauseTab(snap) {
    const subs = snap.active_subscriptions || [];
    const paused = snap.paused_items || [];

    const checkRows = subs
      .map((s) => {
        const sid = Number(s.subscriptionItemId);
        const checked = this._pauseSelected.has(sid) ? "checked" : "";
        return `
          <label class="check-row" style="flex-direction:row;color:var(--mm-text);cursor:pointer;">
            <input type="checkbox" data-action="pause-check" data-id="${escapeHtml(sid)}" ${checked} />
            ${renderThumb(s.imageUrl, s.productName)}
            <span>${escapeHtml(s.productName)} <span style="color:var(--mm-muted);">(${escapeHtml(s.orderType || "Repeat")})</span></span>
          </label>
        `;
      })
      .join("");

    const activePauses = paused.length
      ? paused
          .map((item) => {
            const ranges = (item.pauseDetails || [])
              .map((r) => `${fmtDate(r.fromDate)} → ${fmtDate(r.toDate)}${r.isDonated ? " (donated)" : ""}`)
              .join(", ");
            return `
              <div class="row">
                <div class="row-main">
                  ${renderThumb(item.imageUrl, item.productName)}
                  <div class="row-col">
                    <div class="row-title">${escapeHtml(item.productName)}</div>
                    <div class="row-sub">${escapeHtml(ranges || "Paused")}</div>
                  </div>
                </div>
                <button class="btn btn-sm btn-green" data-action="resume-item" data-id="${escapeHtml(item.subscriptionItemId)}" data-name="${escapeHtml(item.productName)}">Resume</button>
              </div>
            `;
          })
          .join("")
      : `<div class="empty">No active holiday pauses.</div>`;

    return `
      <div class="form-grid">
        <label>From Date<input type="date" id="pause-from" value="${escapeHtml(this._pauseFrom)}" /></label>
        <label>To Date<input type="date" id="pause-to" value="${escapeHtml(this._pauseTo)}" /></label>
      </div>
      <div class="list" style="margin-bottom:10px;">
        ${checkRows || `<div class="empty">No active subscriptions found.</div>`}
      </div>
      <label class="check-row" style="flex-direction:row;color:var(--mm-text);cursor:pointer;margin-bottom:10px;">
        <input type="checkbox" id="pause-donate" ${this._pauseDonate ? "checked" : ""} />
        <span>Donate items to charity instead of pausing</span>
      </label>
      <div style="display:flex;justify-content:flex-end;">
        <button class="btn btn-accent" data-action="submit-pause" ${subs.length ? "" : "disabled"}>Preview & Apply Pause</button>
      </div>
      <div class="section-label">Active Pauses</div>
      <div class="list">${activePauses}</div>
    `;
  }

  _render() {
    if (!this.shadowRoot) return;
    const snap = this._snapshot || {};
    const nextDate = snap.next_delivery_date;
    const days = snap.days_until_delivery;
    const daysText =
      days === 0
        ? "Delivering today"
        : days === 1
          ? "Tomorrow morning"
          : typeof days === "number"
            ? `In ${days} days`
            : "No round scheduled";

    const cutoffTime = snap.cutoff_time || "20:00";
    const cutoffPassed = Boolean(snap.is_passed_cutoff);
    let cutoffPill = "";
    if (!nextDate) {
      cutoffPill = "";
    } else if (days === 0) {
      cutoffPill = `<span class="pill pill-accent">Out for delivery today</span>`;
    } else if (days === 1) {
      cutoffPill = cutoffPassed
        ? `<span class="pill pill-red">Cutoff passed (${escapeHtml(cutoffTime)})</span>`
        : `<span class="pill pill-ok">Editable until ${escapeHtml(cutoffTime)}</span>`;
    } else if (typeof days === "number" && days > 1) {
      const deadlineDt = new Date(`${nextDate}T12:00:00`);
      deadlineDt.setDate(deadlineDt.getDate() - 1);
      const deadlineStr = deadlineDt.toLocaleDateString("en-GB", {
        weekday: "short",
        day: "numeric",
        month: "short",
      });
      cutoffPill = `<span class="pill pill-ok">Editable until ${escapeHtml(deadlineStr)}, ${escapeHtml(cutoffTime)}</span>`;
    } else {
      cutoffPill = cutoffPassed
        ? `<span class="pill pill-red">Cutoff passed (${escapeHtml(cutoffTime)})</span>`
        : `<span class="pill pill-ok">Editable until ${escapeHtml(cutoffTime)}</span>`;
    }

    const moved = snap.upcoming_moved || [];
    const movedBanner = moved.length
      ? `<div class="banner">Bank holiday change: ${escapeHtml(fmtDate(moved[0].usualDate))} moved to ${escapeHtml(fmtDate(moved[0].deliveryDate))}.</div>`
      : "";

    const errorBanner = this._error
      ? `<div class="banner banner-error">${escapeHtml(this._error)}</div>`
      : "";

    const kpiHtml = this._config.show_kpis !== false
      ? `
        <div class="kpis">
          <div class="kpi"><div class="kpi-label">Bottles Saved</div><div class="kpi-val">${escapeHtml(snap.bottles_saved ?? "—")}</div></div>
          <div class="kpi"><div class="kpi-label">Next Basket</div><div class="kpi-val">${escapeHtml(fmtMoney(snap.next_basket_cost))}</div></div>
          <div class="kpi"><div class="kpi-label">Balance</div><div class="kpi-val">${escapeHtml(fmtMoney(snap.account_balance))}</div></div>
          <div class="kpi"><div class="kpi-label">Subscriptions</div><div class="kpi-val">${escapeHtml(snap.active_subscription_count ?? 0)}</div></div>
        </div>
      `
      : "";

    let tabBody = "";
    if (this._tab === "schedule") tabBody = this._renderScheduleTab(snap);
    else if (this._tab === "shop") tabBody = this._renderShopTab(snap);
    else if (this._tab === "pause") tabBody = this._renderPauseTab(snap);
    else tabBody = this._renderNextTab(snap);

    const confirmHtml = this._pendingAction
      ? `
        <div class="confirm-box">
          <div style="font-size:0.84rem;font-weight:600;">${escapeHtml(this._pendingAction.prompt)}</div>
          <div style="display:flex;gap:8px;justify-content:flex-end;">
            <button class="btn" data-action="cancel-confirm">Cancel</button>
            <button class="btn btn-accent" data-action="confirm-yes">Confirm</button>
          </div>
        </div>
      `
      : "";

    const toastHtml = this._toast
      ? `<div class="toast ${this._toast.isError ? "banner-error" : "pill-ok"}">${escapeHtml(this._toast.message)}</div>`
      : "";

    const availDays = ((snap.account || {}).available_days || []).join(", ");

    this.shadowRoot.innerHTML = `
      <style>${this._styles()}</style>
      <div class="card">
        <div class="header">
          <div class="title-wrap">
            <div class="title">${escapeHtml(this._config.title || "Modern Milkman")}</div>
            <div class="subtitle">${availDays ? `Round days: ${escapeHtml(availDays)}` : "Doorstep delivery"}</div>
          </div>
          <button class="btn" data-action="refresh" ${this._loading ? "disabled" : ""}>${this._loading ? "Syncing…" : "Refresh"}</button>
        </div>
        ${errorBanner}
        ${movedBanner}
        <div class="hero">
          <div>
            <div class="hero-date">${nextDate ? escapeHtml(fmtDate(nextDate)) : "No Delivery Scheduled"}</div>
            <div class="hero-meta">${escapeHtml(daysText)} · ${escapeHtml(snap.next_item_count ?? 0)} item(s)</div>
          </div>
          ${cutoffPill}
        </div>
        ${kpiHtml}
        <div class="tabs">
          <button class="tab ${this._tab === "next" ? "active" : ""}" data-action="tab" data-tab="next">Next</button>
          <button class="tab ${this._tab === "schedule" ? "active" : ""}" data-action="tab" data-tab="schedule">Schedule</button>
          <button class="tab ${this._tab === "shop" ? "active" : ""}" data-action="tab" data-tab="shop">Shop</button>
          <button class="tab ${this._tab === "pause" ? "active" : ""}" data-action="tab" data-tab="pause">Pause</button>
        </div>
        ${tabBody}
        ${confirmHtml}
        ${toastHtml}
      </div>
    `;

    this._bindEvents();
  }

  _bindEvents() {
    const root = this.shadowRoot;
    const fromEl = root.getElementById("pause-from");
    if (fromEl) fromEl.addEventListener("change", (e) => { this._pauseFrom = e.target.value; });
    const toEl = root.getElementById("pause-to");
    if (toEl) toEl.addEventListener("change", (e) => { this._pauseTo = e.target.value; });
    const donateEl = root.getElementById("pause-donate");
    if (donateEl) donateEl.addEventListener("change", (e) => { this._pauseDonate = Boolean(e.target.checked); });

    const shopSearch = root.getElementById("shop-search");
    if (shopSearch) {
      shopSearch.addEventListener("input", (e) => {
        const pos = e.target.selectionStart;
        this._shopQuery = e.target.value;
        this._render();
        const nextInput = this.shadowRoot.getElementById("shop-search");
        if (nextInput) {
          nextInput.focus();
          if (typeof pos === "number") nextInput.setSelectionRange(pos, pos);
        }
      });
    }
    const shopCat = root.getElementById("shop-cat");
    if (shopCat) {
      shopCat.addEventListener("change", (e) => {
        this._shopCategory = e.target.value;
        this._render();
      });
    }
    const shopDate = root.getElementById("shop-date");
    if (shopDate) {
      shopDate.addEventListener("change", (e) => {
        this._shopDate = e.target.value;
      });
    }

    root.querySelectorAll("[data-action]").forEach((el) => {
      const action = el.dataset.action;
      if (action === "pause-check") {
        el.addEventListener("change", () => {
          const id = Number(el.dataset.id);
          if (el.checked) this._pauseSelected.add(id);
          else this._pauseSelected.delete(id);
        });
        return;
      }
      el.addEventListener("click", () => this._handleAction(action, el.dataset));
    });
  }

  _handleAction(action, ds) {
    const snap = this._snapshot || {};
    if (action === "refresh") {
      this._fetchSnapshot(true);
    } else if (action === "tab") {
      this._tab = ds.tab;
      this._pendingAction = null;
      this._render();
    } else if (action === "toggle-date") {
      const d = ds.date;
      if (this._expandedDates.has(d)) this._expandedDates.delete(d);
      else this._expandedDates.add(d);
      this._render();
    } else if (action === "cancel-confirm") {
      this._pendingAction = null;
      this._render();
    } else if (action === "confirm-yes") {
      this._executeConfirmedAction();
    } else if (action === "skip-item") {
      const donate = ds.donate === "1";
      this._pendingAction = {
        wsType: "modern_milkman/skip",
        payload: { skip_date: snap.next_delivery_date, subscription_item_ids: [Number(ds.id)], donate },
        prompt: `${donate ? "Donate" : "Skip"} "${ds.name}" on ${fmtDate(snap.next_delivery_date)}?`,
        successMsg: `${donate ? "Donated" : "Skipped"} ${ds.name}`,
      };
      this._render();
    } else if (action === "skip-item-date") {
      const donate = ds.donate === "1";
      this._pendingAction = {
        wsType: "modern_milkman/skip",
        payload: { skip_date: ds.date, subscription_item_ids: [Number(ds.id)], donate },
        prompt: `${donate ? "Donate" : "Skip"} "${ds.name}" on ${fmtDate(ds.date)}?`,
        successMsg: `${donate ? "Donated" : "Skipped"} ${ds.name} on ${fmtDate(ds.date)}`,
      };
      this._render();
    } else if (action === "resume-item-date") {
      this._pendingAction = {
        wsType: "modern_milkman/resume_items",
        payload: { resume_date: ds.date, subscription_item_ids: [Number(ds.id)] },
        prompt: `Resume "${ds.name}" from ${fmtDate(ds.date)}?`,
        successMsg: `Resumed ${ds.name}`,
      };
      this._render();
    } else if (action === "qty-change") {
      const qty = Number(ds.qty);
      this._pendingAction = {
        wsType: "modern_milkman/update_quantity",
        payload: { subscription_item_id: Number(ds.id), quantity: qty },
        prompt: `Update "${ds.name}" quantity to ${qty}?`,
        successMsg: `Updated ${ds.name} to ${qty}`,
      };
      this._render();
    } else if (action === "add-item") {
      const targetDate = this._shopDate || snap.next_delivery_date || addDaysIso(1);
      this._pendingAction = {
        wsType: "modern_milkman/add_item",
        payload: { product_item_id: Number(ds.id), delivery_date: targetDate, quantity: 1, one_time: true },
        prompt: `Add 1× "${ds.name}" as a one-time item for ${fmtDate(targetDate)}?`,
        successMsg: `Added ${ds.name} for ${fmtDate(targetDate)}`,
      };
      this._render();
    } else if (action === "skip-all") {
      const donate = ds.donate === "1";
      this._pendingAction = {
        wsType: "modern_milkman/skip",
        payload: { skip_date: snap.next_delivery_date, donate },
        prompt: `${donate ? "Donate" : "Skip"} your entire delivery on ${fmtDate(snap.next_delivery_date)}?`,
        successMsg: `${donate ? "Donated" : "Skipped"} entire round`,
      };
      this._render();
    } else if (action === "skip-day") {
      const targetEv = (snap.calendar_events || []).find((e) => e.start_date === ds.date);
      const dayIds = targetEv
        ? Array.from(
            new Set(
              (targetEv.items || [])
                .filter((i) => !i.paused && i.subscriptionItemId != null)
                .map((i) => Number(i.subscriptionItemId))
            )
          )
        : [];
      const payload = { skip_date: ds.date, donate: false };
      if (dayIds.length) payload.subscription_item_ids = dayIds;
      this._pendingAction = {
        wsType: "modern_milkman/skip",
        payload,
        prompt: `Skip ${dayIds.length ? `${dayIds.length} item(s)` : "scheduled items"} on ${fmtDate(ds.date)}?`,
        successMsg: `Skipped ${fmtDate(ds.date)}`,
      };
      this._render();
    } else if (action === "resume-day") {
      this._pendingAction = {
        wsType: "modern_milkman/resume_day",
        payload: { resume_date: ds.date },
        prompt: `Resume delivery on ${fmtDate(ds.date)}?`,
        successMsg: `Resumed ${fmtDate(ds.date)}`,
      };
      this._render();
    } else if (action === "resume-item") {
      this._pendingAction = {
        wsType: "modern_milkman/resume_items",
        payload: { resume_date: todayIso(), subscription_item_ids: [Number(ds.id)] },
        prompt: `Resume "${ds.name}" from today?`,
        successMsg: `Resumed ${ds.name}`,
      };
      this._render();
    } else if (action === "submit-pause") {
      const ids = Array.from(this._pauseSelected);
      if (!ids.length) {
        this._showToast("Select at least one subscription item to pause", true);
        return;
      }
      if (!this._pauseFrom || !this._pauseTo || this._pauseTo < this._pauseFrom) {
        this._showToast("Choose a valid pause date range", true);
        return;
      }
      this._pendingAction = {
        wsType: "modern_milkman/pause",
        payload: {
          from_date: this._pauseFrom,
          to_date: this._pauseTo,
          subscription_item_ids: ids,
          donate: this._pauseDonate,
        },
        prompt: `${this._pauseDonate ? "Donate" : "Pause"} ${ids.length} item(s) from ${fmtDate(this._pauseFrom)} to ${fmtDate(this._pauseTo)}?`,
        successMsg: `Holiday ${this._pauseDonate ? "donation" : "pause"} applied`,
      };
      this._render();
    }
  }
}

if (!customElements.get(EDITOR_TAG)) {
  customElements.define(EDITOR_TAG, ModernMilkmanCardEditor);
}
if (!customElements.get(CARD_TAG)) {
  customElements.define(CARD_TAG, ModernMilkmanCard);
}

window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === CARD_TAG)) {
  window.customCards.push({
    type: CARD_TAG,
    name: "Modern Milkman Card",
    description: "Manage next delivery, schedule, spend, hub catalog add-ons, skips, donations, and holiday pauses.",
    preview: true,
  });
}
