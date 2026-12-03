(() => {
  "use strict";
  const apiBase = window.SIA_CONFIG?.apiBaseUrl || "http://127.0.0.1:8000";
  const labels = { atual: "Coleta recente", desatualizado: "Coleta desatualizada", indisponivel: "Dados indisponíveis" };
  const colors = { inpe: "#ff883f", nasa_viirs: "#6cb7ff" };
  const regions = ["Norte", "Nordeste", "Centro-Oeste", "Sudeste", "Sul"];
  const $ = (id) => document.getElementById(id);
  const numberLabel = (value) => Number(value || 0).toLocaleString("pt-BR");
  let points = [];
  let markers = new Map();
  let samplePage = 0;
  let lastData = null;
  let hasLoaded = false;
  let inFlight = false;
  let map;
  let layer;
  let places = [];
  let selectedPlace = null;
  let searchSeq = 0;
  let nearbySeq = 0;

  function dateLabel(value) {
    return value ? new Date(value).toLocaleString("pt-BR", { timeZone: "America/Sao_Paulo", dateStyle: "short", timeStyle: "short" }) + " (Brasília)" : "não informada";
  }

  function initMap() {
    if (!window.L) {
      $("map").textContent = "O mapa não carregou. Consulte a lista de pontos em texto abaixo.";
      return;
    }
    map = L.map("map", { preferCanvas: true }).setView([-15, -52], 4);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
      maxZoom: 18,
    }).addTo(map);
    layer = L.layerGroup().addTo(map);
  }

  function filteredPoints() {
    const selected = $("source-filter").value;
    return points.map((point, index) => ({ point, index }))
      .filter(({ point }) => selected === "all" || point.fonte === selected);
  }

  function drawMap() {
    if (layer) {
      layer.clearLayers();
      markers = new Map();
    }
    const visible = filteredPoints();
    for (const { point, index } of visible) {
      if (!Number.isFinite(point.latitude) || !Number.isFinite(point.longitude)) continue;
      if (!layer) continue;
      const marker = L.circleMarker([point.latitude, point.longitude], {
        radius: 5, color: colors[point.fonte] || "#fff", fillOpacity: .8, weight: 1,
      });
      const popup = document.createElement("div");
      popup.textContent = `${point.fonte === "inpe" ? "INPE" : "NASA VIIRS"} · ${point.satelite || "Satélite não informado"} · ${dateLabel(point.detectado_em_utc)}`;
      marker.bindPopup(popup);
      marker.addTo(layer);
      markers.set(index, marker);
    }
    renderSampleList();
    const selected = $("source-filter").value;
    const inpeShown = visible.filter(({ point }) => point.fonte === "inpe").length;
    const nasaShown = visible.filter(({ point }) => point.fonte === "nasa_viirs").length;
    const inpeTotal = numberLabel(lastData?.fontes?.inpe?.total_pontos);
    const nasaTotal = numberLabel(lastData?.fontes?.nasa_viirs?.total_pontos);
    $("map-note").textContent = selected === "inpe" ?
      `Amostra exibida: ${numberLabel(inpeShown)} de ${inpeTotal} INPE.` :
      selected === "nasa_viirs" ?
        `Amostra exibida: ${numberLabel(nasaShown)} de ${nasaTotal} NASA VIIRS.` :
        `Amostra exibida: ${numberLabel(inpeShown)} de ${inpeTotal} INPE e ${numberLabel(nasaShown)} de ${nasaTotal} NASA. Não é distribuição proporcional.`;
  }

  function renderSampleList() {
    const list = filteredPoints().sort((a, b) =>
      String(b.point.detectado_em_utc).localeCompare(String(a.point.detectado_em_utc)));
    const pages = Math.ceil(list.length / 20);
    samplePage = Math.min(samplePage, Math.max(0, pages - 1));
    $("sample-count").textContent = `${numberLabel(list.length)} ${list.length === 1 ? "ponto" : "pontos"} na amostra selecionada`;
    $("sample-page").textContent = `Página ${pages ? samplePage + 1 : 0} de ${pages}`;
    $("sample-prev").disabled = samplePage === 0;
    $("sample-next").disabled = samplePage + 1 >= pages;
    const container = $("sample-points");
    container.replaceChildren();
    if (!list.length) {
      const row = document.createElement("li");
      row.textContent = "Nenhum ponto na amostra atual.";
      container.append(row);
      return;
    }
    for (const { point, index } of list.slice(samplePage * 20, (samplePage + 1) * 20)) {
      const row = document.createElement("li");
      const description = document.createElement("span");
      description.textContent = `${point.fonte === "inpe" ? "INPE" : "NASA VIIRS"} · ${dateLabel(point.detectado_em_utc)} · ${point.satelite || "Satélite não informado"} · ${Number(point.latitude).toFixed(3)}, ${Number(point.longitude).toFixed(3)}`;
      row.append(description);
      if (markers.has(index)) {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = "Ver no mapa";
        button.addEventListener("click", () => {
          map.setView([point.latitude, point.longitude], Math.max(map.getZoom(), 7));
          markers.get(index).openPopup();
        });
        row.append(button);
      }
      container.append(row);
    }
  }

  function renderRegions() {
    const summary = lastData?.resumo_inpe;
    const period = $("regional-period").value;
    const values = period === "24" ? summary?.por_regiao_24h : summary?.por_regiao_7d;
    const total = period === "24" ? summary?.ultimas_24h : summary?.ultimos_7d;
    const container = $("regional-list");
    container.replaceChildren();
    if (!values) {
      $("regional-total").textContent = "Contagens regionais indisponíveis.";
      return;
    }
    $("regional-total").textContent = `${numberLabel(total)} ${total === 1 ? "detecção" : "detecções"} do INPE no Brasil no período selecionado; não são incêndios individuais.`;
    const highest = Math.max(1, ...regions.map((region) => values[region] || 0));
    for (const region of regions) {
      const row = document.createElement("li");
      const label = document.createElement("span");
      label.textContent = region;
      const bar = document.createElement("span");
      bar.className = "region-bar";
      bar.setAttribute("aria-hidden", "true");
      const fill = document.createElement("i");
      fill.style.width = `${(values[region] || 0) / highest * 100}%`;
      bar.append(fill);
      const count = document.createElement("strong");
      count.textContent = numberLabel(values[region]);
      row.append(label, bar, count);
      container.append(row);
    }
  }

  function markCachedData() {
    if (!hasLoaded) return;
    renderRegions();
    $("regional-total").textContent += " Valores da última consulta válida; podem estar desatualizados.";
    if (selectedPlace) $("place-status").textContent = "Fonte indisponível; resultados da busca anterior podem estar desatualizados.";
  }

  function renderSource(key, data) {
    const prefix = key === "inpe" ? "inpe" : "nasa";
    $(prefix + "-count").textContent = data?.estado === "indisponivel" ? "—" : numberLabel(data?.total_pontos);
    $(prefix + "-status").textContent = labels[data?.estado] || "Dados indisponíveis";
    $(prefix + "-time").textContent = `${data?.recorte || ""} · Coleta: ${dateLabel(data?.ultima_coleta_utc)}`;
    $(prefix + "-latest").textContent = `Última detecção no recorte: ${dateLabel(data?.ultima_deteccao_utc)}`;
  }

  function render(data, httpOk) {
    if (httpOk) {
      renderSource("inpe", data.fontes?.inpe);
      renderSource("nasa_viirs", data.fontes?.nasa_viirs);
      points = Array.isArray(data.pontos) ? data.pontos : [];
      lastData = data;
      hasLoaded = true;
      drawMap();
      renderRegions();
      const statuses = Object.values(data.fontes || {}).map((source) => source.estado);
      const partial = statuses.includes("indisponivel");
      const stale = statuses.includes("desatualizado");
      const updating = Object.values(data.fontes || {}).some((source) => source.atualizando);
      $("overall-status").textContent = partial ? "Dados parciais" : stale ? "Coleta desatualizada" : "Coletas recentes";
      $("overall-detail").textContent = partial ? "Uma fonte está indisponível; a outra continua visível." :
        stale ? `Exibindo a última coleta válida.${updating ? " Atualização em andamento." : " Nova tentativa será feita em breve."}` :
        points.length ? "Observações disponíveis no mapa e na lista em texto." : "Nenhum foco detectado no recorte consultado.";
      if (selectedPlace) lookupNearby();
    } else {
      if (hasLoaded) {
        $("inpe-status").textContent = "Coleta desatualizada · última válida";
        $("nasa-status").textContent = "Coleta desatualizada · última válida";
        markCachedData();
      } else {
        renderSource("inpe", data.fontes?.inpe);
        renderSource("nasa_viirs", data.fontes?.nasa_viirs);
        renderRegions();
        renderSampleList();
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
      markCachedData();
      if (!hasLoaded) {
        renderRegions();
        renderSampleList();
      }
    } finally {
      inFlight = false;
      $("refresh").disabled = false;
    }
  }

  async function lookupNearby() {
    if (!selectedPlace) return;
    const seq = ++nearbySeq;
    $("place-status").textContent = `Consultando o catálogo do INPE perto de ${selectedPlace.nome}...`;
    $("place-results").replaceChildren();
    const query = new URLSearchParams({
      latitude: String(selectedPlace.latitude), longitude: String(selectedPlace.longitude),
      raio_km: $("place-radius").value, periodo_h: $("place-period").value,
    });
    try {
      const response = await fetch(`${apiBase}/api/v1/proximos?${query}`, { cache: "no-store" });
      const data = await response.json();
      if (seq !== nearbySeq) return;
      if (!response.ok) throw new Error("Consulta indisponível.");
      const period = data.periodo_h === 24 ? "nas 24 horas" : "nos 7 dias";
      const stale = data.estado === "desatualizado" ? " Dados da última coleta válida, possivelmente desatualizados." : "";
      const distance = data.mais_proximo_km == null ? "" : ` Mais próxima: ${Number(data.mais_proximo_km).toLocaleString("pt-BR")} km.`;
      $("place-status").textContent = `${numberLabel(data.total)} ${data.total === 1 ? "detecção" : "detecções"} em até ${data.raio_km} km de ${selectedPlace.nome}, ${period} anteriores à coleta de ${dateLabel(data.referencia_utc)}.${stale}${distance}${data.total ? "" : " Não encontrar detecções não comprova ausência de fogo."}`;
      for (const detection of data.deteccoes) {
        const row = document.createElement("li");
        row.textContent = `${Number(detection.distancia_km).toLocaleString("pt-BR")} km · ${detection.estado} · ${dateLabel(detection.detectado_em_utc)} · ${detection.satelite || "Satélite não informado"}`;
        $("place-results").append(row);
      }
      if (data.limitado) {
        const row = document.createElement("li");
        row.textContent = "Mostrando as 20 detecções mais próximas; o total acima inclui todas no raio.";
        $("place-results").append(row);
      }
    } catch (_) {
      if (seq === nearbySeq) $("place-status").textContent = "Não foi possível consultar as detecções próximas. Tente novamente.";
    }
  }

  async function searchPlace(event) {
    event.preventDefault();
    const query = $("place-query").value.trim();
    if (query.length < 2) return;
    const seq = ++searchSeq;
    ++nearbySeq;
    selectedPlace = null;
    places = [];
    $("place-match-field").hidden = true;
    $("place-results").replaceChildren();
    $("place-status").textContent = "Buscando local...";
    $("place-search").disabled = true;
    try {
      const response = await fetch(`${apiBase}/api/v1/locais?${new URLSearchParams({ q: query })}`, { cache: "no-store" });
      const data = await response.json();
      if (seq !== searchSeq) return;
      if (!response.ok) throw new Error("Busca indisponível.");
      places = data.locais || [];
      if (!places.length) {
        $("place-status").textContent = "Local não encontrado. Tente outra cidade ou CEP.";
        return;
      }
      const select = $("place-match");
      select.replaceChildren();
      places.forEach((place, index) => {
        const option = document.createElement("option");
        option.value = String(index);
        option.textContent = place.nome;
        select.append(option);
      });
      $("place-match-field").hidden = places.length < 2;
      selectedPlace = places[0];
      lookupNearby();
    } catch (_) {
      if (seq === searchSeq) $("place-status").textContent = "Não foi possível buscar o local. Tente novamente.";
    } finally {
      if (seq === searchSeq) $("place-search").disabled = false;
    }
  }

  $("source-filter").addEventListener("change", () => { samplePage = 0; drawMap(); });
  $("sample-prev").addEventListener("click", () => { samplePage--; renderSampleList(); });
  $("sample-next").addEventListener("click", () => { samplePage++; renderSampleList(); });
  $("regional-period").addEventListener("change", renderRegions);
  $("place-form").addEventListener("submit", searchPlace);
  $("place-match").addEventListener("change", () => {
    selectedPlace = places[Number($("place-match").value)];
    lookupNearby();
  });
  $("place-radius").addEventListener("change", lookupNearby);
  $("place-period").addEventListener("change", lookupNearby);
  $("refresh").addEventListener("click", refresh);
  initMap();
  refresh();
  setInterval(refresh, 15 * 60 * 1000);
})();
