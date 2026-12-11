# Empresas de Remoção de Pacientes · Bahia

**Pipeline de dados que concilia os pagamentos públicos do Estado da Bahia (FIPLAN) com os atos do Diário Oficial para atribuir cada pagamento à base credenciada certa do Credenciamento SESAB nº 002/2013, e publica o resultado num painel interativo.**

Resultado: **1.396 pagamentos aprovados, R$ 349,0 milhões em 2023–2026**, distribuídos entre 50 bases de 41 empresas em 26 municípios.

[**Acessar o painel**](https://remocao-pacientes-ba.pages.dev/)

[![Painel Empresas de Remoção de Pacientes · Bahia: mapa da Bahia com as bases credenciadas, totais de 2023–2026 e ranking de empresas](docs/imagens/painel.png)](https://remocao-pacientes-ba.pages.dev/)

<sub>Retrato de 10 de dezembro de 2026. Os números do site mudam a cada atualização.</sub>

## O problema

O portal de dados abertos publica os pagamentos da SESAB, mas não diz a qual credenciamento cada pagamento pertence. O campo de processo vem preenchido sem padrão: o número que o FIPLAN usa para o termo de adesão às vezes difere do número publicado no Diário Oficial, o mesmo número aparece em empresas diferentes e há pagamentos registrados com o número de contrato de outra base. Somar por empresa dá um número errado.

## Destaques técnicos

- **Vínculo por (CNPJ completo, termo de adesão).** Cada base é um CNPJ completo com o seu próprio termo. O número alternativo usado pelo FIPLAN só vale para o CNPJ em que foi registrado; matriz e filial nunca se misturam.
- **Quarentena em vez de palpite.** Toda linha é classificada em uma de 12 classes. Só três são importáveis; na dúvida (instrumento divergente, pagamento anterior ao termo, número ambíguo, dado inválido), a linha vai para quarentena, nunca para o total.
- **Revisão humana antes de publicar.** O que não fecha automaticamente vai para uma central de revisão; só entram no painel os pagamentos aprovados. Pendentes e excluídos ficam de fora.
- **Conciliação conferida.** Totais conferidos em centavos, conferência com a fonte oficial, paridade entre a API interna e o JSON público, e uma guarda que reprova o pacote se houver campo ou arquivo fora da lista permitida.

## Arquitetura

```
CSV do portal (FIPLAN)          Diário Oficial (termos, habilitações, distratos)
        │                                   │
        ▼                                   ▼
  regras de vínculo  ──────►  PostgreSQL (bases, termos, pagamentos, quarentena)
  (scripts/vinculo_pagamentos.py)           │
                                            ▼
                         revisão humana (FastAPI + React, uso local)
                                            │
                                            ▼
                    snapshot só com aprovados → exportador com lista de campos permitidos
                                            │
                                            ▼
                    JSON agregado por CNPJ e ano → painel estático (Cloudflare Pages)
```

A parte pública é estática: o navegador calcula os filtros sobre um JSON agregado, sem acesso ao banco. O banco, o acervo do Diário Oficial e a central de revisão ficam em ambiente privado; o repositório publica as regras de vínculo (com testes sobre dados sintéticos), o exportador, as guardas e o painel.

## Dados e escala

| Indicador | Quantidade |
|---|---:|
| Pagamentos importados no banco após o vínculo (todo o histórico) | 2.012 |
| Incluídos após a revisão | 1.758 |
| Excluídos na revisão | 254 |
| Aprovados no período publicado (2023–2026) | 1.396 |
| Valor aprovado | R$ 349.025.847,69 |
| Bases no cadastro (CNPJ completo) | 50, das quais 48 credenciadas hoje |
| Empresas (raiz do CNPJ) | 41 |
| Municípios com base | 26 |

Fonte: pagamentos de janeiro de 2023 a 3 de dezembro de 2026; situação das bases conferida no Diário Oficial até 10 de dezembro de 2026.

## Stack

| Camada | Tecnologias |
|---|---|
| Tratamento, regras e exportação | Python 3.13 (uv) |
| Banco | PostgreSQL (psycopg 3) |
| API e central de revisão (local) | FastAPI, Uvicorn, React |
| Painel público | React 18, TypeScript, Vite, MapLibre GL com malhas do IBGE |
| Testes | unittest (regras de vínculo), Vitest e Testing Library (painel) |
| Publicação | GitHub Actions → Cloudflare Pages; contador de visitas em Pages Functions + Workers Analytics Engine |

O desenvolvimento foi assistido por agentes de IA, com as regras de conciliação definidas e cada achado aprovado pelo autor.

## Como rodar

```bash
# regras de vínculo (sem banco, dados sintéticos)
python -I -m unittest discover -s tests -p "test_vinculo_pagamentos.py" -v

# painel público
cd web
npm ci
npm run test:publico
npm run build:publico
npx vite preview --config vite.publico.config.ts   # http://127.0.0.1:4180/
```

## Metodologia e limitações

- Análise de dados públicos; não é auditoria nem ferramenta oficial da SESAB.
- Os valores são nominais, pelo ano do pagamento; 2026 está incompleto.
- O mapa usa o município cadastral das bases, não o local dos atendimentos.
- As empresas são agrupadas pela raiz do CNPJ, sem presumir grupo econômico.
- Ausência de pagamento aprovado não demonstra ausência de serviço.

O painel não usa cookies nem guarda dados pessoais; as visitas são contadas de forma agregada, sem IP.

## Fontes e licença

[Portal de Dados Abertos da Bahia](https://dados.ba.gov.br/dataset/pagamentos) (FIPLAN), Diário Oficial do Estado da Bahia, SESAB (PDR 2026) e IBGE. O código está sob a [licença MIT](LICENSE), que não se estende aos dados e malhas de terceiros.

---

Projeto independente, sem vínculo com o Governo do Estado da Bahia ou com a SESAB. Desenvolvido por Lucas Almeida Piau Santana.
