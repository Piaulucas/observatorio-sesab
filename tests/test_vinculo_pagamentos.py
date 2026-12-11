"""Testes das regras de vínculo (sem banco), com dados SINTÉTICOS: CNPJs, termos e instrumentos são fictícios.
Rodar da raiz do projeto:
    python -I -m unittest discover -s tests -p "test_vinculo_pagamentos.py" -v
"""
import datetime as dt
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "scripts"))
import vinculo_pagamentos as vp  # noqa: E402

# CNPJs fictícios (dígitos verificadores válidos)
FILIAL_A = "00.000.101/0002-43"
EMPRESA_B = "00.000.202/0001-33"
EMPRESA_C = "00.000.303/0001-04"
EMPRESA_D = "00.000.404/0001-85"
FORA = "00.000.505/0001-56"   # CNPJ válido fora das bases


def termos():
    return [
        vp.Termo(1, FILIAL_A, "301/2024", "confirmado_documentalmente", False, dt.date(2024, 6, 29),
                 frozenset({"309/2024"}), frozenset({"99999.0001.24.0000001-1"})),
        vp.Termo(2, EMPRESA_C, "402/2025", "confirmado_documentalmente", False, dt.date(2025, 12, 10),
                 frozenset(), frozenset({"99999.0001.26.0000002-1"})),
        vp.Termo(3, EMPRESA_B, "350/2024", "confirmado_documentalmente", False, dt.date(2024, 7, 26),
                 frozenset(), frozenset()),
        vp.Termo(4, EMPRESA_D, "055/2014", "indicio_consistente_pendente", True, None, frozenset(), frozenset()),
    ]


def regras(**kw):
    return vp.regras_de_arquivo_e_banco(RAIZ / "tests/dados_sinteticos/regras_vinculo.json",
                                        kw.get("bases", [FILIAL_A, EMPRESA_B, EMPRESA_C, EMPRESA_D]), kw.get("termos", termos()))


def linha(cnpj, proc, instr="", data="10/10/2025", valor="1000,00", numero="9999900012500000001", origem="atual"):
    return vp.Linha(origem=origem, numero=numero, cnpj=cnpj, data_txt=data, valor_txt=valor, processo=proc,
                    instrumento=instr)


class Normalizacao(unittest.TestCase):
    def test_canon_termo(self):
        self.assertEqual(vp.canon_termo("035/2020"), (35, 2020))
        self.assertEqual(vp.canon_termo(" 35 / 2020 "), (35, 2020))
        self.assertEqual(vp.canon_termo("04/2025"), vp.canon_termo("4/2025"))
        self.assertIsNone(vp.canon_termo("002.2013"))
        self.assertIsNone(vp.canon_termo(""))

    def test_valor(self):
        self.assertEqual(vp.ler_valor("23329,00"), Decimal("23329.00"))
        self.assertEqual(vp.ler_valor("23.329,00"), Decimal("23329.00"))
        self.assertEqual(vp.ler_valor("5,5"), Decimal("5.5"))
        for ruim in ("23,329.00", "abc", "", "1.2.3", "12,345"):
            with self.assertRaises(ValueError, msg=ruim):
                vp.ler_valor(ruim)

    def test_cnpj(self):
        for c in (FILIAL_A, EMPRESA_B, EMPRESA_C, EMPRESA_D, FORA):
            self.assertTrue(vp.cnpj_valido(c), c)
        self.assertFalse(vp.cnpj_valido("00.000.101/0002-44"))
        self.assertFalse(vp.cnpj_valido("00000101000243"))
        self.assertFalse(vp.cnpj_valido("11.111.111/1111-11"))


