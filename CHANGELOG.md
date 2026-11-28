# Changelog

Todas as mudanças notáveis do `mcp-investidor10-wallet` são registradas aqui.
O formato segue o [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/)
e o projeto adota [versionamento semântico](https://semver.org/lang/pt-BR/).
Enquanto a versão for 0.x: mudanças de comportamento (features) incrementam o
minor; correções incrementam o patch.

## [Não lançado]

### Adicionado

- **`get_earnings` traz os proventos recebidos e os futuros** (issue #51): além de
  `data.sum`, a resposta tem `data.received` e `data.future`, por ano e mês e
  separados por classe de ativo. `future` não depende da janela pedida.

### Corrigido

- A descrição de `get_earnings` tratava `data.sum` como valor recebido, mas com data
  final depois de hoje a fonte soma também pagamentos ainda não feitos.
- A skill e o comando `resumo-de-dividendos` calculam o recebido e a renda mensal por
  `data.received`, e não pelo total, que pode incluir pagamentos futuros.
- `get_earnings` recusa total `NaN` ou infinito (`unexpected_format`), que antes era
  aceito e guardado em cache.

## [0.5.0] - 2026-11-25

Primeira versão depois do fechamento da spec 005: leitura de ETFs nacionais, dependências
atualizadas e as correções do pipeline de release e do alarme semanal da API.

### Adicionado

- **`get_wallet_positions` aceita `Etf`** (issue #38): ETFs nacionais da B3 passam a
  ser carregados pelo endpoint `/summary/actives/{id}/Etf`. Antes só `EtfInternational`
  era aceito. O tipo é case-insensitive como os demais (`etf`, `ETF`, `Etf`).

### Alterado

- **Dependências:** `fastmcp` 4.1.2 para 4.2.0 (traz `fastmcp-slim` 4.2.0, `authlib` 1.9.10 e
  `uncalled-for` 0.6.2, e deixa de instalar a cadeia do `keyring`: `keyring`, `secretstorage`,
  `jeepney`, `jaraco.*`, `more-itertools`, `zipp` e outras), `hatchling` 1.32.4 para 1.33.0
  (build), e as de desenvolvimento `pytest` 9.2.0, `pytest-asyncio` 1.5.0 e `pre-commit` 4.7.0.
  Wheel e sdist com os mesmos arquivos de antes do `hatchling` novo.
- **`live.yml`** passa a rodar às segundas, 14:17 UTC (11:17 em Brasília), depois da abertura
  da B3, e o teste live da cotação **pula** quando não há pregão (fim de semana, feriado ou
  antes da abertura) em vez de falhar. Como o agendamento só vale a partir da `main`, a
  correção chega lá com esta versão.
- **`verify` do release** passa a exportar também `UV_CACHE_DIR`, junto de `UV_PYTHON_INSTALL_DIR`.
  O `setup-uv` 10 deixou de exportar essa variável, e o teste de fumaça, que roda o servidor com
  um `HOME` falso e um proxy morto, deixou de achar o pacote em cache no Ubuntu e no macOS. A
  `0.5.0rc1` foi publicada e falhou só nesse passo; a pré-versão seguinte é a `0.5.0rc2`.
- **Actions do GitHub** atualizadas, todas pinadas por SHA: `actions/checkout` 7.0.1,
  `astral-sh/setup-uv` 10.3.3, `actions/upload-artifact` 7.0.2 e `actions/download-artifact`
  8.0.2. O `release.yml` e o `promote.yml` as usam pela primeira vez nesta versão.

### Documentação

- Revisão final da spec 005 (ciclo 1, veredito APPROVED), emendas dos ADR-0019 e ADR-0020,
  aviso em `docs/PRIVACY.md` sobre a flag `--link`, lição sobre dígitos Unicode, débitos
  técnicos DT-001 a DT-008 em `docs/technical-debt/` e o `fechamento.md` da spec 005.

## [0.4.0] - 2026-11-20

Distribuição para o Claude Desktop: o servidor passa a subir sem carteira configurada
e a carteira se configura por uma página local ou pelo terminal, inclusive a carteira
restrita, e o plugin passa a levar o servidor. O passo a passo de instalação está no
README e em `docs/INSTALACAO-DESKTOP.md`, e quem atualiza da 0.3.x encontra a
migração no fim desta seção.

A `0.4.0rc4` é a primeira pré-versão cujo tag carrega o **plugin único** (o plugin
declara o servidor `carteira` com `uvx` e a versão fixada); nas anteriores o plugin
ainda era só de comportamento. O servidor não muda em relação à `0.4.0rc1`.

A `0.4.0rc2` e a `0.4.0rc3` não mudam o servidor em relação à `0.4.0rc1`: repetem a
publicação para o `verify` do release passar nos três sistemas. A `0.4.0rc1` e a
`0.4.0rc2` ficaram com o `verify (ubuntu-latest)` vermelho porque o teste de fumaça
troca o `HOME` do processo e o `uvx` passava a usar outro Python, não por defeito do
pacote; a `0.4.0rc3` sai com o `verify` corrigido.

### Adicionado

- **Plugin único com servidor** (ADR-0018): `plugin/.claude-plugin/plugin.json` declara
  o servidor `carteira` (`uvx --from mcp-investidor10-wallet==<versão>`), então o Claude
  Desktop e o Claude Code instalam um plugin só. O `uv` é pré-requisito do Desktop
  (`docs/INSTALACAO-DESKTOP.md`). Skill nova `configurar-carteira`; o hook de início de
  sessão virou um JSON estático; o guardião de disciplina herda as tools da sessão.
- **Configuração local única** (`~/.investidor10/config.json`, arquivo 0600): ID da
  carteira, credencial do link de compartilhamento, modo (pública ou restrita) e
  mascaramento de valores. Todos os clientes leem o mesmo arquivo, e uma mudança vale
  na chamada seguinte, sem reiniciar.
- **Carteira restrita**: o link de compartilhamento (`.../wallet/public/<id>?h=...`)
  é aceito, a credencial vai à fonte só nas requisições da carteira e nunca aparece
  em mensagens de erro, logs ou arquivos versionados.
- **Página local de configuração** e a tool `open_wallet_setup` (a 20ª tool, sem
  parâmetros): o usuário cola o link numa página aberta no navegador, em
  `127.0.0.1`, com token de uso único de 10 minutos e conferência de `Host` e
  `Origin`; o link não passa pela conversa.
- **Bloco `configuration` em `get_session_context`**, com o estado da configuração e
  a carteira mascarada.
- **`mcp-investidor10-wallet configure`**: refaz o link e o mascaramento pelo
  terminal, sem registrar nem instalar nada. O assistente de instalação ganhou
  `--link` e `--mask`/`--no-mask`.
- Três novos códigos de erro: `wallet_not_configured`, `access_denied` e
  `setup_unavailable` (15 no total).
- **Pipeline de release em três jobs** (`build`, `publish`, `verify`): o `verify`
  instala a versão exata publicada, por pip e por `uvx`, em Linux, macOS e Windows.
  Novos scripts `scripts/check_release_tag.py` e `scripts/smoke_mcp.py`.
- `scripts/check-no-wallet-id` também procura a credencial (`WALLET_HASH`) em
  arquivos versionados e dentro de pacotes `.mcpb`.
- **`mcp-investidor10-wallet doctor`**: confere a instalação (configuração, servidor,
  clientes e a entrada manual duplicada no Claude Desktop) e imprime um resumo com
  causa e ação para cada problema, sem ID, credencial, valores nem o nome do usuário,
  pronto para colar numa issue.
- **Marketplace próprio** (`.claude-plugin/marketplace.json`): o Claude Desktop e o
  Claude Code adicionam o repositório como marketplace e instalam o plugin por ele.
  `main` só contém versões já publicadas no PyPI, então é o que o marketplace entrega.
- **Fluxo de branches e promoção** (ADR-0020): o trabalho entra por `develop`; a tag
  `vX.Y.Z` sai de `develop`, é publicada e verificada; o `promote.yml` cria
  `promote/vX.Y.Z` e abre o pedido para `main`, onde o `main-gate` só aceita origem
  `promote/v*` com o commit da tag, versões iguais nos manifestos e a versão já no
  índice. O passo a passo do mantenedor está em `docs/RELEASING.md`, e o fluxo
  desenhado em `docs/CI-VERSIONAMENTO.md`.
- **Alarme semanal contra a API real** (`live.yml`): roda os testes `live` toda
  segunda-feira, com uma carteira fictícia, e mostra só o código do erro nos logs.
- **Dependabot** para o `uv` e para as actions, contra `develop`, com intervalo semanal
  e carência de 7 dias para versões novas. A CI também valida o plugin e o marketplace
  com `claude plugin validate`.

### Alterado

- O servidor sobe sem `WALLET_ID`. Sem carteira, as tools de carteira devolvem
  `wallet_not_configured`; a memória e as cotações continuam funcionando.
- Resposta 3xx, 401 ou 403 do proxy da carteira (como o 301 sem `Location` que a
  fonte devolve para carteira restrita sem credencial válida) vira `access_denied`,
  e não mais `unexpected_format`.
- O mascaramento de valores liga se o arquivo de configuração **ou** `WALLET_MASK_VALUES`
  ligar.
- A sonda de inicialização só avisa quando o acesso é recusado, e quando a carteira da
  configuração local não existe; carteira inexistente vinda de `WALLET_ID` continua
  abortando.
- Os clientes (Claude Code, Devin, Codex e Gemini) são registrados sem a variável
  `WALLET_ID`.
- No Claude Code, o assistente de instalação instala o plugin (marketplace fixado em
  `#v<versão>`) e não roda mais `claude mcp add`; `--mcp-only` segue como escape. Ele
  pergunta antes de remover o registro antigo `carteira`, o marketplace da 0.3.x ou uma
  cópia local, e não instala cópia local quando o plugin chega sincronizado pelo
  Claude Desktop.
- `docs/PRIVACY.md` recomenda a carteira restrita e explica onde fica a credencial.
- No Codex e no Gemini CLI, o assistente instala o plugin fixado na tag da versão
  (`--ref vX.Y.Z`). O Devin CLI não aceita referência, então o relatório avisa que o
  plugin dele segue a branch padrão do repositório.
- As instruções do servidor e as descrições das tools falam em carteira pública ou
  restrita e apontam `open_wallet_setup` quando a configuração está pendente. O modo
  privacidade deixa de ser descrito como ligado por um "operador": o usuário também o
  liga pela página local, e a mensagem `privacy_mode_unavailable` acompanha isso.

### Migração desde a 0.3.x

- **Claude Code:** rode `uvx mcp-investidor10-wallet@latest install`. O assistente
  instala o plugin, que já traz o servidor, e pergunta uma vez se deve remover o
  registro antigo `carteira` (`claude mcp add`), o marketplace da 0.3.x e uma cópia
  local do plugin, para as tools não aparecerem em duplicidade.
- **Claude Desktop:** se você tinha uma entrada manual do servidor `carteira` em
  `claude_desktop_config.json` (`~/Library/Application Support/Claude/` no Mac), remova
  essa entrada: o plugin já traz o servidor, e as duas juntas duplicam as tools. O
  `doctor` avisa quando encontra essa entrada.
- **Carteira:** `WALLET_ID` e `WALLET_MASK_VALUES` continuam valendo. Sem eles, a
  configuração vem do arquivo `~/.investidor10/config.json`, criado pelo assistente
  ou pela página local.

## [0.3.0] - 2026-10-28

Hardening antes da distribuição Desktop: memória segura com vários clientes,
modo privacidade e erros sinalizados como erro.

### Adicionado

- `scripts/check-no-wallet-id` e um hook do pre-commit que falham se o ID da
  carteira (lido da variável `WALLET_ID`) estiver em arquivo versionado.
- **Trava da memória entre processos** (macOS, Linux e Windows): vários clientes
  abertos ao mesmo tempo não perdem gravações. Cada operação relê o arquivo sob
  uma trava (`memory.json.lock`); identificadores são únicos e um alerta é
  disparado uma única vez. Se o sistema de arquivos não suporta trava (ex.:
  algumas pastas de rede), as leituras continuam e as gravações são recusadas
  com orientação em PT-BR. Nova dependência de runtime: `filelock`.
- **Histórico de mudanças da memória** (`memory.json.log`, JSONL append-only):
  uma linha por mudança, com estado anterior e novo, para auditar e recuperar
  gravações erradas.
- **Modo privacidade** (`WALLET_MASK_VALUES=1`): valores em R$ e quantidades não
  chegam ao modelo; só campos reconhecidamente não monetários passam, e a
  resposta traz `privacy.omitted`. `get_patrimony_history` e `get_earnings` ficam
  indisponíveis nesse modo.
- **`docs/PRIVACY.md`**: o que vai para onde, o ID da carteira como credencial e
  os limites do modo privacidade. O assistente de instalação aponta para ele.
- **Descrição do servidor** (`instructions`) com propósito e índice de uso.
- Quatro novos códigos de erro: `memory_busy`, `memory_read_only`,
  `privacy_mode_unavailable` e `state_conflict` (12 no total).
- **`truncated` em `get_wallet_positions`**: quando a fonte para de devolver
  linhas novas antes do total declarado, a resposta traz `truncated: true`, e o
  modelo avisa que a lista está incompleta.
- **Job `audit` no CI**: `pip-audit` sobre o lock em todo push e PR.

### Alterado

- **Erros previstos agora chegam com `isError`**, além do envelope
  `{error: {code, message}}`, que continua no conteúdo da resposta. Clientes que
  tratavam erro como sucesso passam a enxergar a falha. Mensagens revisadas com
  a próxima ação.
- Após uma falha de gravação, a memória não fica mais "presa" como indisponível
  no processo: a próxima operação relê o arquivo e se recupera.
- Backup de arquivo corrompido ganha o hash do conteúdo no nome e não é duplicado.
- Skill `resumo-de-dividendos` (plugin 0.1.1) trata o modo privacidade.
- **Cancelar um alerta já disparado ou cancelado** devolve `state_conflict`, e
  não mais `invalid_params`. A mensagem de `invalid_params` passa a nomear o
  argumento inválido.
- **O assistente de instalação registra a versão exata**
  (`uvx mcp-investidor10-wallet@<versão>`), em vez da mais recente do PyPI a cada
  abertura. Para atualizar, rode o assistente da versão nova.
- Dependências: `fastmcp` 4.0.11 → 4.1.2; no lock, `authlib` 1.9.1, `certifi`
  2026.10.19 e `virtualenv` 21.14.13. Isso fecha 2 GHSAs do FastMCP, 7 CVEs do
  `authlib` e o certificado emSign comprometido do `certifi`. As actions do CI
  estão fixadas por SHA.

### Corrigido

- O pacote-fonte (sdist) agora leva só `src/` e o `CHANGELOG.md`, além dos arquivos
  que o empacotador sempre inclui. Antes ele incluía `reports/`, `specs/`, `docs/`
  e as pastas locais dos clientes.
- O ID da carteira não aparece mais nas mensagens de erro que chegam ao modelo
  (o caminho da requisição continha o ID, e o `mask_error_details` não cobre
  erros devolvidos como resultado). O ID aparece como `<wallet>`.
- Um JSON da fonte aninhado demais (`RecursionError`) agora é
  `unexpected_format`, e uma única cotação assim não derruba mais o
  `get_session_context`.
- As regras de uso de 5 ferramentas (`get_wallet_positions`, `get_asset_quote`
  com o aviso do atraso de ~15 minutos das cotações, `get_earnings`,
  `get_patrimony_history`, `create_price_alert`) estavam depois do bloco `Args:`
  da docstring e nunca chegavam ao modelo; passaram a ser servidas.

- Exceções inesperadas (bugs) deixam de expor o texto interno ao cliente: ele
  recebe apenas `Error calling tool '<nome>'`, e o detalhe fica no stderr do
  servidor.
- Os arquivos auxiliares `memory.json.lock` e `memory.json.log` ficam com modo
  0600 (um arquivo preexistente com permissão mais aberta é apertado), e o
  arquivo temporário `.memory-*` entra no `.gitignore`.
- **Alertas não disparam com cotação velha.** Durante uma queda da fonte, a
  cotação em cache vencido não dispara mais um alerta, porque o disparo é
  definitivo. O alerta fica em `pending_check` com o motivo `stale_quote` e é
  avaliado na próxima sessão (ADR-0017).
- **Memória apagada com o servidor rodando** não é mais recriada vazia em
  silêncio. Ela fica indisponível, o operador recebe um aviso apontando o
  histórico `memory.json.log`, e restaurar o arquivo traz a memória de volta.
- **Robustez da memória**: `fsync` antes de substituir o arquivo. Um erro de
  leitura passageiro, como antivírus ou sincronização, não é mais tratado como
  corrupção nem gera backup. O modo somente-leitura não grava backup. O
  changelog não segue symlink e é restrito a 0600 pelo descritor, e uma falha
  ao restringir a permissão gera aviso.
- **Modo privacidade**: um campo permitido que chegue com valor aninhado
  (objeto ou lista) é omitido, em vez de passar inteiro.
- **Disponibilidade**: o cache em memória tem limite de 256 entradas e descarta
  as que já passaram da idade máxima, e respostas acima de 10 MB são
  recusadas sem serem lidas inteiras. A paginação de posições para em 400
  páginas e marca `truncated: true`, de modo que uma fonte que devolva linhas
  novas sem fim não prende o servidor.
- **A idade da cotação nos alertas vem do relógio monotônico do cache**, e não
  do `fetched_at`. Um relógio do sistema atrasado não faz mais uma cotação
  vencida parecer fresca.
- **A memória nunca é lida por link simbólico.** Um `memory.json` (ou
  `WALLET_MEMORY_PATH`) que seja link fica indisponível, com aviso em PT-BR, e o
  link não é seguido nem substituído. A trava também é restringida a 0600 sem
  seguir link.
- **`ENOLCK` (tabela de travas do kernel cheia) é tratado como passageiro**:
  falha uma operação, e a memória não fica mais somente-leitura até reiniciar.
- **Trava entre threads**: uma segunda thread do mesmo processo espera a trava
  da memória em vez de passar direto.
- `get_patrimony_history` valida `months` antes de checar o modo privacidade.
  `get_session_context` mantém o `pending_check` quando a memória falha durante
  a avaliação dos alertas.
- O ID real da carteira do mantenedor foi trocado por `<id>` em specs, docs e
  relatórios.
- **Memória aninhada demais é tratada como corrompida.** Um `memory.json`
  editado à mão com estruturas muito fundas derrubava toda operação com erro
  genérico e não gerava backup. Agora ele gera `.broken-*` e a memória fica
  indisponível, como qualquer arquivo corrompido.
- **`get_wallet_positions` não confia num `total` impossível.** Um total zero,
  negativo ou menor que as linhas recebidas encerrava a coleta na primeira
  página sem marcar `truncated`. Agora esse total é ignorado e a coleta segue
  até a última página. Se uma página seguinte declara um total maior, vale o
  maior, e a coleta continua em vez de parar no primeiro.
- `get_patrimony_history` aceita `months` de 1 a 600; um horizonte absurdo é
  `invalid_params`, e não vai para a fonte.
- **Um `memory.json` salvo com BOM** (Bloco de Notas do Windows) é lido
  normalmente, e não tratado como corrompido.
- **Apagar um `memory.json` rejeitado** (corrompido ou de versão futura) com o
  servidor rodando não recria mais a memória vazia: ela segue indisponível até
  o arquivo voltar ou o servidor reiniciar.
- `get_session_context` mantém o resumo da memória quando a leitura dos alertas
  falha, e informa `read_only` (e não `unavailable`) quando a trava deixa de ser
  suportada durante a checagem das cotações.

### Removido

- **Migração automática de `./memory.json`** para `~/.investidor10/memory.json`.
  O servidor deixa de inspecionar o diretório corrente: um `memory.json` solto
  é ignorado. Quem ainda tem a memória no diretório do repositório deve mover o
  arquivo: `mv ./memory.json ~/.investidor10/memory.json`, ou definir
  `WALLET_MEMORY_PATH`.

## [0.2.0] - 2026-10-26

Assistente de instalação e plugin de comportamento — o produto passa a ser o
bundle (MCP + plugin) distribuído por um único comando.

### Adicionado

- **Assistente de instalação** (`mcp-investidor10-wallet install`): detecta
  os CLIs de agente presentes (Claude Code, Devin CLI, Codex, Gemini CLI),
  valida o `WALLET_ID` e registra o servidor `carteira` via comando nativo
  de cada cliente (escopo user), com protocolo interativo de colisão de
  alias, idempotência, `--dry-run` e relatório em PT-BR.
- **Bundle por padrão**: o assistente instala o plugin de comportamento após
  o registro (`--mcp-only` registra apenas o servidor — modo técnico).
- **Plugin de comportamento** (`plugin/`, instalável nos 4 clientes):
  - 3 skills (`/analise-da-carteira`, `/check-de-tese`,
    `/resumo-de-dividendos`) com as regras do produto embutidas;
  - subagente `guardiao-de-disciplina` (read-only, confronta decisões com
    regras/teses salvas);
  - persona do assistente via hook `SessionStart` (`additionalContext`);
  - lembrete de memória via hook `Stop` (propõe `log_decision`/
    `log_insight` com confirmação; fail-open);
  - manifestos finos por cliente (`.claude-plugin`, `.devin-plugin`,
    `.codex-plugin`, `gemini-extension.json`) + `commands/*.toml` para o
    Gemini + marketplace do Claude Code.
- Pesquisa de formato de plugins dos 4 clientes em `docs/research/plugins-*`.

### Alterado

- Configuração manual do Devin CLI documentada com as flags verificadas
  (`devin mcp add -s user carteira -e WALLET_ID=…`) — learning lesson nova.
- README reestruturado: instalação automática como caminho principal,
  configuração manual rebaixada, links relativos corrigidos para URLs
  absolutas (quebravam na página do PyPI).

## [0.1.0] - 2026-10-18

Primeira release pública — prontidão para distribuição (Fase 0 do ROADMAP).

### Adicionado

- Empacotamento no PyPI: pacote `mcp-investidor10-wallet` com console script
  de mesmo nome; instalação/execução em uma linha via `uvx`.
- Validação da carteira no início de cada execução: carteira inexistente ou
  privada aborta com instrução em PT-BR; fonte indisponível apenas avisa e o
  servidor continua.
- Migração automática da memória legada (`./memory.json`) para o local
  canônico `~/.investidor10/memory.json`, com backup identificável em caso de
  conflito e mensagens de operador em PT-BR.
- Onboarding em PT-BR no README: obtenção do `WALLET_ID`, exigência de
  carteira pública, configuração por cliente (Claude Desktop, Claude Code,
  Devin) e tabela de troubleshooting.
- Gates de qualidade: pre-commit (ruff lint + format), CI em matriz de
  Python 3.11/3.12/3.13 × Ubuntu/macOS e workflow de release com smoke test
  do artefato e verificação de changelog.

### Alterado

- `WALLET_ID` deixou de ter valor padrão — o servidor agora exige a variável
  de ambiente e aborta com instrução clara quando ausente (antes usava
  silenciosamente a carteira do autor como default).
- Caminho padrão da memória mudou de `./memory.json` (relativo ao diretório
  de trabalho) para `~/.investidor10/memory.json`; `WALLET_MEMORY_PATH`
  continua como override com precedência total.
- Código reestruturado para layout de pacote (`src/investidor10_wallet/`),
  com entrada única de execução `investidor10_wallet.server:main`.

### Interno

- Formatação do código existente e dos blocos Python em Markdown (`docs/learning-lessons/`) padronizada com ruff (lint + format).