// Адрес уже опубликованного Python API на Render.
const API_URL = "https://factory-optimizer-api.onrender.com";

const materialSelect = document.getElementById("materialSelect");
const quantityInput = document.getElementById("quantityInput");
const drawButton = document.getElementById("drawButton");
const apiStatus = document.getElementById("apiStatus");
const message = document.getElementById("message");
const drawingArea = document.getElementById("drawingArea");
const drawingLabel = document.getElementById("drawingLabel");
const stats = document.getElementById("stats");
const resultNote = document.getElementById("resultNote");

let serverReady = false;

function setMessage(text, type = "") {
  message.textContent = text;
  message.className = "message" + (type ? " " + type : "");
}

function setApiStatus(text, type) {
  apiStatus.textContent = text;
  apiStatus.className = "status status-" + type;
}

async function loadMaterials() {
  try {
    const response = await fetch(`${API_URL}/api/materials`);
    if (!response.ok) {
      throw new Error(`Сервер вернул HTTP ${response.status}`);
    }

    const data = await response.json();
    const materials = Array.isArray(data) ? data : data.materials;

    if (!Array.isArray(materials) || materials.length === 0) {
      throw new Error("Сервер не вернул список материалов.");
    }

    materialSelect.innerHTML = "";
    materials.forEach((item) => {
      // API обычно возвращает список строк. Объекты тоже поддерживаются.
      const name = typeof item === "string"
        ? item
        : (item.name || item.material || item["English name"]);

      if (!name) return;

      const option = document.createElement("option");
      option.value = name;
      option.textContent = name;
      materialSelect.appendChild(option);
    });

    if (materialSelect.options.length === 0) {
      throw new Error("Список материалов имеет неизвестный формат.");
    }

    materialSelect.disabled = false;
    serverReady = true;
    drawButton.disabled = false;
    setApiStatus("Сервер подключён", "online");
    setMessage(`Загружено материалов: ${materialSelect.options.length}.`, "success");
    document.getElementById("materialsInfo").textContent =
      "Выберите материал из списка доступных рецептов.";
  } catch (error) {
    serverReady = false;
    setApiStatus("Нет связи с сервером", "offline");
    materialSelect.innerHTML = '<option value="">Не удалось загрузить материалы</option>';
    setMessage(
      error.message + " Проверьте Render и endpoint /api/materials.",
      "error"
    );
  }
}

function showLoading() {
  drawingLabel.textContent = "Выполняется оптимизация...";
  drawingArea.innerHTML = `
    <div class="loading-state">
      <div class="loader-square"></div>
      <div>Строим производственную схему...</div>
    </div>
  `;
  stats.classList.add("hidden");
  resultNote.textContent = "";
}

function formatNumber(value, digits = 2) {
  if (value === null || value === undefined || value === "") return "—";
  const number = Number(value);
  return Number.isFinite(number)
    ? number.toLocaleString("ru-RU", { maximumFractionDigits: digits })
    : String(value);
}

function initials(unit) {
  return String(unit || "M")
    .trim()
    .split(/[\s_-]+/)
    .filter(Boolean)
    .map(word => word[0])
    .join("")
    .toUpperCase()
    .slice(0, 3);
}

function svgElement(tag, attributes = {}) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  Object.entries(attributes).forEach(([key, value]) => node.setAttribute(key, value));
  return node;
}