class Classificacao(unittest.TestCase):
    def setUp(self):
        self.r = regras()

    def c(self, p):
        return vp.classificar(p, self.r)

    def test_processo_credenciamento(self):
        res = self.c(linha(FILIAL_A, "002/2013"))
        self.assertEqual(res.classe, vp.CRIT_CREDENCIAMENTO)
        self.assertTrue(vp.eh_importavel(res.classe))
        self.assertEqual(self.c(linha(FORA, "002/2013")).classe, vp.CNPJ_NAO_CADASTRADO)

    def test_termo_oficial(self):
        res = self.c(linha(EMPRESA_C, "402/2025", "99999.0001.26.0000002-1", data="15/12/2025"))
        self.assertEqual(res.classe, vp.CRIT_TERMO)
        self.assertEqual(res.termo.id, 2)

    def test_alias_fiplan_preserva_numero_oficial(self):
        res = self.c(linha(FILIAL_A, "309/2024", "99999.0001.24.0000001-1", data="04/10/2024"))
        self.assertEqual(res.classe, "alias_fiplan_309_2024_para_ta_301_2024")
        self.assertEqual(res.termo.numero, "301/2024")
        self.assertTrue(vp.eh_importavel(res.classe))

    def test_alias_so_vale_para_o_proprio_cnpj(self):
        # o mesmo número pode existir em outras empresas: com outro CNPJ não pode casar com a filial A
        self.assertEqual(self.c(linha(EMPRESA_C, "309/2024", "99999.0001.24.0000001-1")).classe, vp.SEM_VINCULO)
        self.assertEqual(self.c(linha(FORA, "309/2024")).classe, vp.CNPJ_NAO_CADASTRADO)

    def test_matriz_e_filial_nao_se_misturam(self):
        matriz_a = "00.000.101/0001-62"
        r = regras(bases=[FILIAL_A, matriz_a, EMPRESA_B, EMPRESA_C, EMPRESA_D])
        self.assertEqual(vp.classificar(linha(matriz_a, "309/2024", "99999.0001.24.0000001-1"), r).classe,
                         vp.SEM_VINCULO)

    def test_pendencia_sei_do_arquivo(self):
        res = self.c(linha(EMPRESA_B, "320/2024", "qualquer"))
        self.assertEqual(res.classe, vp.PENDENTE_SEI)
        self.assertFalse(vp.eh_importavel(res.classe))

    def test_termo_depende_sei(self):
        res = self.c(linha(EMPRESA_D, "055/2014", "x"))
        self.assertEqual(res.classe, vp.PENDENTE_SEI)
        self.assertEqual(self.c(linha(EMPRESA_D, "55/2014", "x")).classe, vp.PENDENTE_SEI)

    def test_excluido_001_2018(self):
        self.assertEqual(self.c(linha(FILIAL_A, "001/2018")).classe, vp.EXCLUIDO)
        self.assertEqual(self.c(linha(FILIAL_A, "01.2018")).classe, vp.EXCLUIDO)

    def test_exclusao_que_casa_com_termo_vira_ambiguo(self):
        t = termos() + [vp.Termo(9, FILIAL_A, "001/2018", "confirmado_documentalmente", False, None,
                                 frozenset(), frozenset({"I"}))]
        self.assertEqual(vp.classificar(linha(FILIAL_A, "001/2018", "I"), regras(termos=t)).classe, vp.AMBIGUO)

    def test_instrumento_divergente_e_nao_registrado(self):
        self.assertEqual(self.c(linha(EMPRESA_C, "402/2025", "99999.0001.26.9999999-9", data="15/12/2025")).classe,
                         vp.INSTRUMENTO_DIVERGENTE)
        self.assertEqual(self.c(linha(EMPRESA_B, "350/2024", "99999.0001.24.0000003-1")).classe,
                         vp.INSTRUMENTO_NAO_REGISTRADO)

    def test_anterior_ao_termo(self):
        self.assertEqual(self.c(linha(EMPRESA_C, "402/2025", "99999.0001.26.0000002-1", data="01/01/2025")).classe,
                         vp.ANTERIOR_AO_TERMO)

    def test_dados_invalidos(self):
        for kw in ({"valor": "0,00"}, {"valor": "-5,00"}, {"valor": "1,000.00"}, {"data": "31/02/2025"},
                   {"data": "01/01/2099"}, {"numero": " "}):
            p = linha(EMPRESA_C, "402/2025", "99999.0001.26.0000002-1", **{"data": "15/12/2025", **kw})
            self.assertEqual(self.c(p).classe, vp.DADOS_INVALIDOS, kw)
        self.assertEqual(self.c(linha(FILIAL_A, "002/2013", valor="x")).classe, vp.DADOS_INVALIDOS)

    def test_sem_vinculo(self):
        self.assertEqual(self.c(linha(EMPRESA_C, "999/2025")).classe, vp.SEM_VINCULO)
        self.assertEqual(self.c(linha(EMPRESA_C, "")).classe, vp.SEM_VINCULO)


class RegrasInconsistentes(unittest.TestCase):
    def test_instrumento_em_dois_termos(self):
        t = termos()
        t[1] = vp.Termo(2, EMPRESA_C, "402/2025", "confirmado_documentalmente", False, None, frozenset(),
                        frozenset({"99999.0001.24.0000001-1"}))
        with self.assertRaises(ValueError):
            regras(termos=t)

    def test_termo_repetido_apos_normalizar(self):
        t = termos() + [vp.Termo(10, EMPRESA_C, "0402/2025", "confirmado_documentalmente", False, None)]
        with self.assertRaises(ValueError):
            regras(termos=t)

    def test_alias_para_dois_termos(self):
        t = termos() + [vp.Termo(11, FILIAL_A, "200/2025", "confirmado_documentalmente", False, None,
                                 frozenset({"309/2024"}))]
        with self.assertRaises(ValueError):
            regras(termos=t)


class LeituraFonte(unittest.TestCase):
    def _csv(self, linhas, cab=None):
        cab = cab or [f"c{i}" for i in range(44)]
        if cab[4] == "c4":
            for i, n in vp.CABECALHO_ESPERADO.items():
                cab[i] = n
        f = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8-sig", newline="")
        f.write(";".join(cab) + "\n")
        for d in linhas:
            x = [""] * 44
            for k, v in d.items():
                x[vp.COL[k]] = v
            f.write(";".join(x) + "\n")
        f.close()
        return Path(f.name)

    def test_filtro_da_fonte(self):
        base = dict(orgao="SESAB", tipo="PAGAMENTO PRINCIPAL", efetivado="Sim", cnpj=FILIAL_A, numero="1",
                    data="04/10/2024", valor="10,00", processo="309/2024", instrumento="99999.0001.24.0000001-1")
        arq = self._csv([base, {**base, "numero": "2", "orgao": "SEC"}, {**base, "numero": "3", "efetivado": "Não"},
                         {**base, "numero": "4", "tipo": "RETENCAO"}])
        lidas = list(vp.ler_fonte("atual", arq, regras()))
        self.assertEqual([p.numero for p in lidas], ["1"])
        self.assertEqual(lidas[0].chave, ("atual", "1"))

    def test_cabecalho_mudou(self):
        cab = [f"c{i}" for i in range(44)]
        for i, n in vp.CABECALHO_ESPERADO.items():
            cab[i] = n
        cab[35] = "Valor Bruto"
        with self.assertRaises(ValueError):
            list(vp.ler_fonte("atual", self._csv([], cab), regras()))


if __name__ == "__main__":
    unittest.main()
