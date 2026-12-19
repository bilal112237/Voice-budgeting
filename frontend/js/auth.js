const SUPABASE_KEY =
  CONFIG.SUPABASE_PUBLISHABLE_KEY || CONFIG.SUPABASE_ANON_KEY;

const supabaseClient = window.supabase.createClient(
  CONFIG.SUPABASE_URL,
  SUPABASE_KEY
);

async function signUpUser(email, password, fullName) {
  const { data, error } = await supabaseClient.auth.signUp({
    email,
    password,
    options: {
      data: { full_name: fullName },
      emailRedirectTo: `${window.location.origin}/dashboard.html`,
    },
  });
  if (error) throw error;
  return data;
}

async function loginUser(email, password) {
  const { data, error } = await supabaseClient.auth.signInWithPassword({
    email,
    password,
  });
  if (error) throw error;
  return data;
}

async function logoutUser() {
  await supabaseClient.auth.signOut();
  window.location.href = "index.html";
}

async function getAccessToken() {
  const {
    data: { session },
  } = await supabaseClient.auth.getSession();
  return session ? session.access_token : null;
}

document.addEventListener("DOMContentLoaded", () => {
  const authForms = Array.from(document.querySelectorAll("form")).filter(
    (form) => form.querySelector('input[name="password"]')
  );

  authForms.forEach((form) => {
    form.addEventListener("submit", async (e) => {
      e.preventDefault(); // Stops ?full_name=... GET reload

      const emailInput = form.querySelector('input[name="email"]');
      const passwordInput = form.querySelector('input[name="password"]');
      const fullNameInput = form.querySelector('input[name="full_name"]');
      const submitBtn = form.querySelector('button[type="submit"], button:not([type])');

      const email = (emailInput?.value || "").trim();
      const password = passwordInput?.value || "";
      const fullName = (fullNameInput?.value || "").trim();

      // Detect Sign up mode whether the page uses one toggled form or two separate forms
      const fullNameVisible = Boolean(
        fullNameInput && fullNameInput.offsetParent !== null
      );
      const btnLooksLikeSignup = /sign\s*up|create|register/i.test(
        submitBtn?.textContent || ""
      );
      const isSignup = fullNameVisible || btnLooksLikeSignup;

      const originalBtnText = submitBtn ? submitBtn.textContent : "";
      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.textContent = isSignup ? "Creating account..." : "Logging in...";
      }

      try {
        if (isSignup) {
          const data = await signUpUser(email, password, fullName);
          if (data.session) {
            window.location.href = "dashboard.html";
          } else {
            alert(
              "Account created! Check your inbox to confirm your email, then log in."
            );
          }
        } else {
          await loginUser(email, password);
          window.location.href = "dashboard.html";
        }
      } catch (err) {
        console.error("Auth error:", err);
        alert(err.message || "Authentication failed.");
      } finally {
        if (submitBtn) {
          submitBtn.disabled = false;
          submitBtn.textContent = originalBtnText;
        }
      }
    });
  });
});