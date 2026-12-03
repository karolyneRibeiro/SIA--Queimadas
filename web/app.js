(() => {
  "use strict";
  const apiBase = window.SIA_CONFIG?.apiBaseUrl || "http://127.0.0.1:8000";
  const labels = { atual: "Atual", desatualizado: "Desatualizado", indisponivel: "Dados indisponíveis" };
  const colors = { inpe: "#ff883f", nasa_viirs: "#6cb7ff" };
  const $ = (id) => document.getElementById(id);
  let points = [];
  let hasLoaded = false;
  let inFlight = false;
  let map;
  let layer;

  function dateLabel(value) {
    return value ? new Date(value).toLocaleString("pt-BR", { timeZone: "America/Sao_Paulo", dateStyle: "short", timeStyle: "short" }) + " (Brasília)" : "Sem coleta bem-sucedida";
  }

  function initMap() {
    if (!window.L) {
      $("map").textContent = "O mapa não carregou. Verifique sua conexão e tente atualizar a página.";
      return;
    }
    map = L.map("map", { preferCanvas: true }).setView([-15, -52], 4);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
      maxZoom: 18,
    }).addTo(map);
    layer = L.layerGroup().addTo(map);
  }

  function drawMap() {
    if (!layer) return;
    layer.clearLayers();
    const selected = $("source-filter").value;
    for (const point of points) {
      if (selected !== "all" && point.fonte !== selected) continue;
      if (!Number.isFinite(point.latitude) || !Number.isFinite(point.longitude)) continue;
      const marker = L.circleMarker([point.latitude, point.longitude], {
        radius: 5, color: colors[point.fonte] || "#fff", fillOpacity: .8, weight: 1,
      });
      const popup = document.createElement("div");
      popup.textContent = `${point.fonte === "inpe" ? "INPE" : "NASA VIIRS"} · ${point.satelite || "Satélite não informado"} · ${dateLabel(point.detectado_em_utc)}`;
      marker.bindPopup(popup);
      marker.addTo(layer);
    }
  }

  function renderSource(key, data) {
    const prefix = key === "inpe" ? "inpe" : "nasa";
    $(prefix + "-count").textContent = data?.estado === "indisponivel" ? "—" : (data?.total_pontos ?? 0).toLocaleString("pt-BR");
    $(prefix + "-status").textContent = labels[data?.estado] || "Dados indisponíveis";
    $(prefix + "-time").textContent = `${data?.recorte || ""} · ${dateLabel(data?.ultima_coleta_utc)}`;
  }

  function render(data, httpOk) {
    if (httpOk) {
      renderSource("inpe", data.fontes?.inpe);
      renderSource("nasa_viirs", data.fontes?.nasa_viirs);
      points = Array.isArray(data.pontos) ? data.pontos : [];
      hasLoaded = true;
      drawMap();
      const statuses = Object.values(data.fontes || {}).map((source) => source.estado);
      const partial = statuses.includes("indisponivel");
      const stale = statuses.includes("desatualizado");
      $("overall-status").textContent = partial ? "Dados parciais" : stale ? "Dados desatualizados" : "Dados atuais";
      $("overall-detail").textContent = partial ? "Uma fonte está indisponível; a outra continua visível." :
        stale ? "Exibindo a última coleta válida enquanto uma fonte é atualizada." :
        points.length ? "Observações disponíveis no mapa." : "Nenhum foco detectado no recorte consultado.";
      $("map-note").textContent = data.limitado ? "Marcadores amostrados; totais completos nos cards." : "Marcadores disponíveis no recorte consultado.";
    } else {
      if (hasLoaded) {
        $("inpe-status").textContent = "Desatualizado · última coleta válida";
        $("nasa-status").textContent = "Desatualizado · última coleta válida";
      } else {
        renderSource("inpe", data.fontes?.inpe);
        renderSource("nasa_viirs", data.fontes?.nasa_viirs);
      }
      $("overall-status").textContent = "Dados indisponíveis";
      $("overall-detail").textContent = "Não foi possível obter uma coleta válida. Tentaremos novamente; pontos anteriores foram mantidos.";
    }
    $("last-check").textContent = `Última consulta: ${dateLabel(data.consultado_em_utc)}`;
  }

  async function refresh() {
    if (inFlight) return;
    inFlight = true;
    $("refresh").disabled = true;
    try {
      const response = await fetch(`${apiBase}/api/v1/focos`, { cache: "no-store" });
      const data = await response.json();
      render(data, response.ok);
    } catch (_) {
      $("overall-status").textContent = "Dados indisponíveis";
      $("overall-detail").textContent = "Falha na conexão com a API. Os últimos pontos carregados permanecem no mapa.";
    } finally {
      inFlight = false;
      $("refresh").disabled = false;
    }
  }

  $("source-filter").addEventListener("change", drawMap);
  $("refresh").addEventListener("click", refresh);
  initMap();
  refresh();
  setInterval(refresh, 15 * 60 * 1000);
})();
