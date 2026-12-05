# Teste manual — Declaração anual (IRPF)

Roteiro para conferir a aba **Imposto → Declaração anual** do branch
`feature/irpf-annual-report`. Os valores esperados foram calculados à mão.
Hoje é 05/12/2026, então o ano de 2026 aparece como **prévia**.

## 0. Preparar

Pare antes os servidores do checkout principal, se estiverem rodando nas portas 8000 e 5173.
Os comandos rodam a partir do worktree, usando um banco novo só para este teste:

```bash
cd /Users/samuelmendes/Documents/GitHub/InvestTrack/.claude/worktrees/irpf-annual
```

```bash
DATABASE_URL=sqlite:///irpf-teste.db .venv/bin/uvicorn investtrack.api:app --reload
```

Em outro terminal, também a partir do worktree:

```bash
npm --prefix web run dev
```

Abra http://localhost:5173 e **crie uma conta nova**. Ela começa vazia, então só os
dados deste roteiro entram no cálculo.

> Proventos (dividendos e JCP) vêm da B3 sozinhos para os ativos que você tiver.
> Os valores deles não são fixos: a regra é que **a declaração bate com a página Proventos**.

## 1. Entradas

### Operações (página Operações; taxa 0, a não ser quando indicada)

| # | Data | Tipo | Ticker | Qtd | Preço | Taxas |
|---|---|---|---|---|---|---|
| 1 | 10/03/2025 | Compra | PETR4 | 100 | 30,00 | 10,00 |
| 2 | 05/06/2025 | Compra | VALE3 | 200 | 60,00 | 0 |
| 3 | 05/01/2026 | Compra | MXRF11 | 100 | 10,00 | 0 |
| 4 | 10/01/2026 | Compra | HGLG11 | 10 | 160,00 | 0 |
| 5 | 10/02/2026 | Compra | BOVA11 | 10 | 120,00 | 0 |
| 6 | 10/02/2026 | Venda | VALE3 | 200 | 70,00 | 0 |
| 7 | 02/03/2026 | Compra | ABEV3 | 2000 | 12,00 | 0 |
| 8 | 15/04/2026 | Compra | PETR4 | 100 | 34,00 | 0 |
| 9 | 18/05/2026 | Venda | ABEV3 | 2000 | 13,50 | 0 |
| 10 | 10/07/2026 | Venda | MXRF11 | 100 | 9,00 | 0 |

### Renda fixa (página Renda Fixa)

| # | Nome | Produto | Indexador | Taxa | Início | Vencimento | Valor | Resgate |
|---|---|---|---|---|---|---|---|---|
| A | CDB Teste | CDB | CDI | 100 | 02/01/2026 | 02/01/2028 | 10.000,00 | — |
| B | LCI Teste | LCI | CDI | 90 | 02/06/2025 | 02/06/2027 | 5.000,00 | resgatar em 01/10/2026 |

**Confirme que o formulário de adicionar não pediu CNPJ** (operação e renda fixa).

### Na aba Mensal

Marque como pago o DARF de **Maio/2026**.

## 2. Resultados esperados — 2026 (Declaração anual)

### Avisos no topo

- Faixa "Prévia: valores até hoje (05/12/2026)." e faixa "Códigos da declaração de 2026; confira…".
- "Sem CNPJ: HGLG11, BOVA11, CDB Teste, LCI Teste…". A ordem pode variar, e MXRF11 também entra se tiver pago rendimento enquanto você tinha as cotas. PETR4, VALE3 e ABEV3 **não** aparecem, porque o CNPJ delas vem da B3.
- "Os meses antes da primeira venda não foram calculados." com o link para o diálogo.
- Aviso mensal de **operações sem taxa** em Fev, Mai e Jul. É esperado: as vendas têm taxa 0.

### Bens e Direitos

| Código | Ativo | Discriminação (início) | 31/12/2025 | 31/12/2026 |
|---|---|---|---|---|
| 03-01 | PETR4 · CNPJ 33.000.167/0001-01 | 200 ações PETR4 — PETROLEO BRASILEIRO… Custo médio R$ 32,05 | **R$ 3.010,00** | **R$ 6.410,00** |
| 03-01 | VALE3 | "Posição vendida em 2026" | **R$ 12.000,00** | **R$ 0,00** |
| 04-02 | CDB Teste | — | R$ 0,00 | = valor **bruto** de hoje na página Renda Fixa |
| 04-03 | LCI Teste | — | = valor bruto em 31/12/2025 (> 5.000) | **R$ 0,00** |
| 07-03 | HGLG11 | 10 cotas… Custo médio R$ 160,00 | R$ 0,00 | **R$ 1.600,00** |
| 07-09 | BOVA11 | 10 cotas… Custo médio R$ 120,00 | R$ 0,00 | **R$ 1.200,00** |

