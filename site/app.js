const labels = {
  operational: {
    badge: "Operacional",
    title: "Todos os sistemas estão operacionais",
    detail: "O site da UFC Quixadá respondeu normalmente na última verificação.",
  },
  degraded: {
    badge: "Atenção",
    title: "O serviço apresenta instabilidade",
    detail: "O site respondeu, mas há alerta de latência ou certificado SSL.",
  },
  outage: {
    badge: "Indisponível",
    title: "O serviço está indisponível",
    detail: "O site da UFC Quixadá não respondeu corretamente na última verificação.",
  },
};

const formatDate = (value) => {
  if (!value) return "--";
  return new Intl.DateTimeFormat("pt-BR", {
    dateStyle: "short",
    timeStyle: "short",
    timeZone: "America/Fortaleza",
  }).format(new Date(value));
};

const setText = (id, value) => {
  document.getElementById(id).textContent = value;
};

function renderStatus(service, generatedAt) {
  const hasSslWarning =
    service.available && service.ssl.enabled && service.ssl.valid === false;
  const copy = hasSslWarning
    ? {
        badge: "Alerta SSL",
        title: "Site online com alerta no certificado",
        detail: "O site respondeu, mas a cadeia do certificado SSL não pôde ser validada.",
      }
    : labels[service.status] || labels.outage;
  const label = document.getElementById("status-label");
  label.className = `status-label ${service.status}`;
  label.lastChild.textContent = copy.badge;

  setText("status-title", copy.title);
  setText("status-detail", service.error || copy.detail);
  setText("last-check", formatDate(service.checked_at));
  setText("generated-at", `Dados gerados em ${formatDate(generatedAt)}`);

  const serviceLink = document.getElementById("service-link");
  serviceLink.href = service.url;
}

function renderMetrics(service) {
  const uptime = service.uptime_percent;
  setText("uptime", uptime === null ? "--" : `${uptime.toFixed(2)}%`);
  setText(
    "check-count",
    service.total_checks === 1
      ? "1 medição"
      : `${service.total_checks} medições`,
  );
  setText("latency", `${service.latency_ms} ms`);
  setText("http-status", service.http_status || "Falha");
  setText(
    "final-url",
    service.final_url ? new URL(service.final_url).hostname : "Sem resposta",
  );

  if (!service.ssl.enabled) {
    setText("ssl-days", "Não utilizado");
    setText("ssl-expiry", "Conexão sem HTTPS");
  } else if (!service.ssl.valid) {
    setText("ssl-days", "Inválido");
    setText("ssl-expiry", service.ssl.error || "Falha na validação");
  } else {
    setText("ssl-days", `${service.ssl.days_remaining} dias`);
    setText("ssl-expiry", `Expira em ${formatDate(service.ssl.expires_at)}`);
  }

  const incidents = service.incident_count;
  setText(
    "incident-count",
    incidents === 0
      ? "Nenhum incidente registrado"
      : incidents === 1
        ? "1 incidente registrado"
        : `${incidents} incidentes registrados`,
  );
}

function renderChart(history) {
  const chart = document.getElementById("latency-chart");
  chart.replaceChildren();
  const records = history.slice(0, 24).reverse();

  if (!records.length) {
    const empty = document.createElement("span");
    empty.className = "chart-empty";
    empty.textContent = "O gráfico aparecerá após a primeira verificação.";
    chart.appendChild(empty);
    return;
  }

  const maximum = Math.max(2000, ...records.map((item) => item.latency_ms || 0));
  const average = Math.round(
    records.reduce((total, item) => total + (item.latency_ms || 0), 0) /
      records.length,
  );
  setText("latency-summary", `Média recente: ${average} ms`);

  records.forEach((record) => {
    const bar = document.createElement("span");
    bar.className = `latency-bar ${record.status}`;
    bar.style.height = `${Math.max(4, ((record.latency_ms || 0) / maximum) * 100)}%`;
    bar.title = `${formatDate(record.checked_at)}: ${record.latency_ms} ms`;
    chart.appendChild(bar);
  });
}

function renderChecks(history) {
  const body = document.getElementById("checks-body");
  body.replaceChildren();

  if (!history.length) {
    const row = document.createElement("tr");
    const cell = document.createElement("td");
    cell.colSpan = 5;
    cell.className = "empty-state";
    cell.textContent = "Nenhuma verificação disponível.";
    row.appendChild(cell);
    body.appendChild(row);
    return;
  }

  history.slice(0, 10).forEach((record) => {
    const row = document.createElement("tr");
    const values = [
      formatDate(record.checked_at),
      labels[record.status]?.badge || "Falha",
      record.http_status || "--",
      `${record.latency_ms} ms`,
      record.ssl_valid ? "Válido" : "Falha",
    ];

    values.forEach((value, index) => {
      const cell = document.createElement("td");
      if (index === 1) {
        const status = document.createElement("span");
        status.className = `table-status ${record.status}`;
        status.textContent = value;
        cell.appendChild(status);
      } else {
        cell.textContent = value;
      }
      row.appendChild(cell);
    });
    body.appendChild(row);
  });
}

function renderError() {
  const label = document.getElementById("status-label");
  label.className = "status-label error";
  label.lastChild.textContent = "Sem dados";
  setText("status-title", "Não foi possível carregar o monitor");
  setText("status-detail", "A última atualização não está disponível. Tente novamente em alguns minutos.");
}

async function loadStatus() {
  try {
    const response = await fetch(`status.json?t=${Date.now()}`, { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const data = await response.json();
    const service = data.services[0];
    const history = data.history.filter((item) => item.service_id === service.id);

    renderStatus(service, data.generated_at);
    renderMetrics(service);
    renderChart(history);
    renderChecks(history);
  } catch (error) {
    renderError();
  }
}

loadStatus();
window.setInterval(loadStatus, 60000);
