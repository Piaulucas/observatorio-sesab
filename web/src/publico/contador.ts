// Contador próprio e anônimo de visitas: avisa a Pages Function /api/visita uma vez por carga da página.
// Só roda no domínio de produção (nunca em desenvolvimento, no admin ou nos testes). Não usa cookie nem ID.
// Corpo: {p: caminho com ano/aba, o: etiqueta ?origem=, r: host do referrer, d: aparelho}.
// Depois do envio, tira só o parâmetro `origem` da URL (mantém ano e aba). Qualquer falha é silenciosa.

export const HOST_PRODUCAO = "remocao-pacientes-ba.pages.dev";
const ETIQUETA = /^[a-z0-9-]{1,40}$/;

export type Aparelho = "celular" | "tablet" | "computador";

type Janela = Pick<Window, "location" | "history" | "navigator" | "document" | "innerWidth" | "matchMedia" | "fetch">;

export function normalizarEtiqueta(bruta: string | null | undefined): string {
  const e = (bruta ?? "").trim().toLowerCase();
  return ETIQUETA.test(e) ? e : "";
}

export function detectarAparelho(janela: Janela): Aparelho {
  const largura = janela.innerWidth;
  if (largura <= 640) return "celular";
  const toque =
    (typeof janela.matchMedia === "function" && janela.matchMedia("(pointer: coarse)").matches) ||
    (janela.navigator.maxTouchPoints ?? 0) > 0;
  return largura <= 1024 && toque ? "tablet" : "computador";
}

function hostReferrer(referrer: string, hostSite: string): string {
  if (!referrer) return "";
  try {
    const host = new URL(referrer).hostname.toLowerCase();
    return host === hostSite ? "" : host.slice(0, 100);
  } catch {
    return "";
  }
}

export function registrarVisita(janela: Janela = window): void {
  try {
    if (janela.location.hostname !== HOST_PRODUCAO) return;
    const url = new URL(janela.location.href);
    const etiqueta = normalizarEtiqueta(url.searchParams.get("origem"));
    const temOrigem = url.searchParams.has("origem");
    url.searchParams.delete("origem");
    const corpo = JSON.stringify({
      p: url.pathname + url.search,
      o: etiqueta,
      r: hostReferrer(janela.document.referrer, url.hostname),
      d: detectarAparelho(janela),
    });
    // text/plain evita a restrição de alguns navegadores a sendBeacon com Blob application/json; o servidor lê JSON.
    const enviado =
      typeof janela.navigator.sendBeacon === "function" &&
      janela.navigator.sendBeacon("/api/visita", new Blob([corpo], { type: "text/plain;charset=UTF-8" }));
    if (!enviado) {
      void janela
        .fetch("/api/visita", { method: "POST", body: corpo, keepalive: true, credentials: "omit" })
        .catch(() => undefined);
    }
    if (temOrigem) janela.history.replaceState(janela.history.state, "", url.pathname + url.search + url.hash);
  } catch {
    /* contador nunca atrapalha o painel */
  }
}
