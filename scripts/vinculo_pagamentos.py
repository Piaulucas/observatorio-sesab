"""Regras de vínculo entre pagamentos FIPLAN e termos de adesão do Credenciamento 002/2013.

Módulo sem acesso ao banco: recebe as regras já carregadas e classifica cada linha da fonte.
Usado por 07_importar_pagamentos_vinculados.py e pelos testes em tests/.

Princípios:
- cada CNPJ completo é uma base; o vínculo é sempre (CNPJ completo, número do termo);
- o número oficial do termo e o número usado pelo FIPLAN (alias) ficam separados:
  o alias só vale para o CNPJ em que foi registrado (termos_identificadores.tipo = 'numero_fiplan');
- nada que dependa de confirmação no SEI é importado automaticamente;
- na dúvida, a linha vai para quarentena, e nunca para o banco.
"""
from __future__ import annotations

import csv
import datetime as dt
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

# Colunas (base 0) de VW_PAINEL_PAGAMENTO_NOTA_ORDEM_BANCARIA[_HISTORICO].csv
COL = {
    "liquidacao": 0,      # Nº da Liquidação
    "credor": 2,          # Recebedor do pag principal
    "cnpj": 4,            # CPF/CNPJ Credor do Pagamento Principal
    "numero": 8,          # Nº do Pagamento
    "orgao": 13,          # Sigla do Órgão
    "tipo": 32,           # Tipo de Pagamento
    "data": 34,           # Data do Pagamento (dd/mm/aaaa)
    "valor": 35,          # Valor do Pagamento (vírgula decimal)
    "processo": 37,       # Nº do Processo de Licitação/Inexigibilidade/Dispensa (termo ou credenciamento)
    "instrumento": 39,    # num_instrumento_formatado
    "efetivado": 43,      # Pagamento Efetivado
}
CABECALHO_ESPERADO = {
    4: "CPF/CNPJ Credor do Pagamento Principal",
    8: "Nº do Pagamento",
    13: "Sigla do Órgão",
    32: "Tipo de Pagamento",
    34: "Data do Pagamento",
    35: "Valor do Pagamento",
    37: "Nº do Processo de Licitação/Inexigibilidade/Dispensa",
    39: "num_instrumento_formatado",
    43: "Pagamento Efetivado",
}

# Classes que podem ser importadas (nome = criterio_vinculo gravado no banco)
CRIT_CREDENCIAMENTO = "processo_credenciamento_002_2013"
CRIT_TERMO = "processo_fiplan_igual_termo_confirmado_do_cnpj"
CRIT_ALIAS_PREFIXO = "alias_fiplan"
IMPORTAVEIS_PREFIXOS = (CRIT_CREDENCIAMENTO, CRIT_TERMO, CRIT_ALIAS_PREFIXO)

# Classes que nunca são importadas automaticamente
PENDENTE_SEI = "pendente_sei"                      # pendência registrada ou termo depende_sei / indício
EXCLUIDO = "excluido_outro_credenciamento"         # ex.: 001/2018
SEM_VINCULO = "sem_vinculo_002_2013"               # CNPJ cadastrado, processo não corresponde a termo
CNPJ_NAO_CADASTRADO = "cnpj_nao_cadastrado"        # processo 002/2013, mas CNPJ fora de bases_credenciadas
INSTRUMENTO_DIVERGENTE = "quarentena_instrumento_divergente"
INSTRUMENTO_NAO_REGISTRADO = "quarentena_instrumento_nao_registrado"
ANTERIOR_AO_TERMO = "quarentena_anterior_ao_termo"
AMBIGUO = "quarentena_ambiguo"
DADOS_INVALIDOS = "quarentena_dados_invalidos"


def eh_importavel(classe: str) -> bool:
    return classe.startswith(IMPORTAVEIS_PREFIXOS)


# ---------------------------------------------------------------- normalização
_RE_TERMO = re.compile(r"^\s*0*(\d+)\s*/\s*(\d{4})\s*$")
_RE_VALOR_BR = re.compile(r"^-?(\d{1,3}(\.\d{3})+|\d+)(,\d{1,2})?$")
_RE_CNPJ = re.compile(r"^\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}$")


def canon_termo(numero: str | None) -> tuple[int, int] | None:
    """'035/2020', '35/2020' e ' 035 / 2020 ' -> (35, 2020). Outros formatos -> None."""
    if not numero:
        return None
    m = _RE_TERMO.match(numero)
    return (int(m.group(1)), int(m.group(2))) if m else None


def ler_valor(txt: str) -> Decimal:
    """'23329,00' ou '23.329,00' -> Decimal('23329.00'). Formato inesperado -> ValueError."""
    t = (txt or "").strip()
    if not _RE_VALOR_BR.match(t):
        raise ValueError(f"valor em formato inesperado: {txt!r}")
    try:
        return Decimal(t.replace(".", "").replace(",", "."))
    except InvalidOperation as e:  # pragma: no cover - a regex já barra
        raise ValueError(f"valor ilegível: {txt!r}") from e


