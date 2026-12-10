import { describe, expect, it, vi } from "vitest";
import { detectarAparelho, HOST_PRODUCAO, normalizarEtiqueta, registrarVisita } from "../publico/contador";

function janelaFalsa(href: string, opcoes: { referrer?: string; largura?: number; toque?: boolean; beacon?: boolean } = {}) {
  const url = new URL(href);
  const sendBeacon = vi.fn((_url: string, _dados?: Blob) => opcoes.beacon ?? true);
  const fetch = vi.fn(() => Promise.resolve(new Response(null, { status: 204 })));
  const replaceState = vi.fn();
  const janela = {
    location: { href, hostname: url.hostname } as Location,
    history: { state: null, replaceState } as unknown as History,
    navigator: { sendBeacon, maxTouchPoints: opcoes.toque ? 5 : 0 } as unknown as Navigator,
    document: { referrer: opcoes.referrer ?? "" } as Document,
    innerWidth: opcoes.largura ?? 1440,
    matchMedia: ((q: string) => ({ matches: q === "(pointer: coarse)" && Boolean(opcoes.toque) })) as unknown as Window["matchMedia"],
    fetch: fetch as unknown as Window["fetch"],
  };
  return { janela, sendBeacon, fetch, replaceState };
}

async function corpoEnviado(sendBeacon: ReturnType<typeof janelaFalsa>["sendBeacon"]) {
  const blob = sendBeacon.mock.calls[0][1] as Blob;
  // jsdom não tem Blob.text(); FileReader lê o mesmo conteúdo.
  const texto = await new Promise<string>((resolver) => {
    const leitor = new FileReader();
    leitor.onload = () => resolver(String(leitor.result));
    leitor.readAsText(blob);
  });
  expect(blob.type).toBe("text/plain;charset=utf-8");
  return JSON.parse(texto);
}

describe("contador de visitas (cliente)", () => {
  it("não envia nada fora do host de produção", () => {
    for (const href of ["http://127.0.0.1:4180/?origem=teste", "https://outro.pages.dev/", "https://x.remocao-pacientes-ba.pages.dev/"]) {
      const { janela, sendBeacon, fetch, replaceState } = janelaFalsa(href);
      registrarVisita(janela);
      expect(sendBeacon).not.toHaveBeenCalled();
      expect(fetch).not.toHaveBeenCalled();
      expect(replaceState).not.toHaveBeenCalled();
    }
  });

  it("envia {p,o,r,d} por sendBeacon, remove só origem e mantém ano", async () => {
    const { janela, sendBeacon, replaceState } = janelaFalsa(
      `https://${HOST_PRODUCAO}/?ano=2025&origem=LinkedIn-Post#mapa`,
      { referrer: "https://www.linkedin.com/feed/abc?x=1" },
    );
    registrarVisita(janela);
    expect(sendBeacon).toHaveBeenCalledTimes(1);
    expect(sendBeacon.mock.calls[0][0]).toBe("/api/visita");
    expect(await corpoEnviado(sendBeacon)).toEqual({ p: "/?ano=2025", o: "linkedin-post", r: "www.linkedin.com", d: "computador" });
    expect(replaceState).toHaveBeenCalledWith(null, "", "/?ano=2025#mapa");
  });

  it("não mexe na URL sem origem e ignora referrer do próprio site", async () => {
    const { janela, sendBeacon, replaceState } = janelaFalsa(`https://${HOST_PRODUCAO}/?aba=em-credenciamento`, {
      referrer: `https://${HOST_PRODUCAO}/`,
    });
    registrarVisita(janela);
    expect(await corpoEnviado(sendBeacon)).toMatchObject({ p: "/?aba=em-credenciamento", o: "", r: "" });
    expect(replaceState).not.toHaveBeenCalled();
  });

  it("usa fetch keepalive quando sendBeacon falha", () => {
    const { janela, fetch } = janelaFalsa(`https://${HOST_PRODUCAO}/`, { beacon: false });
    registrarVisita(janela);
    expect(fetch).toHaveBeenCalledWith("/api/visita", expect.objectContaining({ method: "POST", keepalive: true }));
  });

  it("falha em silêncio", () => {
    const { janela } = janelaFalsa(`https://${HOST_PRODUCAO}/`);
    (janela.navigator as unknown as { sendBeacon: () => never }).sendBeacon = () => {
      throw new Error("x");
    };
    expect(() => registrarVisita(janela)).not.toThrow();
  });

  it("normaliza a etiqueta", () => {
    expect(normalizarEtiqueta("  LinkedIn-Post ")).toBe("linkedin-post");
    expect(normalizarEtiqueta("com espaço")).toBe("");
    expect(normalizarEtiqueta("<script>")).toBe("");
    expect(normalizarEtiqueta("a".repeat(41))).toBe("");
    expect(normalizarEtiqueta(null)).toBe("");
  });

  it("detecta o aparelho pela largura e toque", () => {
    expect(detectarAparelho(janelaFalsa("https://a/", { largura: 390, toque: true }).janela)).toBe("celular");
    expect(detectarAparelho(janelaFalsa("https://a/", { largura: 820, toque: true }).janela)).toBe("tablet");
    expect(detectarAparelho(janelaFalsa("https://a/", { largura: 900 }).janela)).toBe("computador");
    expect(detectarAparelho(janelaFalsa("https://a/", { largura: 1440, toque: true }).janela)).toBe("computador");
  });
});
