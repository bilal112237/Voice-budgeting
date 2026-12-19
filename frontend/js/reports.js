/* reports.js - Monthly Chart.js analytics wired to GET /api/reports/summary */
(function () {
  "use strict";

  Chart.defaults.color = "#a8a095";
  Chart.defaults.borderColor = "#2d2924";
  Chart.defaults.font.family = '"Manrope", system-ui, sans-serif';

  const $ = (id) => document.getElementById(id);
  const money = (n) =>
    "Rs. " + Number(n || 0).toLocaleString("en-US", { maximumFractionDigits: 2 });

  const CATEGORY_COLORS = [
    "#c59b56", "#e06b58", "#45b887", "#6b9bd2", "#b783c9",
    "#d98a4e", "#5ca8a0", "#c96e8c", "#7e786f",
  ];

  const TOOLTIP_THEME = {
    backgroundColor: "#12110f",
    titleColor: "#f2ede4",
    bodyColor: "#d8d1c5",
    borderColor: "#413b33",
    borderWidth: 1,
    padding: 10,
  };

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
            borderColor: "#1b1916",
            hoverOffset: 6,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: "64%",
        plugins: {
          legend: {
            position: "bottom",
            labels: {
              padding: 14,
              usePointStyle: true,
              pointStyle: "circle",
            },
          },
          tooltip: {
            ...TOOLTIP_THEME,
            callbacks: {
              label: (ctx) => ` ${ctx.label}: ${money(ctx.parsed)}`,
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
            backgroundColor: "#45b887",
            borderRadius: 6,
          },
          {
            label: "Expense",
            data: expenseData,
            backgroundColor: "#e06b58",
            borderRadius: 6,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: {
          x: {
            grid: { display: false },
          },
          y: {
            beginAtZero: true,
            grid: { color: "#2d2924" },
            ticks: {
              callback: (v) => "Rs. " + Number(v).toLocaleString("en-US"),
            },
          },
        },
        plugins: {
          legend: {
            position: "bottom",
            labels: {
              padding: 14,
              usePointStyle: true,
              pointStyle: "circle",
            },
          },
          tooltip: {
            ...TOOLTIP_THEME,
            callbacks: {
              label: (ctx) => ` ${ctx.dataset.label}: ${money(ctx.parsed.y)}`,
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