def ler_data(txt: str) -> dt.date:
    return dt.datetime.strptime((txt or "").strip(), "%d/%m/%Y").date()


def cnpj_valido(cnpj: str) -> bool:
    if not _RE_CNPJ.match(cnpj or ""):
        return False
    d = [int(c) for c in re.sub(r"\D", "", cnpj)]
    if len(set(d)) == 1:
        return False
    for n in (12, 13):
        pesos = list(range(n - 7, 1, -1)) + list(range(9, 1, -1))
        s = sum(a * b for a, b in zip(d[:n], pesos))
        if d[n] != (0 if s % 11 < 2 else 11 - s % 11):
            return False
    return True


# ---------------------------------------------------------------- regras
@dataclass(frozen=True)
class Termo:
    id: int
    cnpj: str
    numero: str                       # número oficial (publicado/retificado)
    status: str                       # status_documental
    depende_sei: bool
    data_publicacao: dt.date | None
    aliases_fiplan: frozenset[str] = frozenset()   # termos_identificadores.numero_fiplan
    instrumentos: frozenset[str] = frozenset()     # termos_identificadores.instrumento_fiplan

    @property
    def confirmado(self) -> bool:
        return self.status == "confirmado_documentalmente" and not self.depende_sei


@dataclass
class Regras:
    bases: frozenset[str]
    termos: list[Termo]
    pendencias_sei: dict[tuple[str, tuple[int, int]], str]   # (cnpj, termo canônico) -> motivo
    excluidos: list[tuple[re.Pattern, str]]
    processo_credenciamento: str = "002/2013"
    filtro: dict = field(default_factory=lambda: {"orgao": "SESAB", "tipo_pagamento": "PAGAMENTO PRINCIPAL",
                                                  "pagamento_efetivado": "Sim"})
    # índices montados em __post_init__
    por_oficial: dict = field(init=False)
    por_alias: dict = field(init=False)

    def __post_init__(self):
        self.por_oficial, self.por_alias = {}, {}
        for t in self.termos:
            k = (t.cnpj, canon_termo(t.numero))
            if k[1] is None:
                raise ValueError(f"número de termo fora do padrão: {t.numero!r} (id {t.id})")
            if k in self.por_oficial:
                raise ValueError(f"dois termos com o mesmo número canônico para {t.cnpj}: {t.numero}")
            self.por_oficial[k] = t
        for t in self.termos:
            for a in t.aliases_fiplan:
                k = (t.cnpj, canon_termo(a))
                if k[1] is None:
                    raise ValueError(f"alias FIPLAN fora do padrão: {a!r} (termo {t.id})")
                if k in self.por_alias and self.por_alias[k] is not t:
                    raise ValueError(f"alias {a} de {t.cnpj} aponta para dois termos")
                self.por_alias[k] = t
        inst = {}
        for t in self.termos:
            for i in t.instrumentos:
                if i in inst and inst[i] is not t:
                    raise ValueError(f"instrumento FIPLAN {i} registrado em dois termos ({inst[i].id} e {t.id})")
                inst[i] = t


def regras_de_arquivo_e_banco(caminho_json: Path, bases: Iterable[str], termos: Iterable[Termo]) -> Regras:
    import json
    cfg = json.loads(Path(caminho_json).read_text(encoding="utf-8"))
    pend = {}
    for p in cfg["pendencias_sei"]:
        c = canon_termo(p["processo_fiplan"])
        if c is None:
            raise ValueError(f"pendência com processo fora do padrão: {p}")
        pend[(p["cnpj"], c)] = p["motivo"]
    excl = [(re.compile(e["regex"]), e["motivo"]) for e in cfg["processos_excluidos"]]
    return Regras(bases=frozenset(bases), termos=list(termos), pendencias_sei=pend, excluidos=excl,
                  processo_credenciamento=cfg["processo_credenciamento"], filtro=cfg["filtro_fonte"])


# ---------------------------------------------------------------- leitura da fonte
@dataclass
class Linha:
    origem: str          # 'atual' | 'historico' (= pagamentos.arquivo_origem)
    numero: str
    cnpj: str
    data_txt: str
    valor_txt: str
    processo: str
    instrumento: str
    credor: str = ""
    data: dt.date | None = None
    valor: Decimal | None = None

    @property
    def chave(self) -> tuple[str, str]:
        return (self.origem, self.numero)


def conferir_cabecalho(cab: list[str], arquivo: Path) -> None:
    cab = [c.lstrip("﻿").strip().strip('"') for c in cab]
    for i, nome in CABECALHO_ESPERADO.items():
        if i >= len(cab) or cab[i] != nome:
            raise ValueError(f"{arquivo}: coluna {i} deveria ser {nome!r}, veio {cab[i] if i < len(cab) else None!r}")


