async function apiFetch(path, options = {}) {
  const token = await getAccessToken();
  const headers = { ...(options.headers || {}) };

  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  if (options.body && !(options.body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
  }

  const res = await fetch(`${CONFIG.API_BASE_URL}${path}`, {
    ...options,
    headers,
  });

  if (res.status === 401) {
    window.location.href = "index.html";
    throw new Error("Session expired. Please log in again.");
  }

  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(body.error || `Request failed (${res.status})`);
  }
  return body;
}

async function fetchTransactions({ month = "", type = "" } = {}) {
  const params = new URLSearchParams();
  if (month) params.set("month", month);
  if (type) params.set("type", type);
  const qs = params.toString() ? `?${params.toString()}` : "";
  const data = await apiFetch(`/transactions${qs}`);
  return data.transactions || [];
}

async function createTransaction(payload) {
  const data = await apiFetch("/transactions", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  return data.transaction;
}

async function updateTransaction(id, payload) {
  const data = await apiFetch(`/transactions/${id}`, {
    method: "PUT",
    body: JSON.stringify(payload),
  });
  return data.transaction;
}

async function deleteTransaction(id) {
  return apiFetch(`/transactions/${id}`, { method: "DELETE" });
}

async function fetchProfile() {
  const data = await apiFetch("/profile");
  return data.profile || null;
}

async function saveWhatsAppNumber(whatsappNumber) {
  const data = await apiFetch("/profile/whatsapp", {
    method: "PUT",
    body: JSON.stringify({ whatsapp_number: whatsappNumber }),
  });
  return data.profile;
}