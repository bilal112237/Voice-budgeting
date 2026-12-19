/* dashboard.js - Wired to live Flask + Supabase API (Phase 3) */
(function () {
  "use strict";

  const API =
    (typeof CONFIG !== "undefined" && CONFIG.API_BASE_URL) ||
    (typeof API_BASE_URL !== "undefined" ? API_BASE_URL : "https://voice-budgeting.vercel.app/api");

  const FALLBACK_CATEGORIES = {
    expense: ["Food & Drinks", "Transport & Fuel", "Bills & Utilities", "Groceries", "Shopping", "Health", "Education", "Entertainment", "Other Expense"],
    income: ["Salary", "Freelance", "Allowance", "Business", "Other Income"],
  };
  let categories = FALLBACK_CATEGORIES;
  let pending = { source: "manual", transcript: null, confidence: null, needs_review: false };
  let editingId = null;

  const $ = (id) => document.getElementById(id);
  const money = (n) => "Rs. " + Number(n).toLocaleString("en-US", { maximumFractionDigits: 2 });
  const pad = (n) => String(n).padStart(2, "0");
  const dateStr = (d) => d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate());
  const today = () => dateStr(new Date());
  const thisMonth = () => today().slice(0, 7);

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text; // textContent keeps user text safe from HTML injection
    return n;
  }

  /* ---------- Live Data Store (via api.js -> Flask -> Supabase) ---------- */
  const store = {
    async list({ month }) {
      return await fetchTransactions({ month });
    },
async create(data) {
  const normalizedSource = ["manual", "mic", "upload"].includes(data.source)
    ? data.source
    : "manual";
  return await createTransaction({ ...data, source: normalizedSource });
},
    async update(id, data) {
      return await updateTransaction(id, { ...data, needs_review: false });
    },
    async remove(id) {
      await deleteTransaction(id);
    },
  };

  /* ---------- Categories ---------- */
  async function loadCategories() {
    try {
      const res = await fetch(API + "/meta/categories");
      if (!res.ok) throw new Error();
      const data = await res.json();
      if (data.expense && data.income) categories = data;
    } catch (e) { /* offline: keep the locked fallback lists */ }
  }

  function fillCategories(select, type, selected) {
    select.replaceChildren();
    const list = categories[type] || [];
    list.forEach((c) => { const o = el("option", "", c); o.value = c; select.appendChild(o); });
    if (selected && !list.includes(selected)) {
      const o = el("option", "", selected); o.value = selected; select.appendChild(o);
    }
    if (selected) select.value = selected;
  }

  /* ---------- Rendering ---------- */
  async function refresh() {
    const month = $("filter-month").value || thisMonth();
    const type = $("filter-type").value;
    try {
      const all = await store.list({ month });

      const income = all.filter((r) => r.type === "income").reduce((s, r) => s + Number(r.amount), 0);
      const expense = all.filter((r) => r.type === "expense").reduce((s, r) => s + Number(r.amount), 0);
      $("total-income").textContent = money(income);
      $("total-expense").textContent = money(expense);
      $("net-balance").textContent = money(income - expense);

      const rows = type ? all.filter((r) => r.type === type) : all;
      const body = $("txn-body");
      body.replaceChildren();
      $("empty-state").hidden = rows.length > 0;
      rows.forEach((r) => body.appendChild(buildRow(r)));
    } catch (err) {
      console.error("Failed to load transactions:", err);
      setMessage("Could not load transactions: " + err.message);
    }
  }

  function buildRow(r) {
    const tr = el("tr");
    tr.appendChild(el("td", "num", r.transaction_date));
    const t = el("td"); t.appendChild(el("span", "badge " + r.type, r.type === "income" ? "Income" : "Expense")); tr.appendChild(t);
    tr.appendChild(el("td", "", r.category));
    tr.appendChild(el("td", "", r.description || "-"));
    const s = el("td"); s.appendChild(el("span", "badge source", r.source)); tr.appendChild(s);
    tr.appendChild(el("td", "right amount " + r.type, money(r.amount)));
    const st = el("td"); if (r.needs_review) st.appendChild(el("span", "badge review", "Needs review")); tr.appendChild(st);

    const actions = el("div", "actions");
    const edit = el("button", "btn btn-ghost btn-sm", "Edit"); edit.type = "button";
    edit.addEventListener("click", () => openEdit(r));
    const del = el("button", "btn btn-danger btn-sm", "Delete"); del.type = "button";
    del.addEventListener("click", () => removeRow(r));
    actions.append(edit, del);
    const a = el("td"); a.appendChild(actions); tr.appendChild(a);
    return tr;
  }

  /* ---------- Confirmation / manual card ---------- */
  function setMessage(text, ok) {
    const m = $("form-msg");
    m.textContent = text || "";
    m.className = "form-error" + (ok ? " form-ok" : "");
  }

  function handleParsed(d) {
    const type = d.type === "income" ? "income" : "expense";
    pending = { source: d.source || "mic", transcript: d.transcript || null, confidence: d.confidence ?? null, needs_review: !!d.needs_review };
    $("f-transcript").value = d.transcript || "";
    $("f-type").value = type;
    fillCategories($("f-category"), type, d.category);
    $("f-amount").value = d.amount > 0 ? d.amount : "";
    $("f-description").value = d.description || "";
    $("f-date").value = today();
    $("review-notice").hidden = !(pending.needs_review || !(d.amount > 0));
    setMessage("");
    $("txn-form").scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  function resetCard() {
    pending = { source: "manual", transcript: null, confidence: null, needs_review: false };
    $("review-notice").hidden = true;
    setMessage("");
    setTimeout(() => { fillCategories($("f-category"), $("f-type").value); $("f-date").value = today(); }, 0);
  }

  async function saveCard(e) {
    e.preventDefault();
    const amount = parseFloat($("f-amount").value);
    if (!(amount > 0)) { setMessage("Enter an amount greater than zero."); return; }
    const payload = {
      type: $("f-type").value,
      amount,
      category: $("f-category").value,
      description: $("f-description").value.trim(),
      transaction_date: $("f-date").value || today(),
      source: pending.source,
      raw_transcript: pending.transcript,
      confidence: pending.confidence,
      needs_review: false, // the user just reviewed it
    };
    try {
      await store.create(payload);
      $("txn-form").reset();
      resetCard();
      setMessage("Transaction saved.", true);
      $("filter-month").value = payload.transaction_date.slice(0, 7);
      await refresh();
    } catch (err) {
      setMessage("Could not save: " + err.message);
    }
  }

  /* ---------- Edit modal ---------- */
  function openEdit(r) {
    editingId = r.id;
    $("e-type").value = r.type;
    fillCategories($("e-category"), r.type, r.category);
    $("e-amount").value = r.amount;
    $("e-date").value = r.transaction_date;
    $("e-description").value = r.description || "";
    $("edit-modal").classList.add("open");
    $("e-amount").focus();
  }
  function closeEdit() {
    $("edit-modal").classList.remove("open");
    editingId = null;
    if (location.hash === "#edit-modal") history.replaceState(null, "", location.pathname);
  }

  async function saveEdit(e) {
    e.preventDefault();
    const amount = parseFloat($("e-amount").value);
    if (!(amount > 0)) { $("e-amount").focus(); return; }
    try {
      await store.update(editingId, {
        type: $("e-type").value,
        amount,
        category: $("e-category").value,
        description: $("e-description").value.trim(),
        transaction_date: $("e-date").value,
      });
      closeEdit();
      await refresh();
    } catch (err) {
      alert("Could not update transaction: " + err.message);
    }
  }

  async function removeRow(r) {
    if (!confirm("Delete this " + r.category + " transaction of " + money(r.amount) + "?")) return;
    try {
      await store.remove(r.id);
      await refresh();
    } catch (err) {
      alert("Could not delete transaction: " + err.message);
    }
  }

  /* ---------- WhatsApp link ---------- */
  async function loadProfile() {
    try {
      const profile = await fetchProfile();
      if (profile && profile.whatsapp_number) {
        $("whatsapp-number").value = profile.whatsapp_number;
        const msg = $("wa-msg");
        msg.textContent = "Linked: " + profile.whatsapp_number;
        msg.className = "form-error form-ok";
      }
    } catch (err) {
      console.error("Failed to load profile:", err);
    }
  }

  async function linkWhatsApp(e) {
    e.preventDefault();
    const digits = $("whatsapp-number").value.replace(/\D/g, "");
    const msg = $("wa-msg");
    if (digits.length < 10 || digits.length > 15) {
      msg.textContent = "Enter the full number with country code, e.g. 923001234567.";
      msg.className = "form-error";
      return;
    }
    $("whatsapp-number").value = digits;
    msg.textContent = "Saving...";
    msg.className = "hint";
    try {
      await saveWhatsAppNumber(digits);
      msg.textContent = "Linked: " + digits + ". Voice notes from this number will appear here.";
      msg.className = "form-error form-ok";
    } catch (err) {
      msg.textContent = "Could not link number: " + err.message;
      msg.className = "form-error";
    }
  }

  /* ---------- Init ---------- */
  async function init() {
    const token = await getAccessToken();
    if (!token) {
      location.href = "index.html";
      return;
    }

    $("filter-month").value = thisMonth();
    $("f-date").value = today();
    await loadCategories();
    fillCategories($("f-category"), $("f-type").value);

    $("f-type").addEventListener("change", () => fillCategories($("f-category"), $("f-type").value));
    $("e-type").addEventListener("change", () => fillCategories($("e-category"), $("e-type").value));
    $("txn-form").addEventListener("submit", saveCard);
    $("txn-form").addEventListener("reset", resetCard);
    $("edit-form").addEventListener("submit", saveEdit);
    $("filter-month").addEventListener("change", refresh);
    $("filter-type").addEventListener("change", refresh);
    $("whatsapp-link").addEventListener("submit", linkWhatsApp);
    document.querySelectorAll("[data-close]").forEach((n) => n.addEventListener("click", (ev) => { ev.preventDefault(); closeEdit(); }));
    $("edit-modal").addEventListener("click", (ev) => { if (ev.target === $("edit-modal")) closeEdit(); });
    document.addEventListener("keydown", (ev) => { if (ev.key === "Escape") closeEdit(); });
    $("logout-btn").addEventListener("click", async () => { await logoutUser(); });

    VoiceInput.init({ onResult: handleParsed });
    await Promise.all([refresh(), loadProfile()]);
  }

  document.addEventListener("DOMContentLoaded", init);
})();