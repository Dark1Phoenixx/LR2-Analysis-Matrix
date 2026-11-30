"use strict";

const form = document.querySelector("#calculation");
const filters = document.querySelector("#filters");
const estimateForm = document.querySelector("#estimate");
const estimateResult = document.querySelector("#estimate-result");
const message = document.querySelector("#message");
const number = new Intl.NumberFormat("ru-RU");
let editId = null;
let labelNames = {};
let refreshVersion = 0;
let previewVersion = 0;
let previewId = null;
let estimateVersion = 0;
let activeFilters = new URLSearchParams();

function node(tag, text) {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = text;
  return item;
}

function announce(text, error = false) {
  message.hidden = false;
  message.textContent = text;
  message.classList.toggle("error", error);
}

function report(error) {
  announce(error.message, true);
}

async function api(path, method = "GET", payload) {
  const options = {method};
  if (payload !== undefined) {
    options.headers = {"Content-Type": "application/json"};
    options.body = JSON.stringify(payload);
  }
  const response = await fetch(path, options);
  if (response.status === 204) return null;
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Запрос не выполнен");
  return result;
}

function action(text, handler) {
  const button = node("button", text);
  button.className = "secondary";
  button.addEventListener("click", () => Promise.resolve().then(handler).catch(report));
  return button;
}

function renderHistory(records) {
  const table = document.querySelector("#history");
  table.replaceChildren();
  document.querySelector("#history-note").hidden = records.length < 200;
  if (!records.length) {
    const row = table.insertRow();
    const cell = row.insertCell();
    cell.colSpan = 5;
    cell.textContent = "Расчёты по заданным фильтрам отсутствуют.";
  }
  for (const record of records) {
    const row = table.insertRow();
    const display = [record.title, `${record.rows} × ${record.columns}`, record.positive_count,
      record.labels.map(code => labelNames[code]).join(", ") || "—"];
    for (const value of display) row.insertCell().textContent = value;
    const cell = row.insertCell();
    cell.className = "actions";
    cell.append(
      action("Открыть", () => showPreview(record.id)),
      action("Изменить", () => edit(record)),
      action("Удалить", () => remove(record))
    );
  }
}

function renderStats(stats) {
  const totals = document.querySelector("#totals");
  totals.replaceChildren();
  const percent = stats.share === null ? "—" : `${number.format(stats.share)} %`;
  for (const [label, value] of [
    ["Расчётов", stats.runs], ["Элементов", stats.elements], ["Положительных", stats.positive],
    ["Доля положительных", percent], ["Среднее на расчёт", stats.mean_positive ?? "—"]
  ]) {
    const formatted = typeof value === "number" ? number.format(value) : value;
    const group = node("div");
    group.append(node("dt", label), node("dd", formatted));
    totals.append(group);
  }
  const groups = document.querySelector("#groups");
  groups.replaceChildren();
  for (const group of stats.groups) {
    const row = node("div");
    const label = `${group.rows} × ${group.columns}`;
    const meter = node("meter");
    meter.min = 0;
    meter.max = 100;
    meter.value = group.share;
    meter.setAttribute("aria-label", `Доля положительных элементов, ${label}`);
    row.className = "group";
    row.append(node("span", label), meter, node("span", `${number.format(group.share)} %`));
    groups.append(row);
  }
}

async function refresh() {
  const version = ++refreshVersion;
  const params = new URLSearchParams(new FormData(filters));
  estimateVersion += 1;
  estimateResult.textContent = "";
  const [records, stats] = await Promise.all([
    api(`/api/runs?${params}`), api(`/api/statistics?${params}`)
  ]);
  if (version === refreshVersion) {
    activeFilters = params;
    renderHistory(records);
    renderStats(stats);
  }
}

async function showPreview(id) {
  const version = ++previewVersion;
  const data = await api(`/api/runs/${id}/preview`);
  if (version !== previewVersion) return;
  previewId = id;
  const {record, cells, clipped} = data;
  const caption = `${record.title} · ${record.rows} × ${record.columns} · Положительных: ${record.positive_count}`;
  document.querySelector("#preview-caption").textContent = caption +
    (clipped ? " · Показаны первые 12 строк и столбцов или меньше" : "");
  const table = node("table");
  table.setAttribute("aria-label", "Значения элементов матрицы");
  table.className = "matrix";
  for (const values of cells) {
    const row = table.insertRow();
    for (const data of values) {
      const cell = row.insertCell();
      cell.textContent = data.value.toLocaleString("ru-RU", {maximumFractionDigits: 4});
      if (data.positive) cell.className = "positive";
    }
  }
  document.querySelector("#preview").replaceChildren(table);
}