def ler_fonte(origem: str, caminho: Path, regras: Regras) -> Iterator[Linha]:
    """Lê o CSV público e devolve só as linhas do filtro (órgão, tipo principal, efetivado)."""
    f = regras.filtro
    with open(caminho, encoding="utf-8-sig", newline="") as fh:
        r = csv.reader(fh, delimiter=";")
        conferir_cabecalho(next(r), caminho)
        for x in r:
            if (x[COL["orgao"]] != f["orgao"] or x[COL["tipo"]] != f["tipo_pagamento"]
                    or x[COL["efetivado"]] != f["pagamento_efetivado"]):
                continue
            yield Linha(origem=origem, numero=x[COL["numero"]], cnpj=x[COL["cnpj"]], data_txt=x[COL["data"]],
                        valor_txt=x[COL["valor"]], processo=x[COL["processo"]], instrumento=x[COL["instrumento"]],
                        credor=x[COL["credor"]])


# ---------------------------------------------------------------- classificação
@dataclass
class Resultado:
    classe: str
    termo: Termo | None = None
    motivo: str = ""


def classificar(p: Linha, regras: Regras) -> Resultado:
    """Classifica uma linha já filtrada. Preenche p.data e p.valor quando legíveis."""
    problemas = []
    if not cnpj_valido(p.cnpj):
        problemas.append("CNPJ inválido")
    try:
        p.valor = ler_valor(p.valor_txt)
        if p.valor <= 0:
            problemas.append("valor não positivo")
    except ValueError as e:
        problemas.append(str(e))
    try:
        p.data = ler_data(p.data_txt)
        if not (dt.date(2013, 1, 1) <= p.data <= dt.date.today()):
            problemas.append("data fora do intervalo 2013–hoje")
    except ValueError:
        problemas.append(f"data ilegível: {p.data_txt!r}")
    if not p.numero.strip():
        problemas.append("número de pagamento vazio")

    proc = p.processo.strip()
    c = canon_termo(proc)

    # 1) processo = número do credenciamento (regra histórica): exige CNPJ cadastrado.
    if proc == regras.processo_credenciamento:
        if p.cnpj not in regras.bases:
            return Resultado(CNPJ_NAO_CADASTRADO, None, "processo 002/2013 com CNPJ fora de bases_credenciadas")
        if problemas:
            return Resultado(DADOS_INVALIDOS, None, "; ".join(problemas))
        return Resultado(CRIT_CREDENCIAMENTO)

    if p.cnpj not in regras.bases:
        return Resultado(CNPJ_NAO_CADASTRADO, None, "CNPJ fora de bases_credenciadas")

    # 2) pendência registrada no SEI (antes de qualquer outra regra)
    if c and (p.cnpj, c) in regras.pendencias_sei:
        return Resultado(PENDENTE_SEI, None, regras.pendencias_sei[(p.cnpj, c)])

    oficial = regras.por_oficial.get((p.cnpj, c)) if c else None
    alias = regras.por_alias.get((p.cnpj, c)) if c else None
    excluido = next((m for rx, m in regras.excluidos if rx.match(proc)), None)

    if oficial and alias and oficial is not alias:
        return Resultado(AMBIGUO, None, f"{proc} é número oficial do termo {oficial.id} e alias do termo {alias.id}")
    termo = oficial or alias
    if termo and excluido:
        return Resultado(AMBIGUO, termo, f"{proc} casa com termo {termo.numero} e com a regra de exclusão ({excluido})")
    if excluido:
        return Resultado(EXCLUIDO, None, excluido)
    if not termo:
        return Resultado(SEM_VINCULO, None, f"processo {proc!r} não corresponde a termo do CNPJ")

    # 3) termo localizado: só importa se confirmado e sem dependência de SEI
    if not termo.confirmado:
        return Resultado(PENDENTE_SEI, termo, f"termo {termo.numero}: {termo.status}, depende_sei={termo.depende_sei}")
    if problemas:
        return Resultado(DADOS_INVALIDOS, termo, "; ".join(problemas))
    if not termo.instrumentos:
        return Resultado(INSTRUMENTO_NAO_REGISTRADO, termo,
                         f"termo {termo.numero} sem instrumento FIPLAN registrado; instrumento da fonte {p.instrumento!r}")
    if p.instrumento not in termo.instrumentos:
        return Resultado(INSTRUMENTO_DIVERGENTE, termo,
                         f"instrumento {p.instrumento!r} não é o registrado para o termo {termo.numero}: {sorted(termo.instrumentos)}")
    if termo.data_publicacao and p.data < termo.data_publicacao:
        return Resultado(ANTERIOR_AO_TERMO, termo, f"pagamento {p.data} anterior à publicação {termo.data_publicacao}")
    if oficial:
        return Resultado(CRIT_TERMO, termo)
    return Resultado(f"{CRIT_ALIAS_PREFIXO}_{proc.replace('/', '_')}_para_ta_{termo.numero.replace('/', '_')}", termo)
