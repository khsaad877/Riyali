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

  function renderTodayExpenses(expenses) {
    todayExpensesListEl.innerHTML = "";
    todayExpensesEmptyEl.classList.toggle("hidden", expenses.length > 0);
    expenses.forEach((item) => {
      const li = document.createElement("li");
      li.className = "expense-item";
      const timePart = (item.spent_at || "").slice(11, 16);
      li.innerHTML = `
        <div class="expense-meta">
          <span class="expense-cat">${item.category_name}</span>
          <span class="expense-sub">${item.payment_method} • <span class="num">${timePart}</span></span>
        </div>
        <span class="expense-amt num">${formatHalalas(item.amount_halalas)} ريال</span>
      `;
      todayExpensesListEl.appendChild(li);
    });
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
      renderCategories(data.categories || []);
      renderTodayExpenses(data.today_expenses || []);
    } catch {
      // Ignore if session expired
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
      await api("/api/expenses", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      expenseAmountInput.value = "";
      expenseSuccessEl.textContent = "تم تسجيل المصروف";
      expenseSuccessEl.classList.remove("hidden");
      await loadDailyStatus();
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
      await loadDailyStatus();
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
})();
