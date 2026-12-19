/* reports.js - Monthly Chart.js analytics wired to GET /api/reports/summary */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const money = (n) =>
    "Rs. " + Number(n || 0).toLocaleString("en-US", { maximumFractionDigits: 2 });

  const CATEGORY_COLORS = [
    "#1e3a8a", "#0f766e", "#d97706", "#b91c1c", "#7c3aed",
    "#0284c7", "#15803d", "#db2777", "#475569",
  ];

  let categoryChart = null;
  let dailyChart = null;

  function currentMonth() {
    const now = new Date();
    const y = now.getFullYear();
    const m = String(now.getMonth() + 1).padStart(2, "0");
    return `${y}-${m}`;
  }

  function showError(msg) {
    const el = $("report-error");
    if (!msg) {
      el.hidden = true;
      el.textContent = "";
      return;
    }
    el.hidden = false;
    el.textContent = msg;
  }

  function renderCategoryChart(expenseByCategory) {
    const entries = Object.entries(expenseByCategory || {});
    const hasData = entries.length > 0;

    $("category-empty").hidden = hasData;
    $("category-box").hidden = !hasData;

    if (categoryChart) {
      categoryChart.destroy();
      categoryChart = null;
    }
    if (!hasData) return;

    const labels = entries.map(([cat]) => cat);
    const values = entries.map(([, amt]) => Number(amt));

    categoryChart = new Chart($("category-chart"), {
      type: "doughnut",
      data: {
        labels,
        datasets: [
          {
            data: values,
            backgroundColor: labels.map((_, i) => CATEGORY_COLORS[i % CATEGORY_COLORS.length]),
            borderWidth: 2,
            borderColor: "#ffffff",
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: "62%",
        plugins: {
          legend: { position: "bottom" },
          tooltip: {
            callbacks: {
              label: (ctx) => `${ctx.label}: ${money(ctx.parsed)}`,
            },
          },
        },
      },
    });
  }

  function renderDailyChart(dailyTotals) {
    const rows = dailyTotals || [];
    const hasData = rows.length > 0;

    $("daily-empty").hidden = hasData;
    $("daily-box").hidden = !hasData;

    if (dailyChart) {
      dailyChart.destroy();
      dailyChart = null;
    }
    if (!hasData) return;

    const labels = rows.map((r) => r.date.slice(5)); // MM-DD
    const incomeData = rows.map((r) => Number(r.income || 0));
    const expenseData = rows.map((r) => Number(r.expense || 0));

    dailyChart = new Chart($("daily-chart"), {
      type: "bar",
      data: {
        labels,
        datasets: [
          {
            label: "Income",
            data: incomeData,
            backgroundColor: "#15803d",
            borderRadius: 6,
          },
          {
            label: "Expense",
            data: expenseData,
            backgroundColor: "#b91c1c",
            borderRadius: 6,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: {
          y: {
            beginAtZero: true,
            ticks: {
              callback: (v) => "Rs. " + Number(v).toLocaleString("en-US"),
            },
          },
        },
        plugins: {
          legend: { position: "bottom" },
          tooltip: {
            callbacks: {
              label: (ctx) => `${ctx.dataset.label}: ${money(ctx.parsed.y)}`,
            },
          },
        },
      },
    });
  }

  async function loadReport() {
    const month = $("report-month").value || currentMonth();
    showError("");
    try {
      const data = await apiFetch(`/reports/summary?month=${encodeURIComponent(month)}`);
      $("r-total-income").textContent = money(data.total_income);
      $("r-total-expense").textContent = money(data.total_expense);
      $("r-net-balance").textContent = money(data.net_balance);

      renderCategoryChart(data.expense_by_category);
      renderDailyChart(data.daily_totals);
    } catch (err) {
      console.error("Report load failed:", err);
      showError("Could not load report: " + err.message);
    }
  }

  async function init() {
    const token = await getAccessToken();
    if (!token) {
      window.location.href = "index.html";
      return;
    }

    $("report-month").value = currentMonth();
    $("report-month").addEventListener("change", loadReport);
    $("logout-btn").addEventListener("click", async () => {
      await logoutUser();
    });

    await loadReport();
  }

  document.addEventListener("DOMContentLoaded", init);
})();