function renderBlueprint(result) {
  const modules = Array.isArray(result.modules) ? result.modules : [];
  const conveyors = Array.isArray(result.conveyors) ? result.conveyors : [];

  if (modules.length === 0) {
    drawingArea.innerHTML = `
      <div class="empty-state">
        <div class="empty-icon">Нет чертежа</div>
        <p>${escapeHtml(result.reason || "Сервер не вернул производственные модули.")}</p>
      </div>
    `;
    drawingLabel.textContent = "Схема не найдена";
    return;
  }

  // Сетка 70 x 70. Одна клетка SVG равна 10 условным единицам.
  const gridSize = 70;
  const cell = 10;
  const svg = svgElement("svg", {
    viewBox: `0 0 ${gridSize * cell} ${gridSize * cell}`,
    class: "blueprint",
    role: "img",
    "aria-label": "Чертёж производственной схемы 70 на 70"
  });

  // Светлый фон чертежа.
  svg.appendChild(svgElement("rect", {
    x: 0, y: 0, width: 700, height: 700, fill: "#e7e9eb"
  }));

  // Тонкая сетка.
  const grid = svgElement("g", {
    stroke: "#c5cbd0",
    "stroke-width": "0.55",
    fill: "none"
  });
  for (let i = 0; i <= gridSize; i++) {
    grid.appendChild(svgElement("line", {
      x1: i * cell, y1: 0, x2: i * cell, y2: 700
    }));
    grid.appendChild(svgElement("line", {
      x1: 0, y1: i * cell, x2: 700, y2: i * cell
    }));
  }
  svg.appendChild(grid);

  // Нумерация осей через каждые 10 клеток.
  const axis = svgElement("g", {
    fill: "#69727a",
    "font-size": "8",
    "font-family": "Arial, sans-serif"
  });
  for (let i = 10; i <= 70; i += 10) {
    const tx = svgElement("text", { x: i * cell - 2, y: 9, "text-anchor": "end" });
    tx.textContent = i;
    axis.appendChild(tx);
    const ty = svgElement("text", { x: 2, y: i * cell - 2 });
    ty.textContent = i;
    axis.appendChild(ty);
  }
  svg.appendChild(axis);

  // Стрелка направления конвейера.
  const defs = svgElement("defs");
  const marker = svgElement("marker", {
    id: "beltArrow",
    markerWidth: "5",
    markerHeight: "5",
    refX: "4",
    refY: "2.5",
    orient: "auto",
    markerUnits: "userSpaceOnUse"
  });
  marker.appendChild(svgElement("path", {
    d: "M0,0 L5,2.5 L0,5 z",
    fill: "#276b91"
  }));
  defs.appendChild(marker);
  svg.appendChild(defs);

  // Конвейеры рисуем до модулей, чтобы линии не перекрывали подписи.
  conveyors.forEach((belt) => {
    const path = Array.isArray(belt.path) ? belt.path : [];
    if (path.length < 2) return;

    for (let i = 0; i < path.length - 1; i++) {
      const p1 = path[i];
      const p2 = path[i + 1];
      if (!Array.isArray(p1) || !Array.isArray(p2)) continue;

      const x1 = (Number(p1[0]) - 0.5) * cell;
      const y1 = (Number(p1[1]) - 0.5) * cell;
      const x2 = (Number(p2[0]) - 0.5) * cell;
      const y2 = (Number(p2[1]) - 0.5) * cell;

      svg.appendChild(svgElement("line", {
        x1, y1, x2, y2,
        stroke: "#276b91",
        "stroke-width": "2.4",
        "stroke-linecap": "round",
        "marker-end": "url(#beltArrow)"
      }));
    }
  });

  // Корпуса модулей с подписями-инициалами.
  modules.forEach((module) => {
    const x = Number(module.X);
    const y = Number(module.Y);
    let width = Number(module.length);
    let height = Number(module.width);

    if (![x, y, width, height].every(Number.isFinite)) return;

    // В API размеры передаются до поворота; для 90/270 меняем стороны.
    const rotation = Number(module.rotation || 0);
    if (Math.abs(rotation % 180) === 90) {
      [width, height] = [height, width];
    }

    const rx = (x - 1) * cell;
    const ry = (y - 1) * cell;
    const rw = width * cell;
    const rh = height * cell;

    const rect = svgElement("rect", {
      x: rx, y: ry, width: rw, height: rh,
      fill: "#aeb8c0",
      stroke: "#303b45",
      "stroke-width": "1.5"
    });
    const title = svgElement("title");
    title.textContent = `${module.id || ""} · ${module.unit || module.material || ""}`;
    rect.appendChild(title);
    svg.appendChild(rect);

    const label = svgElement("text", {
      x: rx + rw / 2,
      y: ry + rh / 2 + 2.5,
      "text-anchor": "middle",
      "dominant-baseline": "middle",
      fill: "#20272d",
      "font-family": "Arial, sans-serif",
      "font-size": Math.max(5, Math.min(9, Math.min(rw, rh) * 0.55)),
      "font-weight": "bold",
      "pointer-events": "none"
    });
    label.textContent = initials(module.unit || module.material);
    svg.appendChild(label);
  });

  drawingArea.innerHTML = "";
  drawingArea.appendChild(svg);
  drawingLabel.textContent = `${modules.length} модулей · ${conveyors.length} конвейеров`;
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, char => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#039;"
  })[char]);
}

