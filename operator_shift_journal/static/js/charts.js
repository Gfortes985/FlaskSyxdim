/**
 * Загрузка данных графиков Chart.js с сервера Flask.
 */
(function () {
  const lineDefaults = {
    responsive: true,
    maintainAspectRatio: true,
    scales: {
      y: { beginAtZero: true },
    },
  };

  function hasLineData(payload) {
    return (
      payload.labels &&
      payload.labels.length &&
      payload.datasets &&
      payload.datasets[0] &&
      payload.datasets[0].data &&
      payload.datasets[0].data.some((v) => Number(v) > 0)
    );
  }

  function hasPieData(payload) {
    return (
      payload.labels &&
      payload.labels.length &&
      payload.data &&
      payload.data.some((v) => Number(v) > 0)
    );
  }

  function showFallback(canvasId, fallbackId, show) {
    const canvas = document.getElementById(canvasId);
    const fb = document.getElementById(fallbackId);
    if (canvas) canvas.classList.toggle("d-none", show);
    if (fb) fb.classList.toggle("d-none", !show);
  }

  async function loadJson(url) {
    const res = await fetch(url, { credentials: "same-origin" });
    if (!res.ok) throw new Error("Ошибка загрузки " + url);
    return res.json();
  }

  document.addEventListener("DOMContentLoaded", async () => {
    if (!window.Chart) return;

    try {
      const prod = await loadJson("/api/charts/production");
      if (hasLineData(prod)) {
        showFallback("chartProduction", "noProduction", false);
        new Chart(document.getElementById("chartProduction"), {
          type: "line",
          data: {
            labels: prod.labels,
            datasets: prod.datasets.map((d) => ({
              ...d,
              borderColor: "#0d6efd",
              backgroundColor: "rgba(13, 110, 253, 0.15)",
              fill: true,
              tension: 0.2,
            })),
          },
          options: lineDefaults,
        });
      } else {
        showFallback("chartProduction", "noProduction", true);
      }

      const defects = await loadJson("/api/charts/defects");
      if (hasLineData(defects)) {
        showFallback("chartDefects", "noDefects", false);
        new Chart(document.getElementById("chartDefects"), {
          type: "bar",
          data: {
            labels: defects.labels,
            datasets: defects.datasets.map((d) => ({
              ...d,
              backgroundColor: "rgba(220, 53, 69, 0.6)",
              borderColor: "#dc3545",
            })),
          },
          options: lineDefaults,
        });
      } else {
        showFallback("chartDefects", "noDefects", true);
      }

      const downtime = await loadJson("/api/charts/downtime");
      if (hasLineData(downtime)) {
        showFallback("chartDowntime", "noDowntime", false);
        new Chart(document.getElementById("chartDowntime"), {
          type: "line",
          data: {
            labels: downtime.labels,
            datasets: downtime.datasets.map((d) => ({
              ...d,
              borderColor: "#fd7e14",
              backgroundColor: "rgba(253, 126, 20, 0.15)",
              fill: true,
              tension: 0.2,
            })),
          },
          options: lineDefaults,
        });
      } else {
        showFallback("chartDowntime", "noDowntime", true);
      }

      const reasons = await loadJson("/api/charts/downtime-reasons");
      if (hasPieData(reasons)) {
        showFallback("chartReasons", "noReasons", false);
        new Chart(document.getElementById("chartReasons"), {
          type: "doughnut",
          data: {
            labels: reasons.labels,
            datasets: [
              {
                data: reasons.data,
                backgroundColor: [
                  "#0d6efd",
                  "#6f42c1",
                  "#d63384",
                  "#fd7e14",
                  "#198754",
                  "#20c997",
                  "#0dcaf0",
                  "#6c757d",
                ],
              },
            ],
          },
          options: { responsive: true, maintainAspectRatio: true },
        });
      } else {
        showFallback("chartReasons", "noReasons", true);
      }
    } catch (e) {
      console.error(e);
    }
  });
})();
