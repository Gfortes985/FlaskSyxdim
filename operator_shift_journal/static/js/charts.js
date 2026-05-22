/**
 * Загрузка данных графиков Chart.js с сервера Flask.
 */
(function () {
  // Общие настройки для линейных и столбчатых графиков: они растягиваются
  // под ширину карточки, а шкала Y всегда начинается с нуля.
  const lineDefaults = {
    responsive: true,
    maintainAspectRatio: true,
    scales: {
      y: { beginAtZero: true },
    },
  };

  function hasLineData(payload) {
    // API линейных графиков возвращает labels и datasets. График показываем
    // только если есть хотя бы одно положительное значение.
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
    // Для диаграммы причин простоев API возвращает labels и простой массив data.
    return (
      payload.labels &&
      payload.labels.length &&
      payload.data &&
      payload.data.some((v) => Number(v) > 0)
    );
  }

  function showFallback(canvasId, fallbackId, show) {
    // Если данных нет, скрываем canvas и показываем текстовую заглушку.
    const canvas = document.getElementById(canvasId);
    const fb = document.getElementById(fallbackId);
    if (canvas) canvas.classList.toggle("d-none", show);
    if (fb) fb.classList.toggle("d-none", !show);
  }

  async function loadJson(url) {
    // credentials: "same-origin" передаёт cookie текущей сессии Flask-Login.
    const res = await fetch(url, { credentials: "same-origin" });
    if (!res.ok) throw new Error("Ошибка загрузки " + url);
    return res.json();
  }

  document.addEventListener("DOMContentLoaded", async () => {
    // Если CDN Chart.js не загрузился, тихо выходим: страница со сводной таблицей
    // всё равно остаётся пригодной для чтения.
    if (!window.Chart) return;

    try {
      // Фактический выпуск по датам.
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

      // Количество брака по датам.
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

      // Минуты простоя по датам.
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

      // Распределение причин простоев.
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
      // Ошибка графиков не должна ломать всю страницу; подробность оставляем
      // в консоли браузера для разработчика.
      console.error(e);
    }
  });
})();