function showStats(result) {
  document.getElementById("scoreValue").textContent =
    formatNumber(result.score);
  document.getElementById("areaValue").textContent =
    result.bounding_area == null ? "—" : `${formatNumber(result.bounding_area, 0)} клеток²`;
  document.getElementById("timeValue").textContent =
    result.total_seconds == null ? "—" : `${formatNumber(result.total_seconds, 2)} с`;
  document.getElementById("pbcValue").textContent =
    formatNumber(result.pbc_score);

  stats.classList.remove("hidden");

  if (result.verified) {
    resultNote.textContent =
      `Проверено: да · Попыток PBC: ${result.attempts ?? "—"} · ` +
      `Кандидатов: ${result.candidate_count ?? "—"} · ` +
      `Время PBC: ${formatNumber(result.pbc_seconds)} с`;
  } else {
    resultNote.textContent = "Допустимая схема не найдена. Попробуйте другое количество или материал.";
  }
}

// Опрашиваем задачу, пока сервер не закончит расчёт.
async function waitForJob(jobId) {
  const pollEvery = 2000;
  const maxWaitMs = 20 * 60 * 1000;
  const startedAt = Date.now();
  let networkErrors = 0;

  while (Date.now() - startedAt < maxWaitMs) {
    await new Promise(resolve => setTimeout(resolve, pollEvery));

    let response;
    try {
      response = await fetch(`${API_URL}/api/jobs/${jobId}`);
      networkErrors = 0;
    } catch (error) {
      // Разовый сбой сети не должен ломать расчёт — пробуем ещё.
      if (++networkErrors >= 5) throw new Error("Потеряна связь с сервером.");
      continue;
    }

    if (response.status === 404) {
      throw new Error("Задача потеряна (сервер перезапустился). Запустите расчёт заново.");
    }
    if (!response.ok) {
      if (++networkErrors >= 5) throw new Error(`Ошибка сервера: HTTP ${response.status}`);
      continue;
    }

    const data = await response.json();
    if (data.status === "done") return data.result;
    if (data.status === "error") throw new Error(data.detail || "Ошибка оптимизации.");

    const seconds = Math.round((Date.now() - startedAt) / 1000);
    setMessage(
      (data.status === "queued" ? "В очереди... " : "Идёт расчёт... ") + `${seconds} с`
    );
  }
  throw new Error("Расчёт занял слишком много времени.");
}

async function getBlueprint() {
  if (!serverReady) {
    setMessage("Сервер пока недоступен. Обновите страницу через некоторое время.", "error");
    return;
  }

  const target = materialSelect.value;
  const quantity = Number(quantityInput.value);

  if (!target) {
    setMessage("Выберите материал.", "error");
    return;
  }

  if (!Number.isInteger(quantity) || quantity <= 0) {
    setMessage("Количество должно быть положительным целым числом.", "error");
    quantityInput.focus();
    return;
  }

  drawButton.disabled = true;
  showLoading();
  setMessage("Запрос отправлен. Ожидаем завершения оптимизации...");

  try {
    const startResponse = await fetch(`${API_URL}/api/optimize`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ target: target, quantity: quantity, seed: null })
    });

    const started = await startResponse.json();
    if (!startResponse.ok) {
      throw new Error(started.detail || `Ошибка сервера: HTTP ${startResponse.status}`);
    }

    const result = await waitForJob(started.job_id);

    renderBlueprint(result);
    showStats(result);

    if (result.verified) {
      setMessage("Чертёж успешно получен.", "success");
    } else {
      setMessage("Расчёт завершён, но допустимая схема не найдена.", "error");
    }
  } catch (error) {
    drawingLabel.textContent = "Ошибка";
    drawingArea.innerHTML = `
      <div class="empty-state">
        <div class="empty-icon">Ошибка</div>
        <p>${escapeHtml(error.message)}</p>
      </div>
    `;
    stats.classList.add("hidden");
    setMessage(error.message, "error");
  } finally {
    drawButton.disabled = false;
  }
}

drawButton.addEventListener("click", getBlueprint);

// При загрузке страницы проверяем сервер и получаем реальный каталог материалов.
loadMaterials();
