(() => {
  "use strict";

  const steps = [
    {
      title: "Fontes e situação da consulta",
      description: "Mostre os totais do INPE e da NASA VIIRS, o horário da coleta e o estado de cada fonte. São detecções de satélite, não incêndios confirmados.",
      targets: [".summary"],
    },
    {
      title: "Regiões e busca por local",
      description: "Alterne entre 24 horas e 7 dias nas regiões. Em seguida, busque uma cidade ou CEP e ajuste distância e período. O CEP usa o centro da cidade; a busca não usa GPS.",
      targets: [".regional", ".place-card"],
    },
    {
      title: "Mapa e amostra de pontos",
      description: "Filtre INPE ou NASA VIIRS e abra um ponto no mapa pela lista em texto. O mapa exibe apenas uma amostra; os totais acima representam a consulta completa.",
      targets: [".map-card"],
    },
  ];
  const $ = (id) => document.getElementById(id);
  let activeStep = -1;

  function showStep(index) {
    document.querySelectorAll(".demo-target").forEach((element) => element.classList.remove("demo-target"));
    activeStep = index;
    const completed = index === steps.length;
    const step = steps[index];
    $("demo-guide").hidden = false;
    $("demo-progress").textContent = completed ? "Próxima parte · painel local" : `Etapa ${index + 1} de 9 · site público`;
    $("demo-title").textContent = completed ? "Continue no painel local" : step.title;
    $("demo-description").textContent = completed
      ? "Abra o painel local no computador da apresentação e clique em ‘Demonstração’. O roteiro continua na etapa 4. O site público não acessa os controles privados do painel."
      : step.description;
    $("demo-back").disabled = index === 0;
    $("demo-next").hidden = completed;
    $("demo-next").textContent = index === steps.length - 1 ? "Continuar no painel" : "Próximo";
    if (!completed) {
      for (const selector of step.targets) document.querySelector(selector)?.classList.add("demo-target");
      document.querySelector(step.targets[0])?.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }

  function closeDemo() {
    document.querySelectorAll(".demo-target").forEach((element) => element.classList.remove("demo-target"));
    $("demo-guide").hidden = true;
    activeStep = -1;
    $("demo-start").focus();
  }

  $("demo-start").addEventListener("click", () => showStep(0));
  $("demo-back").addEventListener("click", () => showStep(activeStep - 1));
  $("demo-next").addEventListener("click", () => showStep(activeStep + 1));
  $("demo-close").addEventListener("click", closeDemo);
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && activeStep >= 0) closeDemo();
  });
})();
