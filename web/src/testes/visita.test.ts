import { describe, expect, it, vi } from "vitest";
import { normalizarCaminho, normalizarReferrer, onRequestPost, type Contexto, type DadosCf } from "../../functions/api/visita";

const SITE = "https://remocao-pacientes-ba.pages.dev";
const UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Safari/604.1";
const CF: DadosCf = { country: "BR", regionCode: "BA", region: "Bahia", city: "Salvador" };

function contexto(corpo: unknown, opcoes: { headers?: Record<string, string>; cf?: DadosCf; semBinding?: boolean } = {}) {
  const writeDataPoint = vi.fn();
  const texto = typeof corpo === "string" ? corpo : JSON.stringify(corpo);
  const request = Object.assign(
    new Request(`${SITE}/api/visita`, {
      method: "POST",
      body: texto,
      headers: { Origin: SITE, "User-Agent": UA, "Content-Type": "text/plain;charset=UTF-8", ...opcoes.headers },
    }),
    { cf: opcoes.cf ?? CF },
  );
  const ctx: Contexto = { request, env: opcoes.semBinding ? {} : { VISITAS: { writeDataPoint } } };
  return { ctx, writeDataPoint };
}

describe("Pages Function /api/visita", () => {
  it("grava o data point com os blobs no layout combinado e responde 204", async () => {
    const { ctx, writeDataPoint } = contexto({ p: "/?ano=2025&origem=x&foo=1", o: "LinkedIn-Post", r: "www.linkedin.com", d: "celular" });
    const resposta = await onRequestPost(ctx);
    expect(resposta.status).toBe(204);
    expect(writeDataPoint).toHaveBeenCalledWith({
      indexes: ["v1"],
      blobs: ["/?ano=2025", "linkedin-post", "www.linkedin.com", "BR", "BA", "Bahia", "Salvador", "celular"],
      doubles: [1],
    });
  });

  it("valida e zera campos inválidos, sem gravar IP nem UA", async () => {
    const { ctx, writeDataPoint } = contexto(
      { p: "/admin/?aba=<x>&ano=99", o: "não vale", r: "remocao-pacientes-ba.pages.dev", d: "geladeira" },
      { cf: { country: "Brasil", regionCode: "BA", region: "Ba\u0000hia", city: "x".repeat(150) }, headers: { "CF-Connecting-IP": "203.0.113.9" } },
    );
    expect((await onRequestPost(ctx)).status).toBe(204);
    const { blobs } = writeDataPoint.mock.calls[0][0];
    expect(blobs).toEqual(["/", "", "", "", "BA", "Bahia", "x".repeat(100), ""]);
    expect(JSON.stringify(writeDataPoint.mock.calls)).not.toMatch(/203\.0\.113\.9|iPhone/);
  });

  it("ignora robô óbvio e pedido sem user-agent", async () => {
    for (const ua of ["Googlebot/2.1", "facebookexternalhit preview", "HeadlessChrome/120", ""]) {
      const { ctx, writeDataPoint } = contexto({ p: "/" }, { headers: { "User-Agent": ua } });
      expect((await onRequestPost(ctx)).status).toBe(204);
      expect(writeDataPoint).not.toHaveBeenCalled();
    }
  });

  it("sem binding VISITAS responde 204 sem gravar", async () => {
    const { ctx } = contexto({ p: "/" }, { semBinding: true });
    expect((await onRequestPost(ctx)).status).toBe(204);
  });

  it("recusa outra origem e corpo grande", async () => {
    const fora = contexto({ p: "/" }, { headers: { Origin: "https://malicioso.example" } });
    expect((await onRequestPost(fora.ctx)).status).toBe(403);
    expect(fora.writeDataPoint).not.toHaveBeenCalled();
    const cruzado = contexto({ p: "/" }, { headers: { "Sec-Fetch-Site": "cross-site" } });
    expect((await onRequestPost(cruzado.ctx)).status).toBe(403);
    const grande = contexto({ p: "/", o: "a".repeat(2000) });
    expect((await onRequestPost(grande.ctx)).status).toBe(413);
    expect(grande.writeDataPoint).not.toHaveBeenCalled();
  });

  it("aceita pedido sem Origin e descarta JSON inválido", async () => {
    const semOrigin = contexto({ p: "/" }, { headers: { Origin: "" } });
    semOrigin.ctx.request.headers.delete("Origin");
    expect((await onRequestPost(semOrigin.ctx)).status).toBe(204);
    expect(semOrigin.writeDataPoint).toHaveBeenCalledTimes(1);
    for (const ruim of ["não é json", "[1,2]", "null"]) {
      const { ctx, writeDataPoint } = contexto(ruim);
      expect((await onRequestPost(ctx)).status).toBe(204);
      expect(writeDataPoint).not.toHaveBeenCalled();
    }
  });

  it("normaliza caminho e referrer", () => {
    expect(normalizarCaminho("/?aba=EM-CREDENCIAMENTO&ano=2026")).toBe("/?ano=2026&aba=em-credenciamento");
    expect(normalizarCaminho(42)).toBe("/");
    expect(normalizarReferrer("https://L.Instagram.com/x", "remocao-pacientes-ba.pages.dev")).toBe("l.instagram.com");
    expect(normalizarReferrer("host com espaço", "remocao-pacientes-ba.pages.dev")).toBe("");
  });
});
