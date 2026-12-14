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
})();
