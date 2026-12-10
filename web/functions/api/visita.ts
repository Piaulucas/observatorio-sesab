// Pages Function: contador próprio e anônimo de visitas do painel público.
// Recebe {p, o, r, d} da página (web/src/publico/contador.ts), valida tudo e grava um data point no
// Workers Analytics Engine (binding VISITAS, dataset remocao_pacientes_ba_visitas).
// Nunca grava IP, user-agent, cookie nem identificador de pessoa. Sempre responde 204 (falha silenciosa),
// exceto para pedidos de fora do site (403) ou grandes demais (413).
//
// Layout do data point (contrato com api/admin/metricas.py):
//   indexes: ["v1"]
//   blobs:   [caminho, etiqueta de origem, host do referrer, país, código do estado, nome do estado, cidade, aparelho]
//   doubles: [1]
// Contagem correta no SQL: SUM(_sample_interval).

// Tipos mínimos locais (evita depender de @cloudflare/workers-types só para isto).
export interface DataPoint {
  indexes?: string[];
  blobs?: string[];
  doubles?: number[];
}
export interface ConjuntoAnalytics {
  writeDataPoint(ponto: DataPoint): void;
}
export interface Ambiente {
  VISITAS?: ConjuntoAnalytics;
}
export interface DadosCf {
  country?: string;
  regionCode?: string;
  region?: string;
  city?: string;
}
export interface Contexto {
  request: Request & { cf?: DadosCf };
  env: Ambiente;
}

export const LIMITE_CORPO = 1024;
const APARELHOS = new Set(["celular", "computador", "tablet"]);
const ROBO = /bot|crawler|spider|preview|headless/i;
const ETIQUETA = /^[a-z0-9-]{1,40}$/;
const HOST = /^[a-z0-9.-]{1,100}$/;
const ABA = /^[a-z0-9-]{1,40}$/;
const ANO = /^20\d{2}$/;

const vazio = () => new Response(null, { status: 204, headers: { "Cache-Control": "no-store" } });

/** Texto livre vindo do Cloudflare (estado, cidade): sem caracteres de controle, máx. 100. */
function textoCf(v: unknown, padrao?: RegExp): string {
  if (typeof v !== "string") return "";
  const limpo = v.replace(/[\u0000-\u001f\u007f]/g, "").trim().slice(0, 100);
  return padrao && !padrao.test(limpo) ? "" : limpo;
}

/** Caminho normalizado: só "/" com, no máximo, ?ano=AAAA e/ou ?aba=slug (nessa ordem). */
export function normalizarCaminho(p: unknown): string {
  if (typeof p !== "string" || p.length > 300) return "/";
  let url: URL;
  try {
    url = new URL(p, "https://exemplo.invalid");
  } catch {
    return "/";
  }
  const saida = new URLSearchParams();
  const ano = url.searchParams.get("ano");
  const aba = url.searchParams.get("aba")?.toLowerCase();
  if (ano && ANO.test(ano)) saida.set("ano", ano);
  if (aba && ABA.test(aba)) saida.set("aba", aba);
  const busca = saida.toString();
  return busca ? `/?${busca}` : "/";
}

export function normalizarEtiqueta(o: unknown): string {
  if (typeof o !== "string") return "";
  const e = o.trim().toLowerCase();
  return ETIQUETA.test(e) ? e : "";
}

/** Só o host do referrer, minúsculo; "" se vazio, inválido ou o próprio site. */
export function normalizarReferrer(r: unknown, hostSite: string): string {
  if (typeof r !== "string" || !r) return "";
  let host = r.trim().toLowerCase();
  if (host.includes("/")) {
    try {
      host = new URL(host).hostname;
    } catch {
      return "";
    }
  }
  host = host.replace(/^www\./, "") === hostSite.replace(/^www\./, "") ? "" : host;
  return HOST.test(host) ? host : "";
}

export async function onRequestPost(contexto: Contexto): Promise<Response> {
  const { request, env } = contexto;
  const url = new URL(request.url);

  // Só a própria página: navegadores sempre mandam Origin em POST (inclusive sendBeacon); sem ele, não conta.
  const origem = request.headers.get("Origin");
  if (origem === null) return vazio();
  {
    let hostOrigem = "";
    try {
      hostOrigem = new URL(origem).host;
    } catch {
      /* Origin inválido */
    }
    if (hostOrigem !== url.host) return new Response(null, { status: 403 });
  }
  const sitio = request.headers.get("Sec-Fetch-Site");
  if (sitio !== null && sitio !== "same-origin") return new Response(null, { status: 403 });

  const declarado = Number(request.headers.get("Content-Length") ?? "0");
  if (declarado > LIMITE_CORPO) return new Response(null, { status: 413 });

  // Robô óbvio (ou sem user-agent): não conta. O UA é lido só para isto e nunca é gravado.
  const ua = request.headers.get("User-Agent") ?? "";
  if (!ua || ROBO.test(ua)) return vazio();

  if (!env.VISITAS) return vazio();

  let corpo: Record<string, unknown>;
  try {
    // Lê no máximo LIMITE_CORPO bytes, mesmo sem Content-Length (envio em partes).
    const leitor = request.body?.getReader();
    const partes: Uint8Array[] = [];
    let total = 0;
    while (leitor) {
      const { done, value } = await leitor.read();
      if (done) break;
      total += value.byteLength;
      if (total > LIMITE_CORPO) { await leitor.cancel(); return new Response(null, { status: 413 }); }
      partes.push(value);
    }
    const bytes = new Uint8Array(total);
    let pos = 0;
    for (const parte of partes) { bytes.set(parte, pos); pos += parte.byteLength; }
    const texto = new TextDecoder().decode(bytes);
    const lido: unknown = JSON.parse(texto);
    if (!lido || typeof lido !== "object" || Array.isArray(lido)) return vazio();
    corpo = lido as Record<string, unknown>;
  } catch {
    return vazio();
  }

  const cf = request.cf ?? {};
  const aparelho = typeof corpo.d === "string" && APARELHOS.has(corpo.d) ? corpo.d : "";
  try {
    env.VISITAS.writeDataPoint({
      indexes: ["v1"],
      blobs: [
        normalizarCaminho(corpo.p),
        normalizarEtiqueta(corpo.o),
        normalizarReferrer(corpo.r, url.hostname),
        textoCf(cf.country, /^[A-Z]{2}$/),
        textoCf(cf.regionCode, /^[A-Z0-9]{1,3}$/),
        textoCf(cf.region),
        textoCf(cf.city),
        aparelho,
      ],
      doubles: [1],
    });
  } catch {
    /* falha silenciosa: contador nunca derruba a página */
  }
  return vazio();
}
