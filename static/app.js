(() => {
  const homeView = document.getElementById("home-view");
  const headerUsername = document.getElementById("header-username");

  const LOCAL_KEY = "riyali_local_store_v1";
  const DEFAULT_CATS = ["تحويل", "سوبرماركت", "أكل", "ترفيه", "مواصلات", "فواتير", "تسوق", "أخرى"];

  function getLocalStore() {
    const raw = localStorage.getItem(LOCAL_KEY);
    if (raw) {
      try { return JSON.parse(raw); } catch {}
    }
    const today = new Date().toISOString().slice(0, 10);
    const initStore = {
      user: { id: 1, username: "ريالي", theme: "rajhi", dark_mode: false },
      daily_limits: [{ effective_date: today, daily_limit_halalas: 20000 }],
      categories: DEFAULT_CATS.map((name, i) => ({ id: i + 1, name, is_default: true })),
      expenses: [],
      nextExpenseId: 1,
      nextCategoryId: DEFAULT_CATS.length + 1,
    };
    localStorage.setItem(LOCAL_KEY, JSON.stringify(initStore));
    return initStore;
  }

  function saveLocalStore(store) {
    localStorage.setItem(LOCAL_KEY, JSON.stringify(store));
  }

  function effectiveLimitFor(store, dayStr) {
    const sorted = [...store.daily_limits].sort((a, b) => a.effective_date.localeCompare(b.effective_date));
    let limit = 20000;
    for (const row of sorted) {
      if (row.effective_date <= dayStr) limit = row.daily_limit_halalas;
    }
    return limit;
  }

  function limitStatus(spent, limit) {
    const pct = limit > 0 ? Math.round((spent / limit) * 100) : 100;
    const status = pct >= 100 ? "exceeded" : pct >= 80 ? "near_limit" : "safe";
    return { pct, status };
  }

  function localApi(path, options = {}) {
    const method = (options.method || "GET").toUpperCase();
    const body = options.body ? JSON.parse(options.body) : {};
    const store = getLocalStore();
    const today = new Date().toISOString().slice(0, 10);

    if (path === "/api/auth/me") return { user: store.user };
    if (path === "/api/preferences" && method === "PUT") {
      store.user.theme = body.theme || "rajhi";
      store.user.dark_mode = Boolean(body.dark_mode);
      saveLocalStore(store);
      return { user: store.user };
    }
    if (path.startsWith("/api/daily-status")) {
      const todayExps = store.expenses.filter((e) => e.spent_at.slice(0, 10) === today);
      const spent = todayExps.reduce((s, e) => s + e.amount_halalas, 0);
      const limit = effectiveLimitFor(store, today);
      const { pct, status } = limitStatus(spent, limit);
      return {
        date: today,
        spent_today_halalas: spent,
        daily_limit_halalas: limit,
        percentage: pct,
        status,
        today_expenses: todayExps,
        categories: store.categories,
      };
    }
    if (path === "/api/daily-limit" && method === "PUT") {
      const val = Number(body.daily_limit_halalas);
      const idx = store.daily_limits.findIndex((d) => d.effective_date === today);
      if (idx >= 0) store.daily_limits[idx].daily_limit_halalas = val;
      else store.daily_limits.push({ effective_date: today, daily_limit_halalas: val });
      saveLocalStore(store);
      return { daily_limit_halalas: val };
    }
    if (path === "/api/expenses" && method === "POST") {
      const cat = store.categories.find((c) => c.id === Number(body.category_id)) || store.categories[0];
      const exp = {
        id: store.nextExpenseId++,
        amount_halalas: Number(body.amount_halalas),
        category_id: cat.id,
        category_name: cat.name,
        payment_method: body.payment_method || "كاش",
        spent_at: body.spent_at || new Date().toISOString().slice(0, 19),
        has_receipt: false,
        receipt_url: null,
      };
      store.expenses.unshift(exp);
      saveLocalStore(store);
      return { expense: exp };
    }
    if (path.startsWith("/api/expenses/") && path.endsWith("/receipt")) {
      const id = Number(path.split("/")[3]);
      const exp = store.expenses.find((e) => e.id === id);
      if (exp) {
        if (method === "POST") {
          exp.has_receipt = true;
          exp.receipt_url = `data:image/png;base64,${body.data_base64 || ""}`;
        } else if (method === "DELETE") {
          exp.has_receipt = false;
          exp.receipt_url = null;
        }
        saveLocalStore(store);
      }
      return { ok: true };
    }
    if (path.startsWith("/api/expenses/")) {
      const id = Number(path.split("/")[3]);
      if (method === "PUT") {
        const exp = store.expenses.find((e) => e.id === id);
        if (exp) {
          if (body.amount_halalas) exp.amount_halalas = Number(body.amount_halalas);
          if (body.category_id) {
            const cat = store.categories.find((c) => c.id === Number(body.category_id));
            if (cat) { exp.category_id = cat.id; exp.category_name = cat.name; }
          }
          if (body.payment_method) exp.payment_method = body.payment_method;
          if (body.spent_at) exp.spent_at = body.spent_at;
          saveLocalStore(store);
        }
        return { expense: exp };
      }
      if (method === "DELETE") {
        store.expenses = store.expenses.filter((e) => e.id !== id);
        saveLocalStore(store);
        return { ok: true };
      }
    }
    if (path === "/api/categories") {
      if (method === "GET") return { categories: store.categories };
      if (method === "POST") {
        const cat = { id: store.nextCategoryId++, name: body.name, is_default: false };
        store.categories.push(cat);
        saveLocalStore(store);
        return { category: cat };
      }
    }
    if (path.startsWith("/api/categories/") && method === "DELETE") {
      const id = Number(path.split("/")[3]);
      store.categories = store.categories.filter((c) => c.id !== id || c.is_default);
      saveLocalStore(store);
      return { ok: true };
    }
    if (path.startsWith("/api/summaries")) {
      const ym = today.slice(0, 7);
      const y = today.slice(0, 4);
      const todayTotal = store.expenses.filter((e) => e.spent_at.slice(0, 10) === today).reduce((s, e) => s + e.amount_halalas, 0);
      const monthExps = store.expenses.filter((e) => e.spent_at.slice(0, 7) === ym);
      const monthTotal = monthExps.reduce((s, e) => s + e.amount_halalas, 0);
      const yearTotal = store.expenses.filter((e) => e.spent_at.slice(0, 4) === y).reduce((s, e) => s + e.amount_halalas, 0);
      const activeDays = new Set(monthExps.map((e) => e.spent_at.slice(0, 10))).size;
      return {
        daily_average_halalas: activeDays ? Math.round(monthTotal / activeDays) : 0,
        today_total_halalas: todayTotal,
        month_total_halalas: monthTotal,
        year_total_halalas: yearTotal,
        by_category: [],
        by_payment_method: [],
      };
    }
    if (path.startsWith("/api/past-days")) {
      const byDay = {};
      for (const e of store.expenses) {
        const d = e.spent_at.slice(0, 10);
        if (d < today) {
          byDay[d] = byDay[d] || [];
          byDay[d].push(e);
        }
      }
      const days = Object.keys(byDay).sort().reverse().map((d) => {
        const total = byDay[d].reduce((s, e) => s + e.amount_halalas, 0);
        const limit = effectiveLimitFor(store, d);
        return { date: d, total_halalas: total, daily_limit_halalas: limit, status: limitStatus(total, limit).status, items: byDay[d] };
      });
      return { days };
    }
    return {};
  }

  async function api(path, options = {}) {
    try {
      const resp = await fetch(path, {
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        ...options,
      });
      const data = await resp.json().catch(() => ({}));
      if (resp.status >= 404) {
        return localApi(path, options);
      }
      if (!resp.ok) {
        throw new Error(data.error || "حدث خطأ غير متوقع");
      }
      return data;
    } catch (err) {
      if (err instanceof TypeError || err.message.includes("Failed to fetch")) {
        return localApi(path, options);
      }
      throw err;
    }
  }

  function showHome(user) {
    headerUsername.textContent = user.username || "ريالي";
    homeView.classList.remove("hidden");
    loadDailyStatus();
    loadSummaries();
    loadPastDays();
  }

  async function init() {
    try {
      const data = await api("/api/auth/me");
      showHome(data.user || { username: "ريالي" });
    } catch {
      showHome({ username: "ريالي" });
    }
  }

  // --- Quick Entry, Daily Limit & Bottom Nav ---
  const spentTodayEl = document.getElementById("spent-today-amount");
  const dailyLimitEl = document.getElementById("daily-limit-amount");
  const progressBarEl = document.getElementById("limit-progress-bar");
  const limitPctEl = document.getElementById("limit-percentage");
  const alertBadgeEl = document.getElementById("limit-alert-badge");

  const quickEntryForm = document.getElementById("quick-entry-form");
  const expenseAmountInput = document.getElementById("expense-amount");
  const categoryPillsEl = document.getElementById("category-pills");
  const paymentPillsEl = document.getElementById("payment-pills");
  const btnToggleDatetime = document.getElementById("btn-toggle-datetime");
  const manualDatetimeWrap = document.getElementById("manual-datetime-wrap");
  const expenseSpentAtInput = document.getElementById("expense-spent-at");
  const expenseErrorEl = document.getElementById("expense-error");
  const expenseSuccessEl = document.getElementById("expense-success");
  const todayExpensesListEl = document.getElementById("today-expenses-list");
  const todayExpensesEmptyEl = document.getElementById("today-expenses-empty");

  const btnEditLimit = document.getElementById("btn-edit-limit");
  const limitModal = document.getElementById("limit-modal");
  const btnCloseLimit = document.getElementById("btn-close-limit");
  const limitForm = document.getElementById("limit-form");
  const newDailyLimitInput = document.getElementById("new-daily-limit");
  const limitErrorEl = document.getElementById("limit-error");

  let selectedCategoryId = null;
  let selectedPaymentMethod = "بطاقة";
  let lastAlertStatus = "safe";

  function formatHalalas(halalas) {
    return (Number(halalas || 0) / 100).toFixed(2);
  }

  function parseSarToHalalas(raw) {
    const normalized = String(raw || "").trim();
    if (!/^\d+(\.\d{1,2})?$/.test(normalized)) {
      return null;
    }
    const halalas = Math.round(parseFloat(normalized) * 100);
    return halalas > 0 ? halalas : null;
  }

  function maybeNotifyThreshold(status, percentage) {
    if (status === lastAlertStatus) return;
    lastAlertStatus = status;
    if (status === "safe") return;
    if (!("Notification" in window) || Notification.permission !== "granted") return;

    const title = status === "exceeded" ? "ريالي: تجاوز الحد اليومي" : "ريالي: تنبيه قرب الحد اليومي";
    const body =
      status === "exceeded"
        ? `بلغ المصروف إلى الآن ${percentage}% من الحد اليومي.`
        : `بلغ المصروف إلى الآن ${percentage}% من الحد اليومي.`;
    new Notification(title, { body });
  }

  function renderCategories(categories) {
    renderCategoriesManageList(categories);
    categoryPillsEl.innerHTML = "";
    if (!categories.length) return;
    if (!selectedCategoryId || !categories.some((c) => c.id === selectedCategoryId)) {
      selectedCategoryId = categories[0].id;
    }
    categories.forEach((cat) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "pill-btn" + (cat.id === selectedCategoryId ? " active" : "");
      btn.textContent = cat.name;
      btn.addEventListener("click", () => {
        selectedCategoryId = cat.id;
        renderCategories(categories);
      });
      categoryPillsEl.appendChild(btn);
    });
  }

  function createExpenseItemElement(item) {
    const li = document.createElement("li");
    li.className = "expense-item";
    const timePart = (item.spent_at || "").slice(11, 16);
    li.innerHTML = `
      <div class="expense-meta">
        <span class="expense-cat">${item.category_name}</span>
        <span class="expense-sub">${item.payment_method} • <span class="num">${timePart}</span></span>
        <div class="expense-actions">
          ${item.has_receipt ? '<button type="button" class="btn-receipt">الفاتورة</button>' : ""}
          <button type="button" class="btn-secondary btn-xs btn-edit-expense">تعديل</button>
          <button type="button" class="btn-danger-outline btn-xs btn-delete-expense">حذف</button>
        </div>
      </div>
      <span class="expense-amt num">${formatHalalas(item.amount_halalas)} ريال</span>
    `;
    const receiptBtn = li.querySelector(".btn-receipt");
    if (receiptBtn) {
      receiptBtn.addEventListener("click", () => openReceiptViewer(item.id));
    }
    li.querySelector(".btn-edit-expense").addEventListener("click", () => openEditExpenseModal(item));
    li.querySelector(".btn-delete-expense").addEventListener("click", () => handleDeleteExpense(item.id));
    return li;
  }

  let cachedTodayExpenses = [];
  const filterReceiptsOnlyCheckbox = document.getElementById("filter-receipts-only");
  if (filterReceiptsOnlyCheckbox) {
    filterReceiptsOnlyCheckbox.addEventListener("change", () => {
      renderTodayExpenses(cachedTodayExpenses);
    });
  }

  function renderTodayExpenses(expenses) {
    cachedTodayExpenses = expenses;
    const onlyReceipts = filterReceiptsOnlyCheckbox && filterReceiptsOnlyCheckbox.checked;
    const filtered = onlyReceipts ? expenses.filter((item) => item.has_receipt) : expenses;
    todayExpensesListEl.innerHTML = "";
    todayExpensesEmptyEl.classList.toggle("hidden", filtered.length > 0);
    filtered.forEach((item) => {
      todayExpensesListEl.appendChild(createExpenseItemElement(item));
    });
  }

  let cachedCategories = [];

  async function refreshAllData() {
    await Promise.all([loadDailyStatus(), loadSummaries(), loadPastDays()]);
  }

  async function loadDailyStatus() {
    try {
      const data = await api("/api/daily-status");
      spentTodayEl.textContent = formatHalalas(data.spent_today_halalas);
      dailyLimitEl.textContent = formatHalalas(data.daily_limit_halalas);
      limitPctEl.textContent = `${data.percentage}%`;

      const clampedWidth = Math.min(100, Math.max(0, data.percentage));
      progressBarEl.style.width = `${clampedWidth}%`;
      progressBarEl.className = `progress-bar ${data.status}`;

      if (data.status === "near_limit") {
        alertBadgeEl.textContent = "تنبيه قرب الحد (80%+)";
        alertBadgeEl.className = "alert-badge near_limit";
      } else if (data.status === "exceeded") {
        alertBadgeEl.textContent = "تجاوز الحد (100%+)";
        alertBadgeEl.className = "alert-badge exceeded";
      } else {
        alertBadgeEl.className = "alert-badge hidden";
      }

      maybeNotifyThreshold(data.status, data.percentage);
      cachedCategories = data.categories || [];
      renderCategories(cachedCategories);
      renderTodayExpenses(data.today_expenses || []);
    } catch {
      // Ignore if session expired
    }
  }

  async function loadSummaries() {
    try {
      const data = await api("/api/summaries");
      document.getElementById("header-daily-average").textContent = formatHalalas(data.daily_average_halalas);
      document.getElementById("sum-today").textContent = formatHalalas(data.today_total_halalas);
      document.getElementById("sum-month").textContent = formatHalalas(data.month_total_halalas);
      document.getElementById("sum-year").textContent = formatHalalas(data.year_total_halalas);

      const catList = document.getElementById("summary-categories");
      catList.innerHTML = "";
      (data.by_category || []).forEach((c) => {
        const li = document.createElement("li");
        li.className = "breakdown-item";
        li.innerHTML = `<span>${c.category_name}</span><strong class="num">${formatHalalas(c.total_halalas)} ريال</strong>`;
        catList.appendChild(li);
      });

      const methodList = document.getElementById("summary-methods");
      methodList.innerHTML = "";
      (data.by_payment_method || []).forEach((m) => {
        const li = document.createElement("li");
        li.className = "breakdown-item";
        li.innerHTML = `<span>${m.payment_method}</span><strong class="num">${formatHalalas(m.total_halalas)} ريال</strong>`;
        methodList.appendChild(li);
      });
    } catch {
      // Ignore if session expired
    }
  }

  async function loadPastDays() {
    try {
      const data = await api("/api/past-days");
      const listEl = document.getElementById("past-days-list");
      const emptyEl = document.getElementById("past-days-empty");
      const days = data.days || [];
      listEl.innerHTML = "";
      emptyEl.classList.toggle("hidden", days.length > 0);

      days.forEach((day) => {
        const card = document.createElement("div");
        card.className = "past-day-card";

        const headerBtn = document.createElement("button");
        headerBtn.type = "button";
        headerBtn.className = "past-day-header";
        headerBtn.innerHTML = `
          <span><span class="past-day-status ${day.status}"></span><span class="num">${day.date}</span></span>
          <span class="num">${formatHalalas(day.total_halalas)} / ${formatHalalas(day.daily_limit_halalas)} ريال</span>
        `;

        const itemsWrap = document.createElement("div");
        itemsWrap.className = "past-day-items hidden";
        const ul = document.createElement("ul");
        ul.className = "expenses-list";
        (day.items || []).forEach((item) => {
          ul.appendChild(createExpenseItemElement(item));
        });
        itemsWrap.appendChild(ul);

        headerBtn.addEventListener("click", () => {
          itemsWrap.classList.toggle("hidden");
        });

        card.appendChild(headerBtn);
        card.appendChild(itemsWrap);
        listEl.appendChild(card);
      });
    } catch {
      // Ignore if session expired
    }
  }

  const editExpenseModal = document.getElementById("edit-expense-modal");
  const btnCloseEditExpense = document.getElementById("btn-close-edit-expense");
  const editExpenseForm = document.getElementById("edit-expense-form");
  const editExpenseIdInput = document.getElementById("edit-expense-id");
  const editExpenseAmountInput = document.getElementById("edit-expense-amount");
  const editExpenseCategorySelect = document.getElementById("edit-expense-category");
  const editExpenseMethodSelect = document.getElementById("edit-expense-method");
  const editExpenseReceiptInput = document.getElementById("edit-expense-receipt");
  const btnDeleteEditReceipt = document.getElementById("btn-delete-edit-receipt");
  const editExpenseError = document.getElementById("edit-expense-error");

  const receiptViewerModal = document.getElementById("receipt-viewer-modal");
  const receiptViewerImg = document.getElementById("receipt-viewer-img");
  const btnCloseReceiptViewer = document.getElementById("btn-close-receipt-viewer");

  function openReceiptViewer(expenseId) {
    receiptViewerImg.src = `/api/receipts/${expenseId}?t=${Date.now()}`;
    receiptViewerModal.classList.remove("hidden");
  }

  if (btnCloseReceiptViewer) {
    btnCloseReceiptViewer.addEventListener("click", () => {
      receiptViewerModal.classList.add("hidden");
      receiptViewerImg.src = "";
    });
  }

  async function uploadReceiptFile(expenseId, file) {
    const res = await fetch(`/api/expenses/${expenseId}/receipt`, {
      method: "POST",
      headers: { "Content-Type": file.type || "application/octet-stream" },
      body: file,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.error || "تعذر رفع الفاتورة");
    }
    return data;
  }

  function openEditExpenseModal(item) {
    editExpenseError.classList.add("hidden");
    editExpenseIdInput.value = item.id;
    editExpenseAmountInput.value = formatHalalas(item.amount_halalas);
    if (editExpenseReceiptInput) editExpenseReceiptInput.value = "";
    if (btnDeleteEditReceipt) {
      btnDeleteEditReceipt.classList.toggle("hidden", !item.has_receipt);
    }
    editExpenseCategorySelect.innerHTML = "";
    cachedCategories.forEach((cat) => {
      const opt = document.createElement("option");
      opt.value = cat.id;
      opt.textContent = cat.name;
      if (cat.id === item.category_id) opt.selected = true;
      editExpenseCategorySelect.appendChild(opt);
    });
    editExpenseMethodSelect.value = item.payment_method;
    editExpenseModal.classList.remove("hidden");
  }

  btnCloseEditExpense.addEventListener("click", () => {
    editExpenseModal.classList.add("hidden");
  });

  editExpenseForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    editExpenseError.classList.add("hidden");
    const amountHalalas = parseSarToHalalas(editExpenseAmountInput.value);
    if (!amountHalalas) {
      editExpenseError.textContent = "أدخل مبلغاً صحيحاً بالريال";
      editExpenseError.classList.remove("hidden");
      return;
    }
    const id = editExpenseIdInput.value;
    try {
      await api(`/api/expenses/${id}`, {
        method: "PUT",
        body: JSON.stringify({
          amount_halalas: amountHalalas,
          category_id: Number(editExpenseCategorySelect.value),
          payment_method: editExpenseMethodSelect.value,
        }),
      });
      if (editExpenseReceiptInput && editExpenseReceiptInput.files && editExpenseReceiptInput.files[0]) {
        await uploadReceiptFile(id, editExpenseReceiptInput.files[0]);
      }
      editExpenseModal.classList.add("hidden");
      await refreshAllData();
    } catch (err) {
      editExpenseError.textContent = err.message;
      editExpenseError.classList.remove("hidden");
    }
  });

  async function handleDeleteExpense(id) {
    try {
      await api(`/api/expenses/${id}`, { method: "DELETE" });
      await refreshAllData();
    } catch {
      // Ignore
    }
  }
  }

  paymentPillsEl.querySelectorAll(".pill-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      selectedPaymentMethod = btn.dataset.method;
      paymentPillsEl.querySelectorAll(".pill-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
    });
  });

  btnToggleDatetime.addEventListener("click", () => {
    manualDatetimeWrap.classList.toggle("hidden");
  });

  quickEntryForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    expenseErrorEl.classList.add("hidden");
    expenseSuccessEl.classList.add("hidden");

    const amountHalalas = parseSarToHalalas(expenseAmountInput.value);
    if (!amountHalalas) {
      expenseErrorEl.textContent = "أدخل مبلغاً صحيحاً بالريال (مثال: 25.50)";
      expenseErrorEl.classList.remove("hidden");
      return;
    }

    const payload = {
      amount_halalas: amountHalalas,
      category_id: selectedCategoryId,
      payment_method: selectedPaymentMethod,
    };
    if (!manualDatetimeWrap.classList.contains("hidden") && expenseSpentAtInput.value) {
      payload.spent_at = expenseSpentAtInput.value;
    }

    try {
      const created = await api("/api/expenses", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      const receiptInput = document.getElementById("expense-receipt");
      if (receiptInput && receiptInput.files && receiptInput.files[0]) {
        await uploadReceiptFile(created.expense.id, receiptInput.files[0]);
        receiptInput.value = "";
      }
      expenseAmountInput.value = "";
      expenseSuccessEl.textContent = "تم تسجيل المصروف";
      expenseSuccessEl.classList.remove("hidden");
      await refreshAllData();
    } catch (err) {
      expenseErrorEl.textContent = err.message;
      expenseErrorEl.classList.remove("hidden");
    }
  });

  btnEditLimit.addEventListener("click", () => {
    limitErrorEl.classList.add("hidden");
    newDailyLimitInput.value = dailyLimitEl.textContent;
    limitModal.classList.remove("hidden");
  });

  btnCloseLimit.addEventListener("click", () => {
    limitModal.classList.add("hidden");
  });

  limitForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    limitErrorEl.classList.add("hidden");
    const limitHalalas = parseSarToHalalas(newDailyLimitInput.value);
    if (!limitHalalas) {
      limitErrorEl.textContent = "أدخل حداً يومياً صحيحاً بالريال";
      limitErrorEl.classList.remove("hidden");
      return;
    }
    try {
      await api("/api/daily-limit", {
        method: "PUT",
        body: JSON.stringify({ daily_limit_halalas: limitHalalas }),
      });
      limitModal.classList.add("hidden");
      await refreshAllData();
    } catch (err) {
      limitErrorEl.textContent = err.message;
      limitErrorEl.classList.remove("hidden");
    }
  });

  document.querySelectorAll(".bottom-nav-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.tab;
      document.querySelectorAll(".bottom-nav-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      document.querySelectorAll(".tab-panel").forEach((panel) => {
        panel.classList.toggle("hidden", panel.id !== `tab-panel-${target}`);
      });
    });
  });

  if (btnDeleteEditReceipt) {
    btnDeleteEditReceipt.addEventListener("click", async () => {
      const id = editExpenseIdInput.value;
      try {
        await api(`/api/expenses/${id}/receipt`, { method: "DELETE" });
        btnDeleteEditReceipt.classList.add("hidden");
        await refreshAllData();
      } catch (err) {
        editExpenseError.textContent = err.message;
        editExpenseError.classList.remove("hidden");
      }
    });
  }

  const btnAddCategory = document.getElementById("btn-add-category");
  const addCategoryForm = document.getElementById("add-category-form");
  const newCategoryNameInput = document.getElementById("new-category-name");
  const categoryErrorEl = document.getElementById("category-error");
  const categoriesManageList = document.getElementById("categories-manage-list");

  function renderCategoriesManageList(categories) {
    if (!categoriesManageList) return;
    categoriesManageList.innerHTML = "";
    categories.forEach((cat) => {
      const li = document.createElement("li");
      li.className = "categories-manage-item";
      li.innerHTML = `<span>${cat.name}</span>`;
      if (!cat.is_default) {
        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "btn-danger-outline btn-xs";
        delBtn.textContent = "حذف";
        delBtn.addEventListener("click", async () => {
          categoryErrorEl.classList.add("hidden");
          try {
            await api(`/api/categories/${cat.id}`, { method: "DELETE" });
            await refreshAllData();
          } catch (err) {
            categoryErrorEl.textContent = err.message;
            categoryErrorEl.classList.remove("hidden");
          }
        });
        li.appendChild(delBtn);
      }
      categoriesManageList.appendChild(li);
    });
  }

  if (btnAddCategory) {
    btnAddCategory.addEventListener("click", () => {
      const settingsBtn = document.querySelector('.bottom-nav-btn[data-tab="settings"]');
      if (settingsBtn) settingsBtn.click();
      if (newCategoryNameInput) newCategoryNameInput.focus();
    });
  }

  if (addCategoryForm) {
    addCategoryForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      categoryErrorEl.classList.add("hidden");
      const name = newCategoryNameInput.value.trim();
      if (!name) return;
      try {
        await api("/api/categories", {
          method: "POST",
          body: JSON.stringify({ name }),
        });
        newCategoryNameInput.value = "";
        await refreshAllData();
      } catch (err) {
        categoryErrorEl.textContent = err.message;
        categoryErrorEl.classList.remove("hidden");
      }
    });
  }

  const themeSelectEl = document.getElementById("theme-select");
  const btnDarkModeEl = document.getElementById("btn-dark-mode");

  function applyThemePreferences(theme, darkMode) {
    const safeTheme = theme || "rajhi";
    const isDark = Boolean(darkMode);
    document.documentElement.dataset.theme = safeTheme;
    document.documentElement.dataset.mode = isDark ? "dark" : "light";
    if (themeSelectEl) themeSelectEl.value = safeTheme;
    if (btnDarkModeEl) {
      btnDarkModeEl.setAttribute("aria-pressed", isDark ? "true" : "false");
      btnDarkModeEl.textContent = isDark ? "الوضع الفاتح" : "الوضع الداكن";
    }
  }

  async function persistPreferences(theme, darkMode) {
    applyThemePreferences(theme, darkMode);
    try {
      await api("/api/preferences", {
        method: "PUT",
        body: JSON.stringify({ theme, dark_mode: Boolean(darkMode) }),
      });
    } catch (_) {
      // Ignore network errors; state will resync on next load
    }
  }

  if (themeSelectEl) {
    themeSelectEl.addEventListener("change", () => {
      const isDark = document.documentElement.dataset.mode === "dark";
      persistPreferences(themeSelectEl.value, isDark);
    });
  }

  if (btnDarkModeEl) {
    btnDarkModeEl.addEventListener("click", () => {
      const currentTheme = document.documentElement.dataset.theme || "rajhi";
      const nextDark = document.documentElement.dataset.mode !== "dark";
      persistPreferences(currentTheme, nextDark);
    });
  }

  // Sync theme preferences on initial load if already authenticated
  api("/api/auth/me")
    .then((data) => {
      if (data && data.user) {
        applyThemePreferences(data.user.theme, data.user.dark_mode);
      }
    })
    .catch(() => {});
  init();
})();
