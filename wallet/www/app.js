(() => {
  const TYPE_LABELS = {
    courant: "Compte courant",
    epargne: "Épargne",
    credit: "Carte de crédit",
    pret: "Prêt / emprunt",
    crypto: "Crypto",
    autre: "Autre",
  };
  const CRYPTO_CHAIN_LABELS = {
    bitcoin: "Bitcoin",
    ethereum: "Ethereum",
    solana: "Solana",
    base: "Base",
    arbitrum: "Arbitrum",
    optimism: "Optimism",
    polygon: "Polygon",
    bsc: "BNB Chain",
  };
  const CRYPTO_CHAIN_FAMILY = {
    bitcoin: "bitcoin",
    ethereum: "evm",
    solana: "solana",
    base: "evm",
    arbitrum: "evm",
    optimism: "evm",
    polygon: "evm",
    bsc: "evm",
  };
  const CRYPTO_ADDRESS_PLACEHOLDERS = {
    bitcoin: "bc1…",
    evm: "0x…",
    solana: "Adresse Solana",
  };
  const PAGE_SIZE = 50;
  const MAX_LABELS = 5;
  const DEFAULT_COLOR = "#6b7280";

  // Must be declared before state init (currentMonth reads it).
  let periodStartDayValue = 1;

  const state = {
    accounts: [],
    categories: [],
    labels: [],
    budgets: [],
    selectedBudgetCategories: new Set(),
    transactions: [],
    transactionsTotal: 0,
    hasMore: false,
    filters: {
      q: "",
      account_id: "",
      type: "",
      category_id: "",
      label_id: "",
      reconciled: "",
      date_from: "",
      date_to: "",
    },
    dashboard: { month: currentMonth(), currency: "" },
    selectedLabels: new Set(),
    templates: [],
    goals: [],
    goalsReturnToAccount: null,
    debts: [],
    // Behaviour of the transaction dialog (also used for templates).
    txForm: {
      mode: "transaction",
      templateId: null,
      suggest: false,
      suggestions: [],
      suggestRequest: 0,
      categoryTouched: false,
      labelsTouched: false,
      budgetCache: {},
      budgetRequest: 0,
    },
    balanceCharts: {},
    scheduled: {
      payments: [],
      occurrences: [],
      calendarItems: [],
      forecast: null,
      days: 30,
      account_id: "",
      currency: "",
      mode: "list",
      month: currentMonth(),
      selectedDay: "",
      labels: new Set(),
      request: 0,
    },
    activeView: "dashboard",
    accountDetail: {
      id: null,
      month: currentMonth(),
      q: "",
      reconciled: "",
      date_from: "",
      date_to: "",
      transactions: [],
      dayBalances: {},
      total: 0,
      hasMore: false,
      forecast: null,
      forecastOpen: false,
      forecastRequest: 0,
      chartWidth: 0,
      goalsOpen: false,
      selection: null,
    },
    stats: {
      period: "6m",
      account_id: "",
      currency: "",
      from: "",
      to: "",
      kind: "expense",
      data: null,
      request: 0,
      returnToAccount: null,
    },
    periodStartDay: 1,
  };

  const $ = (id) => document.getElementById(id);

  const els = {
    tabs: document.querySelectorAll(".tab"),
    views: {
      dashboard: $("view-dashboard"),
      accounts: $("view-accounts"),
      transactions: $("view-transactions"),
      budgets: $("view-budgets"),
      stats: $("view-stats"),
      organisation: $("view-organisation"),
      scheduled: $("view-scheduled"),
      templates: $("view-templates"),
      goals: $("view-goals"),
      security: $("view-security"),
    },
    budgetDialog: $("budget-dialog"),
    budgetForm: $("budget-form"),
    accountBudgetsDialog: $("account-budgets-dialog"),
    accountScheduledDialog: $("account-scheduled-dialog"),
    accountForecastDialog: $("account-forecast-dialog"),
    scheduledDetailDialog: $("scheduled-detail-dialog"),
    toast: $("toast"),
    accountsList: $("accounts-list"),
    accountsSort: $("accounts-sort"),
    accountsSummary: $("accounts-summary"),
    accountDialog: $("account-dialog"),
    accountForm: $("account-form"),
    transactionsList: $("transactions-list"),
    transactionsCount: $("transactions-count"),
    loadMore: $("btn-load-more"),
    transactionDialog: $("transaction-dialog"),
    transactionForm: $("transaction-form"),
    categoryDialog: $("category-dialog"),
    categoryForm: $("category-form"),
    labelDialog: $("label-dialog"),
    labelForm: $("label-form"),
  };

  // ------------------------------------------------------------------ utils

  function periodStartDay() {
    return periodStartDayValue;
  }

  function setPeriodStartDay(day) {
    const value = Math.max(1, Math.min(28, Math.trunc(Number(day)) || 1));
    periodStartDayValue = value;
    state.periodStartDay = value;
    return value;
  }

  function periodForDate(date) {
    const day = periodStartDay();
    const key = `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`;
    if (date.getDate() >= day) return key;
    return shiftMonth(key, -1);
  }

  function currentMonth() {
    return periodForDate(new Date());
  }

  function shiftMonth(month, delta) {
    const [year, mon] = month.split("-").map(Number);
    const date = new Date(year, mon - 1 + delta, 1);
    return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`;
  }

  function periodRange(month, startDay = periodStartDay()) {
    const [year, mon] = month.split("-").map(Number);
    const day = Math.max(1, Math.min(28, Number(startDay) || 1));
    const fromDate = new Date(year, mon - 1, day);
    const toDate = new Date(year, mon, day - 1);
    const iso = (date) =>
      `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
    return { from: iso(fromDate), to: iso(toDate) };
  }

  function formatPeriodDay(iso) {
    const [year, mon, day] = iso.split("-").map(Number);
    const label = new Date(year, mon - 1, day).toLocaleDateString("fr-FR", {
      day: "numeric",
      month: "short",
      year: "numeric",
    });
    return label;
  }

  function calendarMonthLabel(month) {
    const [year, mon] = month.split("-").map(Number);
    const label = new Date(year, mon - 1, 1).toLocaleDateString("fr-FR", {
      month: "long",
      year: "numeric",
    });
    return label.charAt(0).toUpperCase() + label.slice(1);
  }

  function monthLabel(month) {
    if (periodStartDay() !== 1) {
      const { from, to } = periodRange(month);
      return `${formatPeriodDay(from)} – ${formatPeriodDay(to)}`;
    }
    return calendarMonthLabel(month);
  }

  function apiUrl(path) {
    // Keep the ingress prefix (/api/hassio_ingress/<token>/) by resolving
    // against the current page URL with a guaranteed trailing slash.
    const base = new URL(window.location.href);
    base.pathname = base.pathname.replace(/\/*$/, "/");
    base.search = "";
    base.hash = "";
    return new URL(path.replace(/^\//, ""), base).toString();
  }

  function queryString(params) {
    const search = new URLSearchParams();
    Object.entries(params).forEach(([key, value]) => {
      if (value !== "" && value !== null && value !== undefined) {
        search.set(key, value);
      }
    });
    const text = search.toString();
    return text ? `?${text}` : "";
  }

  function errorMessage(detail) {
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      return detail
        .map((item) => {
          const field = Array.isArray(item.loc) ? item.loc[item.loc.length - 1] : "";
          return field ? `${field} : ${item.msg}` : item.msg;
        })
        .join(", ");
    }
    return "Une erreur est survenue";
  }

  // ------------------------------------------------------------ lock token

  const TOKEN_KEY = "wallet-token";

  function getToken() {
    try {
      return sessionStorage.getItem(TOKEN_KEY) || "";
    } catch {
      return "";
    }
  }

  function setToken(token) {
    try {
      if (token) {
        sessionStorage.setItem(TOKEN_KEY, token);
      } else {
        sessionStorage.removeItem(TOKEN_KEY);
      }
    } catch {
      // Storage unavailable: the lock then only lasts for this page load.
    }
  }

  class LockedError extends Error {
    constructor() {
      super("Application verrouillée");
      this.locked = true;
    }
  }

  async function api(path, options = {}) {
    const token = getToken();
    const response = await fetch(apiUrl(path), {
      headers: {
        "Content-Type": "application/json",
        ...(token ? { "X-Wallet-Token": token } : {}),
        ...(options.headers || {}),
      },
      ...options,
    });
    if (response.status === 204) return null;
    const text = await response.text();
    let data = null;
    try {
      data = text ? JSON.parse(text) : null;
    } catch {
      data = null;
    }
    if (response.status === 401 && data && data.detail === "locked") {
      setToken("");
      showLockScreen();
      throw new LockedError();
    }
    if (!response.ok) {
      throw new Error(errorMessage(data && data.detail));
    }
    return data;
  }

  function money(amount, currency = "EUR") {
    try {
      return new Intl.NumberFormat("fr-FR", {
        style: "currency",
        currency,
      }).format(amount);
    } catch {
      return `${Number(amount).toFixed(2)} ${currency}`;
    }
  }

  function formatDate(iso) {
    const [y, m, d] = iso.split("-");
    return `${d}/${m}/${y}`;
  }

  function formatDateLong(iso) {
    const [y, m, d] = iso.split("-").map(Number);
    const date = new Date(y, m - 1, d);
    const label = new Intl.DateTimeFormat("fr-FR", {
      weekday: "long",
      day: "numeric",
      month: "long",
      year: "numeric",
    }).format(date);
    return label.charAt(0).toUpperCase() + label.slice(1);
  }

  function todayIso() {
    const now = new Date();
    const offset = now.getTimezoneOffset();
    const local = new Date(now.getTime() - offset * 60 * 1000);
    return local.toISOString().slice(0, 10);
  }

  function escapeHtml(value) {
    return String(value)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  function safeColor(color) {
    return /^#[0-9a-fA-F]{6}$/.test(color || "") ? color : DEFAULT_COLOR;
  }

  function dot(color) {
    return `<span class="dot" style="background:${safeColor(color)}"></span>`;
  }

  let busyDepth = 0;

  function showToast(message, kind) {
    const toast = els.toast;
    toast.textContent = message;
    toast.classList.remove("is-ok", "is-error");
    if (kind === "ok") toast.classList.add("is-ok");
    if (kind === "error") toast.classList.add("is-error");
    toast.hidden = false;
    clearTimeout(showToast._timer);
    showToast._timer = setTimeout(
      () => {
        toast.hidden = true;
        toast.classList.remove("is-ok", "is-error");
      },
      kind === "error" ? 4200 : 2800
    );
  }

  function showBusy(label) {
    busyDepth += 1;
    const overlay = $("app-busy");
    const text = $("app-busy-label");
    if (text) text.textContent = label || "Chargement…";
    if (overlay) {
      overlay.hidden = false;
      overlay.setAttribute("aria-hidden", "false");
    }
    document.documentElement.setAttribute("aria-busy", "true");
  }

  function hideBusy() {
    busyDepth = Math.max(0, busyDepth - 1);
    if (busyDepth > 0) return;
    const overlay = $("app-busy");
    if (overlay) {
      overlay.hidden = true;
      overlay.setAttribute("aria-hidden", "true");
    }
    document.documentElement.removeAttribute("aria-busy");
  }

  function setButtonBusy(button, busy) {
    if (!button) return;
    button.classList.toggle("is-busy", busy);
    button.disabled = busy;
  }

  async function runBusy(work, options = {}) {
    const { button, label, overlay = true } = options;
    if (overlay) showBusy(label);
    setButtonBusy(button, true);
    try {
      return await work();
    } finally {
      setButtonBusy(button, false);
      if (overlay) hideBusy();
    }
  }

  function debounce(fn, delay) {
    let timer;
    return (...args) => {
      clearTimeout(timer);
      timer = setTimeout(() => fn(...args), delay);
    };
  }

  function accountName(id) {
    const account = state.accounts.find((entry) => entry.id === id);
    return account ? account.name : "";
  }

  // ------------------------------------------------------------------- views

  function switchView(name) {
    state.activeView = name;
    els.tabs.forEach((tab) => {
      const active = tab.dataset.view === name;
      tab.classList.toggle("is-active", active);
      tab.setAttribute("aria-selected", String(active));
    });
    Object.entries(els.views).forEach(([key, node]) => {
      node.classList.toggle("is-active", key === name);
    });
    if (name === "dashboard") {
      runBusy(() => loadDashboard(), { label: "Chargement…" }).catch(reportError);
    } else if (name === "budgets") {
      runBusy(() => loadBudgets(), { label: "Chargement…" }).catch(reportError);
    } else if (name === "stats") {
      runBusy(() => loadStats(), { label: "Chargement…" }).catch(reportError);
    } else if (name === "scheduled") {
      runBusy(() => loadScheduledPage(), { label: "Chargement…" }).catch(reportError);
    } else if (name === "templates") {
      runBusy(() => loadTemplates(), { label: "Chargement…" }).catch(reportError);
    } else if (name === "goals") {
      runBusy(() => loadGoalsPage(), { label: "Chargement…" }).catch(reportError);
    }
  }

  function updateMonthLabels() {
    const label = monthLabel(state.dashboard.month);
    $("dash-month-label").textContent = label;
    $("bud-month-label").textContent = label;
  }

  function changeMonth(delta) {
    state.dashboard.month = shiftMonth(state.dashboard.month, delta);
    updateMonthLabels();
    if (state.activeView === "budgets") {
      runBusy(() => loadBudgets(), { label: "Chargement…" }).catch(reportError);
    } else {
      runBusy(() => loadDashboard(), { label: "Chargement…" }).catch(reportError);
    }
  }

  function reportError(error) {
    if (error && error.locked) return;
    showToast(
      error && error.message ? error.message : "Une erreur est survenue",
      "error"
    );
  }

  // -------------------------------------------------------------- categories

  function topLevel(type) {
    return state.categories.filter((c) => c.type === type && !c.parent_id);
  }

  function childrenOf(id) {
    return state.categories.filter((c) => c.parent_id === id);
  }

  function categoryOptionsForType(type) {
    return topLevel(type)
      .flatMap((parent) => [
        { id: parent.id, label: parent.name },
        ...childrenOf(parent.id).map((child) => ({
          id: child.id,
          label: `${parent.name} › ${child.name}`,
        })),
      ])
      .map(
        (option) =>
          `<option value="${option.id}">${escapeHtml(option.label)}</option>`
      )
      .join("");
  }

  function setSelectOptions(select, html, preferred) {
    const previous = preferred !== undefined ? preferred : select.value;
    select.innerHTML = html;
    if ([...select.options].some((option) => option.value === String(previous))) {
      select.value = String(previous);
    } else if (select.options.length) {
      select.selectedIndex = 0;
    }
  }

  function renderFilterOptions() {
    setSelectOptions(
      $("f-account"),
      '<option value="">Tous les comptes</option>' +
        state.accounts
          .map(
            (account) =>
              `<option value="${account.id}">${escapeHtml(accountLabel(account))}${
                account.archived ? " (clôturé)" : ""
              }</option>`
          )
          .join(""),
      state.filters.account_id
    );
    setSelectOptions(
      $("f-category"),
      '<option value="">Toutes les catégories</option>' +
        `<optgroup label="Dépenses">${categoryOptionsForType("expense")}</optgroup>` +
        `<optgroup label="Revenus">${categoryOptionsForType("income")}</optgroup>`,
      state.filters.category_id
    );
    setSelectOptions(
      $("f-label"),
      '<option value="">Toutes les étiquettes</option>' +
        state.labels
          .map(
            (label) =>
              `<option value="${label.id}">${escapeHtml(label.name)}</option>`
          )
          .join(""),
      state.filters.label_id
    );
  }

  function categoryRow(category, isChild) {
    const usage = category.usage_count;
    const meta = `${usage} transaction${usage > 1 ? "s" : ""}`;
    return `
      <article class="item cat-row ${isChild ? "is-child" : ""}" data-category-id="${category.id}">
        <div>
          <p class="item-title">${dot(category.color)}${escapeHtml(category.name)}</p>
          <p class="item-meta">${meta}</p>
        </div>
        <div class="item-actions">
          ${
            isChild
              ? ""
              : '<button class="btn small ghost" data-action="add-subcategory" type="button">Sous-catégorie</button>'
          }
          <button class="btn small ghost" data-action="edit-category" type="button">Modifier</button>
          <button class="btn small danger" data-action="delete-category" type="button">Supprimer</button>
        </div>
      </article>
    `;
  }

  function renderCategories() {
    ["expense", "income"].forEach((type) => {
      const container = $(`categories-${type}`);
      const parents = topLevel(type);
      if (!parents.length) {
        container.innerHTML =
          '<div class="empty">Aucune catégorie. Créez-en une pour classer vos transactions.</div>';
        return;
      }
      container.innerHTML = parents
        .map(
          (parent) =>
            categoryRow(parent, false) +
            childrenOf(parent.id)
              .map((child) => categoryRow(child, true))
              .join("")
        )
        .join("");
    });
  }

  function updateCategoryParentOptions(selectedParent) {
    const type = $("category-type").value;
    const editingId = Number($("category-id").value) || null;
    const editing = editingId
      ? state.categories.find((c) => c.id === editingId)
      : null;
    const hasChildren = editing && editing.children_count > 0;
    const options = topLevel(type)
      .filter((c) => c.id !== editingId)
      .map(
        (c) => `<option value="${c.id}">${escapeHtml(c.name)}</option>`
      )
      .join("");
    const select = $("category-parent");
    setSelectOptions(
      select,
      '<option value="">Aucune (catégorie principale)</option>' + options,
      selectedParent === undefined ? select.value : selectedParent || ""
    );
    select.disabled = Boolean(hasChildren);
  }

  function openCategoryDialog(category, parentId) {
    $("category-dialog-title").textContent = category
      ? "Modifier la catégorie"
      : parentId
        ? "Nouvelle sous-catégorie"
        : "Nouvelle catégorie";
    $("category-id").value = category ? category.id : "";
    $("category-name").value = category ? category.name : "";
    const parent = parentId
      ? state.categories.find((c) => c.id === parentId)
      : null;
    $("category-type").value = category
      ? category.type
      : parent
        ? parent.type
        : "expense";
    $("category-type").disabled = Boolean(
      category && (category.usage_count || category.children_count)
    ) || Boolean(parent && !category);
    $("category-color").value = safeColor(
      category ? category.color : parent ? parent.color : DEFAULT_COLOR
    );
    updateCategoryParentOptions(category ? category.parent_id : parentId || "");
    els.categoryDialog.showModal();
  }

  // ------------------------------------------------------------------ labels

  function labelChip(label) {
    return `<span class="chip static" style="--chip:${safeColor(label.color)}">${escapeHtml(label.name)}</span>`;
  }

  function renderLabels() {
    const container = $("labels-list");
    if (!state.labels.length) {
      container.innerHTML =
        '<div class="empty">Aucune étiquette pour le moment.</div>';
      return;
    }
    container.innerHTML = state.labels
      .map((label) => {
        const usage = label.usage_count;
        return `
          <article class="item" data-label-id="${label.id}">
            <div>
              <p class="item-title">${dot(label.color)}${escapeHtml(label.name)}</p>
              <p class="item-meta">${usage} transaction${usage > 1 ? "s" : ""}</p>
            </div>
            <div class="item-actions">
              <button class="btn small ghost" data-action="edit-label" type="button">Modifier</button>
              <button class="btn small danger" data-action="delete-label" type="button">Supprimer</button>
            </div>
          </article>
        `;
      })
      .join("");
  }

  function openLabelDialog(label) {
    $("label-dialog-title").textContent = label
      ? "Modifier l’étiquette"
      : "Nouvelle étiquette";
    $("label-id").value = label ? label.id : "";
    $("label-name").value = label ? label.name : "";
    $("label-color").value = safeColor(label ? label.color : DEFAULT_COLOR);
    els.labelDialog.showModal();
  }

  // ---------------------------------------------------------------- accounts

  function renderAccounts() {
    $("accounts-sort-bar").hidden = state.accounts.length < 2;
    if (!state.accounts.length) {
      els.accountsSummary.hidden = true;
      els.accountsList.innerHTML =
        '<div class="empty">Aucun compte pour le moment. Créez votre premier compte pour commencer.</div>';
      return;
    }

    const active = state.accounts.filter((account) => !account.archived);
    const archived = state.accounts.filter((account) => account.archived);
    const counted = active.filter((account) => !account.excluded);
    const excludedCount = active.length - counted.length;
    const buckets = accountSummaryBuckets(counted);
    const currencies = [
      ...new Set(counted.map((account) => account.currency || "EUR")),
    ].sort();
    const multi = currencies.length > 1;
    const excludedNote = excludedCount
      ? `<small>${excludedCount} compte${excludedCount > 1 ? "s" : ""} hors analyse non compté${excludedCount > 1 ? "s" : ""}</small>`
      : "";
    const bucketCell = (label, amount, currency, { expense = false, note = "" } = {}) => {
      const strongClass =
        (expense && amount > 0) || amount < 0 ? ' class="expense"' : "";
      return `
      <div class="summary-item">
        <span>${label}${multi ? ` (${escapeHtml(currency)})` : ""}</span>
        <strong${strongClass}>${money(amount, currency)}</strong>
        ${note}
      </div>`;
    };
    els.accountsSummary.hidden = false;
    els.accountsSummary.innerHTML = `
      <div class="summary-item">
        <span>Nombre de comptes</span>
        <strong>${active.length}</strong>
        ${
          archived.length
            ? `<small>+ ${archived.length} clôturé${archived.length > 1 ? "s" : ""}</small>`
            : ""
        }
      </div>
      ${currencies
        .map((currency, index) => {
          const row = buckets[currency] || {
            liquidite: 0,
            epargne: 0,
            credit: 0,
            patrimoine: 0,
            hasLiquidite: false,
            hasEpargne: false,
            hasCredit: false,
            hasAutre: false,
          };
          const cells = [];
          if (row.hasLiquidite) {
            cells.push(bucketCell("Liquidité", row.liquidite, currency));
          }
          if (row.hasEpargne) {
            cells.push(bucketCell("Épargne", row.epargne, currency));
          }
          if (row.hasCredit) {
            cells.push(bucketCell("Crédit", row.credit, currency, { expense: true }));
          }
          if (row.hasLiquidite || row.hasEpargne || row.hasCredit || row.hasAutre) {
            cells.push(
              bucketCell("Patrimoine", row.patrimoine, currency, {
                note: index === 0 ? excludedNote : "",
              })
            );
          }
          return cells.join("");
        })
        .join("")}
    `;

    const wasArchivedOpen = Boolean(
      els.accountsList.querySelector(".archived-section[open]")
    );

    const sort = els.accountsSort.value;
    let html;
    if (sort === "amount_desc" || sort === "amount_asc") {
      // Flat list ordered by balance.
      const direction = sort === "amount_desc" ? -1 : 1;
      const sorted = [...active].sort(
        (a, b) => direction * (a.balance - b.balance) || a.name.localeCompare(b.name, "fr")
      );
      html = sorted.length
        ? `<div class="list">${sorted.map(accountCard).join("")}</div>`
        : "";
    } else {
      // Group active accounts by bank (accounts without a bank come last)
      // or by account type (in the order of TYPE_LABELS).
      const byType = sort === "type";
      const groups = new Map();
      active.forEach((account) => {
        const key = byType ? account.type : account.bank_name || "";
        if (!groups.has(key)) {
          groups.set(key, []);
        }
        groups.get(key).push(account);
      });
      const typeOrder = Object.keys(TYPE_LABELS);
      const keys = [...groups.keys()].sort((a, b) => {
        if (byType) {
          const rank = (key) => {
            const index = typeOrder.indexOf(key);
            return index === -1 ? typeOrder.length : index;
          };
          return rank(a) - rank(b);
        }
        if (!a) return 1;
        if (!b) return -1;
        return a.localeCompare(b, "fr", { sensitivity: "base" });
      });
      const showHeaders = byType || keys.some((key) => key);

      html = keys
        .map((key) => {
          const members = groups.get(key);
          const title = byType ? TYPE_LABELS[key] || key : key || "Sans banque";
          const header = showHeaders
            ? accountGroupHeader(title, members.filter((a) => !a.excluded))
            : "";
          return `<section class="account-group">${header}<div class="list">${members
            .map(accountCard)
            .join("")}</div></section>`;
        })
        .join("");
    }

    if (!active.length) {
      html =
        '<div class="empty">Tous vos comptes sont clôturés. Créez un nouveau compte ou réactivez-en un ci-dessous.</div>';
    }

    if (archived.length) {
      html += `
        <details class="archived-section"${wasArchivedOpen ? " open" : ""}>
          <summary>Comptes clôturés (${archived.length})</summary>
          <div class="list">${archived.map(accountCard).join("")}</div>
        </details>`;
    }
    els.accountsList.innerHTML = html;
  }

  function sumByCurrency(accounts) {
    const totals = {};
    accounts.forEach((account) => {
      totals[account.currency] = (totals[account.currency] || 0) + account.balance;
    });
    return totals;
  }

  function accountOwed(account) {
    if (account.display_owed != null) return Math.max(0, Number(account.display_owed) || 0);
    if (account.owed != null) return Math.max(0, Number(account.owed) || 0);
    return Math.max(0, -(Number(account.balance) || 0));
  }

  function accountSummaryBuckets(accounts) {
    const buckets = {};
    const ensure = (currency) => {
      if (!buckets[currency]) {
        buckets[currency] = {
          liquidite: 0,
          epargne: 0,
          credit: 0,
          autre: 0,
          hasLiquidite: false,
          hasEpargne: false,
          hasCredit: false,
          hasAutre: false,
        };
      }
      return buckets[currency];
    };
    accounts.forEach((account) => {
      const currency = account.currency || "EUR";
      const row = ensure(currency);
      const balance = Number(account.balance) || 0;
      if (account.type === "courant") {
        row.liquidite += balance;
        row.hasLiquidite = true;
      } else if (account.type === "epargne" || account.type === "crypto") {
        row.epargne += balance;
        row.hasEpargne = true;
      } else if (account.type === "credit" || account.type === "pret") {
        row.credit += accountOwed(account);
        row.hasCredit = true;
      } else {
        row.autre += balance;
        row.hasAutre = true;
      }
    });
    Object.values(buckets).forEach((row) => {
      row.patrimoine = row.liquidite + row.epargne + row.autre - row.credit;
    });
    return buckets;
  }

  function accountGroupHeader(title, countedMembers) {
    const subtotal = Object.entries(sumByCurrency(countedMembers))
      .map(([currency, total]) => money(total, currency))
      .join(" · ");
    return `
      <div class="group-header">
        <h3 class="group-title">${escapeHtml(title)}</h3>
        <span class="group-subtotal">${subtotal}</span>
      </div>`;
  }

  function accountCard(account) {
    const meta = [TYPE_LABELS[account.type] || escapeHtml(account.type)];
    if (account.archived && account.bank_name) {
      // Closed accounts are not grouped by bank, so show it inline.
      meta.unshift(escapeHtml(account.bank_name));
    }
    let amountHtml;
    if (account.type === "credit") {
      const owed = account.display_owed ?? account.owed ?? 0;
      amountHtml = `<div class="item-amount expense">${money(owed, account.currency)}</div>`;
      if (account.credit_limit != null) {
        meta.push(
          `Dispo ${money(account.available, account.currency)} / plafond ${money(account.credit_limit, account.currency)}`
        );
      } else {
        meta.push(`Encours ${money(owed, account.currency)}`);
      }
    } else if (account.type === "pret") {
      const owed = account.display_owed ?? account.owed ?? 0;
      amountHtml = `<div class="item-amount expense">${money(owed, account.currency)}</div>`;
      if (account.linked_debts && account.linked_debts.length) {
        const first = account.linked_debts[0];
        meta.push(
          first.counterparty
            ? escapeHtml(first.counterparty)
            : `${account.linked_debts.length} dette${account.linked_debts.length > 1 ? "s" : ""} liée${account.linked_debts.length > 1 ? "s" : ""}`
        );
      } else {
        meta.push("Capital restant");
      }
    } else if (account.type === "crypto") {
      amountHtml = `<div class="item-amount">${money(account.balance, account.currency)}</div>`;
      const addrCount = Array.isArray(account.crypto_addresses)
        ? account.crypto_addresses.length
        : 0;
      meta.push(
        addrCount === 0
          ? "Aucune adresse"
          : `${addrCount} adresse${addrCount > 1 ? "s" : ""}`
      );
    } else {
      amountHtml = `<div class="item-amount${account.balance < 0 ? " expense" : ""}">${money(account.balance, account.currency)}</div>`;
      if (account.overdraft_limit > 0) {
        meta.push(`Découvert ${money(account.overdraft_limit, account.currency)}`);
      }
      if (account.max_balance) {
        meta.push(`Plafond ${money(account.max_balance, account.currency)}`);
      }
    }
    if (account.notes) {
      meta.push(escapeHtml(account.notes));
    }
    const tags = [];
    if (account.excluded) {
      tags.push('<span class="tag" title="Ignoré dans les totaux, statistiques et budgets">Hors analyse</span>');
    }
    if (account.archived) {
      tags.push('<span class="tag muted">Clôturé</span>');
    }
    return `
      <article class="item account-card${account.archived ? " is-archived" : ""}" data-account-id="${account.id}" role="button" tabindex="0" aria-label="Ouvrir le compte ${escapeHtml(account.name)}" style="--account-color:${safeColor(account.color)}">
          <div>
          <p class="item-title">${escapeHtml(account.name)}${tags.join("")}</p>
          <p class="item-meta">${meta.join(" · ")}</p>
          </div>
        ${amountHtml}
      </article>`;
  }

  function accountLabel(account) {
    return account.bank_name ? `${account.bank_name} · ${account.name}` : account.name;
  }

  function renderBankSuggestions() {
    const banks = [
      ...new Set(state.accounts.map((a) => a.bank_name).filter(Boolean)),
    ].sort((a, b) => a.localeCompare(b, "fr", { sensitivity: "base" }));
    $("bank-suggestions").innerHTML = banks
      .map((bank) => `<option value="${escapeHtml(bank)}"></option>`)
      .join("");
  }

  function primaryLinkedLoanDebt(account) {
    if (!account || !account.linked_debts || !account.linked_debts.length) {
      return null;
    }
    return (
      account.linked_debts.find(
        (debt) => debt.direction === "i_owe" && Number(debt.remaining_amount) > 0
      ) ||
      account.linked_debts.find((debt) => Number(debt.remaining_amount) > 0) ||
      account.linked_debts[0]
    );
  }

  function openAccountDialog(account) {
    $("account-dialog-title").textContent = account
      ? "Modifier le compte"
      : "Nouveau compte";
    $("account-id").value = account ? account.id : "";
    $("account-bank").value = account ? account.bank_name : "";
    $("account-name").value = account ? account.name : "";
    $("account-type").value = account ? account.type : "courant";
    $("account-currency").value = account ? account.currency : "EUR";
    $("account-initial-balance").value = account ? account.initial_balance : 0;
    $("account-color").value = account ? safeColor(account.color) : "#0f6b56";
    $("account-notes").value = account ? account.notes : "";
    $("account-overdraft").value = account ? account.overdraft_limit : 0;
    $("account-max-balance").value =
      account && account.max_balance != null ? account.max_balance : "";
    $("account-excluded").checked = account ? account.excluded : false;
    const linked = account ? primaryLinkedLoanDebt(account) : null;
    $("account-loan-counterparty").value = linked ? linked.counterparty || "" : "";
    $("account-loan-principal").value = linked
      ? linked.original_amount
      : account && account.type === "pret"
        ? Math.abs(Number(account.initial_balance) || 0) || ""
        : "";
    $("account-loan-due").value = linked && linked.due_date ? linked.due_date : "";
    $("account-loan-monthly").value =
      linked && linked.monthly_payment != null ? linked.monthly_payment : "";
    $("account-loan-duration").value =
      linked && linked.duration_months != null ? linked.duration_months : "";
    $("account-loan-insurance").value =
      linked && linked.insurance_monthly != null ? linked.insurance_monthly : "0";
    $("account-loan-first").value =
      linked && linked.first_payment != null ? linked.first_payment : "";
    $("account-loan-start").value =
      linked && linked.start_date ? linked.start_date : todayIso();
    const keepPay = linked && linked.payment_account_id ? [linked.payment_account_id] : [];
    const payAccounts = usableAccounts(keepPay).filter(
      (entry) => !account || entry.id !== account.id
    );
    $("account-loan-payment-account").innerHTML =
      '<option value="">Aucun</option>' + accountOptionsHtml(payAccounts);
    $("account-loan-payment-account").value =
      linked && linked.payment_account_id ? String(linked.payment_account_id) : "";
    const creditMode =
      account && account.type === "credit" && account.credit_mode === "differe"
        ? "differe"
        : "renouvelable";
    const modeRadio = document.querySelector(
      `input[name="account-credit-mode"][value="${creditMode}"]`
    );
    if (modeRadio) modeRadio.checked = true;
    const cardPayKeep =
      account && account.card_payment_account_id ? [account.card_payment_account_id] : [];
    const cardPayAccounts = usableAccounts(cardPayKeep).filter(
      (entry) =>
        (!account || entry.id !== account.id) &&
        (entry.type === "courant" || cardPayKeep.includes(entry.id))
    );
    $("account-card-payment-account").innerHTML = accountOptionsHtml(
      cardPayAccounts.length ? cardPayAccounts : usableAccounts(cardPayKeep)
    );
    $("account-card-payment-account").value =
      account && account.card_payment_account_id
        ? String(account.card_payment_account_id)
        : $("account-card-payment-account").options[0]
          ? $("account-card-payment-account").options[0].value
          : "";
    $("account-card-settle-day").value =
      account && account.card_settle_day != null ? account.card_settle_day : 5;
    const revolvingDebt =
      account &&
      account.type === "credit" &&
      account.credit_mode !== "differe"
        ? primaryLinkedLoanDebt(account)
        : null;
    $("account-credit-plafond").value =
      account && account.max_balance != null
        ? account.max_balance
        : account && account.credit_limit != null
          ? account.credit_limit
          : "";
    $("account-credit-monthly").value =
      revolvingDebt && revolvingDebt.monthly_payment != null
        ? revolvingDebt.monthly_payment
        : "";
    $("account-credit-insurance").value =
      revolvingDebt && revolvingDebt.insurance_monthly != null
        ? revolvingDebt.insurance_monthly
        : "0";
    $("account-credit-taeg").value =
      revolvingDebt && revolvingDebt.annual_rate != null
        ? revolvingDebt.annual_rate
        : "";
    $("account-credit-start").value =
      revolvingDebt && revolvingDebt.start_date
        ? revolvingDebt.start_date
        : todayIso();
    $("account-credit-first").value =
      revolvingDebt && revolvingDebt.first_payment != null
        ? revolvingDebt.first_payment
        : "";
    updateAccountFormForType();
    // Show the advanced options right away when any of them is in use.
    $("account-advanced").open = Boolean(
      (account &&
        (account.overdraft_limit > 0 ||
          (account.type !== "credit" && account.max_balance != null) ||
          account.excluded)) ||
        $("account-type").value === "credit"
    );
    els.accountDialog.showModal();
  }

  // ----------------------------------------------------------- account page

  function detailAccount() {
    return state.accounts.find((entry) => entry.id === state.accountDetail.id);
  }

  function showAccountsOverview() {
    $("accounts-overview").hidden = false;
    $("account-detail").hidden = true;
    updateAccountAddFab();
  }

  function showAccountMain() {
    state.accountDetail.forecastOpen = false;
    state.accountDetail.goalsOpen = false;
    $("account-main").hidden = false;
    $("account-goals").hidden = true;
    if (els.accountForecastDialog?.open) els.accountForecastDialog.close();
    updateAccountAddFab();
  }

  function closeAccountDetail() {
    clearAccountSelection({ render: false });
    state.accountDetail.id = null;
    state.accountDetail.forecast = null;
    showAccountMain();
    showAccountsOverview();
  }

  async function openAccountDetail(id) {
    const detail = state.accountDetail;
    Object.assign(detail, {
      id,
      month: currentMonth(),
      q: "",
      reconciled: "",
      date_from: "",
      date_to: "",
      transactions: [],
      dayBalances: {},
      total: 0,
      hasMore: false,
      forecast: null,
      forecastOpen: false,
      goalsOpen: false,
      selection: null,
    });
    $("ad-q").value = "";
    $("ad-reconciled").value = "";
    $("ad-from").value = "";
    $("ad-to").value = "";
    $("ad-facts-details").open = false;
    const upcomingFold = $("ad-upcoming-details");
    if (upcomingFold) upcomingFold.open = false;
    $("ad-filters-panel").hidden = true;
    $("ad-filters-btn").setAttribute("aria-expanded", "false");
    updateAccountBulkBar();
    updateAccountFiltersBadge();
    showAccountMain();
    $("accounts-overview").hidden = true;
    $("account-detail").hidden = false;
    window.scrollTo(0, 0);
    updateAccountAddFab();
    await runBusy(() => refreshAccountDetail(), { label: "Chargement du compte…" });
    updateAccountAddFab();
  }

  function accountGoalsForDetail() {
    const id = state.accountDetail.id;
    if (id == null) return [];
    return state.goals.filter((goal) => goal.account_id === id);
  }

  function renderAccountGoals() {
    const account = detailAccount();
    if (!account) return;
    const goals = accountGoalsForDetail();
    const cur = account.currency;
    const balance = Number(account.balance) || 0;
    $("ag-subtitle").textContent = `${accountLabel(account)} · solde ${money(balance, cur)}`;

    const totalTarget = goals.reduce((sum, goal) => sum + Number(goal.target_amount || 0), 0);
    if (!goals.length) {
      $("ag-split").innerHTML = "";
      $("ag-list").innerHTML =
        '<div class="empty">Aucun objectif lié à ce compte.</div>';
      return;
    }

    const segments = goals
      .map((goal) => {
        const share = totalTarget > 0 ? (goal.target_amount / totalTarget) * 100 : 0;
        const allocated = totalTarget > 0 ? balance * (goal.target_amount / totalTarget) : 0;
        return { goal, share, allocated };
      })
      .filter((entry) => entry.share > 0);

    const stack = segments
      .map(
        (entry) =>
          `<span class="goal-split-seg" style="width:${Math.max(entry.share, 1.5)}%;background:${safeColor(entry.goal.color)}" title="${escapeHtml(entry.goal.name)}"></span>`
      )
      .join("");

    $("ag-split").innerHTML = `
      <div class="summary-strip sch-summary">
        <div class="summary-item"><span>Solde</span><strong>${escapeHtml(money(balance, cur))}</strong></div>
        <div class="summary-item"><span>Cibles (${goals.length})</span><strong>${escapeHtml(money(totalTarget, cur))}</strong></div>
        <div class="summary-item"><span>Couverture</span><strong>${totalTarget > 0 ? Math.round((balance / totalTarget) * 100) : 0} %</strong></div>
      </div>
      <p class="item-meta" style="margin:0.65rem 0 0.35rem">Répartition des cibles</p>
      <div class="bar goal-split-bar">${stack}</div>
      <div class="goal-split-legend">
        ${segments
          .map(
            (entry) => `
          <div class="goal-split-item">
            <span>${dot(entry.goal.color)}${escapeHtml(entry.goal.name)}</span>
            <span>${escapeHtml(money(entry.goal.target_amount, cur))} · ${Math.round(entry.share)} % · part solde ${escapeHtml(money(entry.allocated, cur))}</span>
          </div>`
          )
          .join("")}
      </div>`;

    $("ag-list").innerHTML = goals
      .map((goal) => {
        const meta = [
          goal.deadline ? `Échéance ${formatDate(goal.deadline)}` : null,
          goal.reached ? "Atteint" : `Reste ${money(goal.remaining, goal.currency)}`,
          `${money(goal.current, goal.currency)} / ${money(goal.target_amount, goal.currency)}`,
        ].filter(Boolean);
        return `<article class="item tpl-item" data-goal-id="${goal.id}">
          <div>
            <p class="item-title">${escapeHtml(goal.name)}</p>
            <p class="item-meta">${meta.join(" · ")}</p>
            <div class="bar budget-bar" style="margin-top:0.4rem"><span style="width:${Math.max(goal.percent, goal.current > 0 ? 1.5 : 0)}%;background:${safeColor(goal.color)}"></span></div>
          </div>
          <div class="item-amount">${goal.percent}%</div>
          ${goalMenuHtml()}
        </article>`;
      })
      .join("");
  }

  async function openAccountGoals() {
    const id = state.accountDetail.id;
    if (id == null) return;
    state.accountDetail.goalsOpen = true;
    state.accountDetail.forecastOpen = false;
    state.goalsReturnToAccount = id;
    if (els.accountForecastDialog?.open) els.accountForecastDialog.close();
    $("account-main").hidden = true;
    $("account-goals").hidden = false;
    updateAccountAddFab();
    window.scrollTo(0, 0);
    state.goals = await api("api/goals");
    renderAccountGoals();
  }

  async function refreshAccountGoalsIfOpen() {
    if (!state.accountDetail.goalsOpen || state.accountDetail.id == null) return;
    state.goals = await api("api/goals");
    const accounts = await api("api/accounts");
    state.accounts = accounts;
    renderAccountGoals();
  }

  function accountForecastWidth() {
    const width = $("af-forecast").clientWidth || SVG_NS_W;
    return Math.max(300, Math.min(SVG_NS_W, Math.round(width)));
  }

  function renderAccountForecast() {
    const detail = state.accountDetail;
    const data = detail.forecast;
    const account = detailAccount();
    if (!data || !account) return;
    $("af-subtitle").textContent = `${accountLabel(account)} · 6 mois · échéances et budgets`;
    const cur = data.currency;
    const delta = data.end_balance - data.start_balance;
    const deltaClass = delta >= 0 ? "income" : "expense";
    const width = accountForecastWidth();
    detail.chartWidth = width;
    const budgetNote = data.budget_outgoing
      ? `<div class="summary-item"><span>Budgets projetés</span><strong class="expense">−${escapeHtml(money(data.budget_outgoing, cur))}</strong></div>`
      : "";
    $("af-forecast").innerHTML = `
      <div class="summary-strip sch-summary">
        <div class="summary-item"><span>Solde actuel</span><strong>${escapeHtml(money(data.start_balance, cur))}</strong></div>
        <div class="summary-item"><span>Prévu au ${escapeHtml(formatDate(data.date_to))}</span><strong class="${deltaClass}">${escapeHtml(money(data.end_balance, cur))}</strong><small>${delta >= 0 ? "+" : ""}${escapeHtml(money(delta, cur))}</small></div>
        <div class="summary-item"><span>Point le plus bas</span><strong class="${data.min_balance < 0 ? "expense" : ""}">${escapeHtml(money(data.min_balance, cur))}</strong></div>
        <div class="summary-item"><span>Échéances (${data.count})</span><strong class="income">+${escapeHtml(money(data.incoming, cur))}</strong><small class="expense">−${escapeHtml(money(data.outgoing, cur))}</small></div>
        ${budgetNote}
      </div>
      ${statsBalanceHtml(data.series, cur, width, "af")}`;
  }

  async function loadAccountForecast() {
    const detail = state.accountDetail;
    if (detail.id == null) return;
    const request = ++detail.forecastRequest;
    const data = await api(`api/accounts/${detail.id}/forecast`);
    if (request !== detail.forecastRequest) return;
    detail.forecast = data;
    renderAccountForecast();
  }

  async function openAccountForecast() {
    if (state.accountDetail.id == null) return;
    state.accountDetail.forecastOpen = true;
    $("af-forecast").innerHTML = '<div class="empty">Chargement…</div>';
    els.accountForecastDialog.showModal();
    await loadAccountForecast();
  }

  async function refreshAccountDetail() {
    const detail = state.accountDetail;
    if (detail.id === null) return;
    const account = detailAccount();
    if (!account) {
      closeAccountDetail();
      return;
    }
    renderAccountHeader(account);
    const tasks = [loadAccountTransactions(true), loadAccountUpcoming()];
    if (account.type !== "pret") tasks.unshift(loadAccountSummary());
    await Promise.all(tasks);
  }

  function accountGaugeHtml(account) {
    const parts = [];
    if (account.type === "credit" && account.credit_limit != null) {
      const percent = account.utilization_percent ?? 0;
      const status = percent > 100 ? "over" : percent >= 80 ? "warning" : "ok";
      parts.push(`
        <div class="gauge">
          <div class="bar budget-bar"><span style="width:${Math.min(100, percent)}%;background:${STATUS_COLORS[status]}"></span></div>
          <p class="item-meta">Encours ${money(account.owed, account.currency)} · disponible ${money(account.available, account.currency)} sur ${money(account.credit_limit, account.currency)}</p>
        </div>`);
      return parts.join("");
    }
    if (account.type === "pret" && account.linked_debts && account.linked_debts.length) {
      const original = account.linked_debts.reduce(
        (sum, debt) => sum + Number(debt.original_amount || 0),
        0
      );
      const remaining = account.linked_remaining || 0;
      const paid = Math.max(0, original - remaining);
      const percent = original > 0 ? Math.min(100, (paid / original) * 100) : 0;
      parts.push(`
        <div class="gauge">
          <div class="bar budget-bar"><span style="width:${Math.max(percent, paid > 0 ? 1.5 : 0)}%;background:${STATUS_COLORS.ok}"></span></div>
          <p class="item-meta">${Math.round(percent)} % remboursé · reste ${money(remaining, account.currency)}</p>
        </div>`);
      return parts.join("");
    }
    if (account.max_balance) {
      const percent = Math.max(0, (account.balance / account.max_balance) * 100);
      const status = percent >= 100 ? "over" : percent >= 90 ? "warning" : "ok";
      parts.push(`
        <div class="gauge">
          <div class="bar budget-bar"><span style="width:${Math.min(100, percent)}%;background:${STATUS_COLORS[status]}"></span></div>
          <p class="item-meta">${Math.round(percent)} % du montant maximum (${money(account.max_balance, account.currency)})</p>
        </div>`);
    }
    if (account.balance < 0) {
      if (account.overdraft_limit > 0) {
        const used = -account.balance;
        const percent = (used / account.overdraft_limit) * 100;
        const status = percent > 100 ? "over" : percent >= 80 ? "warning" : "ok";
        parts.push(`
        <div class="gauge">
          <div class="bar budget-bar"><span style="width:${Math.min(100, percent)}%;background:${STATUS_COLORS[status]}"></span></div>
          <p class="item-meta">Découvert utilisé : ${money(used, account.currency)} sur ${money(account.overdraft_limit, account.currency)}${
            percent > 100 ? " (dépassé)" : ""
            }</p>
        </div>`);
      } else if (account.type !== "credit" && account.type !== "pret") {
        parts.push('<p class="item-meta">Solde négatif (aucun découvert autorisé).</p>');
      }
    }
    return parts.join("");
  }

  function formatCryptoAmount(amount) {
    const value = Number(amount) || 0;
    if (value === 0) return "0";
    if (Math.abs(value) >= 1) {
      return value.toLocaleString("fr-FR", {
        maximumFractionDigits: 8,
      });
    }
    return value.toLocaleString("fr-FR", {
      maximumSignificantDigits: 8,
    });
  }

  function truncateAddress(address) {
    const text = String(address || "");
    if (text.length <= 16) return text;
    return `${text.slice(0, 8)}…${text.slice(-6)}`;
  }

  function cryptoSyncedMeta(syncedAt) {
    if (!syncedAt) return "Jamais actualisé";
    const day = formatDate(String(syncedAt).slice(0, 10));
    const time =
      String(syncedAt).length > 10
        ? ` · ${escapeHtml(String(syncedAt).slice(11, 16))} UTC`
        : "";
    return `Dernière maj. ${day}${time}`;
  }

  function renderCryptoAddresses(account) {
    const node = $("ad-crypto-addresses");
    if (!node) return;
    if (account.type !== "crypto") {
      node.hidden = true;
      node.innerHTML = "";
      return;
    }
    const addresses = Array.isArray(account.crypto_addresses)
      ? account.crypto_addresses
      : [];
    const rows =
      addresses.length === 0
        ? `<p class="empty">Aucune adresse. Ajoutez une adresse publique pour suivre le solde.</p>`
        : addresses
            .map((entry) => {
              const chainLabel =
                CRYPTO_CHAIN_LABELS[entry.chain] || escapeHtml(entry.chain || "—");
              const title = entry.label
                ? escapeHtml(entry.label)
                : escapeHtml(truncateAddress(entry.address));
              const meta = [
                chainLabel,
                entry.label ? escapeHtml(truncateAddress(entry.address)) : null,
                cryptoSyncedMeta(entry.synced_at),
              ]
                .filter(Boolean)
                .join(" · ");
              return `<article class="item" data-crypto-address-id="${entry.id}">
            <div>
              <p class="item-title">${title}</p>
              <p class="item-meta">${meta}</p>
            </div>
            <div class="item-side">
              <div class="item-amount">${money(entry.balance, account.currency)}</div>
              <div class="item-actions">
                <button class="btn ghost small" type="button" data-crypto-edit="${entry.id}">Modifier</button>
                <button class="btn ghost small danger" type="button" data-crypto-delete="${entry.id}">Supprimer</button>
              </div>
            </div>
          </article>`;
            })
            .join("");
    node.hidden = false;
    node.innerHTML = `
      <div class="panel-head" style="padding:0;margin-bottom:0.75rem">
        <h3 class="group-title">Adresses</h3>
        <button class="btn ghost small" id="ad-crypto-add" type="button" ${
          account.archived ? "disabled" : ""
        }>
          Ajouter une adresse
        </button>
      </div>
      <div class="list">${rows}</div>`;
    const addBtn = $("ad-crypto-add");
    if (addBtn) {
      addBtn.onclick = () => openCryptoAddressDialog(null);
    }
    node.querySelectorAll("[data-crypto-edit]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = Number(btn.getAttribute("data-crypto-edit"));
        const entry = addresses.find((row) => row.id === id);
        if (entry) openCryptoAddressDialog(entry);
      });
    });
    node.querySelectorAll("[data-crypto-delete]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = Number(btn.getAttribute("data-crypto-delete"));
        deleteCryptoAddress(account.id, id);
      });
    });
  }

  function renderCryptoHoldings(account) {
    const node = $("ad-crypto-holdings");
    if (!node) return;
    if (account.type !== "crypto") {
      node.hidden = true;
      node.innerHTML = "";
      return;
    }
    const holdings = Array.isArray(account.crypto_holdings)
      ? account.crypto_holdings
      : [];
    const addresses = Array.isArray(account.crypto_addresses)
      ? account.crypto_addresses
      : [];
    const syncedMeta = cryptoSyncedMeta(account.crypto_synced_at);
    const rows =
      holdings.length === 0
        ? `<p class="empty">${
            addresses.length
              ? "Aucun avoir. Actualisez le solde pour lire les chaînes."
              : "Ajoutez une adresse pour voir les avoirs."
          }</p>`
        : holdings
            .map((row) => {
              const value =
                row.value != null
                  ? money(row.value, account.currency)
                  : "—";
              return `<article class="item">
            <div>
              <p class="item-title">${escapeHtml(row.symbol || "?")}</p>
              <p class="item-meta">${escapeHtml(formatCryptoAmount(row.amount))}</p>
            </div>
            <div class="item-amount">${escapeHtml(value)}</div>
          </article>`;
            })
            .join("");
    node.hidden = false;
    node.innerHTML = `
      <div class="panel-head" style="padding:0;margin-bottom:0.75rem">
        <h3 class="group-title">Avoirs du portefeuille</h3>
        <button class="btn ghost small" id="ad-crypto-refresh" type="button" ${
          !addresses.length || account.archived ? "disabled" : ""
        }>
          Actualiser le solde
        </button>
      </div>
      <p class="item-meta">${syncedMeta}</p>
      <div class="list">${rows}</div>`;
    const refreshBtn = $("ad-crypto-refresh");
    if (refreshBtn) {
      refreshBtn.onclick = () => refreshCryptoBalance(account.id);
    }
  }

  function openCryptoAddressDialog(entry) {
    const dialog = $("crypto-address-dialog");
    if (!dialog) return;
    $("crypto-address-dialog-title").textContent = entry
      ? "Modifier l’adresse"
      : "Ajouter une adresse";
    $("crypto-address-id").value = entry ? entry.id : "";
    $("crypto-address-label").value = entry ? entry.label || "" : "";
    $("crypto-address-chain").value = entry ? entry.chain : "bitcoin";
    $("crypto-address-value").value = entry ? entry.address : "";
    updateCryptoAddressDialogUi();
    dialog.showModal();
  }

  function updateCryptoAddressDialogUi() {
    const chain = $("crypto-address-chain")?.value || "bitcoin";
    const family = CRYPTO_CHAIN_FAMILY[chain] || "evm";
    const input = $("crypto-address-value");
    if (input) {
      input.placeholder = CRYPTO_ADDRESS_PLACEHOLDERS[family] || "Adresse publique";
    }
    const hint = $("crypto-address-hint");
    if (!hint) return;
    if (family === "bitcoin") {
      hint.textContent =
        "Watch-only : aucune clé privée. Solde BTC lu sur Bitcoin.";
    } else if (family === "solana") {
      hint.textContent =
        "Watch-only : aucune clé privée. Solde SOL + USDC / USDT.";
    } else if (chain === "ethereum") {
      hint.textContent =
        "Watch-only : ETH + USDT / USDC / DAI / WETH. Une adresse 0x… n’a pas le même solde selon la chaîne.";
    } else {
      hint.textContent =
        "Watch-only : natif + USDC / USDT. Choisissez la bonne chaîne pour cette adresse 0x….";
    }
  }

  async function refreshCryptoBalance(accountId) {
    try {
      await runBusy(async () => {
        const updated = await api(`api/accounts/${accountId}/crypto/refresh`, {
          method: "POST",
        });
        const index = state.accounts.findIndex((entry) => entry.id === accountId);
        if (index >= 0) state.accounts[index] = updated;
        else state.accounts.push(updated);
        showToast("Solde crypto actualisé", "ok");
        if (state.accountDetail.id === accountId) {
          renderAccountHeader(updated);
        }
        renderAccounts();
      });
    } catch (error) {
      showToast(error.message || "Actualisation impossible", "error");
    }
  }

  async function deleteCryptoAddress(accountId, addressId) {
    if (!confirm("Supprimer cette adresse du portefeuille ?")) return;
    try {
      await runBusy(async () => {
        await api(`api/accounts/${accountId}/crypto/addresses/${addressId}`, {
          method: "DELETE",
        });
        const updated = await api(`api/accounts/${accountId}`);
        const index = state.accounts.findIndex((entry) => entry.id === accountId);
        if (index >= 0) state.accounts[index] = updated;
        showToast("Adresse supprimée", "ok");
        if (state.accountDetail.id === accountId) {
          renderAccountHeader(updated);
        }
        renderAccounts();
      });
    } catch (error) {
      showToast(error.message || "Suppression impossible", "error");
    }
  }

  function renderLinkedDebts(account) {
    const node = $("ad-linked-debts");
    if (account.type !== "pret" || !account.linked_debts || !account.linked_debts.length) {
      node.hidden = true;
      node.innerHTML = "";
      return;
    }
    node.hidden = false;
    node.innerHTML =
      `<h3 class="group-title">Dettes liées</h3>` +
      account.linked_debts
        .map((debt) => {
          const meta = [
            debt.direction === "i_owe" ? "Je dois" : "On me doit",
            debt.counterparty ? escapeHtml(debt.counterparty) : null,
            debt.due_date ? `Échéance ${formatDate(debt.due_date)}` : null,
          ].filter(Boolean);
          return `<article class="item">
            <div>
              <p class="item-title">${escapeHtml(debt.name)}</p>
              <p class="item-meta">${meta.join(" · ")}</p>
          </div>
            <div class="item-amount expense">${money(debt.remaining_amount, debt.currency)}</div>
          </article>`;
        })
        .join("") +
      `<p class="hint">Utilisez Rembourser ci-dessus, ou Paramètres › Objectifs et dettes pour l’historique.</p>`;
  }

  function renderLoanSchedule(account) {
    const node = $("ad-loan-schedule");
    const debt = primaryLinkedLoanDebt(account);
    const isRevolving =
      account.type === "credit" && account.credit_mode === "renouvelable" && debt;
    if (isRevolving) {
      const currency = debt.currency || account.currency;
      const terms = [
        debt.monthly_payment != null
          ? ["Mensualité", money(debt.monthly_payment, currency)]
          : null,
        debt.annual_rate != null
          ? ["TAEG", `${Number(debt.annual_rate).toLocaleString("fr-FR", { maximumFractionDigits: 2 })} %`]
          : null,
        debt.insurance_monthly
          ? ["Assurance", `${money(debt.insurance_monthly, currency)} / mois`]
          : null,
        debt.first_payment != null &&
        debt.monthly_payment != null &&
        Number(debt.first_payment) !== Number(debt.monthly_payment)
          ? ["1ʳᵉ mensualité", money(debt.first_payment, currency)]
          : null,
        debt.start_date ? ["1ʳᵉ échéance", formatDate(debt.start_date)] : null,
        debt.estimated_end_date
          ? [
              "Fin estimée",
              `${formatDate(debt.estimated_end_date)}${
                debt.estimated_months
                  ? ` · ${debt.estimated_months} mois`
                  : ""
              }`,
            ]
          : null,
        debt.payment_account_name
          ? ["Prélèvement", escapeHtml(debt.payment_account_name)]
          : null,
      ].filter(Boolean);
      if (!terms.length) {
        node.hidden = true;
        node.innerHTML = "";
        return;
      }
      const next = debt.next_payment;
      const showInterest = next && Number(next.interest || 0) > 0;
      node.hidden = false;
      node.innerHTML =
        `<h3 class="group-title">Crédit renouvelable</h3>` +
        (next
          ? `<div class="summary-strip loan-next-strip">
        <div class="summary-item"><span>Prochain paiement</span><strong class="expense">${money(next.total, currency)}</strong></div>
        <div class="summary-item"><span>Capital</span><strong>${money(next.principal, currency)}</strong></div>
        ${
          showInterest
            ? `<div class="summary-item"><span>Intérêts</span><strong>${money(next.interest, currency)}</strong></div>`
            : ""
        }
        <div class="summary-item"><span>Assurance</span><strong>${money(next.insurance || 0, currency)}</strong></div>
      </div>`
          : "") +
        `<dl class="loan-terms">${terms
          .map(
            ([label, value]) =>
              `<div><dt>${escapeHtml(label)}</dt><dd>${value}</dd></div>`
          )
          .join("")}</dl>` +
        `<p class="hint">Le plafond reste la réserve ; l’encours suit les achats et remboursements. Fin estimée si vous maintenez la mensualité sur l’encours actuel${
          debt.annual_rate != null
            ? " (intérêts ≈ encours × TAEG/12)"
            : ""
        }.</p>`;
      return;
    }
    if (
      account.type !== "pret" ||
      !debt ||
      !debt.next_payment ||
      !debt.schedule ||
      !debt.schedule.length
    ) {
      node.hidden = true;
      node.innerHTML = "";
      return;
    }
    const currency = debt.currency || account.currency;
    const next = debt.next_payment;
    const preview = debt.schedule.slice(0, 6);
    const cost = debt.cost_estimate;
    const nextDate =
      debt.schedule[0] && debt.schedule[0].date
        ? formatDate(debt.schedule[0].date)
        : null;
    const terms = [
      debt.monthly_payment != null
        ? ["Mensualité", money(debt.monthly_payment, currency)]
        : null,
      debt.duration_months
        ? [
            "Durée",
            `${debt.duration_months} mois · ${next.months_left} restant${
              next.months_left > 1 ? "s" : ""
            }`,
          ]
        : null,
      debt.insurance_monthly
        ? ["Assurance", `${money(debt.insurance_monthly, currency)} / mois`]
        : null,
      debt.first_payment != null &&
      debt.monthly_payment != null &&
      Number(debt.first_payment) !== Number(debt.monthly_payment)
        ? ["1ʳᵉ échéance", money(debt.first_payment, currency)]
        : null,
    ].filter(Boolean);
    node.hidden = false;
    node.innerHTML =
      `<h3 class="group-title">Prochaine échéance</h3>` +
      (nextDate ? `<p class="item-meta">${escapeHtml(nextDate)}</p>` : "") +
      `<div class="summary-strip loan-next-strip">
        <div class="summary-item"><span>Total</span><strong class="expense">${money(next.total, currency)}</strong></div>
        <div class="summary-item"><span>Capital</span><strong>${money(next.principal, currency)}</strong></div>
        <div class="summary-item"><span>Intérêts</span><strong>${money(next.interest, currency)}</strong></div>
        <div class="summary-item"><span>Assurance</span><strong>${money(next.insurance || 0, currency)}</strong></div>
      </div>` +
      (terms.length
        ? `<dl class="loan-terms">${terms
      .map(
              ([label, value]) =>
                `<div><dt>${escapeHtml(label)}</dt><dd>${value}</dd></div>`
            )
            .join("")}</dl>`
        : "") +
      (cost
        ? `<p class="hint">Coût total estimé (intérêts + assurance) : ${money(
            cost.cost_total,
            currency
          )}.</p>`
        : "") +
      `<h3 class="group-title schedule-preview-title">Échéances à venir</h3>` +
      `<div class="schedule-table">` +
      `<div class="schedule-row schedule-head">
        <span>Date</span>
        <span>Total</span>
        <span>Capital</span>
        <span>Intérêts</span>
      </div>` +
      preview
        .map((row) => {
          const label = row.date ? formatDate(row.date) : `#${row.n}`;
          return `<div class="schedule-row">
            <span>${escapeHtml(label)}</span>
            <span>${money(row.total, currency)}</span>
            <span>${money(row.principal, currency)}</span>
            <span class="muted">${money(row.interest, currency)}</span>
          </div>`;
        })
        .join("") +
      (debt.schedule.length > preview.length
        ? `<p class="hint">… ${debt.schedule.length - preview.length} échéance(s) suivante(s)</p>`
        : "") +
      `</div>`;
  }

  function renderAccountHeader(account) {
    $("ad-title").innerHTML = `${dot(account.color)}${escapeHtml(account.name)}`;
    const subtitle = [
      account.bank_name ? escapeHtml(account.bank_name) : "",
      TYPE_LABELS[account.type] || escapeHtml(account.type),
      escapeHtml(account.currency),
    ].filter(Boolean);
    $("ad-subtitle").innerHTML = subtitle.join(" · ");

    if (account.type === "credit") {
      const owed = account.display_owed ?? account.owed ?? 0;
      $("ad-balance").innerHTML = `
        <span class="muted">Encours</span>
        <strong class="expense">${money(owed, account.currency)}</strong>`;
    } else if (account.type === "pret") {
      const owed = account.display_owed ?? account.owed ?? 0;
      $("ad-balance").innerHTML = `
        <span class="muted">Capital restant</span>
        <strong class="expense">${money(owed, account.currency)}</strong>`;
    } else {
      $("ad-balance").innerHTML = `
        <span class="muted">Solde actuel</span>
        <strong class="${account.balance < 0 ? "expense" : ""}">${money(account.balance, account.currency)}</strong>`;
    }
    $("ad-gauge").innerHTML = accountGaugeHtml(account);
    $("ad-month-panel").hidden =
      account.type === "pret" ||
      account.type === "credit" ||
      account.type === "crypto";
    $("ad-goal").hidden = account.type !== "epargne";
    $("ad-budgets").hidden = account.type !== "courant";
    if ($("ad-forecast")) {
      $("ad-forecast").hidden = account.type === "crypto";
    }
    if ($("ad-stats")) {
      $("ad-stats").hidden = account.type === "crypto";
    }
    if ($("ad-scheduled")) {
      $("ad-scheduled").hidden = account.type === "crypto";
    }
    const loanActions = $("ad-loan-actions");
    const repayDebt = primaryLinkedLoanDebt(account);
    const isRevolvingCard =
      account.type === "credit" && account.credit_mode === "renouvelable";
    const loanLike = account.type === "pret" || isRevolvingCard;
    const canRepay =
      loanLike &&
      !account.archived &&
      repayDebt &&
      Number(repayDebt.remaining_amount) > 0;
    const canSchedule =
      loanLike &&
      !account.archived &&
      repayDebt &&
      (account.type === "pret"
        ? Number(repayDebt.remaining_amount) > 0
        : Number(repayDebt.monthly_payment) > 0);
    const isLinked = Boolean(repayDebt && repayDebt.scheduled_payment_id);
    loanActions.hidden = !canRepay && !canSchedule;
    $("ad-repay").disabled = !canRepay;
    $("ad-repay").hidden = !canRepay;
    $("ad-schedule-loan").hidden = !canSchedule;
    $("ad-schedule-loan").classList.toggle("is-scheduled", isLinked);
    $("ad-schedule-loan-check").hidden = !isLinked;
    $("ad-link-scheduled").hidden = true;
    $("ad-link-scheduled").dataset.debtId = repayDebt ? String(repayDebt.id) : "";
    if (canSchedule && !isLinked && account.type === "pret") {
      // Show Rapprocher when orphan scheduled payments may exist (resolved on click).
      $("ad-link-scheduled").hidden = false;
    }
    const cardActions = $("ad-card-actions");
    const canScheduleCard =
      account.type === "credit" &&
      account.credit_mode === "differe" &&
      !account.archived &&
      account.card_payment_account_id;
    const cardLinked = Boolean(account.card_settle_scheduled);
    cardActions.hidden = !canScheduleCard;
    $("ad-schedule-card").classList.toggle("is-scheduled", cardLinked);
    $("ad-schedule-card-check").hidden = !cardLinked;
    renderLoanSchedule(account);
    renderLinkedDebts(account);
    renderCryptoAddresses(account);
    renderCryptoHoldings(account);

    const state_ = [account.archived ? "Clôturé" : "Actif"];
    if (account.excluded) state_.push("Hors analyse");
    const facts = [
      ["Banque", account.bank_name ? escapeHtml(account.bank_name) : "—"],
      ["Type", TYPE_LABELS[account.type] || escapeHtml(account.type)],
      ["Devise", escapeHtml(account.currency)],
    ];
    if (account.type !== "crypto") {
      facts.push([
        "Solde initial",
        money(account.initial_balance, account.currency),
      ]);
    }
    if (account.type === "crypto") {
      const addrCount = Array.isArray(account.crypto_addresses)
        ? account.crypto_addresses.length
        : 0;
      facts.push([
        "Adresses",
        addrCount === 0
          ? "Aucune"
          : `${addrCount} adresse${addrCount > 1 ? "s" : ""}`,
      ]);
      facts.push([
        "Dernière maj.",
        account.crypto_synced_at
          ? escapeHtml(
              String(account.crypto_synced_at).replace("T", " ").replace("Z", " UTC")
            )
          : "Jamais",
      ]);
    } else if (account.type === "credit") {
      facts.push([
        "Mode",
        account.credit_mode === "differe" ? "Débit différé" : "Crédit renouvelable",
      ]);
      facts.push([
        "Plafond",
        account.credit_limit != null
          ? money(account.credit_limit, account.currency)
          : "Aucun",
      ]);
      if (account.available != null) {
        facts.push(["Disponible", money(account.available, account.currency)]);
      }
      if (account.credit_mode === "differe") {
        facts.push([
          "Prélèvement",
          account.card_settle_day
            ? `le ${account.card_settle_day}${
                account.card_payment_account_name
                  ? ` · ${escapeHtml(account.card_payment_account_name)}`
                  : ""
              }`
            : "—",
        ]);
      } else {
        const revolving = primaryLinkedLoanDebt(account);
        if (revolving && revolving.monthly_payment != null) {
          facts.push([
            "Mensualité",
            money(revolving.monthly_payment, account.currency),
          ]);
        }
        if (revolving && revolving.annual_rate != null) {
          facts.push([
            "TAEG",
            `${Number(revolving.annual_rate).toLocaleString("fr-FR", {
              maximumFractionDigits: 2,
            })} %`,
          ]);
        }
        if (revolving && revolving.estimated_end_date) {
          facts.push([
            "Fin estimée",
            `${formatDate(revolving.estimated_end_date)}${
              revolving.estimated_months
                ? ` · ${revolving.estimated_months} mois`
                : ""
            }`,
          ]);
        }
        if (account.card_payment_account_name) {
          facts.push([
            "Prélèvement",
            escapeHtml(account.card_payment_account_name),
          ]);
        }
      }
    } else if (account.type === "pret") {
      facts.push([
        "Capital restant (écritures)",
        money(account.owed || 0, account.currency),
      ]);
      if (account.linked_debts && account.linked_debts.length) {
        facts.push([
          "Capital restant (dettes liées)",
          money(account.linked_remaining, account.currency),
        ]);
      }
    } else if (account.type !== "crypto") {
      facts.push([
        "Découvert autorisé",
        account.overdraft_limit > 0
          ? money(account.overdraft_limit, account.currency)
          : "Aucun",
      ]);
      facts.push([
        "Montant maximum",
        account.max_balance ? money(account.max_balance, account.currency) : "Aucun",
      ]);
    }
    facts.push(["État", state_.join(" · ")]);
    facts.push([
      "Créé le",
      account.created_at ? formatDate(account.created_at.slice(0, 10)) : "—",
    ]);
    if (account.notes) facts.push(["Notes", escapeHtml(account.notes)]);
    $("ad-facts").innerHTML = facts
      .map(([label, value]) => `<div><dt>${label}</dt><dd>${value}</dd></div>`)
      .join("");

    $("ad-archive").textContent = account.archived ? "Réactiver" : "Clôturer";
    const addButton = $("ad-add");
    const addFab = $("ad-add-fab");
    const cryptoLocked = account.type === "crypto";
    const addTitle = cryptoLocked
      ? "Compte crypto en lecture seule (pas d’écritures locales)"
      : account.archived
        ? "Compte clôturé : réactivez-le pour ajouter une transaction"
        : "Ajouter une transaction";
    addButton.disabled = account.archived || cryptoLocked;
    addButton.hidden = cryptoLocked;
    addButton.title = addTitle;
    if (addFab) {
      addFab.disabled = account.archived || cryptoLocked;
      addFab.hidden = cryptoLocked;
      addFab.title = addTitle;
      addFab.setAttribute("aria-label", addTitle);
    }
  }

  function selectedCreditMode() {
    const checked = document.querySelector('input[name="account-credit-mode"]:checked');
    return checked ? checked.value : "renouvelable";
  }

  function updateAccountFormForType() {
    const type = $("account-type").value;
    const hint = $("account-type-hint");
    const overdraftField = $("account-overdraft-field");
    const maxLabel = $("account-max-balance-label");
    const maxField = $("account-max-balance-field");
    const loanFields = $("account-loan-fields");
    const creditFields = $("account-credit-fields");
    const cryptoFields = $("account-crypto-fields");
    const renouvFields = $("account-credit-renouvelable-fields");
    const differeFields = $("account-credit-differe-fields");
    const payField = $("account-card-payment-field");
    const initialField = $("account-initial-balance-field");
    const isLoan = type === "pret";
    const isCredit = type === "credit";
    const isCrypto = type === "crypto";
    const mode = selectedCreditMode();
    loanFields.hidden = !isLoan;
    creditFields.hidden = !isCredit;
    cryptoFields.hidden = !isCrypto;
    initialField.hidden = isLoan || isCrypto;
    $("account-loan-principal").required = isLoan;
    const needDiffere = isCredit && mode === "differe";
    const needRenouv = isCredit && mode === "renouvelable";
    payField.hidden = !isCredit;
    renouvFields.hidden = !needRenouv;
    differeFields.hidden = !needDiffere;
    $("account-card-payment-account").required = isCredit;
    $("account-card-settle-day").required = needDiffere;
    $("account-credit-plafond").required = needRenouv;
    $("account-credit-monthly").required = needRenouv;
    $("account-credit-start").required = needRenouv;
    if (maxField) {
      maxField.hidden = needRenouv || isCrypto;
    }
    if (isCredit) {
      hint.hidden = false;
      if (mode === "differe") {
        hint.textContent =
          "Débit différé : encours du mois prélevé en une fois sur le compte choisi. Plafond optionnel (limite de paiement).";
      } else {
        hint.textContent =
          "Crédit renouvelable : le plafond est la réserve. Mensualité et prélèvement comme un prêt (Planifier / Rembourser). TAEG optionnel pour découper les intérêts à Rembourser.";
      }
      overdraftField.hidden = true;
      maxLabel.textContent = "Plafond de la carte";
      $("account-advanced").open = true;
    } else if (isLoan) {
      hint.hidden = false;
      hint.textContent =
        "Saisissez la mensualité de votre échéancier banque. La dette liée est créée automatiquement.";
      overdraftField.hidden = true;
      maxLabel.textContent = "Montant maximum";
      if (maxField) maxField.hidden = false;
    } else if (isCrypto) {
      hint.hidden = false;
      hint.textContent =
        "Portefeuille crypto : ajoutez ensuite les adresses publiques depuis la fiche.";
      overdraftField.hidden = true;
      maxLabel.textContent = "Montant maximum";
    } else {
      hint.hidden = true;
      hint.textContent = "";
      overdraftField.hidden = false;
      maxLabel.textContent = "Montant maximum";
      if (maxField) maxField.hidden = false;
    }
  }

  function summaryDeltaHtml(current, previous, currency, options = {}) {
    const { invert = false } = options;
    const delta = Number(current) - Number(previous);
    if (Math.abs(delta) < 0.005) {
      return `<small class="summary-delta flat">= 0</small>`;
    }
    const improved = invert ? delta < 0 : delta > 0;
    const arrow = delta > 0 ? "↑" : "↓";
    const sign = delta > 0 ? "+" : "−";
    const cls = improved ? "up" : "down";
    return `<small class="summary-delta ${cls}">${arrow} ${sign}${money(
      Math.abs(delta),
      currency
    )}</small>`;
  }

  function summaryTransferDontHtml(amount, currency, { signed = false } = {}) {
    const value = Number(amount) || 0;
    if (Math.abs(value) < 0.005) return "";
    const shown = signed
      ? `${value > 0 ? "+" : ""}${money(value, currency)}`
      : money(value, currency);
    return `<small class="muted">dont virement interne ${escapeHtml(shown)}</small>`;
  }

  function accountOccurrenceImpact(item, accountId) {
    const amount = Number(item.amount) || 0;
    if (item.type === "transfer") {
      let net = 0;
      if (Number(item.account_id) === accountId) net -= amount;
      if (Number(item.to_account_id) === accountId) net += amount;
      return net;
    }
    if (Number(item.account_id) !== accountId) return 0;
    if (item.type === "income") return amount;
    if (item.type === "expense") return -amount;
    return Number(item.signed_amount) || 0;
  }

  function expandBudgetCategoryIds(selectedIds) {
    if (!selectedIds.length) return new Set();
    const selected = new Set(selectedIds.map(Number));
    const expanded = new Set(selected);
    state.categories.forEach((category) => {
      if (category.parent_id != null && selected.has(Number(category.parent_id))) {
        expanded.add(Number(category.id));
      }
    });
    return expanded;
  }

  function occurrenceCoversBudget(item, expanded, restrict) {
    if (!restrict) return true;
    const categoryId =
      item.category_id != null ? Number(item.category_id) : null;
    return categoryId != null && expanded.has(categoryId);
  }

  function accountLinkedBudgetResidual(budgets, accountId, occurrences) {
    let residual = 0;
    for (const budget of budgets) {
      if (Number(budget.account_id) !== accountId) continue;
      const selected = budget.category_ids || [];
      const restrict = selected.length > 0;
      const expanded = expandBudgetCategoryIds(selected);
      let covered = 0;
      for (const item of occurrences) {
        if (item.type !== "expense") continue;
        if (Number(item.account_id) !== accountId) continue;
        if (occurrenceCoversBudget(item, expanded, restrict)) {
          covered += Number(item.amount) || 0;
        }
      }
      const remaining = Math.max(0, Number(budget.remaining) || 0);
      residual += Math.max(0, remaining - covered);
    }
    return residual;
  }

  function summaryForecastHtml(
    currentBalance,
    upcomingNet,
    budgetResidual,
    currency
  ) {
    const projected = currentBalance + upcomingNet - budgetResidual;
    const lines = [];
    if (Math.abs(upcomingNet) >= 0.005) {
      lines.push(
        `<small class="muted">dont à venir ${upcomingNet > 0 ? "+" : ""}${escapeHtml(
          money(upcomingNet, currency)
        )}</small>`
      );
    }
    if (budgetResidual >= 0.005) {
      lines.push(
        `<small class="muted">dont budgets −${escapeHtml(
          money(budgetResidual, currency)
        )}</small>`
      );
    }
    return `<div class="summary-item"><span>Prévisionnel</span><strong class="${
      projected < 0 ? "expense" : ""
    }">${money(projected, currency)}</strong>${lines.join("")}</div>`;
  }

  async function loadAccountSummary() {
    const detail = state.accountDetail;
    const id = detail.id;
    $("ad-month-label").textContent = monthLabel(detail.month);
    const { from, to } = monthRange(detail.month);
    const [data, occurrences, budgets] = await Promise.all([
      api(`api/accounts/${id}/summary${queryString({ month: detail.month })}`),
      api(
        "api/scheduled/occurrences" +
          queryString({ date_from: from, date_to: to, include_late: "true" })
      ).catch(() => ({ items: [] })),
      api("api/budgets" + queryString({ month: detail.month })).catch(() => []),
    ]);
    if (detail.id !== id) return;
    const account = detailAccount();
    const currency = account ? account.currency : "EUR";
    const prev = data.previous || {
      income: 0,
      expense: 0,
      net: 0,
      transfer_in: 0,
      transfer_out: 0,
      transfer_net: 0,
      inflow: 0,
      outflow: 0,
      balance_delta: 0,
    };
    const transferIn = Number(data.transfer_in) || 0;
    const transferOut = Number(data.transfer_out) || 0;
    const transferNet = Number(data.transfer_net) || 0;
    const balanceDelta = Number(data.balance_delta) || 0;
    const inflow = Number(data.inflow) || 0;
    const outflow = Number(data.outflow) || 0;
    const prevDelta = Number(prev.balance_delta) || 0;
    const prevInflow = Number(prev.inflow) || 0;
    const prevOutflow = Number(prev.outflow) || 0;
    const occurrenceItems = occurrences.items || [];
    const upcomingNet = occurrenceItems
      .filter(
        (item) =>
          Number(item.account_id) === id || Number(item.to_account_id) === id
      )
      .reduce((sum, item) => sum + accountOccurrenceImpact(item, id), 0);
    const budgetResidual =
      account && account.type === "courant"
        ? accountLinkedBudgetResidual(budgets, id, occurrenceItems)
        : 0;
    const currentMonth = todayIso().slice(0, 7);
    const currentBalance = Number(account && account.balance) || 0;
    const showForecast =
      Math.abs(upcomingNet) >= 0.005 ||
      budgetResidual >= 0.005 ||
      detail.month >= currentMonth;
    const forecastCard = showForecast
      ? summaryForecastHtml(
          currentBalance,
          upcomingNet,
          budgetResidual,
          currency
        )
      : "";
    // Savings (and months with only transfers) : versements/retraits instead of empty cash P&L.
    const cashEmpty =
      Math.abs(Number(data.income) || 0) < 0.005 &&
      Math.abs(Number(data.expense) || 0) < 0.005;
    const hasFlow = inflow > 0.005 || outflow > 0.005;
    const savingsLayout =
      (account && account.type === "epargne") || (cashEmpty && hasFlow);
    if (savingsLayout) {
      $("ad-summary").innerHTML = `
      <div class="summary-item"><span>Versements</span><strong class="income">${money(
        inflow,
        currency
      )}</strong>${summaryDeltaHtml(inflow, prevInflow, currency)}
      ${summaryTransferDontHtml(transferIn, currency)}</div>
      <div class="summary-item"><span>Retraits</span><strong class="expense">${money(
        outflow,
        currency
      )}</strong>${summaryDeltaHtml(outflow, prevOutflow, currency, {
        invert: true,
      })}
      ${summaryTransferDontHtml(transferOut, currency)}</div>
      <div class="summary-item"><span>Résultat</span><strong class="${
        balanceDelta < 0 ? "expense" : "income"
      }">${balanceDelta > 0 ? "+" : ""}${money(
        balanceDelta,
        currency
      )}</strong>${summaryDeltaHtml(balanceDelta, prevDelta, currency)}
      ${summaryTransferDontHtml(transferNet, currency, { signed: true })}</div>
      ${forecastCard}`;
      return;
    }
    $("ad-summary").innerHTML = `
      <div class="summary-item"><span>Revenus</span><strong class="income">${money(
        inflow,
        currency
      )}</strong>${summaryDeltaHtml(inflow, prevInflow, currency)}
      ${summaryTransferDontHtml(transferIn, currency)}</div>
      <div class="summary-item"><span>Dépenses</span><strong class="expense">${money(
        outflow,
        currency
      )}</strong>${summaryDeltaHtml(outflow, prevOutflow, currency, {
        invert: true,
      })}
      ${summaryTransferDontHtml(transferOut, currency)}</div>
      <div class="summary-item"><span>Résultat</span><strong class="${
        balanceDelta < 0 ? "expense" : "income"
      }">${balanceDelta > 0 ? "+" : ""}${money(
        balanceDelta,
        currency
      )}</strong>${summaryDeltaHtml(balanceDelta, prevDelta, currency)}
      ${summaryTransferDontHtml(transferNet, currency, { signed: true })}</div>
      ${forecastCard}`;
  }

  async function loadAccountTransactions(reset = true) {
    const detail = state.accountDetail;
    const id = detail.id;
    const offset = reset ? 0 : detail.transactions.length;
    const account = detailAccount();
    const unscoped = account && account.type === "credit";
    const monthBounds = monthRange(detail.month);
    const dateFrom = detail.date_from || (unscoped ? "" : monthBounds.from);
    const dateTo = detail.date_to || (unscoped ? "" : monthBounds.to);
    const data = await api(
      "api/transactions" +
        queryString({
          account_id: id,
          q: detail.q,
          reconciled: detail.reconciled,
          date_from: dateFrom,
          date_to: dateTo,
          limit: PAGE_SIZE,
          offset,
        })
    );
    if (detail.id !== id) return;
    detail.transactions = reset ? data.items : [...detail.transactions, ...data.items];
    detail.dayBalances = reset
      ? { ...(data.day_balances || {}) }
      : { ...(detail.dayBalances || {}), ...(data.day_balances || {}) };
    detail.total = data.total;
    detail.hasMore = data.has_more;
    renderAccountTransactions();
  }

  function txDaySepHtml(date, dayTotal, dayBalance, currency) {
    const totalClass =
      dayTotal > 0 ? "income" : dayTotal < 0 ? "expense" : "";
    const totalText = `${dayTotal > 0 ? "+" : ""}${money(dayTotal, currency)}`;
    const balanceText =
      dayBalance == null
        ? ""
        : `<span class="tx-day-balance">Solde ${escapeHtml(
            money(dayBalance, currency)
          )}</span>`;
    return `<div class="tx-day-sep" data-date="${escapeHtml(date)}">
      <span class="tx-day-label">${escapeHtml(formatDateLong(date))}</span>
      <span class="tx-day-meta">
        <span class="tx-day-total ${totalClass}">${escapeHtml(totalText)}</span>
        ${balanceText}
      </span>
    </div>`;
  }

  function renderAccountTransactions() {
    const detail = state.accountDetail;
    const account = detailAccount();
    const currency = account ? account.currency : "EUR";
    const unscoped = account && account.type === "credit";
    const customDates = Boolean(detail.date_from || detail.date_to);
    const filtered = Boolean(detail.q || detail.reconciled || customDates);
    if (!detail.transactions.length) {
      $("ad-tx-list").innerHTML = `<div class="empty">${
        filtered
          ? "Aucune transaction ne correspond à ces filtres."
          : unscoped
            ? "Aucune transaction."
            : "Aucune transaction ce mois-ci."
      }</div>`;
      $("ad-count").textContent = "";
    } else {
      const parts = [];
      let currentDate = null;
      let dayTotal = 0;
      let dayStartIndex = 0;
      const flushDay = (endIndex) => {
        if (currentDate == null) return;
        const balance = (detail.dayBalances || {})[currentDate];
        const header = txDaySepHtml(currentDate, dayTotal, balance, currency);
        const rows = detail.transactions
          .slice(dayStartIndex, endIndex)
          .map((tx) => transactionItemHtml(tx, true, true))
          .join("");
        parts.push(header + rows);
      };
      detail.transactions.forEach((tx, index) => {
        if (tx.date !== currentDate) {
          flushDay(index);
          currentDate = tx.date;
          dayTotal = 0;
          dayStartIndex = index;
        }
        dayTotal += Number(tx.amount) || 0;
      });
      flushDay(detail.transactions.length);
      $("ad-tx-list").innerHTML = parts.join("");
      $("ad-count").textContent = `${detail.total} transaction${detail.total > 1 ? "s" : ""}${
        filtered ? " (filtrées)" : ""
      }`;
    }
    $("ad-load-more").hidden = !detail.hasMore;
    pruneAccountSelection();
    updateAccountBulkBar();
  }

  function clearAccountSelection(options = {}) {
    const { render = true } = options;
    state.accountDetail.selection = null;
    updateAccountBulkBar();
    if (render && state.accountDetail.id) renderAccountTransactions();
  }

  function pruneAccountSelection() {
    const sel = state.accountDetail.selection;
    if (!sel) return;
    const visible = new Set(state.accountDetail.transactions.map((tx) => tx.id));
    for (const id of [...sel]) {
      if (!visible.has(id)) sel.delete(id);
    }
    if (sel.size === 0) state.accountDetail.selection = null;
  }

  function enterAccountSelection(id) {
    state.accountDetail.selection = new Set([id]);
    updateAccountBulkBar();
    renderAccountTransactions();
  }

  function toggleAccountSelection(id) {
    const sel = state.accountDetail.selection;
    if (!sel) return;
    if (sel.has(id)) sel.delete(id);
    else sel.add(id);
    if (sel.size === 0) {
      clearAccountSelection();
      return;
    }
    updateAccountBulkBar();
    renderAccountTransactions();
  }

  function selectAllAccountTransactions() {
    const txs = state.accountDetail.transactions;
    if (!txs.length) return;
    state.accountDetail.selection = new Set(txs.map((tx) => tx.id));
    updateAccountBulkBar();
    renderAccountTransactions();
  }

  function deselectAllAccountTransactions() {
    if (!state.accountDetail.selection) return;
    clearAccountSelection();
  }

  function updateAccountBulkBar() {
    const sel = state.accountDetail.selection;
    const bar = $("ad-bulk-bar");
    const list = $("ad-tx-list");
    if (!bar || !list) return;
    if (!sel) {
      bar.hidden = true;
      list.classList.remove("is-selecting");
      return;
    }
    bar.hidden = false;
    list.classList.add("is-selecting");
    const n = sel.size;
    const loaded = state.accountDetail.transactions.length;
    $("ad-bulk-count").textContent =
      n <= 1 ? `${n} sélectionnée` : `${n} sélectionnées`;
    const selectAllBtn = $("ad-bulk-select-all");
    if (selectAllBtn) {
      selectAllBtn.disabled = loaded === 0 || n >= loaded;
    }
  }

  function selectedAccountTransactions() {
    const sel = state.accountDetail.selection;
    if (!sel) return [];
    return state.accountDetail.transactions.filter((tx) => sel.has(tx.id));
  }

  function updateAccountFiltersBadge() {
    const detail = state.accountDetail;
    const count = [detail.reconciled, detail.date_from, detail.date_to].filter(
      Boolean
    ).length;
    const badge = $("ad-filters-badge");
    badge.textContent = String(count);
    badge.hidden = count === 0;
    $("ad-filters-btn").classList.toggle("has-filters", count > 0);
  }

  function applyAccountFilters() {
    const detail = state.accountDetail;
    detail.q = $("ad-q").value.trim();
    detail.reconciled = $("ad-reconciled").value;
    detail.date_from = $("ad-from").value;
    detail.date_to = $("ad-to").value;
    clearAccountSelection({ render: false });
    updateAccountFiltersBadge();
    loadAccountTransactions(true).catch(reportError);
  }

  async function toggleAccountArchive(account) {
    const archive = !account.archived;
    try {
      await api(`api/accounts/${account.id}`, {
        method: "PUT",
        body: JSON.stringify({ archived: archive }),
      });
      showToast(archive ? "Compte clôturé" : "Compte réactivé");
      await refreshAll();
    } catch (error) {
      reportError(error);
    }
  }

  async function deleteAccountWithConfirm(account) {
    if (
      !confirm(`Supprimer le compte « ${account.name} » et toutes ses transactions ?`)
    ) {
      return;
    }
    try {
      await api(`api/accounts/${account.id}`, { method: "DELETE" });
      showToast("Compte supprimé", "ok");
      if (state.accountDetail.id === account.id) closeAccountDetail();
      await refreshAll();
    } catch (error) {
      reportError(error);
    }
  }

  // ------------------------------------------------------------ transactions

  function transactionItemHtml(tx, withActions, forAccountDetail = false) {
    const isTransfer = tx.type === "transfer";
        const positive = tx.amount >= 0;
    const title = isTransfer
      ? tx.description || "Virement"
      : tx.description || tx.category || "Sans libellé";

    let accountPart;
    if (isTransfer) {
      const peer = tx.peer_account_name || "?";
      accountPart = positive
        ? `${escapeHtml(peer)} → ${escapeHtml(tx.account_name)}`
        : `${escapeHtml(tx.account_name)} → ${escapeHtml(peer)}`;
    } else {
      accountPart = escapeHtml(tx.account_name);
    }

    const meta = forAccountDetail ? [accountPart] : [formatDate(tx.date), accountPart];
    if (tx.category_name) {
      meta.push(`${dot(tx.category_color)}${escapeHtml(tx.category)}`);
    }
    const labels = (tx.labels || []).map(labelChip).join("");

    const amountClass = isTransfer ? "transfer" : positive ? "income" : "expense";
    const isSelected =
      forAccountDetail &&
      state.accountDetail.selection &&
      state.accountDetail.selection.has(tx.id);
        return `
      <article class="item${withActions ? " tx-item" : ""}${
        withActions && tx.reconciled ? " is-reconciled" : ""
      }${isSelected ? " is-selected" : ""}" data-transaction-id="${tx.id}">
        ${
          withActions
            ? `<button class="reconcile-btn" data-action="toggle-reconciled" type="button" aria-pressed="${
                tx.reconciled ? "true" : "false"
              }" aria-label="${tx.reconciled ? "Dépointer" : "Pointer"} l’opération" title="${
                tx.reconciled ? "Pointée : cliquer pour dépointer" : "Cliquer pour pointer"
              }">
              <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">
                <path d="m5 12.5 4.5 4.5L19 7.5" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" />
              </svg>
            </button>`
            : ""
        }
            <div>
          <p class="item-title">${escapeHtml(title)}</p>
          <p class="item-meta">${meta.join(" · ")}</p>
          ${labels ? `<div class="chips">${labels}</div>` : ""}
            </div>
        <div class="item-amount ${amountClass}">
              ${positive ? "+" : ""}${money(tx.amount, tx.account_currency || "EUR")}
            </div>
        ${
          withActions
            ? `<div class="menu-wrap tx-menu">
            <button class="icon-btn icon-btn-small" data-action="tx-menu" type="button" aria-label="Options de la transaction" title="Options" aria-haspopup="menu" aria-expanded="false">
              <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
                <g fill="currentColor">
                  <circle cx="5.5" cy="12" r="1.7" />
                  <circle cx="12" cy="12" r="1.7" />
                  <circle cx="18.5" cy="12" r="1.7" />
                </g>
              </svg>
            </button>
            <div class="menu" role="menu" hidden>
              <button class="menu-item" data-action="edit-transaction" type="button" role="menuitem">Modifier</button>
              <button class="menu-item" data-action="save-template" type="button" role="menuitem">Enregistrer comme modèle</button>
              <button class="menu-item danger" data-action="delete-transaction" type="button" role="menuitem">Supprimer</button>
            </div>
          </div>`
            : ""
        }
          </article>
        `;
  }

  function renderTransactions() {
    const hasFilter = Object.values(state.filters).some(Boolean);
    if (!state.transactions.length) {
      els.transactionsList.innerHTML = `<div class="empty">${
        hasFilter
          ? "Aucune transaction ne correspond à ces filtres."
          : "Aucune transaction. Ajoutez une dépense, une recette ou un virement."
      }</div>`;
      els.transactionsCount.textContent = "";
    } else {
      els.transactionsList.innerHTML = state.transactions
        .map((tx) => transactionItemHtml(tx, true))
      .join("");
      els.transactionsCount.textContent = `${state.transactionsTotal} transaction${
        state.transactionsTotal > 1 ? "s" : ""
      }${hasFilter ? " (filtrées)" : ""}`;
    }
    els.loadMore.hidden = !state.hasMore;
  }

  async function loadTransactions(reset = true) {
    const offset = reset ? 0 : state.transactions.length;
    const data = await api(
      "api/transactions" +
        queryString({ ...state.filters, limit: PAGE_SIZE, offset })
    );
    state.transactions = reset ? data.items : [...state.transactions, ...data.items];
    state.transactionsTotal = data.total;
    state.hasMore = data.has_more;
    renderTransactions();
  }

  function readFilters() {
    state.filters = {
      q: $("f-q").value.trim(),
      account_id: $("f-account").value,
      type: $("f-type").value,
      category_id: $("f-category").value,
      label_id: $("f-label").value,
      reconciled: $("f-reconciled").value,
      date_from: $("f-from").value,
      date_to: $("f-to").value,
    };
    updateFiltersBadge();
  }

  function updateFiltersBadge() {
    const { q, ...panelFilters } = state.filters;
    const count = Object.values(panelFilters).filter(Boolean).length;
    const badge = $("filters-badge");
    badge.textContent = String(count);
    badge.hidden = count === 0;
    $("btn-filters").classList.toggle("has-filters", count > 0);
  }

  function currentTxType() {
    return document.querySelector('input[name="tx-type"]:checked').value;
  }

  // Closed accounts cannot receive new transactions, except for the accounts
  // the edited transaction already belongs to.
  function usableAccounts(keepIds) {
    const keep = new Set((keepIds || []).filter((id) => id != null));
    return state.accounts.filter(
      (account) =>
        (keep.has(account.id) || account.type !== "crypto") &&
        (!account.archived || keep.has(account.id))
    );
  }

  function accountOptionsHtml(accounts) {
    return accounts
      .map(
        (account) =>
          `<option value="${account.id}">${escapeHtml(accountLabel(account))} (${escapeHtml(account.currency)})${
            account.archived ? " – clôturé" : ""
          }</option>`
      )
      .join("");
  }

  function renderTxLabelChips() {
    const container = $("transaction-labels");
    if (!state.labels.length) {
      container.innerHTML =
        '<span class="muted">Aucune étiquette. Créez-en dans l’onglet Organisation.</span>';
      return;
    }
    container.innerHTML = state.labels
      .map((label) => {
        const pressed = state.selectedLabels.has(label.id);
        return `<button type="button" class="chip ${pressed ? "is-on" : ""}" data-label-id="${label.id}" aria-pressed="${pressed}" style="--chip:${safeColor(label.color)}">${escapeHtml(label.name)}</button>`;
      })
      .join("");
  }

  function updateTxFormForType(preferredCategory) {
    const type = currentTxType();
    const isTransfer = type === "transfer";
    $("tx-to-account-field").hidden = !isTransfer;
    $("tx-category-field").hidden = isTransfer;
    $("tx-labels-field").hidden = isTransfer;
    $("tx-notes").hidden = isTransfer;
    $("tx-account-label").textContent = isTransfer ? "Compte source" : "Compte";
    $("transaction-to-account").required = isTransfer;
    if (!isTransfer) {
      setSelectOptions(
        $("transaction-category"),
        '<option value="">Aucune catégorie</option>' + categoryOptionsForType(type),
        preferredCategory === undefined ? $("transaction-category").value : preferredCategory
      );
    }
  }

  // ``tplMode`` is null for a real transaction, or { id } (id may be null for a
  // new template) when the dialog edits a template: extra name field, optional
  // amount, no date. For a template being edited ``tx`` is a transaction-shaped
  // copy of it.
  function openTransactionDialog(tx, presetAccountId, tplMode) {
    if (!state.accounts.length) {
      showToast("Créez d’abord un compte");
      switchView("accounts");
      return;
    }
    const usable = usableAccounts(
      tx ? [tx.account_id, tx.transfer_from_account_id, tx.transfer_to_account_id] : []
    );
    if (!usable.length) {
      showToast("Tous vos comptes sont clôturés : réactivez-en un d’abord");
      switchView("accounts");
      return;
    }
    const form = state.txForm;
    const isTemplate = Boolean(tplMode);
    form.mode = isTemplate ? "template" : "transaction";
    form.templateId = isTemplate ? tplMode.id : null;
    form.suggest = !tx && !isTemplate;
    form.suggestions = [];
    form.suggestRequest += 1;
    form.categoryTouched = false;
    form.labelsTouched = false;
    form.budgetCache = {};
    form.budgetRequest += 1;
    $("transaction-description-list").innerHTML = "";
    $("tx-suggest-hint").hidden = true;
    $("tx-budget-line").innerHTML = "";
    $("tx-name-field").hidden = !isTemplate;
    $("transaction-name").required = isTemplate;
    $("transaction-name").value = isTemplate && tx ? tx.name : "";
    $("tx-date-field").hidden = isTemplate;
    $("transaction-date").required = !isTemplate;
    $("transaction-amount").required = !isTemplate;
    $("tx-amount-label").textContent = isTemplate ? "Montant (facultatif)" : "Montant";
    $("tx-observation-field").hidden = isTemplate;
    document.querySelector(".tx-attach-placeholder").hidden = isTemplate;

    $("transaction-dialog-title").textContent = isTemplate
      ? tx
        ? "Modifier le modèle"
        : "Nouveau modèle"
      : tx
      ? "Modifier la transaction"
      : "Nouvelle transaction";
    $("transaction-id").value = tx && !isTemplate ? tx.id : "";

    const showTemplates = !tx && !isTemplate && state.templates.length > 0;
    $("tx-template-field").hidden = !showTemplates;
    $("transaction-template").innerHTML =
      '<option value="">Aucun modèle</option>' +
      state.templates
        .map(
          (template) =>
            `<option value="${template.id}">${escapeHtml(template.name)}</option>`
        )
        .join("");
    $("transaction-template").value = "";

    const options = accountOptionsHtml(usable);
    $("transaction-account").innerHTML = options;
    $("transaction-to-account").innerHTML = options;
    $("tx-type-transfer").disabled = usable.length < 2;

    const type = tx ? tx.type : "expense";
    document.querySelector(`input[name="tx-type"][value="${type}"]`).checked = true;

    const isTransfer = type === "transfer";
    const sourceId = tx
      ? isTransfer
        ? tx.transfer_from_account_id
        : tx.account_id
      : (usable.find((account) => account.id === presetAccountId) || usable[0]).id;
    $("transaction-account").value = String(sourceId);
    const fallbackTarget =
      usable.find((account) => account.id !== sourceId) || usable[0];
    $("transaction-to-account").value = String(
      tx && isTransfer ? tx.transfer_to_account_id : fallbackTarget.id
    );

    $("transaction-amount").value =
      tx && tx.amount !== null && tx.amount !== undefined ? Math.abs(tx.amount) : "";
    $("transaction-date").value = tx && tx.date ? tx.date : todayIso();
    $("transaction-description").value = tx ? tx.description || "" : "";
    $("transaction-notes").value = tx ? tx.notes || "" : "";

    state.selectedLabels = new Set(tx ? (tx.labels || []).map((l) => l.id) : []);
    renderTxLabelChips();
    updateTxFormForType(tx && tx.category_id ? tx.category_id : "");
    els.transactionDialog.showModal();
    refreshSuggestions();
    refreshBudgetLine();
  }

  function openTemplateDialog(template) {
    if (!template) {
      openTransactionDialog(null, undefined, { id: null });
      return;
    }
    const isTransfer = template.type === "transfer";
    openTransactionDialog(
      {
        name: template.name,
        type: template.type,
        account_id: template.account_id,
        transfer_from_account_id: isTransfer ? template.account_id : null,
        transfer_to_account_id: isTransfer ? template.to_account_id : null,
        amount: template.amount,
        description: template.description,
        category_id: template.category_id,
        labels: template.labels,
      },
      undefined,
      { id: template.id }
    );
  }

  // ------------------------------------------- suggestions, templates, budget

  // Descriptions already used: feed the datalist and, when the typed text is
  // exactly a known one, copy its category and labels.
  async function refreshSuggestions() {
    const form = state.txForm;
    const list = $("transaction-description-list");
    const type = currentTxType();
    if (!form.suggest || type === "transfer") {
      form.suggestions = [];
      list.innerHTML = "";
      return;
    }
    const request = ++form.suggestRequest;
    let items;
    try {
      items = await api(
        "api/transactions/suggest" +
          queryString({ q: $("transaction-description").value.trim(), type })
      );
    } catch (error) {
      return;
    }
    if (request !== form.suggestRequest || !els.transactionDialog.open) return;
    form.suggestions = items;
    list.innerHTML = items
      .map((item) => `<option value="${escapeHtml(item.description)}"></option>`)
      .join("");
    applySuggestion();
  }

  function applySuggestion() {
    const form = state.txForm;
    const hint = $("tx-suggest-hint");
    const typed = $("transaction-description").value.trim().toLowerCase();
    const match = typed
      ? form.suggestions.find((item) => item.description.toLowerCase() === typed)
      : null;
    if (!match) {
      hint.hidden = true;
      return;
    }
    let applied = false;
    const categorySelect = $("transaction-category");
    if (
      !form.categoryTouched &&
      match.category_id &&
      [...categorySelect.options].some((option) => option.value === String(match.category_id))
    ) {
      categorySelect.value = String(match.category_id);
      applied = true;
    }
    if (!form.labelsTouched && match.label_ids.length) {
      const known = match.label_ids.filter((id) =>
        state.labels.some((label) => label.id === id)
      );
      if (known.length) {
        state.selectedLabels = new Set(known.slice(0, MAX_LABELS));
        renderTxLabelChips();
        applied = true;
      }
    }
    if (applied) {
      hint.textContent = `Repris de la dernière transaction « ${match.description} »`;
      hint.hidden = false;
      refreshBudgetLine();
    } else {
      hint.hidden = true;
    }
  }

  // Remaining budget for the chosen category, account currency and month.
  async function refreshBudgetLine() {
    const form = state.txForm;
    const node = $("tx-budget-line");
    const date = $("transaction-date").value;
    const account = state.accounts.find(
      (entry) => entry.id === Number($("transaction-account").value)
    );
    if (
      form.mode !== "transaction" ||
      currentTxType() !== "expense" ||
      !account ||
      !/^\d{4}-\d{2}-\d{2}$/.test(date)
    ) {
      form.budgetRequest += 1;
      node.innerHTML = "";
      return;
    }
    const request = ++form.budgetRequest;
    const month = date.slice(0, 7);
    let budgets = form.budgetCache[month];
    if (!budgets) {
      try {
        budgets = await api("api/budgets" + queryString({ month }));
      } catch (error) {
        return;
      }
      form.budgetCache[month] = budgets;
    }
    if (request !== form.budgetRequest) return;

    const categoryId = Number($("transaction-category").value) || null;
    const category = state.categories.find((entry) => entry.id === categoryId);
    const covered = new Set([categoryId, category && category.parent_id].filter(Boolean));
    const lines = budgets
      .filter(
        (budget) =>
          budget.currency === account.currency &&
          (budget.period_type !== "custom" ||
            (date >= budget.start_date && date <= budget.end_date)) &&
          (!budget.category_ids.length ||
            budget.category_ids.some((id) => covered.has(id)))
      )
      .slice(0, 3)
      .map((budget) => {
        const over = budget.remaining < 0;
        const text = over
          ? `dépassé de ${money(-budget.remaining, budget.currency)} (budget de ${money(budget.available, budget.currency)})`
          : `reste ${money(budget.remaining, budget.currency)} sur ${money(budget.available, budget.currency)}`;
        return `<p class="tx-note tx-budget ${over ? "over" : budget.status === "warning" ? "warning" : ""}">Budget ${escapeHtml(budget.name)} : ${text}</p>`;
      });
    node.innerHTML = lines.join("");
  }

  function applyTemplate(templateId) {
    const template = state.templates.find((entry) => entry.id === Number(templateId));
    if (!template) return;
    const form = state.txForm;
    const usable = usableAccounts([]);
    if (template.type === "transfer" && usable.length < 2) {
      showToast("Un virement demande deux comptes ouverts");
      return;
    }
    document.querySelector(`input[name="tx-type"][value="${template.type}"]`).checked = true;
    const has = (id) => usable.some((account) => account.id === id);
    if (has(template.account_id)) $("transaction-account").value = String(template.account_id);
    if (template.type === "transfer" && has(template.to_account_id)) {
      $("transaction-to-account").value = String(template.to_account_id);
    }
    if (template.amount !== null && template.amount !== undefined) {
      $("transaction-amount").value = template.amount;
    }
    $("transaction-description").value = template.description;
    form.categoryTouched = Boolean(template.category_id);
    form.labelsTouched = template.label_ids.length > 0;
    state.selectedLabels = new Set(
      template.label_ids.filter((id) => state.labels.some((label) => label.id === id))
    );
    renderTxLabelChips();
    updateTxFormForType(template.category_id || "");
    $("tx-suggest-hint").hidden = true;
    refreshSuggestions();
    refreshBudgetLine();
  }

  async function loadTemplates() {
    state.templates = await api("api/templates");
    renderTemplates();
  }

  function templateMenuHtml() {
    return `<div class="menu-wrap tx-menu">
      <button class="icon-btn icon-btn-small" data-action="tx-menu" type="button" aria-label="Options du modèle" title="Options" aria-haspopup="menu" aria-expanded="false">
        <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
          <g fill="currentColor">
            <circle cx="5.5" cy="12" r="1.7" />
            <circle cx="12" cy="12" r="1.7" />
            <circle cx="18.5" cy="12" r="1.7" />
          </g>
        </svg>
      </button>
      <div class="menu" role="menu" hidden>
        <button class="menu-item" data-action="edit-template" type="button" role="menuitem">Modifier</button>
        <button class="menu-item danger" data-action="delete-template" type="button" role="menuitem">Supprimer</button>
      </div>
    </div>`;
  }

  function templateItemHtml(template) {
    const transfer = template.type === "transfer";
    const typeText = transfer ? "Virement" : template.type === "income" ? "Recette" : "Dépense";
    const meta = [
      typeText,
      transfer
        ? `${escapeHtml(template.account_name)} → ${escapeHtml(template.to_account_name || "?")}`
        : escapeHtml(template.account_name),
    ];
    if (template.category_name) {
      meta.push(`${dot(template.category_color)}${escapeHtml(template.category)}`);
    }
    if (template.description) meta.push(escapeHtml(template.description));
    const labels = (template.labels || []).map(labelChip).join("");
    const amount =
      template.amount === null || template.amount === undefined
        ? '<span class="muted">Montant libre</span>'
        : transfer
          ? money(template.amount, template.account_currency)
          : `${template.type === "income" ? "+" : "−"}${money(template.amount, template.account_currency)}`;
        return `
      <article class="item tpl-item" data-template-id="${template.id}">
            <div>
          <p class="item-title">${escapeHtml(template.name)}</p>
          <p class="item-meta">${meta.join(" · ")}</p>
          ${labels ? `<div class="chips">${labels}</div>` : ""}
            </div>
        <div class="item-amount ${transfer ? "transfer" : template.type}">${amount}</div>
        ${templateMenuHtml()}
      </article>`;
  }

  function renderTemplates() {
    const count = state.templates.length;
    $("templates-count").textContent = count ? `(${count})` : "";
    $("templates-list").innerHTML = count
      ? state.templates.map(templateItemHtml).join("")
      : '<div class="empty">Aucun modèle. Créez-en un ici ou depuis le menu « ⋯ » d’une transaction.</div>';
  }

  // ----------------------------------------------------------------- budgets

  const STATUS_COLORS = {
    ok: "#0f6b56",
    warning: "#c47f2c",
    over: "#a33b2d",
  };

  function budgetPeriodText(budget) {
    if (budget.period_type === "custom") {
      return `${formatDate(budget.start_date)} → ${formatDate(budget.end_date)}`;
    }
    return "Chaque mois";
  }

  function budgetBarHtml(budget) {
    const width = Math.min(budget.percent, 100);
    return `<div class="bar budget-bar"><span style="width:${Math.max(width, budget.spent > 0 ? 1.5 : 0)}%;background:${STATUS_COLORS[budget.status]}"></span></div>`;
  }

  function budgetRemainingText(budget) {
    return budget.status === "over"
      ? `Dépassement de ${money(budget.overspent, budget.currency)}`
      : `Reste ${money(budget.remaining, budget.currency)}`;
  }

  function budgetCardHtml(budget) {
    const categories = budget.categories.length
      ? budget.categories
          .map(
            (category) =>
              `<span class="chip static" style="--chip:${safeColor(category.color)}">${escapeHtml(category.name)}</span>`
          )
          .join("")
      : '<span class="chip static" style="--chip:#6b7280">Toutes les dépenses</span>';
    const carry =
      budget.rollover && budget.carry_in > 0
        ? ` · Report ${money(budget.carry_in, budget.currency)}`
        : budget.rollover
          ? " · Report activé"
          : "";
    const accountPart = budget.account_name
      ? ` · ${escapeHtml(budget.account_name)}`
      : "";
    return `
      <article class="item budget-card status-${budget.status}" data-budget-id="${budget.id}">
        <div class="budget-head">
          <p class="item-title">${escapeHtml(budget.name)}</p>
          <span class="budget-percent">${budget.percent}%</span>
            </div>
        <div class="chips">${categories}</div>
        ${budgetBarHtml(budget)}
        <div class="budget-figures">
          <span>${money(budget.spent, budget.currency)} / ${money(budget.available, budget.currency)}</span>
          <strong class="budget-remaining">${budgetRemainingText(budget)}</strong>
        </div>
        <p class="item-meta">${budgetPeriodText(budget)}${accountPart}${carry}</p>
            <div class="item-actions">
          <button class="btn small ghost" data-action="edit-budget" type="button">Modifier</button>
          <button class="btn small danger" data-action="delete-budget" type="button">Supprimer</button>
            </div>
          </article>
        `;
  }

  function renderBudgets() {
    const container = $("budgets-list");
    if (!state.budgets.length) {
      container.innerHTML =
        '<div class="empty">Aucun budget pour ce mois. Créez-en un pour suivre vos dépenses par catégorie.</div>';
      return;
    }
    container.innerHTML = state.budgets.map(budgetCardHtml).join("");
  }

  async function loadBudgets() {
    updateMonthLabels();
    state.budgets = await api(
      "api/budgets" + queryString({ month: state.dashboard.month })
    );
    renderBudgets();
  }

  let accountBudgetsList = [];

  function renderAccountBudgetsList(budgets) {
    const container = $("account-budgets-list");
    if (!budgets.length) {
      container.innerHTML =
        '<div class="empty">Aucun budget lié à ce compte.</div>';
      return;
    }
    container.innerHTML = budgets.map(budgetCardHtml).join("");
  }

  async function openAccountBudgetsDialog() {
    const accountId = state.accountDetail.id;
    if (!accountId) return;
    const month = state.accountDetail.month;
    $("account-budgets-title").textContent = `Budgets · ${monthLabel(month)}`;
    accountBudgetsList = (
      await api("api/budgets" + queryString({ month }))
    ).filter((budget) => Number(budget.account_id) === accountId);
    renderAccountBudgetsList(accountBudgetsList);
    els.accountBudgetsDialog.showModal();
  }

  let accountScheduledList = [];

  function renderAccountScheduledList(payments) {
    const container = $("account-scheduled-list");
    if (!payments.length) {
      container.innerHTML =
        '<div class="empty">Aucun paiement planifié lié à ce compte.</div>';
      return;
    }
    container.innerHTML = payments.map(scheduledPaymentHtml).join("");
  }

  async function openAccountScheduledDialog() {
    const accountId = state.accountDetail.id;
    if (!accountId) return;
    const account = state.accounts.find((entry) => entry.id === accountId);
    $("account-scheduled-title").textContent = account
      ? `Paiements planifiés · ${account.name}`
      : "Paiements planifiés";
    accountScheduledList = (await api("api/scheduled")).filter(
      (payment) =>
        Number(payment.account_id) === accountId ||
        Number(payment.to_account_id) === accountId
    );
    renderAccountScheduledList(accountScheduledList);
    els.accountScheduledDialog.showModal();
  }

  function renderDashboardBudgets(summary) {
    const container = $("dash-budgets");
    if (!summary || !summary.items.length) {
      container.innerHTML =
        '<div class="empty">Aucun budget ce mois-ci. <button class="btn primary small" id="dash-create-budget" type="button">Créer un budget</button></div>';
      return;
    }
    const alertText = summary.alert_count
      ? `<p class="budget-alert">${summary.alert_count} budget${summary.alert_count > 1 ? "s" : ""} à surveiller</p>`
      : "";
    container.innerHTML =
      alertText +
      summary.items
        .map(
          (budget) => `
        <div class="bar-row status-${budget.status}">
          <div class="bar-head">
            <span>${escapeHtml(budget.name)}</span>
            <span>${money(budget.spent, budget.currency)} / ${money(budget.available, budget.currency)} · ${budget.percent}%</span>
          </div>
          ${budgetBarHtml(budget)}
        </div>`
        )
        .join("");
  }

  function renderDashboardGoals(summary) {
    const panel = $("dash-goals-panel");
    const container = $("dash-goals");
    if (!summary || !summary.total) {
      panel.hidden = true;
      container.innerHTML = "";
      return;
    }
    panel.hidden = false;
    container.innerHTML = summary.items
      .map(
        (goal) => `
      <div class="bar-row status-${goal.reached ? "ok" : goal.status}">
        <div class="bar-head">
          <span>${escapeHtml(goal.name)}</span>
          <span>${money(goal.current, goal.currency)} / ${money(goal.target_amount, goal.currency)} · ${goal.percent}%</span>
        </div>
        <div class="bar budget-bar"><span style="width:${Math.max(goal.percent, goal.current > 0 ? 1.5 : 0)}%;background:${safeColor(goal.color)}"></span></div>
      </div>`
      )
      .join("");
  }

  function renderDashboardDebts(summary) {
    const panel = $("dash-debts-panel");
    const container = $("dash-debts");
    if (!summary || !summary.total) {
      panel.hidden = true;
      container.innerHTML = "";
      return;
    }
    panel.hidden = false;
    const currency = summary.currency || "EUR";
    container.innerHTML = `
      <div class="debt-totals">
        <p><span class="muted">Je dois</span> <strong class="expense">${money(summary.i_owe, currency)}</strong></p>
        <p><span class="muted">On me doit</span> <strong class="income">${money(summary.owed_to_me, currency)}</strong></p>
      </div>
      ${summary.items
        .map((debt) => {
          const direction = debt.direction === "i_owe" ? "Je dois" : "On me doit";
          return `<article class="item">
            <div>
              <p class="item-title">${escapeHtml(debt.name)}</p>
              <p class="item-meta">${direction}${debt.counterparty ? ` · ${escapeHtml(debt.counterparty)}` : ""}</p>
            </div>
            <div class="item-amount ${debt.direction === "i_owe" ? "expense" : "income"}">${money(debt.remaining_amount, debt.currency)}</div>
          </article>`;
        })
        .join("")}`;
  }

  function budgetCategoryOptions() {
    return topLevel("expense").flatMap((parent) => [
      { id: parent.id, label: parent.name, color: parent.color },
      ...childrenOf(parent.id).map((child) => ({
        id: child.id,
        label: `${parent.name} › ${child.name}`,
        color: child.color,
      })),
    ]);
  }

  function renderBudgetCategoryChips() {
    $("budget-categories").innerHTML = budgetCategoryOptions()
      .map((option) => {
        const pressed = state.selectedBudgetCategories.has(option.id);
        return `<button type="button" class="chip ${pressed ? "is-on" : ""}" data-category-id="${option.id}" aria-pressed="${pressed}" style="--chip:${safeColor(option.color)}">${escapeHtml(option.label)}</button>`;
      })
      .join("");
  }

  function currentBudgetPeriod() {
    return document.querySelector('input[name="budget-period"]:checked').value;
  }

  function updateBudgetFormForPeriod() {
    const custom = currentBudgetPeriod() === "custom";
    $("budget-dates").hidden = !custom;
    $("budget-rollover-field").hidden = custom;
    $("budget-start").required = custom;
    $("budget-end").required = custom;
  }

  function openBudgetDialog(budget) {
    $("budget-dialog-title").textContent = budget
      ? "Modifier le budget"
      : "Nouveau budget";
    $("budget-id").value = budget ? budget.id : "";
    $("budget-name").value = budget ? budget.name : "";
    $("budget-amount").value = budget ? budget.amount : "";

    const currencies = [
      ...new Set(
        state.accounts
          .filter((a) => !a.archived && !a.excluded)
          .map((a) => a.currency)
      ),
    ];
    if (budget && !currencies.includes(budget.currency)) {
      currencies.push(budget.currency);
    }
    if (!currencies.length) currencies.push("EUR");
    $("budget-currency").innerHTML = currencies
      .map(
        (cur) => `<option value="${escapeHtml(cur)}">${escapeHtml(cur)}</option>`
      )
      .join("");
    $("budget-currency").value = budget
      ? budget.currency
      : state.dashboard.currency && currencies.includes(state.dashboard.currency)
        ? state.dashboard.currency
        : currencies[0];

    fillBudgetAccountSelect(budget);
    const period = budget ? budget.period_type : "monthly";
    document.querySelector(`input[name="budget-period"][value="${period}"]`).checked = true;
    $("budget-start").value = budget && budget.start_date ? budget.start_date : "";
    $("budget-end").value = budget && budget.end_date ? budget.end_date : "";
    $("budget-rollover").checked = Boolean(budget && budget.rollover);
    state.selectedBudgetCategories = new Set(budget ? budget.category_ids : []);
    renderBudgetCategoryChips();
    updateBudgetFormForPeriod();
    els.budgetDialog.showModal();
  }

  function fillBudgetAccountSelect(budget) {
    const select = $("budget-account");
    if (!select) return;
    const currency = $("budget-currency").value;
    const options = state.accounts.filter(
      (account) =>
        !account.archived &&
        !account.excluded &&
        account.currency === currency &&
        account.type === "courant"
    );
    if (
      budget &&
      budget.account_id &&
      !options.some((account) => account.id === budget.account_id)
    ) {
      const orphan = state.accounts.find((account) => account.id === budget.account_id);
      if (orphan) options.unshift(orphan);
    }
    select.innerHTML =
      `<option value="">Tous les comptes (même devise)</option>` +
      options
        .map(
          (account) =>
            `<option value="${account.id}">${escapeHtml(account.name)}</option>`
        )
        .join("");
    select.value =
      budget && budget.account_id ? String(budget.account_id) : "";
  }

  // --------------------------------------------------------------- dashboard

  function renderDashboard(data) {
    state.dashboard.currency = data.currency;
    updateMonthLabels();
    renderDashboardBudgets(data.budgets);
    renderDashboardGoals(data.goals);
    renderDashboardDebts(data.debts);

    const currencySelect = $("dash-currency");
    currencySelect.hidden = data.currencies.length < 2;
    currencySelect.innerHTML = data.currencies
      .map(
        (cur) =>
          `<option value="${escapeHtml(cur)}" ${cur === data.currency ? "selected" : ""}>${escapeHtml(cur)}</option>`
      )
      .join("");

    if (!data.account_count) {
      $("dash-summary").innerHTML = "";
      $("dash-spending").innerHTML =
        '<div class="empty">Créez un compte pour commencer. <button class="btn primary small" id="dash-create-account" type="button">Créer un compte</button></div>';
      $("dash-recent").innerHTML = "";
      return;
    }

    const current = data.balances.find((entry) => entry.currency === data.currency);
    const others = data.balances.filter((entry) => entry.currency !== data.currency);
    const netClass = data.net >= 0 ? "income" : "expense";
    $("dash-summary").innerHTML = `
      <div class="summary-item">
        <span>Solde total</span>
        <strong>${money(current ? current.balance : 0, data.currency)}</strong>
        ${others
          .map(
            (entry) =>
              `<small>${money(entry.balance, entry.currency)}</small>`
          )
          .join("")}
      </div>
      <div class="summary-item">
        <span>Revenus du mois</span>
        <strong class="income">${money(data.income, data.currency)}</strong>
      </div>
      <div class="summary-item">
        <span>Dépenses du mois</span>
        <strong class="expense">${money(data.expense, data.currency)}</strong>
      </div>
      <div class="summary-item">
        <span>Résultat du mois</span>
        <strong class="${netClass}">${data.net >= 0 ? "+" : ""}${money(data.net, data.currency)}</strong>
      </div>
    `;

    if (!data.spending_by_category.length) {
      $("dash-spending").innerHTML =
        '<div class="empty">Aucune dépense ce mois-ci.</div>';
    } else {
      $("dash-spending").innerHTML = data.spending_by_category
        .map(
          (entry) => `
        <div class="bar-row">
          <div class="bar-head">
            <span>${dot(entry.color)}${escapeHtml(entry.name)}</span>
            <span>${money(entry.total, data.currency)} · ${entry.percent}%</span>
          </div>
          <div class="bar"><span style="width:${Math.max(entry.percent, 1.5)}%;background:${safeColor(entry.color)}"></span></div>
        </div>`
        )
        .join("");
    }

    $("dash-recent").innerHTML = data.recent_transactions.length
      ? data.recent_transactions.map((tx) => transactionItemHtml(tx, false)).join("")
      : '<div class="empty">Aucune transaction pour le moment.</div>';
  }

  async function loadDashboard() {
    const data = await api(
      "api/dashboard" +
        queryString({
          month: state.dashboard.month,
          currency: state.dashboard.currency,
        })
    );
    renderDashboard(data);
    await loadUpcoming();
  }

  // -------------------------------------------------------------- statistics

  const STATS_KEY = "wallet-stats-filters";
  const STATS_PERIODS = ["month", "3m", "6m", "12m", "year", "custom"];
  const SVG_NS_W = 640;

  function loadStatsPrefs() {
    try {
      const saved = JSON.parse(localStorage.getItem(STATS_KEY) || "{}");
      if (STATS_PERIODS.includes(saved.period)) state.stats.period = saved.period;
      ["account_id", "currency", "from", "to"].forEach((key) => {
        if (typeof saved[key] === "string") state.stats[key] = saved[key];
      });
    } catch {
      // Ignore unreadable or unavailable storage.
    }
  }

  function saveStatsPrefs() {
    const { period, account_id, currency, from, to } = state.stats;
    try {
      localStorage.setItem(
        STATS_KEY,
        JSON.stringify({ period, account_id, currency, from, to })
      );
    } catch {
      // Ignore storage errors.
    }
  }

  function statsRange() {
    const stats = state.stats;
    const today = todayIso();
    const monthsBack = { month: 0, "3m": 2, "6m": 5, "12m": 11 }[stats.period];
    if (monthsBack !== undefined) {
      let month = currentMonth();
      for (let i = 0; i < monthsBack; i++) month = shiftMonth(month, -1);
      return { from: monthRange(month).from, to: today };
    }
    if (stats.period === "year") return { from: `${today.slice(0, 4)}-01-01`, to: today };
    return { from: stats.from, to: stats.to };
  }

  function formatPercent(value) {
    return `${Number(value).toLocaleString("fr-FR", { maximumFractionDigits: 1 })} %`;
  }

  function compactMoney(value) {
    return new Intl.NumberFormat("fr-FR", {
      notation: "compact",
      maximumFractionDigits: Math.abs(value) < 1000 ? 0 : 1,
    }).format(value);
  }

  function niceCeil(value) {
    const pow = 10 ** Math.floor(Math.log10(value));
    const fraction = value / pow;
    const nice = [1, 2, 4, 6, 8, 10].find((step) => fraction <= step) || 10;
    return nice * pow;
  }

  function renderStatsControls() {
    const stats = state.stats;
    $("st-period").value = stats.period;
    $("st-custom").hidden = stats.period !== "custom";
    $("st-from").value = stats.from;
    $("st-to").value = stats.to;
    if (stats.account_id && !state.accounts.some((a) => String(a.id) === stats.account_id)) {
      stats.account_id = "";
    }
    setSelectOptions(
      $("st-account"),
      '<option value="">Tous les comptes</option>' +
        state.accounts
          .map(
            (account) =>
              `<option value="${account.id}">${escapeHtml(accountLabel(account))}${
                account.archived ? " (clôturé)" : ""
              }</option>`
          )
          .join(""),
      stats.account_id
    );
  }

  function statsDonutHtml(entries, total, currency) {
    const radius = 70;
    const circumference = 2 * Math.PI * radius;
    let offset = 0;
    const segments = entries
      .map((entry) => {
        const length = (entry.total / total) * circumference;
        const circle = `<circle cx="100" cy="100" r="${radius}" fill="none" stroke="${safeColor(entry.color)}" stroke-width="28" stroke-dasharray="${length.toFixed(2)} ${(circumference - length).toFixed(2)}" stroke-dashoffset="${(-offset).toFixed(2)}" transform="rotate(-90 100 100)"><title>${escapeHtml(entry.name)} : ${escapeHtml(money(entry.total, currency))} (${formatPercent(entry.percent)})</title></circle>`;
        offset += length;
        return circle;
      })
      .join("");
    return `
      <svg class="donut" viewBox="0 0 200 200" role="img" aria-label="Répartition par catégorie">
        <circle cx="100" cy="100" r="${radius}" fill="none" stroke="rgba(28,36,32,0.08)" stroke-width="28" />
        ${segments}
        <text x="100" y="96" text-anchor="middle" class="donut-caption">Total</text>
        <text x="100" y="118" text-anchor="middle" class="donut-total">${escapeHtml(money(total, currency))}</text>
      </svg>`;
  }

  function renderStatsCategories(data) {
    const kind = state.stats.kind;
    const entries = kind === "income" ? data.income_by_category : data.expense_by_category;
    const total = entries.reduce((sum, entry) => sum + entry.total, 0);
    if (!entries.length) {
      $("st-categories").innerHTML = `<div class="empty">${
        kind === "income" ? "Aucun revenu" : "Aucune dépense"
      } sur cette période.</div>`;
      return;
    }
    const rows = entries
      .map((entry) => {
        const children = entry.children
          .map(
            (child) => `
          <div class="stats-sub">
            <span>${dot(child.color)}${escapeHtml(child.name)}</span>
            <span>${escapeHtml(money(child.total, data.currency))} · ${formatPercent(child.percent)}</span>
          </div>`
          )
          .join("");
        const link =
          entry.category_id !== null
            ? `<button class="btn ghost small" type="button" data-action="stats-open-tx" data-category-id="${entry.category_id}">Voir les transactions ›</button>`
            : "";
        return `
        <details class="stats-cat">
          <summary>
            <div class="stats-cat-head">
              <span class="stats-cat-name">${dot(entry.color)}${escapeHtml(entry.name)}</span>
              <span class="stats-cat-amount">${escapeHtml(money(entry.total, data.currency))} · ${formatPercent(entry.percent)}</span>
              <svg class="chevron" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="m6 9 6 6 6-6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" /></svg>
            </div>
            <div class="bar"><span style="width:${Math.max(entry.percent, 1.5)}%;background:${safeColor(entry.color)}"></span></div>
          </summary>
          <div class="stats-cat-body">${children}${link}</div>
        </details>`;
      })
      .join("");
    $("st-categories").innerHTML = `
      <div class="stats-cat-layout">
        ${statsDonutHtml(entries, total, data.currency)}
        <div class="stats-cat-list">${rows}</div>
      </div>`;
  }

  function monthShortLabel(month, compact) {
    const [year, mon] = month.split("-").map(Number);
    if (compact) return `${String(mon).padStart(2, "0")}/${String(year).slice(2)}`;
    return new Date(year, mon - 1, 1)
      .toLocaleDateString("fr-FR", { month: "short" })
      .replace(".", "");
  }

  // Width of the SVG user space: follows the panel so text stays readable on phones.
  function statsChartWidth() {
    const width = $("st-monthly").clientWidth || SVG_NS_W;
    return Math.max(300, Math.min(SVG_NS_W, Math.round(width)));
  }

  function statsMonthlyHtml(monthly, currency, W) {
    const H = 240;
    const left = 46;
    const right = 8;
    const top = 12;
    const bottom = 30;
    const plotW = W - left - right;
    const plotH = H - top - bottom;
    const maxValue = Math.max(...monthly.flatMap((m) => [m.income, m.expense]));
    if (!(maxValue > 0)) {
      return '<div class="empty">Aucun mouvement sur cette période.</div>';
    }
    const scaleMax = niceCeil(maxValue);
    const group = plotW / monthly.length;
    const barW = Math.min(26, group * 0.34);
    const heightOf = (value) =>
      value > 0 ? Math.max(1.5, (value / scaleMax) * plotH) : 0;
    const compact = monthly.length > 12;
    const labelStep = Math.max(1, Math.ceil(38 / group));

    const grid = [0, 0.5, 1]
      .map((fraction) => {
        const y = top + plotH - fraction * plotH;
        return `<line x1="${left}" x2="${W - right}" y1="${y}" y2="${y}" class="chart-grid" />
          <text x="${left - 6}" y="${y + 4}" text-anchor="end" class="chart-axis">${escapeHtml(compactMoney(scaleMax * fraction))}</text>`;
      })
      .join("");

    const bars = monthly
      .map((entry, index) => {
        const cx = left + group * (index + 0.5);
        const incomeH = heightOf(entry.income);
        const expenseH = heightOf(entry.expense);
        const label =
          (monthly.length - 1 - index) % labelStep === 0
            ? `<text x="${cx}" y="${H - 10}" text-anchor="middle" class="chart-axis">${escapeHtml(monthShortLabel(entry.month, compact))}</text>`
            : "";
        return `
        <g class="bar-group" data-month="${entry.month}" tabindex="0" role="button" aria-label="${escapeHtml(calendarMonthLabel(entry.month))}">
          <rect x="${left + group * index}" y="${top}" width="${group}" height="${plotH}" class="bar-hit" />
          <rect x="${cx - barW - 1}" y="${top + plotH - incomeH}" width="${barW}" height="${incomeH}" rx="3" class="bar-income" />
          <rect x="${cx + 1}" y="${top + plotH - expenseH}" width="${barW}" height="${expenseH}" rx="3" class="bar-expense" />
          ${label}
        </g>`;
      })
      .join("");

    return `
      <svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Revenus et dépenses par mois">
        ${grid}${bars}
      </svg>
      <p class="chart-readout" id="st-monthly-readout">Touchez une barre pour voir le détail du mois.</p>`;
  }

  // ``key`` prefixes the element ids so several balance charts can coexist
  // (statistics: "st", scheduled: "sch", account forecast: "af").
  function statsBalanceHtml(series, currency, W, key = "st") {
    if (!series.length) {
      return '<div class="empty">Aucune donnée de solde.</div>';
    }
    const chart = { width: W, points: [], currency };
    state.balanceCharts[key] = chart;
    const H = 220;
    const left = 46;
    const right = 10;
    const top = 12;
    const bottom = 28;
    const plotW = W - left - right;
    const plotH = H - top - bottom;
    const balances = series.map((point) => point.balance);
    const min = Math.min(...balances);
    const max = Math.max(...balances);
    const pad = min === max ? Math.abs(min) * 0.1 || 1 : (max - min) * 0.1;
    const lo = min - pad;
    const hi = max + pad;
    const times = series.map((point) => Date.parse(point.date));
    const t0 = times[0];
    const span = times[times.length - 1] - t0;
    const x = (time) => (span ? left + ((time - t0) / span) * plotW : left + plotW / 2);
    const y = (value) => top + plotH - ((value - lo) / (hi - lo)) * plotH;
    const points = series.map((point, index) => ({
      x: x(times[index]),
      y: y(point.balance),
      date: point.date,
      balance: point.balance,
    }));
    chart.points = points;

    const line = points.map((p, i) => `${i ? "L" : "M"}${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(" ");
    const area = `${line} L${points[points.length - 1].x.toFixed(1)} ${top + plotH} L${points[0].x.toFixed(1)} ${top + plotH} Z`;
    const ticks = [hi, (hi + lo) / 2, lo]
      .map((value) => {
        const yy = y(value);
        return `<line x1="${left}" x2="${W - right}" y1="${yy}" y2="${yy}" class="chart-grid" />
          <text x="${left - 6}" y="${yy + 4}" text-anchor="end" class="chart-axis">${escapeHtml(compactMoney(value))}</text>`;
      })
      .join("");
    const zero =
      lo < 0 && hi > 0
        ? `<line x1="${left}" x2="${W - right}" y1="${y(0)}" y2="${y(0)}" class="chart-zero" />`
        : "";
    const mid = series[Math.floor(series.length / 2)];
    const xLabels = [
      [series[0], "start"],
      [mid, "middle"],
      [series[series.length - 1], "end"],
    ]
      .map(
        ([point, anchor]) =>
          `<text x="${x(Date.parse(point.date))}" y="${H - 8}" text-anchor="${anchor}" class="chart-axis">${escapeHtml(formatDate(point.date))}</text>`
      )
      .join("");
    const last = series[series.length - 1];

    return `
      <svg class="chart balance-chart" id="${key}-balance-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Évolution du solde">
        ${ticks}${zero}
        <path d="${area}" class="line-area" />
        <path d="${line}" class="line-path" />
        <line id="${key}-balance-marker" class="chart-marker" y1="${top}" y2="${top + plotH}" hidden />
        <circle id="${key}-balance-dot" class="chart-dot" r="4" hidden />
        ${xLabels}
      </svg>
      <p class="chart-readout" id="${key}-balance-readout" data-default="Solde au ${escapeHtml(formatDate(last.date))} : ${escapeHtml(money(last.balance, currency))} · plus bas ${escapeHtml(money(min, currency))} · plus haut ${escapeHtml(money(max, currency))}">Solde au ${escapeHtml(formatDate(last.date))} : ${escapeHtml(money(last.balance, currency))} · plus bas ${escapeHtml(money(min, currency))} · plus haut ${escapeHtml(money(max, currency))}</p>`;
  }

  function renderStats(data) {
    const stats = state.stats;
    stats.data = data;
    stats.currency = data.currency;

    const currencyWrap = $("st-currency-wrap");
    currencyWrap.hidden = data.currencies.length < 2 || Boolean(data.account_id);
    $("st-currency").innerHTML = data.currencies
      .map(
        (cur) =>
          `<option value="${escapeHtml(cur)}" ${cur === data.currency ? "selected" : ""}>${escapeHtml(cur)}</option>`
      )
      .join("");

    $("st-range-label").textContent = `Du ${formatDate(data.date_from)} au ${formatDate(data.date_to)}`;

    const totals = data.totals;
    const netClass = totals.net >= 0 ? "income" : "expense";
    $("st-summary").innerHTML = `
      <div class="summary-item"><span>Revenus</span><strong class="income">${escapeHtml(money(totals.income, data.currency))}</strong></div>
      <div class="summary-item"><span>Dépenses</span><strong class="expense">${escapeHtml(money(totals.expense, data.currency))}</strong></div>
      <div class="summary-item"><span>Résultat</span><strong class="${netClass}">${totals.net > 0 ? "+" : ""}${escapeHtml(money(totals.net, data.currency))}</strong></div>
      <div class="summary-item"><span>Taux d’épargne</span><strong class="${totals.savings_rate !== null && totals.savings_rate < 0 ? "expense" : ""}">${totals.savings_rate === null ? "–" : formatPercent(totals.savings_rate)}</strong></div>`;

    renderStatsCategories(data);
    renderStatsCharts(data);
  }

  function renderStatsCharts(data) {
    const width = statsChartWidth();
    state.stats.chartWidth = width;
    $("st-monthly").innerHTML = statsMonthlyHtml(data.monthly, data.currency, width);
    $("st-balance").innerHTML = statsBalanceHtml(data.balance_series, data.currency, width);
  }

  async function loadStats() {
    const stats = state.stats;
    renderStatsControls();
    const { from, to } = statsRange();
    if (!from || !to || from > to) {
      $("st-range-label").textContent =
        stats.period === "custom" ? "Choisissez une date de début et une date de fin." : "";
      $("st-summary").innerHTML = "";
      $("st-categories").innerHTML = "";
      $("st-monthly").innerHTML = "";
      $("st-balance").innerHTML = "";
      return;
    }
    const request = ++stats.request;
    const data = await api(
      "api/stats" +
        queryString({
          date_from: from,
          date_to: to,
          account_id: stats.account_id,
          currency: stats.account_id ? "" : stats.currency,
        })
    );
    if (request !== stats.request) return;
    renderStats(data);
  }

  // ---------------------------------------------------------------- loading

  async function loadReference() {
    const [accounts, categories, labels, templates] = await Promise.all([
      api("api/accounts"),
      api("api/categories"),
      api("api/labels"),
      api("api/templates"),
    ]);
    state.accounts = accounts;
    state.categories = categories;
    state.labels = labels;
    state.templates = templates;
    renderTemplates();
    renderAccounts();
    renderBankSuggestions();
    renderCategories();
    renderLabels();
    renderFilterOptions();
  }

  async function refreshAll() {
    await loadReference();
    await Promise.all([
      loadTransactions(true),
      loadDashboard(),
      loadBudgets(),
      refreshAccountDetail(),
      state.activeView === "stats" ? loadStats() : Promise.resolve(),
      state.activeView === "scheduled" ? loadScheduledPage() : Promise.resolve(),
      state.activeView === "goals" ? loadGoalsPage() : Promise.resolve(),
    ]);
  }

  async function forceRefreshTotals(button) {
    await runBusy(
      async () => {
        await refreshAll();
        showToast("Totaux rafraîchis", "ok");
      },
      { button, label: "Rafraîchissement…" }
    );
  }

  $("btn-refresh").addEventListener("click", () => {
    forceRefreshTotals($("btn-refresh")).catch(reportError);
  });
  $("btn-settings-refresh").addEventListener("click", () => {
    forceRefreshTotals($("btn-settings-refresh")).catch(reportError);
  });
  $("btn-dedupe-transfers").addEventListener("click", () => {
    if (
      !confirm(
        "Supprimer les écritures simples qui doublonnent une jambe de virement déjà liée (même compte, même montant, date proche) ?"
      )
    ) {
      return;
    }
    const button = $("btn-dedupe-transfers");
    runBusy(
      async () => {
        const result = await api("api/maintenance/dedupe-transfer-peers", {
          method: "POST",
          body: "{}",
        });
        await refreshAll();
        const n = Number(result.removed) || 0;
        showToast(
          n
            ? n > 1
              ? `${n} doublons de virement supprimés`
              : "1 doublon de virement supprimé"
            : "Aucun doublon trouvé",
          n ? "ok" : undefined
        );
      },
      { button, label: "Réparation…" }
    ).catch(reportError);
  });

  // --------------------------------------------------------------- handlers

  function updateStatsBack() {
    $("stats-back").hidden = state.stats.returnToAccount == null;
  }

  els.tabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      // Tapping the already active "Comptes" tab goes back to the list (iOS style).
      if (tab.dataset.view === "accounts" && state.activeView === "accounts") {
        closeAccountDetail();
      }
      if (tab.dataset.view === "stats") {
        state.stats.returnToAccount = null;
        updateStatsBack();
      }
      switchView(tab.dataset.view);
    });
  });

  $("stats-back").addEventListener("click", () => {
    const id = state.stats.returnToAccount;
    state.stats.returnToAccount = null;
    updateStatsBack();
    if (id == null) return;
    switchView("accounts");
    if (state.accountDetail.id === id) {
      showAccountMain();
      $("accounts-overview").hidden = true;
      $("account-detail").hidden = false;
    } else {
      openAccountDetail(id).catch(reportError);
    }
  });

  document.querySelectorAll("[data-close]").forEach((button) => {
    button.addEventListener("click", () => {
      $(button.dataset.close).close();
    });
  });

  let txDetailContext = null;

  $("btn-tx-detail-edit").addEventListener("click", () => {
    const tx = txDetailContext && txDetailContext.tx;
    if (!tx) return;
    $("tx-detail-dialog").close();
    editTransactionFromList(tx);
  });

  // Keep the page from scrolling under an open modal (touch + mouse wheel).
  let dialogScrollY = 0;
  const syncDialogScrollLock = () => {
    const open = document.querySelector("dialog[open]");
    if (open) {
      if (!document.body.classList.contains("dialog-open")) {
        dialogScrollY = window.scrollY;
        document.body.classList.add("dialog-open");
        document.body.style.top = `-${dialogScrollY}px`;
      }
    } else if (document.body.classList.contains("dialog-open")) {
      document.body.classList.remove("dialog-open");
      document.body.style.top = "";
      window.scrollTo(0, dialogScrollY);
    }
  };
  document.querySelectorAll("dialog").forEach((dialog) => {
    dialog.addEventListener("toggle", syncDialogScrollLock);
  });

  $("btn-new-account").addEventListener("click", () => openAccountDialog(null));
  $("account-type").addEventListener("change", updateAccountFormForType);
  $("crypto-address-chain")?.addEventListener("change", updateCryptoAddressDialogUi);
  $("crypto-address-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const account = detailAccount();
    if (!account || account.type !== "crypto") return;
    const addressId = $("crypto-address-id").value;
    const payload = {
      label: $("crypto-address-label").value.trim(),
      chain: $("crypto-address-chain").value,
      address: $("crypto-address-value").value.trim(),
    };
    const submitBtn =
      event.submitter ||
      $("crypto-address-form").querySelector('button[type="submit"]');
    try {
      await runBusy(
        async () => {
          if (addressId) {
            await api(
              `api/accounts/${account.id}/crypto/addresses/${addressId}`,
              { method: "PUT", body: JSON.stringify(payload) }
            );
            showToast("Adresse mise à jour", "ok");
          } else {
            await api(`api/accounts/${account.id}/crypto/addresses`, {
              method: "POST",
              body: JSON.stringify(payload),
            });
            showToast("Adresse ajoutée", "ok");
          }
          $("crypto-address-dialog").close();
          const updated = await api(`api/accounts/${account.id}`);
          const index = state.accounts.findIndex((entry) => entry.id === account.id);
          if (index >= 0) state.accounts[index] = updated;
          renderAccountHeader(updated);
          renderAccounts();
        },
        { button: submitBtn, label: "Enregistrement…" }
      );
    } catch (error) {
      reportError(error);
    }
  });
  document.querySelectorAll('input[name="account-credit-mode"]').forEach((radio) => {
    radio.addEventListener("change", updateAccountFormForType);
  });
  $("btn-quick-add").addEventListener("click", () => openTransactionDialog(null));
  $("btn-new-transaction").addEventListener("click", () =>
    openTransactionDialog(null)
  );
  $("btn-new-category").addEventListener("click", () =>
    openCategoryDialog(null, null)
  );
  $("btn-new-label").addEventListener("click", () => openLabelDialog(null));
  $("dash-all-tx").addEventListener("click", () => switchView("transactions"));

  $("dash-prev").addEventListener("click", () => changeMonth(-1));
  $("dash-next").addEventListener("click", () => changeMonth(1));
  $("bud-prev").addEventListener("click", () => changeMonth(-1));
  $("bud-next").addEventListener("click", () => changeMonth(1));
  $("btn-new-budget").addEventListener("click", () => openBudgetDialog(null));
  $("dash-all-budgets").addEventListener("click", () => switchView("budgets"));
  $("dash-budgets").addEventListener("click", (event) => {
    if (event.target.id === "dash-create-budget") {
      switchView("budgets");
      openBudgetDialog(null);
    }
  });
  $("dash-currency").addEventListener("change", (event) => {
    state.dashboard.currency = event.target.value;
    loadDashboard().catch(reportError);
  });
  $("dash-spending").addEventListener("click", (event) => {
    if (event.target.id === "dash-create-account") {
      switchView("accounts");
    openAccountDialog(null);
    }
  });

  // Filters
  const applyFilters = () => {
    readFilters();
    loadTransactions(true).catch(reportError);
  };
  const applyFiltersDebounced = debounce(applyFilters, 300);
  $("f-q").addEventListener("input", applyFiltersDebounced);
  $("btn-filters").addEventListener("click", () => {
    const panel = $("filters-panel");
    panel.hidden = !panel.hidden;
    $("btn-filters").setAttribute("aria-expanded", String(!panel.hidden));
  });
  [
    "f-account",
    "f-type",
    "f-category",
    "f-label",
    "f-reconciled",
    "f-from",
    "f-to",
  ].forEach((id) => $(id).addEventListener("change", applyFilters));
  $("f-reset").addEventListener("click", () => {
    $("f-q").value = "";
    ["f-account", "f-type", "f-category", "f-label", "f-reconciled"].forEach((id) => {
      $(id).value = "";
    });
    $("f-from").value = "";
    $("f-to").value = "";
    applyFilters();
  });
  els.loadMore.addEventListener("click", () => {
    runBusy(() => loadTransactions(false), {
      button: els.loadMore,
      label: "Chargement…",
    }).catch(reportError);
  });

  // Statistics page
  loadStatsPrefs();
  const reloadStats = () => {
    saveStatsPrefs();
    loadStats().catch(reportError);
  };
  $("st-period").addEventListener("change", (event) => {
    state.stats.period = event.target.value;
    if (state.stats.period === "custom" && !state.stats.from && !state.stats.to) {
      const range = { from: `${currentMonth()}-01`, to: todayIso() };
      state.stats.from = range.from;
      state.stats.to = range.to;
    }
    reloadStats();
  });
  ["st-from", "st-to"].forEach((id) =>
    $(id).addEventListener("change", () => {
      state.stats.from = $("st-from").value;
      state.stats.to = $("st-to").value;
      reloadStats();
    })
  );
  $("st-account").addEventListener("change", (event) => {
    state.stats.account_id = event.target.value;
    reloadStats();
  });
  $("st-currency").addEventListener("change", (event) => {
    state.stats.currency = event.target.value;
    reloadStats();
  });
  document.querySelectorAll('input[name="st-kind"]').forEach((radio) => {
    radio.addEventListener("change", () => {
      state.stats.kind = radio.value;
      if (state.stats.data) renderStatsCategories(state.stats.data);
    });
  });

  // Redraw the charts when the available width changes (rotation, resize).
  window.addEventListener(
    "resize",
    debounce(() => {
      const data = state.stats.data;
      if (state.activeView !== "stats" || !data) return;
      if (statsChartWidth() !== state.stats.chartWidth) renderStatsCharts(data);
    }, 200)
  );

  $("st-categories").addEventListener("click", (event) => {
    const button = event.target.closest("button[data-action='stats-open-tx']");
    const data = state.stats.data;
    if (!button || !data) return;
    $("f-q").value = "";
    ["f-type", "f-label", "f-reconciled"].forEach((id) => {
      $(id).value = "";
    });
    $("f-account").value = state.stats.account_id || "";
    $("f-category").value = button.dataset.categoryId;
    $("f-from").value = data.date_from;
    $("f-to").value = data.date_to;
    $("filters-panel").hidden = false;
    $("btn-filters").setAttribute("aria-expanded", "true");
    applyFilters();
    switchView("transactions");
    window.scrollTo(0, 0);
  });

  const showMonthDetail = (target) => {
    const group = target.closest("[data-month]");
    const data = state.stats.data;
    if (!group || !data) return;
    const entry = data.monthly.find((m) => m.month === group.dataset.month);
    if (!entry) return;
    document.querySelectorAll("#st-monthly .bar-group").forEach((node) => {
      node.classList.toggle("is-selected", node === group);
    });
    const cur = data.currency;
    $("st-monthly-readout").textContent = `${calendarMonthLabel(entry.month)} · Revenus ${money(entry.income, cur)} · Dépenses ${money(entry.expense, cur)} · Résultat ${money(entry.net, cur)}`;
  };
  $("st-monthly").addEventListener("click", (event) => showMonthDetail(event.target));
  $("st-monthly").addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      showMonthDetail(event.target);
    }
  });

  const bindBalanceChart = (key) => {
    const container = $(
      key === "st"
        ? "st-balance"
        : key === "af"
          ? "af-forecast"
          : key === "schDetail"
            ? "scheduled-detail-chart"
            : "sch-forecast"
    );
    const showPoint = (event) => {
      const svg = $(`${key}-balance-svg`);
      const chart = state.balanceCharts[key];
      if (!svg || !chart || !chart.points.length) return;
      const rect = svg.getBoundingClientRect();
      const svgX = ((event.clientX - rect.left) / rect.width) * chart.width;
      let nearest = chart.points[0];
      chart.points.forEach((point) => {
        if (Math.abs(point.x - svgX) < Math.abs(nearest.x - svgX)) nearest = point;
      });
      const marker = $(`${key}-balance-marker`);
      marker.setAttribute("x1", nearest.x);
      marker.setAttribute("x2", nearest.x);
      marker.hidden = false;
      const dotNode = $(`${key}-balance-dot`);
      dotNode.setAttribute("cx", nearest.x);
      dotNode.setAttribute("cy", nearest.y);
      dotNode.hidden = false;
      $(`${key}-balance-readout`).textContent = `${formatDate(nearest.date)} : ${money(nearest.balance, chart.currency)}`;
    };
    container.addEventListener("pointermove", showPoint);
    container.addEventListener("click", showPoint);
    container.addEventListener("pointerleave", (event) => {
      // On touch screens the selected point stays until another one is tapped.
      if (event.pointerType !== "mouse") return;
      const readout = $(`${key}-balance-readout`);
      if (!readout) return;
      readout.textContent = readout.dataset.default;
      $(`${key}-balance-marker`).hidden = true;
      $(`${key}-balance-dot`).hidden = true;
    });
  };
  bindBalanceChart("st");
  bindBalanceChart("sch");
  bindBalanceChart("af");
  bindBalanceChart("schDetail");

  // Transaction form interactions
  document.querySelectorAll('input[name="tx-type"]').forEach((radio) => {
    radio.addEventListener("change", () => {
      updateTxFormForType();
      const form = state.txForm;
      form.categoryTouched = false;
      form.labelsTouched = false;
      $("tx-suggest-hint").hidden = true;
      refreshSuggestions();
      refreshBudgetLine();
    });
  });
  $("transaction-description").addEventListener(
    "input",
    debounce(() => {
      if (els.transactionDialog.open) refreshSuggestions();
    }, 150)
  );
  $("transaction-template").addEventListener("change", (event) => {
    if (event.target.value) applyTemplate(event.target.value);
  });
  $("transaction-category").addEventListener("change", () => {
    state.txForm.categoryTouched = true;
    $("tx-suggest-hint").hidden = true;
    refreshBudgetLine();
  });
  $("transaction-account").addEventListener("change", refreshBudgetLine);
  $("transaction-date").addEventListener("change", refreshBudgetLine);
  $("transaction-labels").addEventListener("click", (event) => {
    const chip = event.target.closest("button[data-label-id]");
    if (!chip) return;
    state.txForm.labelsTouched = true;
    $("tx-suggest-hint").hidden = true;
    const id = Number(chip.dataset.labelId);
    if (state.selectedLabels.has(id)) {
      state.selectedLabels.delete(id);
    } else if (state.selectedLabels.size >= MAX_LABELS) {
      showToast(`Maximum ${MAX_LABELS} étiquettes par transaction`);
      return;
    } else {
      state.selectedLabels.add(id);
    }
    renderTxLabelChips();
  });
  $("category-type").addEventListener("change", () =>
    updateCategoryParentOptions("")
  );
  document.querySelectorAll('input[name="budget-period"]').forEach((radio) => {
    radio.addEventListener("change", updateBudgetFormForPeriod);
  });
  $("budget-currency").addEventListener("change", () => {
    fillBudgetAccountSelect(null);
  });
  $("budget-categories").addEventListener("click", (event) => {
    const chip = event.target.closest("button[data-category-id]");
    if (!chip) return;
    const id = Number(chip.dataset.categoryId);
    if (state.selectedBudgetCategories.has(id)) {
      state.selectedBudgetCategories.delete(id);
    } else {
      state.selectedBudgetCategories.add(id);
    }
    renderBudgetCategoryChips();
  });

  // Forms
  els.accountForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const id = $("account-id").value;
    const maxBalance = $("account-max-balance").value.trim();
    const type = $("account-type").value;
    const payload = {
      bank_name: $("account-bank").value.trim(),
      name: $("account-name").value.trim(),
      type,
      currency: $("account-currency").value.trim() || "EUR",
      initial_balance: Number($("account-initial-balance").value || 0),
      overdraft_limit: Number($("account-overdraft").value || 0),
      // null removes the cap on an existing account.
      max_balance: maxBalance === "" ? null : Number(maxBalance),
      excluded: $("account-excluded").checked,
      color: $("account-color").value,
      notes: $("account-notes").value.trim(),
    };
    if (type === "credit") {
      const mode = selectedCreditMode();
      payload.credit_mode = mode;
      payload.card_payment_account_id = Number($("account-card-payment-account").value);
      if (mode === "differe") {
        payload.card_settle_day = Number($("account-card-settle-day").value || 0);
        payload.loan_monthly_payment = null;
        payload.loan_insurance_monthly = null;
        payload.loan_first_payment = null;
        payload.loan_start_date = null;
        payload.loan_annual_rate = null;
      } else {
        const plafond = $("account-credit-plafond").value.trim();
        payload.max_balance = plafond === "" ? null : Number(plafond);
        payload.loan_monthly_payment = Number($("account-credit-monthly").value || 0);
        const insurance = $("account-credit-insurance").value.trim();
        payload.loan_insurance_monthly =
          insurance === "" ? 0 : Number(insurance);
        const taeg = $("account-credit-taeg").value.trim();
        payload.loan_annual_rate = taeg === "" ? null : Number(taeg);
        payload.loan_start_date = $("account-credit-start").value || null;
        const first = $("account-credit-first").value.trim();
        payload.loan_first_payment = first === "" ? null : Number(first);
        if (payload.loan_start_date) {
          const day = Number(payload.loan_start_date.split("-")[2] || 5);
          payload.card_settle_day = Math.min(28, Math.max(1, day));
        }
      }
    }
    if (type === "pret") {
      const principal = Number($("account-loan-principal").value || 0);
      const due = $("account-loan-due").value.trim();
      const monthly = $("account-loan-monthly").value.trim();
      const duration = $("account-loan-duration").value.trim();
      const insurance = $("account-loan-insurance").value.trim();
      const first = $("account-loan-first").value.trim();
      const start = $("account-loan-start").value.trim();
      const payAccount = $("account-loan-payment-account").value;
      payload.loan_counterparty = $("account-loan-counterparty").value.trim();
      payload.loan_principal = principal;
      payload.loan_due_date = due || null;
      payload.loan_monthly_payment = monthly === "" ? null : Number(monthly);
      payload.loan_duration_months = duration === "" ? null : Number(duration);
      payload.loan_insurance_monthly =
        insurance === "" ? null : Number(insurance);
      payload.loan_first_payment = first === "" ? null : Number(first);
      payload.loan_start_date = start || null;
      payload.loan_payment_account_id = payAccount ? Number(payAccount) : null;
      payload.initial_balance = -Math.abs(principal);
    }
    if (type === "crypto") {
      payload.initial_balance = 0;
      payload.overdraft_limit = 0;
      payload.max_balance = null;
    }
    const accountSubmit =
      event.submitter || els.accountForm.querySelector('button[type="submit"]');
    try {
      await runBusy(
        async () => {
          if (id) {
            await api(`api/accounts/${id}`, {
              method: "PUT",
              body: JSON.stringify(payload),
            });
            showToast("Compte mis à jour", "ok");
            els.accountDialog.close();
            await refreshAll();
          } else {
            const created = await api("api/accounts", {
              method: "POST",
              body: JSON.stringify(payload),
            });
            showToast("Compte créé", "ok");
            els.accountDialog.close();
            await refreshAll();
            const setupTypes = new Set(["courant", "epargne", "autre"]);
            if (setupTypes.has(created.type)) {
              openAccountSetupWizard(created);
            }
          }
        },
        { button: accountSubmit, label: "Enregistrement…" }
      );
    } catch (error) {
      reportError(error);
    }
  });

  els.transactionForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const id = $("transaction-id").value;
    const type = currentTxType();
    const isTransfer = type === "transfer";
    const accountId = Number($("transaction-account").value);
    const toAccountId = Number($("transaction-to-account").value);
    if (isTransfer && accountId === toAccountId) {
      showToast("Choisissez deux comptes différents");
      return;
    }
    const categoryValue = $("transaction-category").value;
    if (state.txForm.mode === "template") {
      const templateId = state.txForm.templateId;
      const amountText = $("transaction-amount").value.trim();
      const templatePayload = {
        name: $("transaction-name").value.trim(),
        type,
        account_id: accountId,
        to_account_id: isTransfer ? toAccountId : null,
        amount: amountText ? Math.abs(Number(amountText)) : null,
        description: $("transaction-description").value.trim(),
        category_id: !isTransfer && categoryValue ? Number(categoryValue) : null,
        label_ids: isTransfer ? [] : [...state.selectedLabels],
      };
      const txSubmit =
        event.submitter || els.transactionForm.querySelector('button[type="submit"]');
      try {
        await runBusy(
          async () => {
            await api(templateId ? `api/templates/${templateId}` : "api/templates", {
              method: templateId ? "PUT" : "POST",
              body: JSON.stringify(templatePayload),
            });
            showToast(templateId ? "Modèle mis à jour" : "Modèle créé", "ok");
            els.transactionDialog.close();
            await loadTemplates();
          },
          { button: txSubmit, label: "Enregistrement…" }
        );
      } catch (error) {
        reportError(error);
      }
      return;
    }
    const payload = {
      type,
      account_id: accountId,
      to_account_id: isTransfer ? toAccountId : null,
      amount: Math.abs(Number($("transaction-amount").value || 0)),
      description: $("transaction-description").value.trim(),
      notes: $("transaction-notes").value.trim(),
      category_id: !isTransfer && categoryValue ? Number(categoryValue) : null,
      label_ids: isTransfer ? [] : [...state.selectedLabels],
      date: $("transaction-date").value,
    };
    const txSubmit =
      event.submitter || els.transactionForm.querySelector('button[type="submit"]');
    try {
      await runBusy(
        async () => {
          if (id) {
            await api(`api/transactions/${id}`, {
              method: "PUT",
              body: JSON.stringify(payload),
            });
            showToast("Transaction mise à jour", "ok");
          } else {
            await api("api/transactions", {
              method: "POST",
              body: JSON.stringify(payload),
            });
            showToast("Transaction créée", "ok");
          }
          els.transactionDialog.close();
          await refreshAll();
        },
        { button: txSubmit, label: "Enregistrement…" }
      );
    } catch (error) {
      reportError(error);
    }
  });

  els.categoryForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const id = $("category-id").value;
    const parent = $("category-parent").value;
    const payload = {
      name: $("category-name").value.trim(),
      type: $("category-type").value,
      color: $("category-color").value,
      parent_id: parent ? Number(parent) : null,
    };
    const categorySubmit =
      event.submitter || els.categoryForm.querySelector('button[type="submit"]');
    try {
      await runBusy(
        async () => {
          if (id) {
            await api(`api/categories/${id}`, {
              method: "PUT",
              body: JSON.stringify(payload),
            });
            showToast("Catégorie mise à jour", "ok");
          } else {
            await api("api/categories", {
              method: "POST",
              body: JSON.stringify(payload),
            });
            showToast("Catégorie créée", "ok");
          }
          els.categoryDialog.close();
          await refreshAll();
        },
        { button: categorySubmit, label: "Enregistrement…" }
      );
    } catch (error) {
      reportError(error);
    }
  });

  els.budgetForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const id = $("budget-id").value;
    const period = currentBudgetPeriod();
    const accountEl = $("budget-account");
    const accountValue = accountEl ? accountEl.value : "";
    const payload = {
      name: $("budget-name").value.trim(),
      amount: Number($("budget-amount").value || 0),
      currency: $("budget-currency").value,
      period_type: period,
      start_date: period === "custom" ? $("budget-start").value : null,
      end_date: period === "custom" ? $("budget-end").value : null,
      rollover: period === "monthly" && $("budget-rollover").checked,
      account_id: accountValue ? Number(accountValue) : null,
      category_ids: [...state.selectedBudgetCategories],
    };
    if (period === "custom" && payload.start_date > payload.end_date) {
      showToast("La date de début doit précéder la date de fin");
      return;
    }
    const query = queryString({ month: state.dashboard.month });
    const budgetSubmit =
      event.submitter || els.budgetForm.querySelector('button[type="submit"]');
    try {
      await runBusy(
        async () => {
          if (id) {
            await api(`api/budgets/${id}${query}`, {
              method: "PUT",
              body: JSON.stringify(payload),
            });
            showToast("Budget mis à jour", "ok");
          } else {
            await api(`api/budgets${query}`, {
              method: "POST",
              body: JSON.stringify(payload),
            });
            showToast("Budget créé", "ok");
          }
          els.budgetDialog.close();
          await refreshAll();
        },
        { button: budgetSubmit, label: "Enregistrement…" }
      );
    } catch (error) {
      reportError(error);
    }
  });

  $("budgets-list").addEventListener("click", async (event) => {
    const button = event.target.closest("button[data-action]");
    if (!button) return;
    const item = button.closest("[data-budget-id]");
    const id = Number(item.dataset.budgetId);
    const budget = state.budgets.find((entry) => entry.id === id);
    if (button.dataset.action === "edit-budget") {
      openBudgetDialog(budget);
      return;
    }
    if (button.dataset.action === "delete-budget") {
      if (!confirm(`Supprimer le budget « ${budget.name} » ?`)) return;
      try {
        await api(`api/budgets/${id}`, { method: "DELETE" });
        showToast("Budget supprimé", "ok");
        await refreshAll();
      } catch (error) {
        reportError(error);
      }
    }
  });

  els.labelForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const id = $("label-id").value;
    const payload = {
      name: $("label-name").value.trim(),
      color: $("label-color").value,
    };
    const labelSubmit =
      event.submitter || els.labelForm.querySelector('button[type="submit"]');
    try {
      await runBusy(
        async () => {
          if (id) {
            await api(`api/labels/${id}`, {
              method: "PUT",
              body: JSON.stringify(payload),
            });
            showToast("Étiquette mise à jour", "ok");
          } else {
            await api("api/labels", {
              method: "POST",
              body: JSON.stringify(payload),
            });
            showToast("Étiquette créée", "ok");
          }
          els.labelDialog.close();
          await refreshAll();
        },
        { button: labelSubmit, label: "Enregistrement…" }
      );
    } catch (error) {
      reportError(error);
    }
  });

  // List actions
  // A click on a card opens the account page, where Modifier / Clôturer /
  // Supprimer live in the options menu.
  // Sort / group order of the accounts list (remembered on this device).
  const SORT_KEY = "wallet-accounts-sort";
  const SORT_VALUES = ["bank", "type", "amount_desc", "amount_asc"];
  try {
    const saved = localStorage.getItem(SORT_KEY);
    if (SORT_VALUES.includes(saved)) els.accountsSort.value = saved;
  } catch {
    // Storage may be unavailable (private mode); keep the default order.
  }
  els.accountsSort.addEventListener("change", () => {
    try {
      localStorage.setItem(SORT_KEY, els.accountsSort.value);
    } catch {
      // Ignore storage errors.
    }
    renderAccounts();
  });

  els.accountsList.addEventListener("click", (event) => {
    const item = event.target.closest("[data-account-id]");
    if (!item) return;
    openAccountDetail(Number(item.dataset.accountId)).catch(reportError);
  });

  els.accountsList.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" && event.key !== " ") return;
    const card = event.target.closest(".account-card");
    // Only react when the card itself has focus, not its inner buttons.
    if (!card || event.target !== card) return;
    event.preventDefault();
    openAccountDetail(Number(card.dataset.accountId)).catch(reportError);
  });

  // Account page
  $("account-back").addEventListener("click", closeAccountDetail);
  $("ad-stats").addEventListener("click", () => {
    const id = state.accountDetail.id;
    if (id == null) return;
    state.stats.account_id = String(id);
    state.stats.returnToAccount = id;
    saveStatsPrefs();
    updateStatsBack();
    switchView("stats");
  });
  $("ad-forecast").addEventListener("click", () => {
    openAccountForecast().catch(reportError);
  });
  els.accountForecastDialog.addEventListener("close", () => {
    state.accountDetail.forecastOpen = false;
  });
  $("ad-goal").addEventListener("click", () => {
    openAccountGoals().catch(reportError);
  });
  $("ag-back").addEventListener("click", () => {
    state.goalsReturnToAccount = null;
    showAccountMain();
  });
  $("ag-new").addEventListener("click", () => openGoalDialog(null));
  const openAccountQuickAdd = () => {
    if ($("ad-add")?.disabled) return;
    openTransactionDialog(null, state.accountDetail.id);
  };
  $("ad-add").addEventListener("click", openAccountQuickAdd);

  function updateAccountAddFab() {
    const fab = $("ad-add-fab");
    const addBtn = $("ad-add");
    if (!fab || !addBtn) return;
    const detailOpen = !$("account-detail").hidden;
    const mainOpen = !$("account-main").hidden;
    const addAllowed = !addBtn.hidden && !addBtn.disabled;
    let headerOffscreen = false;
    if (detailOpen && mainOpen && addAllowed) {
      const rect = addBtn.getBoundingClientRect();
      headerOffscreen = rect.bottom <= 0 || rect.top >= window.innerHeight;
    }
    fab.hidden = !(detailOpen && mainOpen && addAllowed && headerOffscreen);
  }

  window.addEventListener("scroll", updateAccountAddFab, { passive: true });
  window.addEventListener("resize", updateAccountAddFab);
  $("ad-add-fab").addEventListener("click", openAccountQuickAdd);
  $("ad-budgets").addEventListener("click", () => {
    runBusy(() => openAccountBudgetsDialog(), {
      label: "Chargement…",
    }).catch(reportError);
  });
  $("ad-scheduled").addEventListener("click", () => {
    runBusy(() => openAccountScheduledDialog(), {
      label: "Chargement…",
    }).catch(reportError);
  });
  $("account-scheduled-list").addEventListener("click", async (event) => {
    const button = event.target.closest("button[data-action]");
    if (!button) {
      const item = event.target.closest("[data-scheduled-id]");
      if (!item) return;
      const id = Number(item.dataset.scheduledId);
      const payment = accountScheduledList.find((entry) => entry.id === id);
      if (!payment) return;
      runBusy(() => openScheduledDetail(payment), {
        label: "Chargement…",
      }).catch(reportError);
      return;
    }
    if (button.dataset.action === "tx-menu") {
      const menu = button.parentElement.querySelector(".menu");
      closeTxMenus(menu);
      menu.hidden = !menu.hidden;
      button.setAttribute("aria-expanded", String(!menu.hidden));
      if (!menu.hidden) {
        const room = window.innerHeight - button.getBoundingClientRect().bottom;
        menu.classList.toggle("up", room < 190);
      }
      return;
    }
    closeTxMenus();
    const item = button.closest("[data-scheduled-id]");
    if (!item) return;
    const id = Number(item.dataset.scheduledId);
    const payment = accountScheduledList.find((entry) => entry.id === id);
    if (!payment) return;
    try {
      if (button.dataset.action === "edit-scheduled") {
        els.accountScheduledDialog.close();
        openScheduledDialog(payment);
        return;
      }
      if (button.dataset.action === "toggle-scheduled") {
        await api(`api/scheduled/${id}`, {
          method: "PUT",
          body: JSON.stringify(
            schedulePayload(payment, { active: !payment.active })
          ),
        });
        showToast(payment.active ? "Paiement mis en pause" : "Paiement repris");
        const accountId = state.accountDetail.id;
        accountScheduledList = (await api("api/scheduled")).filter(
          (entry) =>
            Number(entry.account_id) === accountId ||
            Number(entry.to_account_id) === accountId
        );
        renderAccountScheduledList(accountScheduledList);
        return;
      }
      if (button.dataset.action === "delete-scheduled") {
        if (
          !confirm(
            `Supprimer le paiement planifié « ${payment.name} » ? Les transactions déjà créées sont conservées.`
          )
        ) {
          return;
        }
        await api(`api/scheduled/${id}`, { method: "DELETE" });
        showToast("Paiement supprimé", "ok");
        accountScheduledList = accountScheduledList.filter(
          (entry) => entry.id !== id
        );
        renderAccountScheduledList(accountScheduledList);
      }
    } catch (error) {
      reportError(error);
    }
  });
  $("account-budgets-list").addEventListener("click", async (event) => {
    const button = event.target.closest("button[data-action]");
    if (!button) return;
    const item = button.closest("[data-budget-id]");
    if (!item) return;
    const id = Number(item.dataset.budgetId);
    const budget = accountBudgetsList.find((entry) => entry.id === id);
    if (!budget) return;
    if (button.dataset.action === "edit-budget") {
      els.accountBudgetsDialog.close();
      openBudgetDialog(budget);
      return;
    }
    if (button.dataset.action === "delete-budget") {
      if (!confirm(`Supprimer le budget « ${budget.name} » ?`)) return;
      try {
        await api(`api/budgets/${id}`, { method: "DELETE" });
        showToast("Budget supprimé", "ok");
        accountBudgetsList = accountBudgetsList.filter(
          (entry) => entry.id !== id
        );
        renderAccountBudgetsList(accountBudgetsList);
        await refreshAll();
      } catch (error) {
        reportError(error);
      }
    }
  });
  // Options menu (Modifier / Clôturer / Supprimer)
  const closeAccountMenu = () => {
    $("ad-menu").hidden = true;
    $("ad-menu-btn").setAttribute("aria-expanded", "false");
  };
  $("ad-menu-btn").addEventListener("click", (event) => {
    event.stopPropagation();
    const menu = $("ad-menu");
    menu.hidden = !menu.hidden;
    $("ad-menu-btn").setAttribute("aria-expanded", String(!menu.hidden));
    if (!menu.hidden) $("ad-edit").focus();
  });
  $("ad-menu").addEventListener("click", closeAccountMenu);
  document.addEventListener("click", (event) => {
    if (!event.target.closest(".menu-wrap")) closeAccountMenu();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !$("ad-menu").hidden) {
      closeAccountMenu();
      $("ad-menu-btn").focus();
    }
  });
  $("ad-edit").addEventListener("click", () => {
    const account = detailAccount();
    if (account) openAccountDialog(account);
  });
  $("ad-repay").addEventListener("click", () => {
    const account = detailAccount();
    const debt = primaryLinkedLoanDebt(account);
    if (debt && Number(debt.remaining_amount) > 0) {
      openDebtPaymentDialog({ ...debt, account_name: account.name });
    }
  });
  $("ad-schedule-loan").addEventListener("click", () => {
    const account = detailAccount();
    const debt = primaryLinkedLoanDebt(account);
    if (!debt) return;
    if (account.type === "pret" && Number(debt.remaining_amount) <= 0) return;
    if (debt.monthly_payment == null || Number(debt.monthly_payment) <= 0) {
      showToast(
        account.type === "credit"
          ? "Indiquez d’abord la mensualité de la carte"
          : "Indiquez d’abord la mensualité du prêt"
      );
      return;
    }
    if (debt.scheduled_payment_id) {
      showToast("Un paiement est déjà planifié");
      return;
    }
    const monthsLeft =
      account.type === "pret"
        ? (debt.next_payment && debt.next_payment.months_left) ||
          (debt.schedule && debt.schedule.length) ||
          debt.duration_months ||
          null
        : null;
    openScheduledDialog({
      name: `Mensualité ${account.name}`,
      type: "expense",
      account_id: debt.payment_account_id || account.card_payment_account_id || null,
      amount: debt.monthly_payment,
      start_date: debt.start_date || todayIso(),
      frequency: "monthly",
      interval_count: 1,
      max_occurrences: monthsLeft,
      end_date: null,
      debt_id: debt.id,
      labels: [],
    });
  });

  function nextCardSettleDate(day) {
    const settleDay = Math.min(28, Math.max(1, Number(day) || 1));
    const today = todayIso();
    let [year, month] = today.split("-").map(Number);
    const daysIn = (y, m) => new Date(y, m, 0).getDate();
    let candidate = `${year}-${String(month).padStart(2, "0")}-${String(
      Math.min(settleDay, daysIn(year, month))
    ).padStart(2, "0")}`;
    if (candidate <= today) {
      month += 1;
      if (month > 12) {
        month = 1;
        year += 1;
      }
      candidate = `${year}-${String(month).padStart(2, "0")}-${String(
        Math.min(settleDay, daysIn(year, month))
      ).padStart(2, "0")}`;
    }
    return candidate;
  }

  $("ad-schedule-card").addEventListener("click", () => {
    const account = detailAccount();
    if (
      !account ||
      account.type !== "credit" ||
      account.credit_mode !== "differe" ||
      !account.card_payment_account_id
    ) {
      return;
    }
    if (account.card_settle_scheduled) {
      showToast("Un prélèvement est déjà planifié pour cette carte");
      return;
    }
    const owed = Math.max(
      0.01,
      Number(account.display_owed ?? account.owed ?? 0) || 0.01
    );
    openScheduledDialog({
      name: `Prélèvement ${account.name}`,
      type: "transfer",
      account_id: account.card_payment_account_id,
      to_account_id: account.id,
      amount: owed,
      start_date: nextCardSettleDate(account.card_settle_day),
      frequency: "monthly",
      interval_count: 1,
      max_occurrences: null,
      end_date: null,
      labels: [],
    });
  });
  $("ad-link-scheduled").addEventListener("click", () => {
    openLinkScheduledDialog().catch(reportError);
  });
  $("ad-archive").addEventListener("click", async () => {
    const account = detailAccount();
    if (account) await toggleAccountArchive(account);
  });
  $("ad-delete").addEventListener("click", async () => {
    const account = detailAccount();
    if (account) await deleteAccountWithConfirm(account);
  });
  const changeAccountMonth = (delta) => {
    const account = detailAccount();
    if (account && (account.type === "pret" || account.type === "credit")) return;
    clearAccountSelection({ render: false });
    state.accountDetail.month = shiftMonth(state.accountDetail.month, delta);
    runBusy(
      () =>
        Promise.all([
          loadAccountSummary(),
          loadAccountTransactions(true),
          loadAccountUpcoming(),
        ]),
      { label: "Chargement…" }
    ).catch(reportError);
  };
  $("ad-prev").addEventListener("click", () => changeAccountMonth(-1));
  $("ad-next").addEventListener("click", () => changeAccountMonth(1));
  $("ad-q").addEventListener("input", debounce(applyAccountFilters, 300));
  $("ad-filters-btn").addEventListener("click", () => {
    const panel = $("ad-filters-panel");
    panel.hidden = !panel.hidden;
    $("ad-filters-btn").setAttribute("aria-expanded", String(!panel.hidden));
  });
  ["ad-reconciled", "ad-from", "ad-to"].forEach((id) =>
    $(id).addEventListener("change", applyAccountFilters)
  );
  $("ad-reset").addEventListener("click", () => {
    ["ad-q", "ad-reconciled", "ad-from", "ad-to"].forEach((id) => {
      $(id).value = "";
    });
    applyAccountFilters();
  });
  $("ad-load-more").addEventListener("click", () => {
    runBusy(() => loadAccountTransactions(false), {
      button: $("ad-load-more"),
      label: "Chargement…",
    }).catch(reportError);
  });

  // Edit / delete buttons shared by the transactions list and the account page.
  const closeTxMenus = (except) => {
    document.querySelectorAll(".tx-menu .menu:not([hidden])").forEach((menu) => {
      if (menu === except) return;
      menu.hidden = true;
      menu.classList.remove("up");
      menu.parentElement
        .querySelector("[data-action='tx-menu']")
        .setAttribute("aria-expanded", "false");
    });
  };
  document.addEventListener("click", (event) => {
    if (!event.target.closest(".tx-menu")) closeTxMenus();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closeTxMenus();
  });

  // ``list`` describes the list the handler is attached to: how to read its
  // transactions, redraw it, reload it and whether a pointage filter is active.
  function updateTxDetailChrome() {
    const ctx = txDetailContext;
    const prevBtn = $("btn-tx-detail-prev");
    const nextBtn = $("btn-tx-detail-next");
    const reconcileBtn = $("btn-tx-detail-reconcile");
    const matchBtn = $("btn-tx-detail-match");
    if (!ctx || !ctx.tx) {
      prevBtn.disabled = true;
      nextBtn.disabled = true;
      matchBtn.hidden = true;
      return;
    }
    const list = ctx.get();
    const index = list.findIndex((entry) => entry.id === ctx.tx.id);
    prevBtn.disabled = index <= 0;
    nextBtn.disabled = index < 0 || index >= list.length - 1;
    reconcileBtn.textContent = ctx.tx.reconciled ? "Dépointer" : "Pointer";
    matchBtn.hidden = Boolean(ctx.tx.scheduled_payment_id);
  }

  function openTransactionDetail(tx, list) {
    if (list) {
      txDetailContext = {
        tx,
        get: list.get,
        render: list.render,
        reload: list.reload,
        filtered: list.filtered,
      };
    } else if (txDetailContext) {
      txDetailContext.tx = tx;
    } else {
      txDetailContext = { tx, get: () => [tx], render: () => {}, reload: async () => {}, filtered: () => false };
    }
    $("tx-detail-id").value = String(tx.id);
    const isTransfer = tx.type === "transfer";
    const positive = tx.amount >= 0;
    const typeLabel = isTransfer
      ? "Virement"
      : positive
        ? "Recette"
        : "Dépense";
    const currency =
      (state.accounts.find((account) => account.id === tx.account_id) || {})
        .currency || "EUR";
    let accountValue;
    if (isTransfer) {
      const peer = tx.peer_account_name || "?";
      accountValue = positive
        ? `${peer} → ${tx.account_name}`
        : `${tx.account_name} → ${peer}`;
    } else {
      accountValue = tx.account_name || "—";
    }
    const labels = (tx.labels || []).map((label) => label.name).filter(Boolean);
    const rows = [
      ["Type", typeLabel],
      ["Date", formatDate(tx.date)],
      ["Montant", money(Math.abs(tx.amount), currency)],
      ["Libellé", tx.description || "—"],
      ["Compte", accountValue],
    ];
    if (tx.notes) {
      rows.push(["Observation", tx.notes]);
    }
    if (!isTransfer) {
      rows.push(["Catégorie", tx.category_name || tx.category || "—"]);
      rows.push(["Étiquettes", labels.length ? labels.join(", ") : "—"]);
    }
    if (tx.scheduled_payment_id) {
      rows.push(["Récurrente", tx.scheduled_name || "Paiement planifié"]);
    }
    rows.push(["Pointage", tx.reconciled ? "Pointée" : "Non pointée"]);
    $("tx-detail-facts").innerHTML = rows
      .map(
        ([label, value]) =>
          `<div><dt>${escapeHtml(label)}</dt><dd>${escapeHtml(String(value))}</dd></div>`
      )
      .join("");
    updateTxDetailChrome();
    const dialog = $("tx-detail-dialog");
    if (!dialog.open) dialog.showModal();
  }

  function matchScheduledCandidates(tx) {
    const payments = state.scheduled.payments || [];
    const amount = Math.abs(Number(tx.amount));
    return payments
      .filter(
        (payment) =>
          payment.active &&
          payment.next_date &&
          payment.type === tx.type
      )
      .map((payment) => {
        let score = 0;
        if (payment.account_id === tx.account_id) score += 2;
        if (Math.abs(Number(payment.amount) - amount) < 0.02) score += 2;
        else if (Math.abs(Number(payment.amount) - amount) / Math.max(amount, 1) < 0.1) {
          score += 1;
        }
        return { payment, score };
      })
      .sort(
        (a, b) =>
          b.score - a.score || a.payment.name.localeCompare(b.payment.name, "fr")
      )
      .map((entry) => entry.payment);
  }

  async function openTxMatchScheduledDialog() {
    const ctx = txDetailContext;
    if (!ctx || !ctx.tx || ctx.tx.scheduled_payment_id) return;
    const tx = ctx.tx;
    state.scheduled.payments = await api("api/scheduled");
    const candidates = matchScheduledCandidates(tx);
    if (!candidates.length) {
      showToast("Aucun paiement planifié correspondant");
      return;
    }
    $("tx-match-transaction-id").value = String(tx.id);
    $("tx-match-scheduled-select").innerHTML = candidates
      .map((payment) => {
        const currency =
          payment.account_currency ||
          (state.accounts.find((account) => account.id === payment.account_id) || {})
            .currency ||
          "EUR";
        const meta = [
          money(payment.amount, currency),
          payment.next_date ? formatDate(payment.next_date) : null,
          payment.account_name || null,
        ]
          .filter(Boolean)
          .join(" · ");
        return `<option value="${payment.id}">${escapeHtml(payment.name)} — ${escapeHtml(
          meta
        )}</option>`;
      })
      .join("");
    $("tx-match-scheduled-dialog").showModal();
  }

  function shiftTxDetail(delta) {
    const ctx = txDetailContext;
    if (!ctx || !ctx.tx) return;
    const list = ctx.get();
    const index = list.findIndex((entry) => entry.id === ctx.tx.id);
    if (index < 0) return;
    const next = list[index + delta];
    if (!next) return;
    openTransactionDetail(next);
  }

  const openTransactionFromList = (tx, list) => {
    openTransactionDetail(tx, list);
  };

  $("btn-tx-detail-prev").addEventListener("click", () => shiftTxDetail(-1));
  $("btn-tx-detail-next").addEventListener("click", () => shiftTxDetail(1));
  $("btn-tx-detail-match").addEventListener("click", () => {
    openTxMatchScheduledDialog().catch(reportError);
  });
  $("tx-match-scheduled-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const transactionId = Number($("tx-match-transaction-id").value);
    const scheduledId = Number($("tx-match-scheduled-select").value);
    if (!transactionId || !scheduledId) return;
    const submit =
      event.submitter ||
      $("tx-match-scheduled-form").querySelector('button[type="submit"]');
    try {
      await runBusy(
        async () => {
          const result = await api(`api/scheduled/${scheduledId}/match`, {
            method: "POST",
            body: JSON.stringify({ transaction_id: transactionId }),
          });
          showToast(
            result.debt_repayment
              ? "Rapprochée (remboursement enregistré)"
              : "Opération rapprochée",
            "ok"
          );
          $("tx-match-scheduled-dialog").close();
          const updated = result.transaction;
          await refreshAll();
          if (txDetailContext) {
            const list = txDetailContext.get();
            const idx = list.findIndex((entry) => entry.id === updated.id);
            const next = idx >= 0 ? list[idx] : updated;
            openTransactionDetail(next);
          }
        },
        { button: submit, label: "Rapprochement…" }
      );
    } catch (error) {
      reportError(error);
    }
  });
  $("btn-tx-detail-reconcile").addEventListener("click", async () => {
    const ctx = txDetailContext;
    if (!ctx || !ctx.tx) return;
    const tx = ctx.tx;
    const button = $("btn-tx-detail-reconcile");
    try {
      await runBusy(
        async () => {
          const updated = await api(`api/transactions/${tx.id}/reconciled`, {
            method: "PUT",
            body: JSON.stringify({ reconciled: !tx.reconciled }),
          });
          tx.reconciled = updated.reconciled;
          showToast(updated.reconciled ? "Pointée" : "Dépointée", "ok");
          if (ctx.filtered()) {
            await ctx.reload();
            const refreshed = ctx.get().find((entry) => entry.id === tx.id);
            if (refreshed) {
              openTransactionDetail(refreshed);
            } else {
              $("tx-detail-dialog").close();
              showToast("Opération hors filtre après pointage");
            }
          } else {
            ctx.render();
            openTransactionDetail(tx);
          }
        },
        { button, overlay: false }
      );
    } catch (error) {
      reportError(error);
    }
  });
  document.addEventListener("keydown", (event) => {
    const dialog = $("tx-detail-dialog");
    if (!dialog.open) return;
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    const tag = (event.target && event.target.tagName) || "";
    if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA") return;
    event.preventDefault();
    shiftTxDetail(event.key === "ArrowLeft" ? -1 : 1);
  });

  const editTransactionFromList = (tx) => {
    if (
      tx.reconciled &&
      !confirm("Cette opération est pointée. La modifier quand même ?")
    ) {
      return;
    }
    openTransactionDialog(tx);
  };

  const handleTransactionClick = (list) => async (event) => {
    const getTransactions = list.get;
    const button = event.target.closest("button[data-action]");
    if (!button) {
      const item = event.target.closest("[data-transaction-id]");
      if (!item || !item.classList.contains("tx-item")) return;
      const id = Number(item.dataset.transactionId);
      const tx = getTransactions().find((entry) => entry.id === id);
      if (!tx) return;
      openTransactionFromList(tx, list);
      return;
    }
    if (button.dataset.action === "tx-menu") {
      const menu = button.parentElement.querySelector(".menu");
      closeTxMenus(menu);
      menu.hidden = !menu.hidden;
      button.setAttribute("aria-expanded", String(!menu.hidden));
      if (!menu.hidden) {
        // Open upward when there is no room below (tab bar included).
        const room = window.innerHeight - button.getBoundingClientRect().bottom;
        menu.classList.toggle("up", room < 210);
      }
      return;
    }
    closeTxMenus();
    const item = button.closest("[data-transaction-id]");
    const id = Number(item.dataset.transactionId);
    const tx = getTransactions().find((entry) => entry.id === id);
    if (!tx) return;
    if (button.dataset.action === "toggle-reconciled") {
      try {
        await runBusy(
          async () => {
            const updated = await api(`api/transactions/${id}/reconciled`, {
              method: "PUT",
              body: JSON.stringify({ reconciled: !tx.reconciled }),
            });
            tx.reconciled = updated.reconciled;
            showToast(updated.reconciled ? "Pointée" : "Dépointée", "ok");
            if (list.filtered()) {
              await list.reload();
            } else {
              list.render();
            }
          },
          { button, overlay: false }
        );
      } catch (error) {
        reportError(error);
      }
      return;
    }
    if (button.dataset.action === "save-template") {
      const isTransfer = tx.type === "transfer";
      const suggested = (tx.description || tx.category_name || "").slice(0, 120);
      const answer = prompt("Nom du modèle", suggested);
      if (answer === null) return;
      const name = answer.trim();
      if (!name) {
        showToast("Donnez un nom au modèle");
        return;
      }
      try {
        await api("api/templates", {
          method: "POST",
          body: JSON.stringify({
            name,
            type: tx.type,
            account_id: isTransfer ? tx.transfer_from_account_id : tx.account_id,
            to_account_id: isTransfer ? tx.transfer_to_account_id : null,
            amount: Math.abs(tx.amount),
            description: tx.description || "",
            category_id: isTransfer ? null : tx.category_id || null,
            label_ids: isTransfer ? [] : (tx.labels || []).map((label) => label.id),
          }),
        });
        showToast("Modèle enregistré", "ok");
        await loadTemplates();
      } catch (error) {
        reportError(error);
      }
      return;
    }
    if (button.dataset.action === "edit-transaction") {
      editTransactionFromList(tx);
      return;
    }
    if (button.dataset.action === "delete-transaction") {
      const message =
        (tx.reconciled ? "Cette opération est pointée. " : "") +
        (tx.type === "transfer"
          ? "Supprimer ce virement (les deux écritures) ?"
          : "Supprimer cette transaction ?");
      if (!confirm(message)) return;
      try {
        await api(`api/transactions/${id}`, { method: "DELETE" });
        showToast("Transaction supprimée", "ok");
        await refreshAll();
      } catch (error) {
        reportError(error);
      }
    }
  };

  els.transactionsList.addEventListener(
    "click",
    handleTransactionClick({
      get: () => state.transactions,
      render: renderTransactions,
      reload: () => loadTransactions(true),
      filtered: () => Boolean(state.filters.reconciled),
    })
  );

  const accountTxClick = handleTransactionClick({
    get: () => state.accountDetail.transactions,
    render: renderAccountTransactions,
    reload: () => loadAccountTransactions(true),
    filtered: () => Boolean(state.accountDetail.reconciled),
  });

  const LONG_PRESS_MS = 450;
  let adLongPressTimer = null;
  let adLongPressId = null;
  let adLongPressX = 0;
  let adLongPressY = 0;
  let adSuppressClick = false;

  function clearAdLongPress() {
    if (adLongPressTimer) {
      clearTimeout(adLongPressTimer);
      adLongPressTimer = null;
    }
    adLongPressId = null;
  }

  $("ad-tx-list").addEventListener(
    "pointerdown",
    (event) => {
      if (state.accountDetail.selection) return;
      if (event.pointerType === "mouse" && event.button !== 0) return;
      if (event.target.closest("button")) return;
      const item = event.target.closest("[data-transaction-id].tx-item");
      if (!item) return;
      clearAdLongPress();
      adLongPressId = Number(item.dataset.transactionId);
      adLongPressX = event.clientX;
      adLongPressY = event.clientY;
      adLongPressTimer = setTimeout(() => {
        adLongPressTimer = null;
        const id = adLongPressId;
        adLongPressId = null;
        if (!id) return;
        adSuppressClick = true;
        enterAccountSelection(id);
        if (navigator.vibrate) navigator.vibrate(12);
        setTimeout(() => {
          adSuppressClick = false;
        }, 500);
      }, LONG_PRESS_MS);
    },
    { passive: true }
  );
  $("ad-tx-list").addEventListener("pointerup", clearAdLongPress, { passive: true });
  $("ad-tx-list").addEventListener("pointercancel", clearAdLongPress, {
    passive: true,
  });
  $("ad-tx-list").addEventListener(
    "pointermove",
    (event) => {
      if (!adLongPressTimer) return;
      const dx = event.clientX - adLongPressX;
      const dy = event.clientY - adLongPressY;
      if (dx * dx + dy * dy > 64) clearAdLongPress();
    },
    { passive: true }
  );
  $("ad-tx-list").addEventListener("contextmenu", (event) => {
    if (event.target.closest("[data-transaction-id].tx-item")) {
      event.preventDefault();
    }
  });

  $("ad-tx-list").addEventListener("click", (event) => {
    if (adSuppressClick) {
      adSuppressClick = false;
      event.preventDefault();
      event.stopPropagation();
      return;
    }
    if (state.accountDetail.selection) {
      if (event.target.closest("button")) return;
      const item = event.target.closest("[data-transaction-id].tx-item");
      if (!item) return;
      toggleAccountSelection(Number(item.dataset.transactionId));
      return;
    }
    accountTxClick(event);
  });

  async function bulkSetReconciled(reconciled) {
    const txs = selectedAccountTransactions();
    if (!txs.length) return;
    const button = reconciled ? $("ad-bulk-reconcile") : $("ad-bulk-unreconcile");
    try {
      await runBusy(
        async () => {
          for (const tx of txs) {
            if (Boolean(tx.reconciled) === reconciled) continue;
            const updated = await api(`api/transactions/${tx.id}/reconciled`, {
              method: "PUT",
              body: JSON.stringify({ reconciled }),
            });
            tx.reconciled = updated.reconciled;
          }
          showToast(
            reconciled
              ? txs.length > 1
                ? `${txs.length} opérations pointées`
                : "Opération pointée"
              : txs.length > 1
                ? `${txs.length} opérations dépointées`
                : "Opération dépointée",
            "ok"
          );
          clearAccountSelection({ render: false });
          await refreshAccountDetail();
        },
        { button, label: reconciled ? "Pointage…" : "Dépointage…" }
      );
    } catch (error) {
      reportError(error);
    }
  }

  function openBulkCategoryDialog() {
    const txs = selectedAccountTransactions();
    if (!txs.length) return;
    if (txs.some((tx) => tx.type === "transfer")) {
      showToast("Impossible : la sélection contient un virement");
      return;
    }
    const types = new Set(txs.map((tx) => tx.type));
    if (types.size !== 1) {
      showToast("Impossible : mélange de dépenses et de recettes");
      return;
    }
    const type = [...types][0];
    setSelectOptions(
      $("ad-bulk-category-select"),
      '<option value="">Aucune catégorie</option>' + categoryOptionsForType(type),
      ""
    );
    $("ad-bulk-category-hint").textContent = `Appliquer une catégorie à ${
      txs.length
    } ${type === "expense" ? "dépense" : "recette"}${txs.length > 1 ? "s" : ""}.`;
    $("ad-bulk-category-dialog").showModal();
  }

  async function applyBulkCategory(categoryId) {
    const txs = selectedAccountTransactions().filter(
      (tx) => tx.type !== "transfer"
    );
    if (!txs.length) return;
    try {
      await runBusy(
        async () => {
          for (const tx of txs) {
            await api(`api/transactions/${tx.id}`, {
              method: "PUT",
              body: JSON.stringify({
                type: tx.type,
                account_id: tx.account_id,
                to_account_id: null,
                amount: Math.abs(Number(tx.amount)),
                description: tx.description || "",
                notes: tx.notes || "",
                category_id: categoryId,
                label_ids: (tx.labels || []).map((label) => label.id),
                date: tx.date,
              }),
            });
          }
          showToast(
            txs.length > 1
              ? `Catégorie mise à jour sur ${txs.length} opérations`
              : "Catégorie mise à jour",
            "ok"
          );
          clearAccountSelection({ render: false });
          await refreshAccountDetail();
        },
        {
          button: $("ad-bulk-category-form").querySelector('button[type="submit"]'),
          label: "Mise à jour…",
        }
      );
    } catch (error) {
      reportError(error);
    }
  }

  async function bulkDeleteSelected() {
    const txs = selectedAccountTransactions();
    if (!txs.length) return;
    const n = txs.length;
    const label = n > 1 ? `${n} opérations` : "cette opération";
    if (
      !confirm(
        `Supprimer ${label} sélectionnée${n > 1 ? "s" : ""} ?`
      )
    ) {
      return;
    }
    if (
      !confirm(
        `Confirmer la suppression définitive de ${n} opération${
          n > 1 ? "s" : ""
        } ? Cette action est irréversible.`
      )
    ) {
      return;
    }
    try {
      await runBusy(
        async () => {
          for (const tx of txs) {
            await api(`api/transactions/${tx.id}`, { method: "DELETE" });
          }
          showToast(
            n > 1 ? `${n} opérations supprimées` : "Opération supprimée",
            "ok"
          );
          clearAccountSelection({ render: false });
          await refreshAll();
        },
        { button: $("ad-bulk-delete"), label: "Suppression…" }
      );
    } catch (error) {
      reportError(error);
    }
  }

  $("ad-bulk-cancel").addEventListener("click", () => clearAccountSelection());
  $("ad-bulk-select-all").addEventListener("click", () => {
    selectAllAccountTransactions();
  });
  $("ad-bulk-select-none").addEventListener("click", () => {
    deselectAllAccountTransactions();
  });
  $("ad-bulk-reconcile").addEventListener("click", () => {
    bulkSetReconciled(true).catch(reportError);
  });
  $("ad-bulk-unreconcile").addEventListener("click", () => {
    bulkSetReconciled(false).catch(reportError);
  });
  $("ad-bulk-category").addEventListener("click", openBulkCategoryDialog);
  $("ad-bulk-delete").addEventListener("click", () => {
    bulkDeleteSelected().catch(reportError);
  });
  $("ad-bulk-category-form").addEventListener("submit", (event) => {
    event.preventDefault();
    const raw = $("ad-bulk-category-select").value;
    const categoryId = raw ? Number(raw) : null;
    $("ad-bulk-category-dialog").close();
    applyBulkCategory(categoryId).catch(reportError);
  });

  ["categories-expense", "categories-income"].forEach((containerId) => {
    $(containerId).addEventListener("click", async (event) => {
      const button = event.target.closest("button[data-action]");
      if (!button) return;
      const item = button.closest("[data-category-id]");
      const id = Number(item.dataset.categoryId);
      const category = state.categories.find((entry) => entry.id === id);
      if (button.dataset.action === "edit-category") {
        openCategoryDialog(category, null);
        return;
      }
      if (button.dataset.action === "add-subcategory") {
        openCategoryDialog(null, id);
        return;
      }
      if (button.dataset.action === "delete-category") {
        if (
          !confirm(
            `Supprimer la catégorie « ${category.name} » ? Les transactions concernées n’auront plus de catégorie.`
          )
        ) {
          return;
        }
        try {
          await api(`api/categories/${id}`, { method: "DELETE" });
          showToast("Catégorie supprimée", "ok");
          await refreshAll();
        } catch (error) {
          reportError(error);
        }
      }
    });
  });

  $("labels-list").addEventListener("click", async (event) => {
    const button = event.target.closest("button[data-action]");
    if (!button) return;
    const item = button.closest("[data-label-id]");
    const id = Number(item.dataset.labelId);
    const label = state.labels.find((entry) => entry.id === id);
    if (button.dataset.action === "edit-label") {
      openLabelDialog(label);
      return;
    }
    if (button.dataset.action === "delete-label") {
      if (!confirm(`Supprimer l’étiquette « ${label.name} » ?`)) return;
      try {
        await api(`api/labels/${id}`, { method: "DELETE" });
        showToast("Étiquette supprimée", "ok");
        await refreshAll();
      } catch (error) {
        reportError(error);
      }
    }
  });

  // ------------------------------------------------------- settings & lock

  const lock = {
    enabled: false,
    timeoutMinutes: 5,
    lastActivity: Date.now(),
    lastPing: 0,
    timer: null,
    requiresUsername: false,
    userName: "",
  };

  const DEFAULT_DASH_LEDE = "Votre situation financière en un coup d’œil.";

  const TIMEOUT_CHOICES = [
    [1, "1 minute"],
    [5, "5 minutes"],
    [15, "15 minutes"],
    [30, "30 minutes"],
    [60, "1 heure"],
  ];

  function fillTimeoutSelects() {
    const choices = [...TIMEOUT_CHOICES];
    if (!choices.some(([value]) => value === lock.timeoutMinutes)) {
      choices.push([lock.timeoutMinutes, `${lock.timeoutMinutes} minutes`]);
      choices.sort((a, b) => a[0] - b[0]);
    }
    const html = choices
      .map(([value, label]) => `<option value="${value}">${label}</option>`)
      .join("");
    document.querySelectorAll(".lock-timeout").forEach((select) => {
      select.innerHTML = html;
      select.value = String(lock.timeoutMinutes);
    });
  }

  function syncLockUsernameField() {
    const wrap = $("lock-username-wrap");
    const input = $("lock-username");
    const needsUser = Boolean(lock.requiresUsername);
    wrap.hidden = !needsUser;
    input.required = needsUser;
    if (!needsUser) input.value = "";
    const greeting = $("lock-greeting");
    if (lock.userName && !needsUser) {
      greeting.hidden = false;
      greeting.textContent = `Bonjour, ${lock.userName}.`;
    } else if (needsUser) {
      greeting.hidden = false;
      greeting.textContent =
        "Accès direct : saisissez votre identifiant Home Assistant et le mot de passe de l’espace.";
    } else {
      greeting.hidden = true;
      greeting.textContent = "";
    }
  }

  function showLockScreen(message) {
    document.querySelectorAll("dialog[open]").forEach((dialog) => dialog.close());
    document.body.classList.add("is-locked");
    $("lock-screen").hidden = false;
    const error = $("lock-error");
    error.hidden = !message;
    error.textContent = message || "";
    $("lock-password").value = "";
    syncLockUsernameField();
    setTimeout(() => {
      if (lock.requiresUsername && !$("lock-username").value) {
        $("lock-username").focus();
      } else {
        $("lock-password").focus();
      }
    }, 50);
  }

  function hideLockScreen() {
    document.body.classList.remove("is-locked");
    $("lock-screen").hidden = true;
    $("lock-password").value = "";
    $("lock-username").value = "";
  }

  async function lockNow() {
    try {
      await api("api/auth/lock", { method: "POST" });
    } catch {
      // The local token is dropped anyway.
    }
    setToken("");
    showLockScreen();
  }

  function markActivity() {
    const now = Date.now();
    lock.lastActivity = now;
    // Keep the server-side inactivity timer in sync with real usage.
    const interval = Math.min(20000, (lock.timeoutMinutes * 60000) / 3);
    if (lock.enabled && getToken() && now - lock.lastPing > interval) {
      lock.lastPing = now;
      api("api/auth/status").catch(() => {});
    }
  }

  function checkInactivity() {
    if (!lock.enabled || !getToken()) return;
    if (Date.now() - lock.lastActivity > lock.timeoutMinutes * 60000) {
      lockNow();
    }
  }

  function startInactivityWatch() {
    lock.lastActivity = Date.now();
    lock.lastPing = Date.now();
    if (!lock.timer) {
      lock.timer = setInterval(checkInactivity, 10000);
    }
  }

  ["pointerdown", "keydown", "scroll", "touchstart"].forEach((name) => {
    window.addEventListener(name, markActivity, { passive: true, capture: true });
  });
  // Timers are paused while the app is in the background (iPhone): compare
  // the elapsed time as soon as it comes back.
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") checkInactivity();
  });

  function applyWelcome(user) {
    const lede = document.querySelector("#view-dashboard .lede");
    if (!lede) return;
    const name = user && user.name ? String(user.name).trim() : "";
    lede.textContent = name ? `Bonjour, ${name}.` : DEFAULT_DASH_LEDE;
  }

  function applySpaceInfo(status) {
    const space = status && status.space;
    const user = (status && status.user) || null;
    const multi = Boolean(status && status.multi_user);
    const tag = $("brand-tag");
    const settingsSpace = $("settings-space");
    lock.requiresUsername = Boolean(status && status.requires_username);
    lock.userName = (user && user.name) || (space && space.name) || "";
    if (multi && space && space.name) {
      tag.textContent = `Espace de ${space.name}`;
      settingsSpace.textContent = `Espace de ${space.name}`;
      settingsSpace.hidden = false;
    } else {
      tag.textContent = "Finances personnelles";
      settingsSpace.textContent = "";
      settingsSpace.hidden = true;
    }
    applyWelcome(user || space);
  }

  async function loadLockStatus() {
    const status = await api("api/auth/status");
    lock.enabled = status.enabled;
    lock.timeoutMinutes = status.timeout_minutes;
    applySpaceInfo(status);
    return status;
  }

  const THEME_KEY = "wallet-theme";
  const ACCENT_KEY = "wallet-accent";
  const THEME_VALUES = new Set(["auto", "light", "dark"]);
  const ACCENT_VALUES = new Set(["green", "pink", "blue", "orange", "red"]);

  function getThemePref() {
    try {
      const value = localStorage.getItem(THEME_KEY) || "auto";
      return THEME_VALUES.has(value) ? value : "auto";
    } catch (_error) {
      return "auto";
    }
  }

  function getAccentPref() {
    try {
      const value = localStorage.getItem(ACCENT_KEY) || "green";
      return ACCENT_VALUES.has(value) ? value : "green";
    } catch (_error) {
      return "green";
    }
  }

  function resolveTheme(pref) {
    if (pref === "light" || pref === "dark") return pref;
    return window.matchMedia("(prefers-color-scheme: dark)").matches
      ? "dark"
      : "light";
  }

  function applyTheme(pref = getThemePref()) {
    const resolved = resolveTheme(pref);
    document.documentElement.setAttribute("data-theme", resolved);
  }

  function applyAccent(pref = getAccentPref()) {
    document.documentElement.setAttribute("data-accent", pref);
  }

  function setThemePref(pref) {
    const value = THEME_VALUES.has(pref) ? pref : "auto";
    try {
      localStorage.setItem(THEME_KEY, value);
    } catch (_error) {
      /* ignore quota / private mode */
    }
    applyTheme(value);
  }

  function setAccentPref(pref) {
    const value = ACCENT_VALUES.has(pref) ? pref : "green";
    try {
      localStorage.setItem(ACCENT_KEY, value);
    } catch (_error) {
      /* ignore quota / private mode */
    }
    applyAccent(value);
  }

  function syncInterfaceControls() {
    const theme = getThemePref();
    const accent = getAccentPref();
    document.querySelectorAll('input[name="settings-theme"]').forEach((input) => {
      input.checked = input.value === theme;
    });
    document.querySelectorAll('input[name="settings-accent"]').forEach((input) => {
      input.checked = input.value === accent;
    });
  }

  function fillPeriodStartDaySelect() {
    const select = $("settings-period-start-day");
    if (!select || select.options.length) return;
    select.innerHTML = Array.from({ length: 28 }, (_, index) => {
      const day = index + 1;
      const label =
        day === 1
          ? "1 — mois calendaire"
          : `${day} — du ${day} au ${day === 1 ? 31 : day - 1}`;
      return `<option value="${day}">${label}</option>`;
    }).join("");
  }

  function syncPeriodStartDayControl() {
    fillPeriodStartDaySelect();
    $("settings-period-start-day").value = String(periodStartDay());
  }

  async function loadPreferences() {
    const prefs = await api("api/preferences");
    setPeriodStartDay(prefs.period_start_day);
    state.dashboard.month = currentMonth();
    state.accountDetail.month = currentMonth();
    // Keep the scheduled calendar on a real calendar month.
    const now = new Date();
    state.scheduled.month = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
    syncPeriodStartDayControl();
  }

  function renderSettings() {
    fillTimeoutSelects();
    syncPeriodStartDayControl();
    $("lock-setup-form").hidden = lock.enabled;
    $("lock-manage").hidden = !lock.enabled;
    ["lock-setup-password", "lock-setup-confirm", "lock-change-new", "lock-change-confirm", "lock-change-current", "lock-disable-current"].forEach(
      (id) => {
        $(id).value = "";
      }
    );
    $("lock-manage").querySelector("details").open = false;
    $("security-state").textContent = lock.enabled ? "(activé)" : "(désactivé)";
    syncInterfaceControls();
  }

  $("settings-period-start-day").addEventListener("change", async () => {
    const day = Number($("settings-period-start-day").value);
    try {
      await runBusy(
        async () => {
          const prefs = await api("api/preferences", {
            method: "PUT",
            body: JSON.stringify({ period_start_day: day }),
          });
          setPeriodStartDay(prefs.period_start_day);
          state.dashboard.month = currentMonth();
          state.accountDetail.month = currentMonth();
          syncPeriodStartDayControl();
          await refreshAll();
          showToast("Période mise à jour", "ok");
        },
        { label: "Enregistrement…" }
      );
    } catch (error) {
      syncPeriodStartDayControl();
      reportError(error);
    }
  });

  document.querySelectorAll('input[name="settings-theme"]').forEach((input) => {
    input.addEventListener("change", () => {
      if (input.checked) setThemePref(input.value);
    });
  });

  document.querySelectorAll('input[name="settings-accent"]').forEach((input) => {
    input.addEventListener("change", () => {
      if (input.checked) setAccentPref(input.value);
    });
  });

  const systemThemeMq = window.matchMedia("(prefers-color-scheme: dark)");
  const onSystemThemeChange = () => {
    if (getThemePref() === "auto") applyTheme("auto");
  };
  if (systemThemeMq.addEventListener) {
    systemThemeMq.addEventListener("change", onSystemThemeChange);
  } else if (systemThemeMq.addListener) {
    systemThemeMq.addListener(onSystemThemeChange);
  }

  applyTheme();
  applyAccent();

  // Security (lock) lives in the settings menu, on its own page.
  $("btn-open-security").addEventListener("click", () => {
    $("settings-dialog").close();
    renderSettings();
    switchView("security");
    window.scrollTo(0, 0);
  });
  $("security-back").addEventListener("click", () => {
    switchView("dashboard");
    window.scrollTo(0, 0);
  });

  // Organisation (categories and labels) lives in the settings menu.
  $("btn-open-organisation").addEventListener("click", () => {
    $("settings-dialog").close();
    switchView("organisation");
    window.scrollTo(0, 0);
  });
  $("organisation-back").addEventListener("click", () => {
    switchView("dashboard");
    window.scrollTo(0, 0);
  });

  $("btn-settings").addEventListener("click", async () => {
    try {
      const [health] = await Promise.all([
        api("api/health"),
        loadLockStatus(),
      ]);
      $("settings-version").textContent = health.version
        ? `Version ${health.version}`
        : "";
      applySpaceInfo({
        multi_user: health.multi_user,
        space: health.space,
        user: health.user,
        requires_username: false,
      });
    } catch (error) {
      reportError(error);
      return;
    }
    renderSettings();
    $("settings-dialog").showModal();
  });

  $("btn-backup-export").addEventListener("click", async () => {
    try {
      const backup = await runBusy(
        () => api("api/backup/export"),
        { button: $("btn-backup-export"), label: "Export…" }
      );
      const now = new Date();
      const date = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
      const filename = `ha-finances-backup-${date}.json`;
      const blob = new Blob([JSON.stringify(backup, null, 2)], {
        type: "application/json",
      });
      const href = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = href;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(href);
      showToast("Export JSON téléchargé", "ok");
    } catch (error) {
      reportError(error);
    }
  });

  $("btn-backup-import").addEventListener("click", () => {
    $("backup-import-file").value = "";
    $("backup-import-file").click();
  });

  $("backup-import-file").addEventListener("change", async (event) => {
    const file = event.target.files && event.target.files[0];
    if (!file) return;
    const confirmed = window.confirm(
      "Importer va remplacer toutes les données de l’espace courant. Continuer ?"
    );
    if (!confirmed) return;
    try {
      await runBusy(
        async () => {
          const text = await file.text();
          const payload = JSON.parse(text);
          await api("api/backup/import", {
            method: "POST",
            body: JSON.stringify(payload),
          });
          showToast("Import JSON terminé", "ok");
          $("settings-dialog").close();
          await refreshAll();
        },
        { button: $("btn-backup-import"), label: "Import…" }
      );
    } catch (error) {
      reportError(error);
    }
  });

  const csvImport = {
    content: "",
    headers: [],
    previewRows: [],
    wizardAccountId: null,
    onWizardDone: null,
  };

  const accountSetup = {
    accountId: null,
    accountName: "",
    currency: "EUR",
    step: 2,
  };

  function openAccountSetupWizard(account) {
    accountSetup.accountId = account.id;
    accountSetup.accountName = account.name || "Compte";
    accountSetup.currency = account.currency || "EUR";
    accountSetup.step = 2;
    $("account-setup-subtitle").textContent =
      `${accountSetup.accountName} — finalisez l’import et les suggestions (étapes facultatives).`;
    showWizardStep(2);
    $("account-setup-wizard").showModal();
  }

  function closeAccountSetupWizard() {
    accountSetup.accountId = null;
    accountSetup.step = 2;
    csvImport.wizardAccountId = null;
    csvImport.onWizardDone = null;
    const dialog = $("account-setup-wizard");
    if (dialog.open) dialog.close();
  }

  function showWizardStep(step) {
    accountSetup.step = step;
    $("account-setup-steps")
      .querySelectorAll("li")
      .forEach((li) => {
        const n = Number(li.dataset.step);
        li.classList.toggle("is-active", n === step);
        li.classList.toggle("is-done", n < step);
      });
    [2, 3, 4].forEach((n) => {
      const pane = $(`wizard-pane-${n}`);
      if (pane) pane.hidden = n !== step;
    });
    if (step === 3) {
      loadWizardRecurring().catch(reportError);
    } else if (step === 4) {
      loadWizardCategories().catch(reportError);
    }
  }

  async function loadWizardRecurring() {
    const list = $("wizard-recurring-list");
    const empty = $("wizard-recurring-empty");
    list.innerHTML = `<p class="hint">Analyse en cours…</p>`;
    empty.hidden = true;
    const data = await api(
      `api/accounts/${accountSetup.accountId}/analyze/recurring`,
      { method: "POST", body: "{}" }
    );
    const candidates = data.candidates || [];
    if (!candidates.length) {
      list.innerHTML = "";
      empty.hidden = false;
      $("wizard-recurring-apply").disabled = true;
      return;
    }
    $("wizard-recurring-apply").disabled = false;
    list.innerHTML = candidates
      .map((item, index) => {
        const amount = money(item.amount, accountSetup.currency);
        const kind = item.type === "income" ? "Recette" : "Dépense";
        const amountClass =
          item.type === "income" ? "wizard-item-amount income" : "wizard-item-amount expense";
        return `
          <label class="wizard-item">
            <input type="checkbox" class="wizard-item-check wizard-recurring-check" data-index="${index}" checked />
            <div class="wizard-item-main">
              <strong>${escapeHtml(item.name)}</strong>
              <div class="wizard-item-meta">
                ${kind} · jour ${item.day_of_month} · ${item.occurrence_count} occ.
              </div>
            </div>
            <span class="${amountClass}">${escapeHtml(amount)}</span>
          </label>`;
      })
      .join("");
    list._candidates = candidates;
  }

  async function loadWizardCategories() {
    const list = $("wizard-categories-list");
    const empty = $("wizard-categories-empty");
    list.innerHTML = `<p class="hint">Analyse en cours…</p>`;
    empty.hidden = true;
    if (!state.categories.length) {
      state.categories = await api("api/categories");
    }
    const data = await api(
      `api/accounts/${accountSetup.accountId}/analyze/categories`,
      { method: "POST", body: "{}" }
    );
    const clusters = data.clusters || [];
    if (!clusters.length) {
      list.innerHTML = "";
      empty.hidden = false;
      $("wizard-categories-apply").disabled = true;
      return;
    }
    $("wizard-categories-apply").disabled = false;
    list.innerHTML = clusters
      .map((item, index) => {
        const opts = categoryOptionsForType(item.type);
        return `
          <div class="wizard-item" data-index="${index}">
            <input type="checkbox" class="wizard-item-check wizard-category-check" data-index="${index}" checked />
            <div class="wizard-item-main">
              <strong>${escapeHtml(item.pattern)}</strong>
              <div class="wizard-item-meta">
                ${item.count} opération${item.count > 1 ? "s" : ""}
                ${
                  item.uncategorized_count
                    ? ` · ${item.uncategorized_count} sans catégorie`
                    : ""
                }
              </div>
            </div>
            <select class="wizard-item-select wizard-category-select" data-index="${index}">
              <option value="">— Choisir —</option>
              ${opts}
            </select>
          </div>`;
      })
      .join("");
    list._clusters = clusters;
    list.querySelectorAll(".wizard-category-select").forEach((select) => {
      const index = Number(select.dataset.index);
      const suggested = clusters[index] && clusters[index].suggested_category_id;
      if (
        suggested != null &&
        [...select.options].some((option) => option.value === String(suggested))
      ) {
        select.value = String(suggested);
      }
    });
  }

  $("wizard-csv-open").addEventListener("click", () => {
    openCsvImportDialog({
      accountId: accountSetup.accountId,
      onDone: () => showWizardStep(3),
    }).catch(reportError);
  });

  $("wizard-csv-skip").addEventListener("click", () => showWizardStep(3));

  $("wizard-recurring-skip").addEventListener("click", () => showWizardStep(4));

  $("wizard-recurring-apply").addEventListener("click", async () => {
    const list = $("wizard-recurring-list");
    const candidates = list._candidates || [];
    const selected = Array.from(
      list.querySelectorAll(".wizard-recurring-check:checked")
    ).map((input) => candidates[Number(input.dataset.index)]);
    if (!selected.length) {
      showWizardStep(4);
      return;
    }
    try {
      await runBusy(
        async () => {
          await api(`api/accounts/${accountSetup.accountId}/setup/scheduled`, {
            method: "POST",
            body: JSON.stringify({
              items: selected.map((item) => ({
                name: item.name,
                type: item.type,
                amount: item.amount,
                start_date: item.start_date,
              })),
            }),
          });
          showToast(
            selected.length > 1
              ? `${selected.length} paiements planifiés créés`
              : "Paiement planifié créé",
            "ok"
          );
          showWizardStep(4);
        },
        { button: $("wizard-recurring-apply"), label: "Création…" }
      );
    } catch (error) {
      reportError(error);
    }
  });

  $("wizard-categories-skip").addEventListener("click", async () => {
    closeAccountSetupWizard();
    await refreshAll();
  });

  $("wizard-categories-apply").addEventListener("click", async () => {
    const list = $("wizard-categories-list");
    const clusters = list._clusters || [];
    const assignments = [];
    list.querySelectorAll(".wizard-item").forEach((row) => {
      const index = Number(row.dataset.index);
      const check = row.querySelector(".wizard-category-check");
      const select = row.querySelector(".wizard-category-select");
      if (!check || !check.checked || !select || !select.value) return;
      const cluster = clusters[index];
      if (!cluster) return;
      assignments.push({
        category_id: Number(select.value),
        transaction_ids: cluster.transaction_ids,
      });
    });
    if (!assignments.length) {
      closeAccountSetupWizard();
      await refreshAll();
      return;
    }
    try {
      await runBusy(
        async () => {
          const result = await api(
            `api/accounts/${accountSetup.accountId}/setup/categories`,
            {
              method: "POST",
              body: JSON.stringify({ assignments }),
            }
          );
          showToast(
            result.updated
              ? `${result.updated} opération${result.updated > 1 ? "s" : ""} catégorisée${result.updated > 1 ? "s" : ""}`
              : "Aucune opération mise à jour",
            "ok"
          );
          closeAccountSetupWizard();
          await refreshAll();
        },
        { button: $("wizard-categories-apply"), label: "Application…" }
      );
    } catch (error) {
      reportError(error);
    }
  });

  function isCsvImportableStatus(status) {
    return (
      status === "ok" ||
      status === "duplicate_in_file" ||
      status === "duplicate_in_db" ||
      status === "duplicate"
    );
  }

  function isCsvDuplicateStatus(status) {
    return (
      status === "duplicate_in_file" ||
      status === "duplicate_in_db" ||
      status === "duplicate"
    );
  }

  function selectedCsvIndexes() {
    return Array.from(
      document.querySelectorAll("#csv-preview-body input.csv-row-check:checked")
    ).map((input) => Number(input.value));
  }

  function updateCsvCommitState() {
    const selected = selectedCsvIndexes().length;
    const dupTotal = csvImport.previewRows.filter((row) =>
      isCsvDuplicateStatus(row.status)
    ).length;
    const dupSelected = Array.from(
      document.querySelectorAll(
        "#csv-preview-body input.csv-row-check[data-dup='1']:checked"
      )
    ).length;
    const okCount = csvImport.previewRows.filter((row) => row.status === "ok").length;
    const transferCount = csvImport.previewRows.filter(
      (row) => row.transfer_suggested && row.status === "ok"
    ).length;
    const errorCount = csvImport.previewRows.filter(
      (row) => row.status === "error"
    ).length;
    $("csv-import-summary").hidden = false;
    const transferBit =
      transferCount > 0
        ? ` · ${transferCount} virement${transferCount > 1 ? "s" : ""}`
        : "";
    $("csv-import-summary").textContent =
      `${okCount} OK${transferBit} · ${dupTotal} doublon${dupTotal > 1 ? "s" : ""} (${dupSelected} sélectionné${dupSelected > 1 ? "s" : ""}) · ${errorCount} erreur${errorCount > 1 ? "s" : ""} · ${selected} à importer`;
    $("btn-csv-commit").disabled = selected === 0;
    $("btn-csv-commit").textContent =
      selected > 0
        ? `Importer ${selected} ligne${selected > 1 ? "s" : ""}`
        : "Importer";
    const checkCount = document.querySelectorAll(
      "#csv-preview-body input.csv-row-check"
    ).length;
    $("csv-select-actions").hidden = checkCount === 0;
    $("btn-csv-dup-check").hidden = dupTotal === 0;
    $("btn-csv-dup-uncheck").hidden = dupTotal === 0;
  }

  function scoreCsvEncoding(text) {
    if (!text) return -9999;
    const sample = text.slice(0, 8000);
    const lower = sample.toLowerCase();
    let score = 0;
    // Replacement / mojibake markers
    for (const ch of sample) {
      if (ch === "\uFFFD" || ch === "�") score -= 8;
    }
    if (/Ã.|Â.|opÃ|libellÃ|dÃ.bit|crÃ.dit/i.test(sample)) score -= 20;
    const keywords = [
      "date",
      "opération",
      "operation",
      "libellé",
      "libelle",
      "débit",
      "debit",
      "crédit",
      "credit",
      "description",
      "montant",
      "argent entrant",
    ];
    keywords.forEach((word) => {
      if (lower.includes(word)) score += 5;
    });
    // Prefer text that still has common French accents intact.
    if (/[éèêàùôç]/i.test(sample)) score += 3;
    return score;
  }

  async function readCsvText(file) {
    const buffer = await file.arrayBuffer();
    const encodings = ["utf-8", "windows-1252", "iso-8859-1"];
    let best = "";
    let bestScore = -Infinity;
    encodings.forEach((encoding) => {
      try {
        const text = new TextDecoder(encoding).decode(buffer);
        const score = scoreCsvEncoding(text);
        if (score > bestScore) {
          bestScore = score;
          best = text;
        }
      } catch (_error) {
        /* encoding unsupported */
      }
    });
    return best;
  }

  function setCsvBusy(busy, label) {
    $("btn-csv-pick-file").disabled = busy;
    $("btn-csv-preview").disabled = busy || !csvImport.content;
    $("btn-csv-preview").classList.toggle("is-busy", busy);
    const selected = selectedCsvIndexes().length;
    $("btn-csv-commit").disabled = busy || selected === 0;
    $("btn-csv-commit").classList.toggle("is-busy", busy);
    if (busy) {
      showBusy(label || "Chargement…");
      $("csv-import-summary").hidden = false;
      $("csv-import-summary").textContent = label || "Chargement…";
    } else {
      hideBusy();
    }
  }

  function fillCsvColumnSelect(select, headers, includeBlank) {
    const previous = select.value;
    select.innerHTML = "";
    if (includeBlank) {
      const blank = document.createElement("option");
      blank.value = "";
      blank.textContent = "—";
      select.appendChild(blank);
    }
    headers.forEach((header) => {
      const option = document.createElement("option");
      option.value = header;
      option.textContent = header;
      select.appendChild(option);
    });
    if (previous && headers.includes(previous)) {
      select.value = previous;
    }
  }

  function guessCsvHeader(headers, candidates) {
    const lowered = headers.map((header) => ({
      raw: header,
      key: header.toLowerCase(),
    }));
    for (const candidate of candidates) {
      const hit = lowered.find((entry) => entry.key === candidate);
      if (hit) return hit.raw;
    }
    for (const candidate of candidates) {
      const hit = lowered.find((entry) => entry.key.includes(candidate));
      if (hit) return hit.raw;
    }
    return headers[0] || "";
  }

  function syncCsvAmountMode() {
    const split = $("csv-map-amount-mode").value === "split";
    $("csv-map-amount-wrap").hidden = split;
    $("csv-map-debit-wrap").hidden = !split;
    $("csv-map-credit-wrap").hidden = !split;
  }

  function buildCsvMapping() {
    const split = $("csv-map-amount-mode").value === "split";
    const mapping = {
      date: $("csv-map-date").value,
      description: $("csv-map-description").value,
      category: $("csv-map-category").value || null,
      type: $("csv-map-type").value || null,
      to_account: $("csv-map-to-account").value || null,
    };
    if (split) {
      mapping.debit = $("csv-map-debit").value || null;
      mapping.credit = $("csv-map-credit").value || null;
      mapping.amount = null;
    } else {
      mapping.amount = $("csv-map-amount").value;
      mapping.debit = null;
      mapping.credit = null;
    }
    return mapping;
  }

  function collectCsvRowOverrides() {
    return Array.from(
      document.querySelectorAll("#csv-preview-body select.csv-transfer-account")
    )
      .map((select) => {
        const index = Number(select.dataset.index);
        const value = select.value;
        return {
          index,
          to_account_id: value ? Number(value) : null,
          as_transfer: true,
        };
      })
      .filter((entry) => entry.index);
  }

  function buildCsvPayload(includeIndexes) {
    const defaultTransfer = $("csv-import-transfer-account").value;
    const payload = {
      content: csvImport.content,
      account_id: Number($("csv-import-account").value),
      mapping: buildCsvMapping(),
      options: {
        delimiter: $("csv-import-delimiter").value || null,
        decimal: $("csv-import-decimal").value,
        date_format: $("csv-import-date-format").value,
      },
      default_transfer_account_id: defaultTransfer
        ? Number(defaultTransfer)
        : null,
      row_overrides: collectCsvRowOverrides(),
    };
    if (includeIndexes) {
      payload.import_indexes = selectedCsvIndexes();
    }
    return payload;
  }

  function csvStatusLabel(row) {
    if (row.transfer_suggested && row.status === "ok") {
      return row.to_account_id
        ? "Virement détecté"
        : "Vir — import en opération";
    }
    if (row.status === "ok") return "OK";
    if (row.status === "duplicate_in_file") return "Doublon fichier";
    if (row.status === "duplicate_in_db") return "Déjà en base";
    if (row.status === "duplicate") return "Doublon";
    return row.message || "Erreur";
  }

  function csvTransferAccountOptions(selectedId) {
    const importId = Number($("csv-import-account").value);
    const importAccount = state.accounts.find(
      (account) => account.id === importId
    );
    const currency = importAccount ? importAccount.currency : null;
    const options = state.accounts.filter(
      (account) =>
        !account.archived &&
        account.id !== importId &&
        (!currency || account.currency === currency)
    );
    return (
      `<option value="">Choisir…</option>` +
      options
        .map(
          (account) =>
            `<option value="${account.id}" ${
              selectedId && Number(selectedId) === account.id ? "selected" : ""
            }>${escapeHtml(account.name)}</option>`
        )
        .join("")
    );
  }

  function fillCsvTransferDefaultSelect() {
    const importId = Number($("csv-import-account").value);
    const previous = $("csv-import-transfer-account").value;
    const importAccount = state.accounts.find(
      (account) => account.id === importId
    );
    const currency = importAccount ? importAccount.currency : null;
    const options = state.accounts.filter(
      (account) =>
        !account.archived &&
        account.id !== importId &&
        (!currency || account.currency === currency)
    );
    $("csv-import-transfer-account").innerHTML =
      `<option value="">—</option>` +
      options
        .map(
          (account) =>
            `<option value="${account.id}">${escapeHtml(account.name)}</option>`
        )
        .join("");
    if (
      previous &&
      options.some((account) => String(account.id) === String(previous))
    ) {
      $("csv-import-transfer-account").value = previous;
    }
  }

  function renderCsvPreview(preview) {
    const body = $("csv-preview-body");
    body.innerHTML = "";
    csvImport.previewRows = preview.rows || [];
    preview.rows.forEach((row) => {
      const tr = document.createElement("tr");
      const importable = isCsvImportableStatus(row.status);
      const checked = row.status === "ok";
      const dup = isCsvDuplicateStatus(row.status);
      const statusClass = row.transfer_suggested
        ? "status-transfer"
        : isCsvDuplicateStatus(row.status)
          ? "status-duplicate"
          : `status-${row.status}`;
      const transferCell = row.transfer_suggested
        ? `<select class="csv-transfer-account" data-index="${row.index}">${csvTransferAccountOptions(
            row.to_account_id
          )}</select>`
        : "—";
      tr.innerHTML = `
        <td>${
          importable
            ? `<input type="checkbox" class="csv-row-check" value="${row.index}" data-dup="${dup ? "1" : "0"}" ${checked ? "checked" : ""}>`
            : ""
        }</td>
        <td>${row.index}</td>
        <td class="${statusClass}">${escapeHtml(csvStatusLabel(row))}</td>
        <td>${row.date || "—"}</td>
        <td>${row.transfer_suggested ? "virement" : row.type || "—"}</td>
        <td>${row.amount != null ? row.amount : "—"}</td>
        <td>${escapeHtml(row.description || "—")}</td>
        <td>${transferCell}</td>
      `;
      body.appendChild(tr);
    });
    $("csv-preview-wrap").hidden = false;
    updateCsvCommitState();
  }

  async function openCsvImportDialog(options = {}) {
    if (!state.accounts.length) {
      state.accounts = await api("api/accounts");
    }
    const active = state.accounts.filter((account) => !account.archived);
    if (!active.length) {
      showToast("Créez un compte avant d’importer un CSV");
      return;
    }
    csvImport.wizardAccountId = options.accountId || null;
    csvImport.onWizardDone = options.onDone || null;
    const select = $("csv-import-account");
    select.innerHTML = active
      .map(
        (account) =>
          `<option value="${account.id}">${escapeHtml(account.name)}</option>`
      )
      .join("");
    if (csvImport.wizardAccountId) {
      select.value = String(csvImport.wizardAccountId);
      select.disabled = true;
    } else {
      select.disabled = false;
    }
    fillCsvTransferDefaultSelect();
    csvImport.content = "";
    csvImport.headers = [];
    csvImport.previewRows = [];
    $("csv-import-file-name").textContent = "Aucun fichier";
    $("csv-import-mapping").hidden = true;
    $("csv-import-summary").hidden = true;
    $("csv-select-actions").hidden = true;
    $("csv-preview-wrap").hidden = true;
    $("csv-preview-body").innerHTML = "";
    $("btn-csv-preview").disabled = true;
    $("btn-csv-commit").disabled = true;
    $("btn-csv-commit").textContent = "Importer";
    $("csv-import-file").value = "";
    const settings = $("settings-dialog");
    if (settings.open) settings.close();
    $("csv-import-dialog").showModal();
  }

  $("btn-csv-export").addEventListener("click", async () => {
    try {
      const token = getToken();
      const response = await fetch(apiUrl("api/transactions/export/csv"), {
        headers: {
          ...(token ? { "X-Wallet-Token": token } : {}),
        },
      });
      if (response.status === 401) {
        const text = await response.text();
        let data = null;
        try {
          data = text ? JSON.parse(text) : null;
        } catch {
          data = null;
        }
        if (data && data.detail === "locked") {
          setToken("");
          showLockScreen();
          throw new LockedError();
        }
      }
      if (!response.ok) {
        const text = await response.text();
        let data = null;
        try {
          data = text ? JSON.parse(text) : null;
        } catch {
          data = null;
        }
        throw new Error(errorMessage(data && data.detail));
      }
      const blob = await response.blob();
      const href = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = href;
      link.download = "ha-finances-transactions.csv";
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(href);
      showToast("Export CSV téléchargé", "ok");
    } catch (error) {
      reportError(error);
    }
  });

  $("btn-csv-import").addEventListener("click", () => {
    openCsvImportDialog().catch(reportError);
  });

  $("csv-map-amount-mode").addEventListener("change", syncCsvAmountMode);

  function resetCsvImportFileState() {
    csvImport.content = "";
    csvImport.headers = [];
    csvImport.previewRows = [];
    $("csv-import-delimiter").value = "";
    $("csv-import-decimal").value = ",";
    $("csv-import-date-format").value = "DD/MM/YYYY";
    $("csv-map-amount-mode").value = "amount";
    $("csv-preview-wrap").hidden = true;
    $("csv-preview-body").innerHTML = "";
    $("csv-select-actions").hidden = true;
    $("csv-import-mapping").hidden = true;
    $("btn-csv-commit").disabled = true;
    $("btn-csv-commit").textContent = "Importer";
    $("btn-csv-preview").disabled = true;
    syncCsvAmountMode();
  }

  $("csv-import-file").addEventListener("change", async (event) => {
    const file = event.target.files && event.target.files[0];
    if (!file) return;
    setCsvBusy(true, "Analyse du fichier…");
    // Always re-detect options for the new file (avoid Revolut "," stuck on CA ";").
    resetCsvImportFileState();
    try {
      csvImport.content = await readCsvText(file);
      $("csv-import-file-name").textContent = file.name;
      const inspected = await api("api/transactions/import/csv/inspect", {
        method: "POST",
        body: JSON.stringify({
          content: csvImport.content,
          delimiter: null,
        }),
      });
      csvImport.headers = inspected.headers;
      if (inspected.delimiter) {
        const delimSelect = $("csv-import-delimiter");
        const exists = Array.from(delimSelect.options).some(
          (option) => option.value === inspected.delimiter
        );
        if (exists) delimSelect.value = inspected.delimiter;
      }
      const headers = inspected.headers;
      fillCsvColumnSelect($("csv-map-date"), headers, false);
      fillCsvColumnSelect($("csv-map-description"), headers, false);
      fillCsvColumnSelect($("csv-map-amount"), headers, false);
      fillCsvColumnSelect($("csv-map-debit"), headers, true);
      fillCsvColumnSelect($("csv-map-credit"), headers, true);
      fillCsvColumnSelect($("csv-map-type"), headers, true);
      fillCsvColumnSelect($("csv-map-to-account"), headers, true);
      fillCsvColumnSelect($("csv-map-category"), headers, true);

      const suggested = inspected.suggested_mapping;
      const suggestedOptions = inspected.suggested_options || {};
      if (suggested) {
        const split = Boolean(suggested.debit || suggested.credit);
        $("csv-map-amount-mode").value = split ? "split" : "amount";
        $("csv-map-date").value = suggested.date;
        $("csv-map-description").value = suggested.description;
        if (suggested.amount) $("csv-map-amount").value = suggested.amount;
        if (suggested.debit) $("csv-map-debit").value = suggested.debit;
        if (suggested.credit) $("csv-map-credit").value = suggested.credit;
        if (suggested.type) $("csv-map-type").value = suggested.type;
        if (suggested.to_account) {
          $("csv-map-to-account").value = suggested.to_account;
        }
        if (suggested.category) $("csv-map-category").value = suggested.category;
        $("csv-import-date-format").value =
          suggestedOptions.date_format || "DD/MM/YYYY";
        $("csv-import-decimal").value = suggestedOptions.decimal || ",";
      } else {
        $("csv-map-date").value = guessCsvHeader(headers, [
          "date",
          "date opération",
          "date operation",
          "date comptable",
        ]);
        $("csv-map-description").value = guessCsvHeader(headers, [
          "libelle",
          "libellé",
          "description",
          "label",
          "intitulé",
          "intitule",
        ]);
        $("csv-map-amount").value = guessCsvHeader(headers, [
          "argent entrant/sortant",
          "montant",
          "amount",
          "somme",
        ]);
        const debit = guessCsvHeader(headers, ["debit", "débit"]);
        const credit = guessCsvHeader(headers, ["credit", "crédit"]);
        if (
          headers.some((h) => /d[eé]bit/i.test(h)) &&
          headers.some((h) => /cr[eé]dit/i.test(h))
        ) {
          $("csv-map-amount-mode").value = "split";
          $("csv-map-debit").value = debit;
          $("csv-map-credit").value = credit;
        } else {
          $("csv-map-amount-mode").value = "amount";
        }
      }
      syncCsvAmountMode();
      $("csv-import-mapping").hidden = false;
      $("csv-import-summary").hidden = false;
      $("csv-import-summary").textContent =
        `${inspected.row_count} ligne${inspected.row_count > 1 ? "s" : ""} détectée${inspected.row_count > 1 ? "s" : ""} — vérifiez le mapping puis Aperçu`;
      $("btn-csv-preview").disabled = false;
      $("btn-csv-pick-file").disabled = false;
      showToast("Fichier analysé", "ok");
    } catch (error) {
      csvImport.content = "";
      csvImport.previewRows = [];
      $("csv-import-mapping").hidden = true;
      $("csv-select-actions").hidden = true;
      $("btn-csv-preview").disabled = true;
      $("btn-csv-commit").disabled = true;
      $("btn-csv-pick-file").disabled = false;
      $("csv-import-summary").hidden = false;
      $("csv-import-summary").textContent =
        error && error.message
          ? error.message
          : "Impossible de lire ce fichier CSV";
      reportError(error);
    } finally {
      // Allow selecting the same path again and avoid stale input state.
      $("csv-import-file").value = "";
      setCsvBusy(false);
    }
  });

  $("btn-csv-pick-file").addEventListener("click", () => {
    $("csv-import-file").value = "";
    $("csv-import-file").click();
  });

  $("csv-import-account").addEventListener("change", () => {
    fillCsvTransferDefaultSelect();
  });

  $("csv-preview-body").addEventListener("change", (event) => {
    if (
      event.target &&
      (event.target.classList.contains("csv-row-check") ||
        event.target.classList.contains("csv-transfer-account"))
    ) {
      updateCsvCommitState();
    }
  });

  function setCsvRowChecks(selector, checked) {
    document.querySelectorAll(selector).forEach((input) => {
      input.checked = checked;
    });
    updateCsvCommitState();
  }

  $("btn-csv-check-all").addEventListener("click", () => {
    setCsvRowChecks("#csv-preview-body input.csv-row-check", true);
  });

  $("btn-csv-uncheck-all").addEventListener("click", () => {
    setCsvRowChecks("#csv-preview-body input.csv-row-check", false);
  });

  $("btn-csv-dup-check").addEventListener("click", () => {
    setCsvRowChecks("#csv-preview-body input.csv-row-check[data-dup='1']", true);
  });

  $("btn-csv-dup-uncheck").addEventListener("click", () => {
    setCsvRowChecks("#csv-preview-body input.csv-row-check[data-dup='1']", false);
  });

  $("btn-csv-preview").addEventListener("click", async () => {
    if (!csvImport.content || !$("csv-import-account").value) return;
    setCsvBusy(true, "Prévisualisation…");
    try {
      const preview = await api("api/transactions/import/csv/preview", {
        method: "POST",
        body: JSON.stringify(buildCsvPayload(false)),
      });
      renderCsvPreview(preview);
      showToast("Aperçu prêt", "ok");
    } catch (error) {
      reportError(error);
    } finally {
      setCsvBusy(false);
      updateCsvCommitState();
      $("btn-csv-pick-file").disabled = false;
      $("btn-csv-preview").disabled = false;
    }
  });

  $("btn-csv-commit").addEventListener("click", async () => {
    if (!csvImport.content || !$("csv-import-account").value) return;
    const indexes = selectedCsvIndexes();
    if (!indexes.length) {
      showToast("Sélectionnez au moins une ligne");
      return;
    }
    setCsvBusy(true, "Import en cours…");
    try {
      const result = await api("api/transactions/import/csv", {
        method: "POST",
        body: JSON.stringify(buildCsvPayload(true)),
      });
      showToast(
        `${result.imported} opération${result.imported > 1 ? "s" : ""} importée${result.imported > 1 ? "s" : ""}`,
        "ok"
      );
      const wizardDone = csvImport.onWizardDone;
      csvImport.onWizardDone = null;
      csvImport.wizardAccountId = null;
      $("csv-import-account").disabled = false;
      $("csv-import-dialog").close();
      await refreshAll();
      if (typeof wizardDone === "function") {
        wizardDone();
      }
    } catch (error) {
      reportError(error);
    } finally {
      setCsvBusy(false);
    }
  });

  $("csv-import-dialog").addEventListener("close", () => {
    $("csv-import-account").disabled = false;
    if (csvImport.wizardAccountId && csvImport.onWizardDone) {
      // Cancelled from wizard: stay on step 2, clear one-shot callback only on success.
      csvImport.onWizardDone = null;
    }
    csvImport.wizardAccountId = null;
  });

  $("lock-setup-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const password = $("lock-setup-password").value;
    if (password !== $("lock-setup-confirm").value) {
      showToast("Les mots de passe ne correspondent pas");
      return;
    }
    const lockSubmit =
      event.submitter || $("lock-setup-form").querySelector('button[type="submit"]');
    try {
      await runBusy(
        async () => {
          const result = await api("api/auth/setup", {
            method: "POST",
            body: JSON.stringify({
              password,
              timeout_minutes: Number($("lock-setup-timeout").value),
            }),
          });
          setToken(result.token);
          lock.enabled = true;
          lock.timeoutMinutes = result.timeout_minutes;
          startInactivityWatch();
          renderSettings();
          showToast("Verrouillage activé", "ok");
        },
        { button: lockSubmit, label: "Activation…" }
      );
    } catch (error) {
      reportError(error);
    }
  });

  $("lock-change-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const newPassword = $("lock-change-new").value;
    if (newPassword && newPassword !== $("lock-change-confirm").value) {
      showToast("Les mots de passe ne correspondent pas");
      return;
    }
    const body = {
      current_password: $("lock-change-current").value,
      timeout_minutes: Number($("lock-change-timeout").value),
    };
    if (newPassword) body.new_password = newPassword;
    const changeSubmit =
      event.submitter || $("lock-change-form").querySelector('button[type="submit"]');
    try {
      await runBusy(
        async () => {
          const result = await api("api/auth/settings", {
            method: "POST",
            body: JSON.stringify(body),
          });
          lock.timeoutMinutes = result.timeout_minutes;
          renderSettings();
          showToast(
            newPassword ? "Mot de passe modifié" : "Réglages enregistrés",
            "ok"
          );
        },
        { button: changeSubmit, label: "Enregistrement…" }
      );
    } catch (error) {
      reportError(error);
    }
  });

  $("lock-disable-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const disableSubmit =
      event.submitter || $("lock-disable-form").querySelector('button[type="submit"]');
    try {
      await runBusy(
        async () => {
          await api("api/auth/disable", {
            method: "POST",
            body: JSON.stringify({
              current_password: $("lock-disable-current").value,
            }),
          });
          setToken("");
          lock.enabled = false;
          renderSettings();
          showToast("Verrouillage désactivé", "ok");
        },
        { button: disableSubmit, label: "Désactivation…" }
      );
    } catch (error) {
      reportError(error);
    }
  });

  $("btn-lock-now").addEventListener("click", async () => {
    await lockNow();
  });

  $("lock-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const unlockSubmit =
      event.submitter || $("lock-form").querySelector('button[type="submit"]');
    try {
      await runBusy(
        async () => {
          const body = { password: $("lock-password").value };
          if (lock.requiresUsername) {
            body.username = $("lock-username").value.trim();
          }
          const result = await api("api/auth/unlock", {
            method: "POST",
            body: JSON.stringify(body),
          });
          setToken(result.token);
          lock.enabled = true;
          lock.requiresUsername = false;
          lock.timeoutMinutes = result.timeout_minutes;
          applySpaceInfo(result);
          hideLockScreen();
          startInactivityWatch();
          await loadPreferences();
          await refreshAll();
          showToast("Déverrouillé", "ok");
        },
        { button: unlockSubmit, label: "Déverrouillage…" }
      );
    } catch (error) {
      if (error.locked) return;
      showLockScreen(error.message);
    }
  });

  // ------------------------------------------------------ scheduled payments

  const FREQUENCY_UNITS = {
    daily: "jours",
    weekly: "semaines",
    monthly: "mois",
    quarterly: "trimestres",
    yearly: "ans",
  };
  const FREQUENCY_ALL = {
    once: "Une seule fois",
    daily: "Tous les jours",
    weekly: "Toutes les semaines",
    monthly: "Tous les mois",
    quarterly: "Tous les trimestres",
    yearly: "Tous les ans",
  };

  function isoFromDate(date) {
    return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
  }

  function addDays(iso, days) {
    const date = new Date(`${iso}T00:00:00`);
    date.setDate(date.getDate() + days);
    return isoFromDate(date);
  }

  function dayDiff(iso) {
    return Math.round((Date.parse(iso) - Date.parse(todayIso())) / 86400000);
  }

  function frequencyText(payment) {
    const count = payment.interval_count;
    if (payment.frequency === "once" || count <= 1) return FREQUENCY_ALL[payment.frequency];
    const article = payment.frequency === "weekly" ? "Toutes" : "Tous";
    return `${article} les ${count} ${FREQUENCY_UNITS[payment.frequency]}`;
  }

  function endText(payment) {
    if (payment.frequency === "once") return "";
    if (payment.end_date) return `jusqu’au ${formatDate(payment.end_date)}`;
    if (payment.max_occurrences) return `${payment.max_occurrences} échéances`;
    return "";
  }

  function dateBadge(iso) {
    const diff = dayDiff(iso);
    if (diff < 0) {
      return `<span class="sch-badge late">En retard de ${-diff} j</span>`;
    }
    if (diff === 0) return '<span class="sch-badge today">Aujourd’hui</span>';
    if (diff === 1) return '<span class="sch-badge soon">Demain</span>';
    return "";
  }

  function occurrenceHtml(item) {
    const transfer = item.type === "transfer";
    const income = item.type === "income";
    const amountClass = transfer ? "transfer" : income ? "income" : "expense";
    const accountPart = transfer
      ? `${escapeHtml(item.account_name)} → ${escapeHtml(item.to_account_name || "?")}`
      : escapeHtml(item.account_name);
    const meta = [formatDate(item.date), accountPart];
    if (item.category_name) {
      meta.push(`${dot(item.category_color)}${escapeHtml(item.category_name)}`);
    }
    const amount = transfer
      ? money(item.amount, item.currency)
      : `${income ? "+" : ""}${money(item.signed_amount, item.currency)}`;
    // Compact row: details | amount | round action buttons (same width on every row).
    const actions = item.is_next
      ? `<button class="sch-act" data-action="sch-skip" type="button" aria-label="Passer cette échéance" title="Passer">
          <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M6 6l6 6-6 6M13 6l6 6-6 6" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" /></svg>
        </button>
        <button class="sch-act confirm" data-action="sch-confirm" type="button" aria-label="Valider cette échéance" title="Valider">
          <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="m5 12.5 4.5 4.5L19 7.5" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" /></svg>
        </button>`
      : "";
    return `
      <article class="item sch-item${item.late ? " is-late" : ""}" data-payment-id="${item.payment_id}" data-date="${item.date}" data-amount="${item.amount}" data-name="${escapeHtml(item.name)}" data-currency="${escapeHtml(item.currency)}" data-to-account-id="${item.to_account_id || ""}">
        <div>
          <p class="item-title">${escapeHtml(item.name)} ${dateBadge(item.date)}</p>
          <p class="item-meta">${meta.join(" · ")}</p>
        </div>
        <div class="item-amount ${amountClass}">${amount}</div>
        <div class="sch-actions">${actions}</div>
      </article>`;
  }

  function scheduledChartWidth() {
    const width = $("sch-forecast").clientWidth || SVG_NS_W;
    return Math.max(300, Math.min(SVG_NS_W, Math.round(width)));
  }

  function renderForecast() {
    const s = state.scheduled;
    const data = s.forecast;
    if (!data) return;
    const currencySelect = $("sch-currency");
    currencySelect.hidden = data.currencies.length < 2 || Boolean(data.account_id);
    currencySelect.innerHTML = data.currencies
      .map(
        (cur) =>
          `<option value="${escapeHtml(cur)}" ${cur === data.currency ? "selected" : ""}>${escapeHtml(cur)}</option>`
      )
      .join("");

    const cur = data.currency;
    const delta = data.end_balance - data.start_balance;
    const deltaClass = delta >= 0 ? "income" : "expense";
    const width = scheduledChartWidth();
    s.chartWidth = width;
    $("sch-forecast").innerHTML = `
      <div class="summary-strip sch-summary">
        <div class="summary-item"><span>Solde actuel</span><strong>${escapeHtml(money(data.start_balance, cur))}</strong></div>
        <div class="summary-item"><span>Prévu au ${escapeHtml(formatDate(data.date_to))}</span><strong class="${deltaClass}">${escapeHtml(money(data.end_balance, cur))}</strong><small>${delta >= 0 ? "+" : ""}${escapeHtml(money(delta, cur))}</small></div>
        <div class="summary-item"><span>Point le plus bas</span><strong class="${data.min_balance < 0 ? "expense" : ""}">${escapeHtml(money(data.min_balance, cur))}</strong></div>
        <div class="summary-item"><span>Échéances (${data.count})</span><strong class="income">+${escapeHtml(money(data.incoming, cur))}</strong><small class="expense">−${escapeHtml(money(data.outgoing, cur))}</small></div>
      </div>
      ${statsBalanceHtml(data.series, cur, width, "sch")}`;
  }

  function renderOccurrences() {
    const s = state.scheduled;
    const items = s.occurrences;
    const container = $("sch-occurrences");
    $("sch-cal-label").textContent = calendarMonthLabel(s.month);
    if (!items.length) {
      container.innerHTML = `<div class="empty">Aucune échéance en ${escapeHtml(calendarMonthLabel(s.month))}.${
        s.payments.length ? "" : " Créez un paiement planifié pour suivre vos loyers, abonnements ou salaires."
      }</div>`;
      return;
    }
    const late = items.filter((item) => item.late);
    const upcoming = items.filter((item) => !item.late);
    container.innerHTML =
      (late.length
        ? `<h3 class="group-title">En retard</h3>${late.map(occurrenceHtml).join("")}`
        : "") +
      (upcoming.length
        ? `<h3 class="group-title">${escapeHtml(calendarMonthLabel(s.month))}</h3>${upcoming.map(occurrenceHtml).join("")}`
        : "");
  }

  const WEEKDAYS = ["Lu", "Ma", "Me", "Je", "Ve", "Sa", "Di"];

  function renderCalendar() {
    const s = state.scheduled;
    $("sch-cal-label").textContent = calendarMonthLabel(s.month);
    const [year, mon] = s.month.split("-").map(Number);
    const offset = (new Date(year, mon - 1, 1).getDay() + 6) % 7;
    const days = new Date(year, mon, 0).getDate();
    const today = todayIso();
    const byDay = {};
    s.calendarItems.forEach((item) => {
      (byDay[item.date] = byDay[item.date] || []).push(item);
    });

    const cells = [];
    for (let i = 0; i < offset; i += 1) cells.push('<span class="cal-empty"></span>');
    for (let day = 1; day <= days; day += 1) {
      const iso = `${s.month}-${String(day).padStart(2, "0")}`;
      const items = byDay[iso] || [];
      const dots = items
        .slice(0, 3)
        .map((item) => `<span class="cal-dot ${item.type}"></span>`)
        .join("");
      const more = items.length > 3 ? `<span class="cal-more">+${items.length - 3}</span>` : "";
      const classes = [
        "cal-day",
        iso === today ? "is-today" : "",
        iso === s.selectedDay ? "is-selected" : "",
        items.length ? "has-items" : "",
        items.some((item) => item.late) ? "has-late" : "",
      ]
        .filter(Boolean)
        .join(" ");
      cells.push(
        `<button type="button" class="${classes}" data-day="${iso}" aria-label="${escapeHtml(formatDate(iso))}${items.length ? `, ${items.length} échéance${items.length > 1 ? "s" : ""}` : ""}"><span class="cal-num">${day}</span><span class="cal-dots">${dots}${more}</span></button>`
      );
    }
    $("sch-calendar").innerHTML = `
      <div class="cal-grid">
        ${WEEKDAYS.map((name) => `<span class="cal-head">${name}</span>`).join("")}
        ${cells.join("")}
      </div>`;

    const detail = $("sch-day-detail");
    if (!s.selectedDay) {
      detail.innerHTML = '<p class="muted">Touchez un jour pour voir ses échéances.</p>';
      return;
    }
    const items = byDay[s.selectedDay] || [];
    const title = new Date(`${s.selectedDay}T00:00:00`).toLocaleDateString("fr-FR", {
      weekday: "long",
      day: "numeric",
      month: "long",
    });
    detail.innerHTML =
      `<h3 class="group-title">${escapeHtml(title)}</h3>` +
      (items.length
        ? items.map(occurrenceHtml).join("")
        : '<p class="muted">Aucune échéance ce jour-là.</p>');
  }

  function scheduledMenuHtml(payment) {
    return `<div class="menu-wrap tx-menu">
      <button class="icon-btn icon-btn-small" data-action="tx-menu" type="button" aria-label="Options du paiement" title="Options" aria-haspopup="menu" aria-expanded="false">
        <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
          <g fill="currentColor">
            <circle cx="5.5" cy="12" r="1.7" />
            <circle cx="12" cy="12" r="1.7" />
            <circle cx="18.5" cy="12" r="1.7" />
          </g>
        </svg>
      </button>
      <div class="menu" role="menu" hidden>
        <button class="menu-item" data-action="edit-scheduled" type="button" role="menuitem">Modifier</button>
        <button class="menu-item" data-action="toggle-scheduled" type="button" role="menuitem">${payment.active ? "Mettre en pause" : "Reprendre"}</button>
        <button class="menu-item danger" data-action="delete-scheduled" type="button" role="menuitem">Supprimer</button>
      </div>
    </div>`;
  }

  function scheduledPaymentHtml(payment) {
    const transfer = payment.type === "transfer";
    const income = payment.type === "income";
    const currency = payment.account_currency;
    const amountClass = transfer ? "transfer" : income ? "income" : "expense";
    const amount = transfer
      ? money(payment.amount, currency)
      : `${income ? "+" : "−"}${money(payment.amount, currency)}`;
    const accountPart = transfer
      ? `${escapeHtml(payment.account_name)} → ${escapeHtml(payment.to_account_name || "?")}`
      : escapeHtml(payment.account_name);
    const rhythm = [frequencyText(payment), endText(payment)].filter(Boolean).join(" · ");
    const meta = [rhythm, accountPart];
    if (payment.category_name) {
      meta.push(`${dot(payment.category_color)}${escapeHtml(payment.category)}`);
    }
    let status = "";
    let next = "";
    if (payment.finished) {
      status = '<span class="sch-badge done">Terminé</span>';
    } else if (payment.paused) {
      status = '<span class="sch-badge paused">En pause</span>';
      next = `Prochaine échéance : ${formatDate(payment.next_date)}`;
    } else {
      next = `Prochaine échéance : ${formatDate(payment.next_date)}`;
    }
    const labels = (payment.labels || []).map(labelChip).join("");
    return `
      <article class="item sch-payment${payment.paused || payment.finished ? " is-paused" : ""}" data-scheduled-id="${payment.id}">
        <div>
          <p class="item-title">${escapeHtml(payment.name)} ${status}</p>
          <p class="item-meta">${meta.join(" · ")}</p>
          ${next ? `<p class="item-meta">${next}</p>` : ""}
          ${labels ? `<div class="chips">${labels}</div>` : ""}
        </div>
        <div class="item-amount ${amountClass}">${amount}</div>
        ${scheduledMenuHtml(payment)}
      </article>`;
  }

  let scheduledDetailPayment = null;

  function scheduledTypeLabel(payment) {
    if (payment.type === "transfer") return "Virement";
    if (payment.type === "income") return "Recette";
    return "Dépense";
  }

  function scheduledStatusLabel(payment) {
    if (payment.finished) return "Terminé";
    if (payment.paused) return "En pause";
    return "Actif";
  }

  function scheduledHistoryMenuHtml(entry) {
    const due = entry.due_date || entry.date;
    let items = "";
    if (entry.status === "skipped") {
      items = `
        <button class="menu-item" data-action="restore-occurrence" data-due-date="${escapeHtml(due)}" type="button" role="menuitem">Confirmer</button>
        <button class="menu-item danger" data-action="unskip-occurrence" data-due-date="${escapeHtml(due)}" type="button" role="menuitem">Reprogrammer</button>`;
    } else if (entry.status === "confirmed" && entry.transaction_id) {
      items = `
        <button class="menu-item" data-action="edit-linked-tx" data-transaction-id="${Number(entry.transaction_id)}" type="button" role="menuitem">Modifier l’opération</button>`;
    } else {
      return "";
    }
    return `<div class="menu-wrap tx-menu sch-history-menu">
      <button class="icon-btn icon-btn-small" data-action="tx-menu" type="button" aria-label="Options de l’échéance" title="Options" aria-haspopup="menu" aria-expanded="false">
        <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
          <g fill="currentColor">
            <circle cx="5.5" cy="12" r="1.7" />
            <circle cx="12" cy="12" r="1.7" />
            <circle cx="18.5" cy="12" r="1.7" />
          </g>
        </svg>
      </button>
      <div class="menu" role="menu" hidden>${items}</div>
    </div>`;
  }

  function renderScheduledDetailHistory(items, currency) {
    const container = $("scheduled-detail-history");
    if (!items.length) {
      container.innerHTML =
        '<div class="empty">Aucune échéance passée.</div>';
      return;
    }
    const rows = items
      .map((entry) => {
        const status =
          entry.status === "confirmed" ? "Confirmée" : "Ignorée";
        const statusClass =
          entry.status === "confirmed"
            ? "sch-status-confirmed"
            : "sch-status-skipped";
        const due = entry.due_date || entry.date;
        const operation = entry.operation_date
          ? formatDate(entry.operation_date)
          : "—";
        return `<div class="schedule-row">
          <span>${escapeHtml(formatDate(due))}</span>
          <span>${escapeHtml(operation)}</span>
          <span>${escapeHtml(money(entry.amount, currency))}</span>
          <span class="sch-detail-status"><span class="${statusClass}">${status}</span></span>
          ${scheduledHistoryMenuHtml(entry)}
        </div>`;
      })
      .join("");
    container.innerHTML = `
      <div class="schedule-table">
        <div class="schedule-row schedule-head">
          <span>Échéance</span><span>Opération</span><span>Montant</span><span>Statut</span><span></span>
        </div>
        ${rows}
      </div>`;
  }

  function renderScheduledDetailChart(items, currency) {
    const container = $("scheduled-detail-chart");
    if (items.length < 2) {
      container.innerHTML = "";
      return;
    }
    const series = items.map((entry) => ({
      date: entry.date,
      balance: Number(entry.amount),
    }));
    const width = Math.max(
      280,
      Math.min(SVG_NS_W, Math.round(container.clientWidth || 480))
    );
    container.innerHTML = statsBalanceHtml(series, currency, width, "schDetail");
    const readout = $("schDetail-balance-readout");
    if (readout) {
      const last = series[series.length - 1];
      const amounts = series.map((point) => point.balance);
      const label = `Montant au ${formatDate(last.date)} : ${money(last.balance, currency)} · min ${money(Math.min(...amounts), currency)} · max ${money(Math.max(...amounts), currency)}`;
      readout.dataset.default = label;
      readout.textContent = label;
      const svg = $("schDetail-balance-svg");
      if (svg) svg.setAttribute("aria-label", "Évolution du montant");
    }
  }

  function fillScheduledDetail(data) {
    const payment = data.payment;
    scheduledDetailPayment = payment;
    $("scheduled-detail-id").value = String(payment.id);
    $("scheduled-detail-title").textContent = payment.name || "Détail du paiement planifié";
    const currency = data.currency || payment.account_currency || "EUR";
    const transfer = payment.type === "transfer";
    const accountValue = transfer
      ? `${payment.account_name || "?"} → ${payment.to_account_name || "?"}`
      : payment.account_name || "—";
    const labels = (payment.labels || []).map((label) => label.name).filter(Boolean);
    const rows = [
      ["Type", scheduledTypeLabel(payment)],
      ["Montant", money(payment.amount, currency)],
      ["Compte", accountValue],
      ["Fréquence", frequencyText(payment) || "—"],
      ["Début", formatDate(payment.start_date)],
    ];
    const end = endText(payment);
    if (end) rows.push(["Fin", end]);
    rows.push([
      "Prochaine échéance",
      payment.next_date ? formatDate(payment.next_date) : "—",
    ]);
    rows.push(["Statut", scheduledStatusLabel(payment)]);
    if (!transfer) {
      rows.push(["Catégorie", payment.category || payment.category_name || "—"]);
      rows.push(["Étiquettes", labels.length ? labels.join(", ") : "—"]);
    }
    $("scheduled-detail-facts").innerHTML = rows
      .map(
        ([label, value]) =>
          `<div><dt>${escapeHtml(label)}</dt><dd>${escapeHtml(String(value))}</dd></div>`
      )
      .join("");
    renderScheduledDetailHistory(data.items || [], currency);
    renderScheduledDetailChart(data.items || [], currency);
    const totalEl = $("scheduled-detail-total");
    totalEl.hidden = false;
    totalEl.innerHTML = `<span>Montant total</span><strong>${escapeHtml(
      money(data.total || 0, currency)
    )}</strong>`;
    const toggle = $("btn-sch-detail-toggle");
    toggle.hidden = Boolean(payment.finished);
    toggle.textContent = payment.active ? "Mettre en pause" : "Reprendre";
  }

  async function openScheduledDetail(paymentOrId) {
    const id =
      typeof paymentOrId === "object" && paymentOrId
        ? paymentOrId.id
        : Number(paymentOrId);
    if (!id) return;
    const data = await api(`api/scheduled/${id}/history`);
    fillScheduledDetail(data);
    const dialog = els.scheduledDetailDialog;
    if (!dialog.open) dialog.showModal();
  }

  function renderScheduledPayments() {
    const payments = state.scheduled.payments;
    $("sch-payments").innerHTML = payments.length
      ? payments.map(scheduledPaymentHtml).join("")
      : '<div class="empty">Aucun paiement planifié. <button class="btn primary small" id="sch-create-first" type="button">Créer un paiement</button></div>';
  }

  function renderScheduledControls() {
    const s = state.scheduled;
    setSelectOptions(
      $("sch-account"),
      '<option value="">Tous les comptes</option>' +
        state.accounts
          .map(
            (account) =>
              `<option value="${account.id}">${escapeHtml(accountLabel(account))}${account.archived ? " – clôturé" : ""}</option>`
          )
          .join(""),
      s.account_id
    );
    s.account_id = $("sch-account").value;
    document.querySelectorAll('input[name="sch-days"]').forEach((radio) => {
      radio.checked = Number(radio.value) === s.days;
    });
    document.querySelectorAll('input[name="sch-mode"]').forEach((radio) => {
      radio.checked = radio.value === s.mode;
    });
    $("sch-list-mode").hidden = s.mode !== "list";
    $("sch-calendar-mode").hidden = s.mode !== "calendar";
  }

  function calendarMonthRange(month) {
    const [year, mon] = month.split("-").map(Number);
    const last = new Date(year, mon, 0).getDate();
    return { from: `${month}-01`, to: `${month}-${String(last).padStart(2, "0")}` };
  }

  function monthRange(month) {
    return periodRange(month);
  }

  async function loadCalendarItems() {
    const { from, to } = calendarMonthRange(state.scheduled.month);
    const data = await api(
      "api/scheduled/occurrences" + queryString({ date_from: from, date_to: to })
    );
    return data.items;
  }

  // Occurrences of the selected calendar month, plus the overdue ones.
  async function loadMonthOccurrences() {
    const { from, to } = calendarMonthRange(state.scheduled.month);
    const data = await api(
      "api/scheduled/occurrences" +
        queryString({ date_from: from, date_to: to, include_late: "true" })
    );
    return data.items;
  }

  async function loadForecast() {
    const s = state.scheduled;
    s.forecast = await api(
      "api/scheduled/forecast" +
        queryString({
          days: s.days,
          account_id: s.account_id,
          currency: s.account_id ? "" : s.currency,
        })
    );
    s.currency = s.forecast.currency;
    renderForecast();
  }

  async function loadScheduledPage() {
    const s = state.scheduled;
    const request = ++s.request;
    renderScheduledControls();
    const [payments, occurrences, forecast, calendarItems] = await Promise.all([
      api("api/scheduled"),
      loadMonthOccurrences(),
      api(
        "api/scheduled/forecast" +
          queryString({
            days: s.days,
            account_id: s.account_id,
            currency: s.account_id ? "" : s.currency,
          })
      ),
      s.mode === "calendar" ? loadCalendarItems() : Promise.resolve([]),
    ]);
    if (request !== s.request) return;
    s.payments = payments;
    s.occurrences = occurrences;
    s.calendarItems = calendarItems;
    s.forecast = forecast;
    s.currency = forecast.currency;
    renderScheduledPayments();
    renderOccurrences();
    renderForecast();
    if (s.mode === "calendar") renderCalendar();
  }

  async function loadAccountUpcoming() {
    const detail = state.accountDetail;
    const panel = $("ad-upcoming-panel");
    const list = $("ad-upcoming");
    const count = $("ad-upcoming-count");
    const fold = $("ad-upcoming-details");
    if (!panel || !list) return;
    if (detail.id === null) {
      panel.hidden = true;
      list.innerHTML = "";
      if (count) count.textContent = "";
      return;
    }
    const detailAccountRow = detailAccount();
    if (detailAccountRow && detailAccountRow.type === "crypto") {
      panel.hidden = true;
      list.innerHTML = "";
      if (count) count.textContent = "";
      return;
    }
    const accountId = detail.id;
    const month = detail.month;
    const { from, to } = monthRange(month);
    const wasOpen = fold ? fold.open : false;
    try {
      const occurrences = await api(
        "api/scheduled/occurrences" +
          queryString({ date_from: from, date_to: to, include_late: "true" })
      );
      if (detail.id !== accountId) return;
      const items = (occurrences.items || []).filter(
        (item) =>
          Number(item.account_id) === accountId ||
          Number(item.to_account_id) === accountId
      );
      if (!items.length) {
        panel.hidden = true;
        list.innerHTML = "";
        if (count) count.textContent = "";
        return;
      }
      panel.hidden = false;
      if (count) {
        count.textContent = `(${items.length})`;
      }
      list.innerHTML = items.map(occurrenceHtml).join("");
      if (fold) fold.open = wasOpen;
    } catch (error) {
      panel.hidden = true;
      list.innerHTML = "";
      if (count) count.textContent = "";
      reportError(error);
    }
  }

  // Home: next occurrences and the projected balance.
  async function loadUpcoming() {
    const month = state.dashboard.month;
    const { from, to } = monthRange(month);
    // The projected balance only makes sense up to the end of a month that is not over.
    const showForecast = to >= todayIso();
    const [payments, occurrences, forecast] = await Promise.all([
      api("api/scheduled"),
      api(
        "api/scheduled/occurrences" +
          queryString({ date_from: from, date_to: to, include_late: "true" })
      ),
      showForecast
        ? api(
            "api/scheduled/forecast" +
              queryString({ date_to: to, currency: state.dashboard.currency })
          )
        : Promise.resolve(null),
    ]);
    const items = occurrences.items;
    const hasActive = payments.some((payment) => payment.active && !payment.finished);
    $("dash-upcoming-section").hidden = !hasActive && items.length === 0;

    const forecastNode = $("dash-forecast");
    forecastNode.hidden = !forecast;
    if (forecast) {
      const cur = forecast.currency;
      const delta = forecast.end_balance - forecast.start_balance;
      forecastNode.innerHTML = `Solde prévu au ${escapeHtml(formatDate(forecast.date_to))} : <strong class="${delta >= 0 ? "income" : "expense"}">${escapeHtml(money(forecast.end_balance, cur))}</strong> <span class="muted">(${delta >= 0 ? "+" : ""}${escapeHtml(money(delta, cur))})</span>`;
    }

    if (!items.length) {
      $("dash-upcoming").innerHTML = `<div class="empty">Aucune échéance en ${escapeHtml(monthLabel(month))}.</div>`;
      return;
    }
    const shown = items.slice(0, 5);
    const rest = occurrences.total - shown.length;
    $("dash-upcoming").innerHTML =
      shown.map(occurrenceHtml).join("") +
      (rest > 0 ? `<p class="muted sch-rest">+ ${rest} autre${rest > 1 ? "s" : ""} échéance${rest > 1 ? "s" : ""}</p>` : "");
  }

  // ---- confirm / skip an occurrence

  function openConfirmDialog(dataset) {
    $("confirm-id").value = dataset.paymentId;
    let amount = dataset.amount;
    const toId = dataset.toAccountId ? Number(dataset.toAccountId) : null;
    if (toId) {
      const card = state.accounts.find(
        (entry) =>
          entry.id === toId &&
          entry.type === "credit" &&
          entry.credit_mode === "differe"
      );
      if (card) {
        const owed = Number(card.display_owed ?? card.owed ?? 0);
        if (owed > 0) amount = owed;
      }
    }
    $("confirm-amount").value = amount;
    $("confirm-date").value = dataset.date;
    $("confirm-summary").textContent = `${dataset.name} · échéance du ${formatDate(dataset.date)}`;
    $("confirm-dialog").showModal();
  }

  const handleOccurrenceClick = async (event) => {
    const button = event.target.closest("button[data-action]");
    if (!button) return;
    const item = button.closest("[data-payment-id]");
    if (!item) return;
    if (button.dataset.action === "sch-confirm") {
      openConfirmDialog(item.dataset);
    } else if (button.dataset.action === "sch-skip") {
      try {
        await runBusy(
          async () => {
            await api(`api/scheduled/${item.dataset.paymentId}/skip`, {
              method: "POST",
            });
            showToast("Échéance passée", "ok");
            await refreshAll();
          },
          { button, label: "Traitement…" }
        );
      } catch (error) {
        reportError(error);
      }
    }
  };
  ["dash-upcoming", "ad-upcoming", "sch-occurrences", "sch-day-detail"].forEach(
    (id) => $(id).addEventListener("click", handleOccurrenceClick)
  );

  $("confirm-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const confirmSubmit =
      event.submitter || $("confirm-form").querySelector('button[type="submit"]');
    try {
      await runBusy(
        async () => {
          const result = await api(`api/scheduled/${$("confirm-id").value}/confirm`, {
            method: "POST",
            body: JSON.stringify({
              amount: Math.abs(Number($("confirm-amount").value || 0)),
              date: $("confirm-date").value,
            }),
          });
          $("confirm-dialog").close();
          showToast(
            result.debt_repayment ? "Échéance validée (remboursement)" : "Transaction créée",
            "ok"
          );
          await refreshAll();
        },
        { button: confirmSubmit, label: "Validation…" }
      );
    } catch (error) {
      reportError(error);
    }
  });

  // ---- page controls

  $("btn-open-scheduled").addEventListener("click", () => {
    $("settings-dialog").close();
    switchView("scheduled");
    window.scrollTo(0, 0);
  });
  $("scheduled-back").addEventListener("click", () => {
    switchView("dashboard");
    window.scrollTo(0, 0);
  });
  $("dash-all-scheduled").addEventListener("click", () => {
    switchView("scheduled");
    window.scrollTo(0, 0);
  });
  $("ad-all-scheduled").addEventListener("click", () => {
    switchView("scheduled");
    window.scrollTo(0, 0);
  });
  $("btn-new-scheduled").addEventListener("click", () => openScheduledDialog(null));

  // ---- templates page
  $("btn-open-templates").addEventListener("click", () => {
    $("settings-dialog").close();
    switchView("templates");
    window.scrollTo(0, 0);
  });
  $("templates-back").addEventListener("click", () => {
    switchView("dashboard");
    window.scrollTo(0, 0);
  });
  function updateGoalsBack() {
    const back = $("goals-back");
    if (state.goalsReturnToAccount != null) {
      back.textContent = "‹ Compte";
    } else {
      back.textContent = "‹ Accueil";
    }
  }

  function clearGoalsReturn() {
    state.goalsReturnToAccount = null;
    updateGoalsBack();
  }

  $("btn-open-goals").addEventListener("click", () => {
    $("settings-dialog").close();
    clearGoalsReturn();
    switchView("goals");
    window.scrollTo(0, 0);
  });
  $("goals-back").addEventListener("click", () => {
    const id = state.goalsReturnToAccount;
    clearGoalsReturn();
    if (id != null) {
      switchView("accounts");
      if (state.accountDetail.id === id) {
        showAccountMain();
        $("accounts-overview").hidden = true;
        $("account-detail").hidden = false;
      } else {
        openAccountDetail(id).catch(reportError);
      }
      return;
    }
    switchView("dashboard");
    window.scrollTo(0, 0);
  });
  $("dash-all-goals").addEventListener("click", () => {
    clearGoalsReturn();
    switchView("goals");
    window.scrollTo(0, 0);
  });
  $("dash-all-debts").addEventListener("click", () => {
    clearGoalsReturn();
    switchView("goals");
    window.scrollTo(0, 0);
  });
  $("btn-new-goal").addEventListener("click", () => openGoalDialog(null));
  $("btn-new-debt").addEventListener("click", () => openDebtDialog(null));
  $("goal-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const id = $("goal-id").value;
    const payload = {
      name: $("goal-name").value.trim(),
      account_id: Number($("goal-account").value),
      target_amount: Number($("goal-target").value),
      deadline: $("goal-deadline").value || null,
      color: $("goal-color").value,
    };
    const goalSubmit =
      event.submitter || $("goal-form").querySelector('button[type="submit"]');
    try {
      await runBusy(
        async () => {
          await api(id ? `api/goals/${id}` : "api/goals", {
            method: id ? "PUT" : "POST",
            body: JSON.stringify(payload),
          });
          showToast(id ? "Objectif mis à jour" : "Objectif créé", "ok");
          $("goal-dialog").close();
          await Promise.all([
            loadGoalsPage(),
            loadDashboard(),
            refreshAccountGoalsIfOpen(),
          ]);
        },
        { button: goalSubmit, label: "Enregistrement…" }
      );
    } catch (error) {
      reportError(error);
    }
  });
  $("debt-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const id = $("debt-id").value;
    const remainingText = $("debt-remaining").value.trim();
    const accountValue = $("debt-account").value;
    const payload = {
      name: $("debt-name").value.trim(),
      direction: document.querySelector('input[name="debt-direction"]:checked').value,
      counterparty: $("debt-counterparty").value.trim(),
      currency: $("debt-currency").value.trim() || "EUR",
      original_amount: Number($("debt-original").value),
      remaining_amount: remainingText === "" ? null : Number(remainingText),
      account_id: accountValue ? Number(accountValue) : null,
      due_date: $("debt-due").value || null,
    };
    const debtSubmit =
      event.submitter || $("debt-form").querySelector('button[type="submit"]');
    try {
      await runBusy(
        async () => {
          await api(id ? `api/debts/${id}` : "api/debts", {
            method: id ? "PUT" : "POST",
            body: JSON.stringify(payload),
          });
          showToast(id ? "Dette mise à jour" : "Dette créée", "ok");
          $("debt-dialog").close();
          await Promise.all([loadGoalsPage(), loadDashboard()]);
        },
        { button: debtSubmit, label: "Enregistrement…" }
      );
    } catch (error) {
      reportError(error);
    }
  });
  const syncDebtPaymentTotal = () => {
    if ($("debt-payment-split").hidden) return;
    const total =
      Number($("debt-payment-principal").value || 0) +
      Number($("debt-payment-interest").value || 0) +
      Number($("debt-payment-insurance").value || 0);
    $("debt-payment-total").value = total ? total.toFixed(2) : "";
  };
  ["debt-payment-principal", "debt-payment-interest", "debt-payment-insurance"].forEach(
    (id) => $(id).addEventListener("input", syncDebtPaymentTotal)
  );
  $("debt-payment-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const id = $("debt-payment-id").value;
    const split = !$("debt-payment-split").hidden;
    const payAccount = $("debt-payment-account").value;
    const body = {
      note: $("debt-payment-note").value.trim(),
    };
    if (payAccount) body.payment_account_id = Number(payAccount);
    if (split) {
      body.principal = Number($("debt-payment-principal").value || 0);
      body.interest = Number($("debt-payment-interest").value || 0);
      body.insurance = Number($("debt-payment-insurance").value || 0);
      body.date = $("debt-payment-date-split").value;
    } else {
      body.amount = Number($("debt-payment-amount").value);
      body.date = $("debt-payment-date").value;
    }
    const paySubmit =
      event.submitter ||
      $("debt-payment-form").querySelector('button[type="submit"]');
    try {
      await runBusy(
        async () => {
          await api(`api/debts/${id}/payments`, {
            method: "POST",
            body: JSON.stringify(body),
          });
          showToast("Remboursement enregistré", "ok");
          $("debt-payment-dialog").close();
          await Promise.all([loadGoalsPage(), loadDashboard(), refreshAll()]);
        },
        { button: paySubmit, label: "Enregistrement…" }
      );
    } catch (error) {
      reportError(error);
    }
  });
  const handleGoalListClick = async (event) => {
    const button = event.target.closest("button[data-action]");
    if (!button) return;
    if (button.dataset.action === "tx-menu") {
      const menu = button.parentElement.querySelector(".menu");
      closeTxMenus(menu);
      menu.hidden = !menu.hidden;
      button.setAttribute("aria-expanded", String(!menu.hidden));
      if (!menu.hidden) {
        const room = window.innerHeight - button.getBoundingClientRect().bottom;
        menu.classList.toggle("up", room < 150);
      }
      return;
    }
    closeTxMenus();
    const id = Number(button.closest("[data-goal-id]").dataset.goalId);
    const goal = state.goals.find((entry) => entry.id === id);
    if (!goal) return;
    if (button.dataset.action === "edit-goal") openGoalDialog(goal);
    else if (button.dataset.action === "delete-goal") {
      if (!confirm(`Supprimer l’objectif « ${goal.name} » ?`)) return;
      try {
        await api(`api/goals/${id}`, { method: "DELETE" });
        showToast("Objectif supprimé", "ok");
        await Promise.all([loadGoalsPage(), loadDashboard(), refreshAccountGoalsIfOpen()]);
      } catch (error) {
        reportError(error);
      }
    }
  };
  $("goals-list").addEventListener("click", handleGoalListClick);
  $("ag-list").addEventListener("click", handleGoalListClick);
  $("debts-list").addEventListener("click", async (event) => {
    const button = event.target.closest("button[data-action]");
    if (!button) return;
    if (button.dataset.action === "tx-menu") {
      const menu = button.parentElement.querySelector(".menu");
      closeTxMenus(menu);
      menu.hidden = !menu.hidden;
      button.setAttribute("aria-expanded", String(!menu.hidden));
      if (!menu.hidden) {
        const room = window.innerHeight - button.getBoundingClientRect().bottom;
        menu.classList.toggle("up", room < 190);
      }
      return;
    }
    closeTxMenus();
    const id = Number(button.closest("[data-debt-id]").dataset.debtId);
    const debt = state.debts.find((entry) => entry.id === id);
    if (!debt) return;
    if (button.dataset.action === "edit-debt") openDebtDialog(debt);
    else if (button.dataset.action === "pay-debt") openDebtPaymentDialog(debt);
    else if (button.dataset.action === "delete-debt") {
      if (!confirm(`Supprimer la dette « ${debt.name} » ?`)) return;
      try {
        await api(`api/debts/${id}`, { method: "DELETE" });
        showToast("Dette supprimée", "ok");
        await Promise.all([loadGoalsPage(), loadDashboard()]);
      } catch (error) {
        reportError(error);
      }
    }
  });

  $("btn-new-template").addEventListener("click", () => openTemplateDialog(null));
  $("templates-list").addEventListener("click", async (event) => {
    const button = event.target.closest("button[data-action]");
    if (!button) return;
    if (button.dataset.action === "tx-menu") {
      const menu = button.parentElement.querySelector(".menu");
      closeTxMenus(menu);
      menu.hidden = !menu.hidden;
      button.setAttribute("aria-expanded", String(!menu.hidden));
      if (!menu.hidden) {
        const room = window.innerHeight - button.getBoundingClientRect().bottom;
        menu.classList.toggle("up", room < 150);
      }
      return;
    }
    closeTxMenus();
    const id = Number(button.closest("[data-template-id]").dataset.templateId);
    const template = state.templates.find((entry) => entry.id === id);
    if (!template) return;
    if (button.dataset.action === "edit-template") {
      openTemplateDialog(template);
    } else if (button.dataset.action === "delete-template") {
      if (!confirm(`Supprimer le modèle « ${template.name} » ?`)) return;
      try {
        await api(`api/templates/${id}`, { method: "DELETE" });
        showToast("Modèle supprimé", "ok");
        await loadTemplates();
      } catch (error) {
        reportError(error);
      }
    }
  });

  document.querySelectorAll('input[name="sch-days"]').forEach((radio) => {
    radio.addEventListener("change", () => {
      state.scheduled.days = Number(radio.value);
      loadForecast().catch(reportError);
    });
  });
  $("sch-account").addEventListener("change", (event) => {
    state.scheduled.account_id = event.target.value;
    loadForecast().catch(reportError);
  });
  $("sch-currency").addEventListener("change", (event) => {
    state.scheduled.currency = event.target.value;
    loadForecast().catch(reportError);
  });
  document.querySelectorAll('input[name="sch-mode"]').forEach((radio) => {
    radio.addEventListener("change", () => {
      state.scheduled.mode = radio.value;
      if (radio.value === "calendar" && !state.scheduled.selectedDay) {
        state.scheduled.selectedDay =
          state.scheduled.month === currentMonth() ? todayIso() : "";
      }
      loadScheduledPage().catch(reportError);
    });
  });
  // One month selector for both the list and the calendar.
  const changeScheduleMonth = (delta) => {
    const s = state.scheduled;
    s.month = shiftMonth(s.month, delta);
    s.selectedDay = s.month === currentMonth() ? todayIso() : "";
    $("sch-cal-label").textContent = calendarMonthLabel(s.month);
    const request = ++s.request;
    Promise.all([
      loadMonthOccurrences(),
      s.mode === "calendar" ? loadCalendarItems() : Promise.resolve([]),
    ])
      .then(([occurrences, calendarItems]) => {
        if (request !== s.request) return;
        s.occurrences = occurrences;
        s.calendarItems = calendarItems;
        renderOccurrences();
        if (s.mode === "calendar") renderCalendar();
      })
      .catch(reportError);
  };
  $("sch-cal-prev").addEventListener("click", () => changeScheduleMonth(-1));
  $("sch-cal-next").addEventListener("click", () => changeScheduleMonth(1));
  $("sch-calendar").addEventListener("click", (event) => {
    const day = event.target.closest("[data-day]");
    if (!day) return;
    state.scheduled.selectedDay = day.dataset.day;
    renderCalendar();
  });

  window.addEventListener(
    "resize",
    debounce(() => {
      if (state.activeView !== "scheduled" || !state.scheduled.forecast) return;
      if (scheduledChartWidth() !== state.scheduled.chartWidth) renderForecast();
    }, 200)
  );

  window.addEventListener(
    "resize",
    debounce(() => {
      const detail = state.accountDetail;
      if (!detail.forecastOpen || !detail.forecast) return;
      if (accountForecastWidth() !== detail.chartWidth) renderAccountForecast();
    }, 200)
  );

  // ---- payments list (menu, pause, delete)

  const schedulePayload = (payment, overrides = {}) => ({
    name: payment.name,
    type: payment.type,
    account_id: payment.account_id,
    to_account_id: payment.to_account_id,
    amount: payment.amount,
    category_id: payment.category_id,
    label_ids: (payment.labels || []).map((label) => label.id),
    frequency: payment.frequency,
    interval_count: payment.interval_count,
    start_date: payment.start_date,
    end_date: payment.end_date,
    max_occurrences: payment.max_occurrences,
    active: payment.active,
    ...overrides,
  });

  $("sch-payments").addEventListener("click", async (event) => {
    if (event.target.id === "sch-create-first") {
      openScheduledDialog(null);
      return;
    }
    const button = event.target.closest("button[data-action]");
    if (!button) {
      const item = event.target.closest("[data-scheduled-id]");
      if (!item) return;
      const id = Number(item.dataset.scheduledId);
      const payment = state.scheduled.payments.find((entry) => entry.id === id);
      if (!payment) return;
      runBusy(() => openScheduledDetail(payment), {
        label: "Chargement…",
      }).catch(reportError);
      return;
    }
    if (button.dataset.action === "tx-menu") {
      const menu = button.parentElement.querySelector(".menu");
      closeTxMenus(menu);
      menu.hidden = !menu.hidden;
      button.setAttribute("aria-expanded", String(!menu.hidden));
      if (!menu.hidden) {
        const room = window.innerHeight - button.getBoundingClientRect().bottom;
        menu.classList.toggle("up", room < 190);
      }
      return;
    }
    closeTxMenus();
    const item = button.closest("[data-scheduled-id]");
    const id = Number(item.dataset.scheduledId);
    const payment = state.scheduled.payments.find((entry) => entry.id === id);
    if (!payment) return;
    try {
      if (button.dataset.action === "edit-scheduled") {
        openScheduledDialog(payment);
      } else if (button.dataset.action === "toggle-scheduled") {
        await api(`api/scheduled/${id}`, {
          method: "PUT",
          body: JSON.stringify(schedulePayload(payment, { active: !payment.active })),
        });
        showToast(payment.active ? "Paiement mis en pause" : "Paiement repris");
        await refreshAll();
      } else if (button.dataset.action === "delete-scheduled") {
        if (
          !confirm(
            `Supprimer le paiement planifié « ${payment.name} » ? Les transactions déjà créées sont conservées.`
          )
        ) {
          return;
        }
        await api(`api/scheduled/${id}`, { method: "DELETE" });
        showToast("Paiement supprimé", "ok");
        await refreshAll();
      }
    } catch (error) {
      reportError(error);
    }
  });

  $("scheduled-detail-history").addEventListener("click", async (event) => {
    const button = event.target.closest("button[data-action]");
    if (!button) return;
    if (button.dataset.action === "tx-menu") {
      const menu = button.parentElement.querySelector(".menu");
      closeTxMenus(menu);
      menu.hidden = !menu.hidden;
      button.setAttribute("aria-expanded", String(!menu.hidden));
      if (!menu.hidden) {
        const room = window.innerHeight - button.getBoundingClientRect().bottom;
        menu.classList.toggle("up", room < 190);
      }
      return;
    }
    closeTxMenus();
    const payment = scheduledDetailPayment;
    if (!payment) return;
    const action = button.dataset.action;
    if (action === "edit-linked-tx") {
      const txId = Number(button.dataset.transactionId);
      if (!txId) return;
      try {
        await runBusy(
          async () => {
            const tx = await api(`api/transactions/${txId}`);
            els.scheduledDetailDialog.close();
            openTransactionDialog(tx);
          },
          { button, label: "Chargement…" }
        );
      } catch (error) {
        reportError(error);
      }
      return;
    }
    if (action !== "restore-occurrence" && action !== "unskip-occurrence") {
      return;
    }
    const dueDate = button.dataset.dueDate;
    if (!dueDate) return;
    try {
      await runBusy(
        async () => {
          if (action === "unskip-occurrence") {
            await api(`api/scheduled/${payment.id}/unskip`, {
              method: "POST",
              body: JSON.stringify({ due_date: dueDate }),
            });
            showToast("Échéance reprogrammée", "ok");
          } else {
            await api(`api/scheduled/${payment.id}/restore`, {
              method: "POST",
              body: JSON.stringify({ due_date: dueDate }),
            });
            showToast("Échéance confirmée", "ok");
          }
          await refreshAll();
          await openScheduledDetail(payment.id);
        },
        {
          button,
          label: action === "unskip-occurrence" ? "Reprogrammation…" : "Confirmation…",
        }
      );
    } catch (error) {
      reportError(error);
    }
  });

  $("btn-sch-detail-edit").addEventListener("click", () => {
    const payment = scheduledDetailPayment;
    if (!payment) return;
    els.scheduledDetailDialog.close();
    if (els.accountScheduledDialog.open) els.accountScheduledDialog.close();
    openScheduledDialog(payment);
  });

  $("btn-sch-detail-toggle").addEventListener("click", async () => {
    const payment = scheduledDetailPayment;
    if (!payment || payment.finished) return;
    const button = $("btn-sch-detail-toggle");
    try {
      await runBusy(
        async () => {
          await api(`api/scheduled/${payment.id}`, {
            method: "PUT",
            body: JSON.stringify(
              schedulePayload(payment, { active: !payment.active })
            ),
          });
          showToast(
            payment.active ? "Paiement mis en pause" : "Paiement repris"
          );
          await refreshAll();
          await openScheduledDetail(payment.id);
        },
        { button, overlay: false }
      );
    } catch (error) {
      reportError(error);
    }
  });

  // ---- payment form

  const currentSchType = () =>
    document.querySelector('input[name="sch-type"]:checked').value;

  function renderSchLabelChips() {
    const container = $("scheduled-labels");
    if (!state.labels.length) {
      container.innerHTML =
        '<span class="muted">Aucune étiquette. Créez-en dans Paramètres › Organisation.</span>';
      return;
    }
    container.innerHTML = state.labels
      .map((label) => {
        const pressed = state.scheduled.labels.has(label.id);
        return `<button type="button" class="chip ${pressed ? "is-on" : ""}" data-label-id="${label.id}" aria-pressed="${pressed}" style="--chip:${safeColor(label.color)}">${escapeHtml(label.name)}</button>`;
      })
      .join("");
  }

  function updateScheduledFormForType(preferredCategory) {
    const type = currentSchType();
    const isTransfer = type === "transfer";
    $("scheduled-to-account-field").hidden = !isTransfer;
    $("scheduled-category-field").hidden = isTransfer;
    $("scheduled-labels-field").hidden = isTransfer;
    $("scheduled-account-label").textContent = isTransfer ? "Compte source" : "Compte";
    $("scheduled-to-account").required = isTransfer;
    if (!isTransfer) {
      setSelectOptions(
        $("scheduled-category"),
        '<option value="">Aucune catégorie</option>' + categoryOptionsForType(type),
        preferredCategory === undefined ? $("scheduled-category").value : preferredCategory
      );
    }
  }

  function updateScheduledFormForFrequency() {
    const frequency = $("scheduled-frequency").value;
    const once = frequency === "once";
    $("scheduled-interval-field").hidden = once;
    $("scheduled-end-fields").hidden = once;
    if (!once) {
      $("scheduled-interval-label").textContent = `Tous les (${FREQUENCY_UNITS[frequency]})`;
    }
    const mode = $("scheduled-end-mode").value;
    $("scheduled-end-date-field").hidden = mode !== "date";
    $("scheduled-end-count-field").hidden = mode !== "count";
    $("scheduled-end-date").required = !once && mode === "date";
    $("scheduled-end-count").required = !once && mode === "count";
  }

  function openScheduledDialog(payment) {
    const editing = Boolean(payment && payment.id);
    const usable = usableAccounts(
      payment ? [payment.account_id, payment.to_account_id].filter(Boolean) : []
    );
    if (!usable.length) {
      showToast("Créez d’abord un compte");
      switchView("accounts");
      return;
    }
    $("scheduled-dialog-title").textContent = editing
      ? "Modifier le paiement planifié"
      : "Nouveau paiement planifié";
    $("scheduled-id").value = editing ? payment.id : "";
    $("scheduled-debt-id").value =
      payment && payment.debt_id != null ? String(payment.debt_id) : "";

    const options = accountOptionsHtml(usable);
    $("scheduled-account").innerHTML = options;
    $("scheduled-to-account").innerHTML = options;
    document.querySelector('input[name="sch-type"][value="transfer"]').disabled =
      usable.length < 2;

    const type = payment && payment.type ? payment.type : "expense";
    document.querySelector(`input[name="sch-type"][value="${type}"]`).checked = true;

    const preferredId = payment && payment.account_id ? payment.account_id : null;
    const sourceId =
      preferredId && usable.some((account) => account.id === preferredId)
        ? preferredId
        : usable[0].id;
    $("scheduled-account").value = String(sourceId);
    const fallback = usable.find((account) => account.id !== sourceId) || usable[0];
    $("scheduled-to-account").value = String(
      payment && payment.to_account_id ? payment.to_account_id : fallback.id
    );

    $("scheduled-name").value = payment && payment.name ? payment.name : "";
    $("scheduled-amount").value =
      payment && payment.amount != null ? payment.amount : "";
    $("scheduled-start").value =
      payment && payment.start_date ? payment.start_date : todayIso();
    $("scheduled-frequency").value =
      payment && payment.frequency ? payment.frequency : "monthly";
    $("scheduled-interval").value =
      payment && payment.interval_count != null ? payment.interval_count : 1;
    let mode = "never";
    if (payment && payment.end_date) mode = "date";
    else if (
      payment &&
      payment.frequency !== "once" &&
      payment.max_occurrences
    ) {
      mode = "count";
    }
    $("scheduled-end-mode").value = mode;
    $("scheduled-end-date").value = payment && payment.end_date ? payment.end_date : "";
    $("scheduled-end-count").value =
      payment && payment.max_occurrences ? payment.max_occurrences : 12;

    state.scheduled.labels = new Set(
      payment ? (payment.labels || []).map((label) => label.id) : []
    );
    renderSchLabelChips();
    updateScheduledFormForFrequency();
    updateScheduledFormForType(payment && payment.category_id ? payment.category_id : "");
    $("scheduled-dialog").showModal();
  }

  document.querySelectorAll('input[name="sch-type"]').forEach((radio) => {
    radio.addEventListener("change", () => updateScheduledFormForType());
  });
  $("scheduled-frequency").addEventListener("change", updateScheduledFormForFrequency);
  $("scheduled-end-mode").addEventListener("change", updateScheduledFormForFrequency);
  $("scheduled-labels").addEventListener("click", (event) => {
    const chip = event.target.closest("button[data-label-id]");
    if (!chip) return;
    const id = Number(chip.dataset.labelId);
    const selected = state.scheduled.labels;
    if (selected.has(id)) {
      selected.delete(id);
    } else if (selected.size >= MAX_LABELS) {
      showToast(`Maximum ${MAX_LABELS} étiquettes par paiement`);
      return;
    } else {
      selected.add(id);
    }
    renderSchLabelChips();
  });

  $("scheduled-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const id = $("scheduled-id").value;
    const type = currentSchType();
    const isTransfer = type === "transfer";
    const accountId = Number($("scheduled-account").value);
    const toAccountId = Number($("scheduled-to-account").value);
    if (isTransfer && accountId === toAccountId) {
      showToast("Choisissez deux comptes différents");
      return;
    }
    const frequency = $("scheduled-frequency").value;
    const once = frequency === "once";
    const mode = $("scheduled-end-mode").value;
    const categoryValue = $("scheduled-category").value;
    const existing = id
      ? state.scheduled.payments.find((entry) => entry.id === Number(id))
      : null;
    const payload = {
      name: $("scheduled-name").value.trim(),
      type,
      account_id: accountId,
      to_account_id: isTransfer ? toAccountId : null,
      amount: Math.abs(Number($("scheduled-amount").value || 0)),
      category_id: !isTransfer && categoryValue ? Number(categoryValue) : null,
      label_ids: isTransfer ? [] : [...state.scheduled.labels],
      frequency,
      interval_count: once ? 1 : Math.max(1, Number($("scheduled-interval").value || 1)),
      start_date: $("scheduled-start").value,
      end_date: !once && mode === "date" ? $("scheduled-end-date").value : null,
      max_occurrences:
        !once && mode === "count" ? Number($("scheduled-end-count").value) : null,
      active: existing ? existing.active : true,
      debt_id: $("scheduled-debt-id").value
        ? Number($("scheduled-debt-id").value)
        : existing && existing.debt_id != null
          ? existing.debt_id
          : null,
    };
    const schSubmit =
      event.submitter || $("scheduled-form").querySelector('button[type="submit"]');
    try {
      await runBusy(
        async () => {
          if (id) {
            await api(`api/scheduled/${id}`, {
              method: "PUT",
              body: JSON.stringify(payload),
            });
            showToast("Paiement mis à jour", "ok");
          } else {
            await api("api/scheduled", {
              method: "POST",
              body: JSON.stringify(payload),
            });
            showToast("Paiement planifié créé", "ok");
          }
          $("scheduled-dialog").close();
          await refreshAll();
        },
        { button: schSubmit, label: "Enregistrement…" }
      );
    } catch (error) {
      reportError(error);
    }
  });

  function orphanScheduledCandidates(debt) {
    const payments = state.scheduled.payments || [];
    const monthly =
      debt.monthly_payment != null ? Number(debt.monthly_payment) : null;
    const payAccount = debt.payment_account_id;
    return payments
      .filter(
        (payment) =>
          payment.active &&
          !payment.debt_id &&
          payment.type === "expense" &&
          payment.frequency === "monthly"
      )
      .map((payment) => {
        let score = 0;
        if (monthly != null && Math.abs(Number(payment.amount) - monthly) < 0.02) {
          score += 2;
        }
        if (payAccount && payment.account_id === payAccount) score += 1;
        return { payment, score };
      })
      .sort((a, b) => b.score - a.score || a.payment.name.localeCompare(b.payment.name, "fr"))
      .map((entry) => entry.payment);
  }

  async function openLinkScheduledDialog() {
    const account = detailAccount();
    const debt = primaryLinkedLoanDebt(account);
    if (!debt) return;
    if (!state.scheduled.payments || !state.scheduled.payments.length) {
      await loadScheduledPage();
    }
    const candidates = orphanScheduledCandidates(debt);
    if (!candidates.length) {
      showToast("Aucun paiement planifié à rapprocher");
      $("ad-link-scheduled").hidden = true;
      return;
    }
    $("link-scheduled-debt-id").value = String(debt.id);
    $("link-scheduled-select").innerHTML = candidates
      .map((payment) => {
        const meta = [
          money(payment.amount, payment.account_currency || "EUR"),
          payment.next_date ? formatDate(payment.next_date) : null,
          payment.account_name || null,
        ]
          .filter(Boolean)
          .join(" · ");
        return `<option value="${payment.id}">${escapeHtml(payment.name)} — ${escapeHtml(meta)}</option>`;
      })
      .join("");
    $("link-scheduled-dialog").showModal();
  }

  $("link-scheduled-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const debtId = Number($("link-scheduled-debt-id").value);
    const scheduledId = Number($("link-scheduled-select").value);
    const payment = (state.scheduled.payments || []).find(
      (entry) => entry.id === scheduledId
    );
    if (!payment) {
      showToast("Paiement introuvable");
      return;
    }
    const payload = {
      name: payment.name,
      type: payment.type,
      account_id: payment.account_id,
      to_account_id: payment.to_account_id,
      amount: payment.amount,
      category_id: payment.category_id,
      label_ids: (payment.labels || []).map((label) => label.id),
      frequency: payment.frequency,
      interval_count: payment.interval_count,
      start_date: payment.start_date,
      end_date: payment.end_date,
      max_occurrences: payment.max_occurrences,
      active: payment.active,
      debt_id: debtId,
    };
    try {
      await api(`api/scheduled/${scheduledId}`, {
        method: "PUT",
        body: JSON.stringify(payload),
      });
      showToast("Paiement rapproché", "ok");
      $("link-scheduled-dialog").close();
      await refreshAll();
    } catch (error) {
      reportError(error);
    }
  });

  // ------------------------------------------------------------- goals/debts

  async function loadGoalsPage() {
    const [goals, debts] = await Promise.all([api("api/goals"), api("api/debts")]);
    state.goals = goals;
    state.debts = debts;
    renderGoalsList();
    renderDebtsList();
  }

  function goalMenuHtml() {
    return `<div class="menu-wrap tx-menu">
      <button class="icon-btn icon-btn-small" data-action="tx-menu" type="button" aria-label="Options" title="Options" aria-haspopup="menu" aria-expanded="false">
        <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
          <g fill="currentColor">
            <circle cx="5.5" cy="12" r="1.7" />
            <circle cx="12" cy="12" r="1.7" />
            <circle cx="18.5" cy="12" r="1.7" />
          </g>
        </svg>
      </button>
      <div class="menu" role="menu" hidden>
        <button class="menu-item" data-action="edit-goal" type="button" role="menuitem">Modifier</button>
        <button class="menu-item danger" data-action="delete-goal" type="button" role="menuitem">Supprimer</button>
      </div>
    </div>`;
  }

  function debtMenuHtml(debt) {
    return `<div class="menu-wrap tx-menu">
      <button class="icon-btn icon-btn-small" data-action="tx-menu" type="button" aria-label="Options" title="Options" aria-haspopup="menu" aria-expanded="false">
        <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
          <g fill="currentColor">
            <circle cx="5.5" cy="12" r="1.7" />
            <circle cx="12" cy="12" r="1.7" />
            <circle cx="18.5" cy="12" r="1.7" />
          </g>
        </svg>
      </button>
      <div class="menu" role="menu" hidden>
        ${
          debt.settled
            ? ""
            : '<button class="menu-item" data-action="pay-debt" type="button" role="menuitem">Rembourser</button>'
        }
        <button class="menu-item" data-action="edit-debt" type="button" role="menuitem">Modifier</button>
        <button class="menu-item danger" data-action="delete-debt" type="button" role="menuitem">Supprimer</button>
      </div>
    </div>`;
  }

  function renderGoalsList() {
    const list = $("goals-list");
    const filterId = state.goalsReturnToAccount;
    const goals =
      filterId == null
        ? state.goals
        : state.goals.filter((goal) => goal.account_id === filterId);
    if (!goals.length) {
      list.innerHTML = filterId
        ? '<div class="empty">Aucun objectif lié à ce compte.</div>'
        : '<div class="empty">Aucun objectif. Liez une cagnotte à un compte d’épargne.</div>';
      return;
    }
    list.innerHTML = goals
      .map((goal) => {
        const meta = [
          escapeHtml(goal.account_name),
          goal.deadline ? `Échéance ${formatDate(goal.deadline)}` : null,
          goal.reached ? "Atteint" : `Reste ${money(goal.remaining, goal.currency)}`,
        ].filter(Boolean);
        return `<article class="item tpl-item" data-goal-id="${goal.id}">
          <div>
            <p class="item-title">${escapeHtml(goal.name)}</p>
            <p class="item-meta">${meta.join(" · ")}</p>
            <div class="bar budget-bar" style="margin-top:0.4rem"><span style="width:${Math.max(goal.percent, goal.current > 0 ? 1.5 : 0)}%;background:${safeColor(goal.color)}"></span></div>
          </div>
          <div class="item-amount">${goal.percent}%</div>
          ${goalMenuHtml()}
        </article>`;
      })
      .join("");
  }

  function renderDebtsList() {
    const list = $("debts-list");
    if (!state.debts.length) {
      list.innerHTML =
        '<div class="empty">Aucune dette. Ajoutez un crédit ou un emprunt entre particuliers.</div>';
      return;
    }
    list.innerHTML = state.debts
      .map((debt) => {
        const direction = debt.direction === "i_owe" ? "Je dois" : "On me doit";
        const meta = [
          direction,
          debt.counterparty ? escapeHtml(debt.counterparty) : null,
          debt.account_name ? escapeHtml(debt.account_name) : null,
          debt.due_date ? `Échéance ${formatDate(debt.due_date)}` : null,
          debt.settled ? "Soldée" : null,
        ].filter(Boolean);
        return `<article class="item tpl-item${debt.settled ? " is-paused" : ""}" data-debt-id="${debt.id}">
          <div>
            <p class="item-title">${escapeHtml(debt.name)}</p>
            <p class="item-meta">${meta.join(" · ")}</p>
            <p class="item-meta">${money(debt.paid_amount, debt.currency)} remboursés sur ${money(debt.original_amount, debt.currency)}</p>
          </div>
          <div class="item-amount ${debt.direction === "i_owe" ? "expense" : "income"}">${money(debt.remaining_amount, debt.currency)}</div>
          ${debtMenuHtml(debt)}
        </article>`;
      })
      .join("");
  }

  function openGoalDialog(goal) {
    if (!state.accounts.length) {
      showToast("Créez d’abord un compte");
      switchView("accounts");
      return;
    }
    $("goal-dialog-title").textContent = goal ? "Modifier l’objectif" : "Nouvel objectif";
    $("goal-id").value = goal ? goal.id : "";
    $("goal-name").value = goal ? goal.name : "";
    $("goal-target").value = goal ? goal.target_amount : "";
    $("goal-deadline").value = goal && goal.deadline ? goal.deadline : "";
    $("goal-color").value = goal ? goal.color : "#0f6b56";
    const preferId = goal
      ? goal.account_id
      : state.goalsReturnToAccount;
    const usable = usableAccounts(preferId != null ? [preferId] : []);
    $("goal-account").innerHTML = accountOptionsHtml(usable.length ? usable : state.accounts);
    $("goal-account").value = String(
      preferId != null
        ? preferId
        : (usable.find((account) => account.type === "epargne") || usable[0] || state.accounts[0])
            .id
    );
    $("goal-dialog").showModal();
  }

  function openDebtDialog(debt) {
    $("debt-dialog-title").textContent = debt ? "Modifier la dette" : "Nouvelle dette";
    $("debt-id").value = debt ? debt.id : "";
    $("debt-name").value = debt ? debt.name : "";
    document.querySelector(
      `input[name="debt-direction"][value="${debt ? debt.direction : "i_owe"}"]`
    ).checked = true;
    $("debt-counterparty").value = debt ? debt.counterparty : "";
    $("debt-original").value = debt ? debt.original_amount : "";
    $("debt-remaining").value = debt ? debt.remaining_amount : "";
    $("debt-currency").value = debt ? debt.currency : state.dashboard.currency || "EUR";
    $("debt-due").value = debt && debt.due_date ? debt.due_date : "";
    const usable = usableAccounts(debt && debt.account_id ? [debt.account_id] : []);
    $("debt-account").innerHTML =
      '<option value="">Aucun</option>' + accountOptionsHtml(usable);
    $("debt-account").value = debt && debt.account_id ? String(debt.account_id) : "";
    $("debt-dialog").showModal();
  }

  function openDebtPaymentDialog(debt) {
    $("debt-payment-id").value = debt.id;
    const hasSchedule = Boolean(debt.next_payment);
    const simple = $("debt-payment-simple");
    const split = $("debt-payment-split");
    const accountField = $("debt-payment-account-field");
    simple.hidden = hasSchedule;
    split.hidden = !hasSchedule;
    $("debt-payment-amount").required = !hasSchedule;
    $("debt-payment-date").required = !hasSchedule;
    $("debt-payment-date-split").required = hasSchedule;
    $("debt-payment-principal").required = hasSchedule;

    const hintParts = [
      `Reste dû : ${money(debt.remaining_amount, debt.currency)}`,
    ];
    if (debt.account_name) {
      hintParts.push(
        debt.account_type === "pret" || debt.account_type === "credit"
          ? `capital → ${debt.account_name}`
          : `écriture sur ${debt.account_name}`
      );
    }
    if (debt.payment_account_name) {
      hintParts.push(`prélèvement ${debt.payment_account_name}`);
    }
    $("debt-payment-hint").textContent = hintParts.join(" · ");

    $("debt-payment-amount").value =
      !hasSchedule && debt.monthly_payment != null ? debt.monthly_payment : "";
    $("debt-payment-amount").max = debt.remaining_amount;
    $("debt-payment-date").value = todayIso();
    $("debt-payment-date-split").value = todayIso();
    $("debt-payment-note").value = "";
    if (hasSchedule) {
      const next = debt.next_payment;
      $("debt-payment-principal").value = next.principal;
      $("debt-payment-principal").max = debt.remaining_amount;
      $("debt-payment-interest").value = next.interest;
      $("debt-payment-insurance").value = next.insurance;
      $("debt-payment-total").value = Number(next.total).toFixed(2);
    } else {
      $("debt-payment-principal").value = "";
      $("debt-payment-interest").value = "";
      $("debt-payment-insurance").value = "";
      $("debt-payment-total").value = "";
    }

    const showPayAccount =
      debt.account_type === "pret" ||
      debt.account_type === "credit" ||
      debt.payment_account_id != null;
    accountField.hidden = !showPayAccount;
    if (showPayAccount) {
      const keep = debt.payment_account_id ? [debt.payment_account_id] : [];
      const options = usableAccounts(keep).filter(
        (entry) => entry.id !== debt.account_id
      );
      $("debt-payment-account").innerHTML =
        '<option value="">Aucun</option>' + accountOptionsHtml(options);
      $("debt-payment-account").value = debt.payment_account_id
        ? String(debt.payment_account_id)
        : "";
    }
    $("debt-payment-dialog").showModal();
  }

  async function boot() {
    try {
      await runBusy(
        async () => {
          const status = await loadLockStatus();
          if (status.enabled && !status.unlocked) {
            setToken("");
            showLockScreen();
            return;
          }
          if (status.enabled) startInactivityWatch();
          await loadPreferences();
          await refreshAll();
        },
        { label: "Chargement…" }
      );
    } catch (error) {
      if (error.locked) return;
      showToast(error.message || "Impossible de charger les données", "error");
    }
  }

  boot();
})();