function edit(record) {
  editId = record ? record.id : null;
  form.reset();
  document.querySelector("#form-heading").textContent = record ? "Редактирование расчёта" : "Новый расчёт";
  document.querySelector("#save").textContent = record ? "Пересчитать и сохранить" : "Рассчитать и сохранить";
  document.querySelector("#cancel").hidden = !record;
  if (record) {
    for (const name of ["title", "rows", "columns"]) form.elements[name].value = record[name];
    for (const checkbox of form.querySelectorAll("[name=label]")) {
      checkbox.checked = record.labels.includes(checkbox.value);
    }
    form.elements.title.focus();
    form.scrollIntoView({block: "nearest"});
  }
}

async function remove(record) {
  if (!window.confirm(`Удалить расчёт «${record.title}»?`)) return;
  await api(`/api/runs/${record.id}`, "DELETE");
  if (editId === record.id) edit(null);
  if (previewId === record.id) {
    previewId = null;
    document.querySelector("#preview").replaceChildren();
    document.querySelector("#preview-caption").textContent = "Выберите расчёт в истории.";
  }
  announce("Расчёт удалён.");
  await refresh();
}

form.addEventListener("submit", async event => {
  event.preventDefault();
  const button = document.querySelector("#save");
  button.disabled = true;
  const data = new FormData(form);
  const payload = {title: data.get("title"), rows: Number(data.get("rows")),
    columns: Number(data.get("columns")), labels: data.getAll("label")};
  try {
    const path = editId ? `/api/runs/${editId}` : "/api/runs";
    const record = await api(path, editId ? "PUT" : "POST", payload);
    edit(null);
    announce(`Расчёт сохранён. Положительных элементов: ${record.positive_count}.`);
    await Promise.all([refresh(), showPreview(record.id)]);
  } catch (error) {
    report(error);
  } finally {
    button.disabled = false;
  }
});

document.querySelector("#cancel").addEventListener("click", () => edit(null));
const preferencesKey = "matrix-lr5-filters";
filters.addEventListener("submit", event => {
  event.preventDefault();
  localStorage.setItem(preferencesKey, JSON.stringify(Object.fromEntries(new FormData(filters))));
  refresh().catch(report);
});
document.querySelector("#clear").addEventListener("click", () => {
  filters.reset();
  localStorage.removeItem(preferencesKey);
  refresh().catch(report);
});

estimateForm.addEventListener("submit", async event => {
  event.preventDefault();
  const version = ++estimateVersion;
  const params = new URLSearchParams(activeFilters);
  for (const [key, value] of new FormData(estimateForm)) params.set(key, value);
  try {
    const result = await api(`/api/estimate?${params}`);
    if (version !== estimateVersion) return;
    if (result === null) {
      estimateResult.textContent = "Для оценки нужны расчёты минимум с тремя разными числами элементов.";
      return;
    }
    const scope = result.extrapolation ? " Размер вне диапазона истории." : "";
    estimateResult.textContent = `Оценка: ${number.format(result.positive_estimate)} положительных. ` +
      `Ошибка на контрольном размере (${result.validation_size} элементов): ` +
      `${number.format(result.validation_absolute_error)}.${scope} Точное число даёт расчёт по формуле.`;
  } catch (error) {
    if (version === estimateVersion) report(error);
  }
});

async function initialize() {
  labelNames = await api("/api/labels");
  for (const [code, name] of Object.entries(labelNames)) {
    const label = node("label");
    const checkbox = node("input");
    Object.assign(checkbox, {type: "checkbox", name: "label", value: code});
    label.append(checkbox, name);
    document.querySelector("#labels").append(label);
    const option = node("option", name);
    option.value = code;
    filters.elements.label.append(option);
  }
  try {
    const saved = JSON.parse(localStorage.getItem(preferencesKey) || "{}");
    for (const key of ["rows", "columns", "label", "sort"]) {
      if (typeof saved[key] === "string") filters.elements[key].value = saved[key];
    }
    if (!filters.elements.sort.value || !filters.checkValidity()) filters.reset();
  } catch {
    filters.reset();
  }
  await refresh();
}

initialize().catch(report);