O que **não** deve aparecer: ABEV3 e MXRF11, que foram compradas e vendidas dentro de 2026.

Conta do PETR4: (100 × 30 + 10) = 3.010. Depois + 100 × 34 = 6.410, e 6.410 / 200 = 32,05.

### Rendimentos Isentos

| Linha | Esperado |
|---|---|
| 20 Ganhos líquidos em ações até R$ 20.000 | **R$ 2.000,00**. VALE3 em fevereiro: vendas de 14.000 ≤ 20.000, lucro 14.000 − 12.000. |
| 12 LCI/LCA | Uma linha "LCI Teste" = lucro do resgate mostrado na página Renda Fixa (valor resgatado − 5.000) |
| 09 Dividendos | Uma linha por empresa. O valor é a soma dos dividendos **pagos em 2026** da página Proventos (PETR4, VALE3, ABEV3) |
| 26 FII | HGLG11 (e MXRF11, se pagou enquanto você tinha) = soma dos rendimentos pagos em 2026 na página Proventos |

### Tributação Exclusiva

| Linha | Esperado |
|---|---|
| 10 JCP | Por empresa, a soma **líquida** (já sem os 15%) dos JCP pagos em 2026 na página Proventos |
| 06 Aplicações financeiras | **Não aparece**: o CDB não foi resgatado |

### Renda Variável

| Mês | Comum | FII | IR fonte Comum | Imposto pago Comum |
|---|---|---|---|---|
| Jan | "antes do início do cálculo" | | | |
| Fev | — (o lucro isento foi para a linha 20) | — | — | — |
| Mai | **R$ 3.000,00** | — | **R$ 1,35** | **R$ 448,65** |
| Jul | — | **−R$ 100,00** | — (0,045 é abaixo de R$ 1,00) | — |
| demais | — | — | — | — |

Conta de maio: 27.000 − 24.000 = 3.000, e 15% dá 450,00. O IR fonte é 27.000 × 0,005% = 1,35,
então o DARF fica 450,00 − 1,35 = 448,65. **Isso deve bater com a aba Mensal.**

## 3. CNPJ

1. Em HGLG11 → "informar" → digite `11.728.688/0001-47` → salvar. O aviso "Sem CNPJ" perde o HGLG11, e a linha 26 passa a mostrar o CNPJ.
2. Em BOVA11 → digite `33.000.167/0001-02` → deve aparecer **"CNPJ inválido"**.
3. Em BOVA11 → digite `12.ABC.345/01DE-35` (formato novo, com letras) → **aceito**.
4. Em CDB Teste → `60.701.190/0001-04`. Em LCI Teste → `00.000.000/0001-91`. A linha 12 passa a mostrar o CNPJ do banco.
5. Em PETR4 → "editar" → o botão "Apagar correção" **não** aparece, porque o CNPJ veio da B3. Corrija para `00.000.000/0001-91`: agora o botão aparece. Clique nele: volta o 33.000.167/0001-01.
6. Abra o mesmo ano com **outra conta**: as correções da primeira conta não aparecem.

## 4. Copiar

- "Copiar" no 31/12/2026 do PETR4 → cole num editor: **`6410,00`**.
- Ligue o olho (esconder valores) e copie de novo: os valores ficam escondidos na tela, mas o que cola é `6410,00`.
- Copiar o CNPJ → `33.000.167/0001-01`. Copiar a Discriminação → o texto inteiro.

## 5. Outros anos

- **2025**: sem faixa de "Prévia".
  - Bens: PETR4 31/12/2024 R$ 0,00 → 31/12/2025 R$ 3.010,00. VALE3 R$ 0,00 → R$ 12.000,00. LCI R$ 0,00 → valor bruto em 31/12/2025.
  - Renda Variável sem valores, e **sem** o aviso de meses antes do início, porque não houve vendas.
  - Deve aparecer o aviso de que o histórico de proventos da B3 pode não alcançar PETR4 e VALE3, porque a conta foi criada agora e a B3 guarda só cerca de 12 meses.
- O seletor de ano **não** oferece 2027.

## 6. Aviso da Lei 15.270

Em Proventos, lance um **dividendo manual** de PETR4 de R$ 60.000,00 pago em 15/08/2026.

- A declaração mostra o aviso "mais de R$ 50.000 em dividendos de uma mesma empresa em Ago…".
- A linha 09 da Petrobras sobe R$ 60.000,00.

Apague o lançamento: o aviso some.

## Fora deste roteiro

- Bonificação: depende de um evento real da B3. O aviso de bonificação sem custo só aparece num ativo que teve bonificação.
- BDR: os proventos de BDR vão para o aviso "revise como declará-los".
