(() => {
  const authView = document.getElementById("auth-view");
  const homeView = document.getElementById("home-view");
  const tabLogin = document.getElementById("tab-login");
  const tabRegister = document.getElementById("tab-register");
  const authForm = document.getElementById("auth-form");
  const authSubmit = document.getElementById("auth-submit");
  const authError = document.getElementById("auth-error");
  const headerUsername = document.getElementById("header-username");
  const btnLogout = document.getElementById("btn-logout");

  const passwordModal = document.getElementById("password-modal");
  const btnOpenPassword = document.getElementById("btn-open-password");
  const btnClosePassword = document.getElementById("btn-close-password");
  const passwordForm = document.getElementById("password-form");
  const passwordError = document.getElementById("password-error");
  const passwordSuccess = document.getElementById("password-success");

  let authMode = "login";

  async function api(path, options = {}) {
    const resp = await fetch(path, {
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      ...options,
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      throw new Error(data.error || "حدث خطأ غير متوقع");
    }
    return data;
  }

  function showAuth() {
    authView.classList.remove("hidden");
    homeView.classList.add("hidden");
  }

  function showHome(user) {
    headerUsername.textContent = user.username;
    authView.classList.add("hidden");
    homeView.classList.remove("hidden");
    loadDailyStatus();
    loadSummaries();
    loadPastDays();
  }

  function setAuthMode(mode) {
    authMode = mode;
    tabLogin.classList.toggle("active", mode === "login");
    tabRegister.classList.toggle("active", mode === "register");
    authSubmit.textContent = mode === "login" ? "دخول" : "إنشاء حساب";
    authError.classList.add("hidden");
  }

  tabLogin.addEventListener("click", () => setAuthMode("login"));
  tabRegister.addEventListener("click", () => setAuthMode("register"));

  authForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    authError.classList.add("hidden");
    const username = document.getElementById("auth-username").value;
    const password = document.getElementById("auth-password").value;
    const endpoint = authMode === "login" ? "/api/auth/login" : "/api/auth/register";

    try {
      const data = await api(endpoint, {
        method: "POST",
        body: JSON.stringify({ username, password }),
      });
      authForm.reset();
      showHome(data.user);
    } catch (err) {
      authError.textContent = err.message;
      authError.classList.remove("hidden");
    }
  });

  btnLogout.addEventListener("click", async () => {
    await api("/api/auth/logout", { method: "POST" });
    showAuth();
  });

  btnOpenPassword.addEventListener("click", () => {
    passwordError.classList.add("hidden");
    passwordSuccess.classList.add("hidden");
    passwordForm.reset();
    passwordModal.classList.remove("hidden");
  });

  btnClosePassword.addEventListener("click", () => {
    passwordModal.classList.add("hidden");
  });

  passwordForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    passwordError.classList.add("hidden");
    passwordSuccess.classList.add("hidden");
    const current_password = document.getElementById("current-password").value;
    const new_password = document.getElementById("new-password").value;

    try {
      await api("/api/auth/change-password", {
        method: "POST",
        body: JSON.stringify({ current_password, new_password }),
      });
      passwordSuccess.textContent = "تم تحديث كلمة المرور بنجاح";
      passwordSuccess.classList.remove("hidden");
      passwordForm.reset();
    } catch (err) {
      passwordError.textContent = err.message;
      passwordError.classList.remove("hidden");
    }
  });

  async function init() {
    try {
      const data = await api("/api/auth/me");
      showHome(data.user);
    } catch {
      showAuth();
    }
  }

  init();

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
})();
