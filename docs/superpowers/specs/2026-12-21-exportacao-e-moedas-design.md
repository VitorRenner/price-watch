# Exportação CSV/Excel e outras moedas

Data: 2026-12-21. Desenho aprovado (opção C).

## Objetivo

Deixar o Price Watch vendável para clientes pequenos, em USD ou BRL, que querem os
resultados em arquivo sem mexer em código.

## Abordagens consideradas

- **A, só saída em arquivo:** barata, reaproveita as linhas já montadas para o Google Sheets.
- **B, só entrada por planilha de links:** fideliza, mas exige ler páginas de produto, o que o
  coletor não faz.
- **C, A agora e B quando um cliente pedir:** escolhida. Entrega valor já, sem construir B no escuro.

## Escopo de agora

1. **Preços:** ler `£51.77`, `R$ 1.234,56`, `US$ 1,299.00` e `€ 12,50`. O último `.` ou `,` seguido
   de 1 ou 2 dígitos é o decimal; os separadores de 3 em 3 dígitos são de milhar. Texto ambíguo ou
   sem número gera `ValueError` (a execução falha, nunca grava valor errado).
2. **Moeda:** uma variável, `PRICEWATCH_CURRENCY` (`GBP` padrão, `BRL`, `USD`, `EUR`), define o
   símbolo no relatório e no Telegram e o nome das colunas (`price_gbp`, `price_brl`...). Sem
   conversão cambial. Com o padrão, a demo atual não muda.
3. **Layout inesperado:** elemento ausente no card vira `ValueError`, e a execução fica `failed`.
4. **Exportação:** `price-watch export --db <banco> --out <pasta>` gera `price_watch.xlsx` (abas
   Products e Changes), `products.csv` e `changes.csv`, com o mesmo conteúdo da planilha do Google.
   Preços são números. Textos nunca viram fórmula (xlsx: célula de texto; CSV: apóstrofo antes de
   `=`, `+`, `-`, `@`, tab e CR). Sem execução `ok`, avisa e não cria arquivos.
5. **README:** documentar o comando e a variável.

Dependência nova: `openpyxl`.

## Fora do escopo

Entrada por planilha (B), alerta por e-mail, front-end, sites novos, Playwright e troca do SQLite.
