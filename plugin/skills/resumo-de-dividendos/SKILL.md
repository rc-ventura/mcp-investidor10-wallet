---
name: resumo-de-dividendos
description: Resumo de proventos e renda passiva da carteira usando o rendimento recorrente atual
---

1. Chame `get_session_context` para carregar o contexto do investidor.
2. Obtenha `get_earnings` para o período desejado (pergunte ao usuário se não vier especificado).
3. Se `get_earnings` retornar o erro `privacy_mode_unavailable`, o operador ligou o modo privacidade: informe que o resumo de proventos em R$ não está disponível, use apenas os indicadores de dividend yield por ativo de `get_wallet_positions` e não estime valores.
4. Apresente os proventos recebidos no período e a renda passiva mensal equivalente, usando o rendimento recorrente atual — nunca um dividend yield médio histórico. Calcule os dois pelos totais anuais de `data.received`, dividindo pelos meses do período já decorridos; nunca chame `data.sum` de recebido nem o use nessa média, porque com data final depois de hoje ele inclui pagamentos futuros.
5. Compare com a meta salva na memória (`get_wallet_goal`) quando houver.
6. Use `data.received` também para a quebra mensal por classe e apresente `data.future` à parte, como ainda não recebido. Se `cached` for verdadeiro, as partes podem ser de momentos diferentes e o mesmo pagamento pode aparecer nas duas: avise isso antes de somar uma com a outra.
7. Mencione que `get_earnings` não detalha proventos por ativo, a idade dos dados (`cached`/`fetched_at`) e que cotações têm atraso de aproximadamente 15 minutos.