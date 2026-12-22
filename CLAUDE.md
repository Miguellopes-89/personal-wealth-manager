# CLAUDE.md — regras permanentes do Personal Wealth Manager

Aplicação local e offline (FastAPI + SQLite + Jinja2) para acompanhar o património pessoal.
O dono do projeto não é programador experiente: explica as decisões técnicas em poucas linhas,
em português europeu, e diz sempre o impacto prático. Quando ele tiver de agir no PowerShell,
dá os comandos um a um, prontos a colar, e diz o que deve aparecer.

## Modelo de trabalho (desde 29/11/2026)
- **O Claude (conversa com ligação ao computador) é o responsável principal** pela arquitetura e pela
  programação. Edita os ficheiros pelo filesystem, na pasta `C:\Users\User\Projetos\personal-wealth-manager`.
- **Desde 06/12/2026 o Claude corre o `pytest`** numa shell Linux com a pasta do projeto montada (cópia da pasta
  sem `backup\` nem a base, venv próprio). Limite conhecido: o SQLite dessa shell (3.37) aceita datas impossíveis,
  por isso 4 testes de `test_migracao.py` falham lá e passam no Windows. Antes de cada commit o dono corre também
  `pytest -q` no Windows: **é esse o número que conta**.
- **O dono faz o `git`** (commit e push para `main`) nos comandos que o Claude dá, um a um, com o que deve aparecer.
  O Claude não corre git na pasta (os locks do git precisariam de permissão para apagar ficheiros e o push precisa
  das credenciais do dono).
- **GitHub (`main`) é a fonte da verdade** do código.
- **Computador do dono (Windows, Python 3.14):** é onde a app corre com os dados reais. A pasta do projeto é um
  clone Git normal, fora do OneDrive. Antes de cada commit o Claude indica `git status --short` e `git diff --stat`
  para o dono confirmar que só mudou o que devia.
- Se o `git pull --ff-only` falhar por alterações locais, parar e perguntar: nunca usar `reset --hard` nem `push --force`.
- O que for específico do Windows (`scripts/pwm.bat`, `%LOCALAPPDATA%`, a base real) só se confirma no
  computador do dono: fica "por confirmar" até ele o ver.
- Outras contas ou sessões podem ler o repositório: cada decisão relevante fica em `docs/registo-tecnico.md`.

## Início da sessão
1. Pedir ao dono `git status --short` (deve vir vazio) e `git pull --ff-only`.
2. Ler este ficheiro e `docs/registo-tecnico.md`.
3. Correr o `pytest` (e, antes de mexer em código, pedir ao dono `pytest -q` no venv do Windows) e registar
   quantos testes passam.
4. Ler o `estado-projeto.md` na pasta do projeto do computador do dono (pela ligação ao computador).
   Se a ligação não estiver disponível, pedir-lhe o ficheiro em anexo.

## Durante a sessão
- Commits pequenos, com mensagens descritivas, um tema por commit.
- Testes a passar antes de cada commit. Código novo leva testes novos.
- Valores nos testes e na demo (`scripts/seed_demo.py`) são sempre fictícios.
- Nunca incluir no Git: `*.db`, `data/`, `backup/`, `scripts/seed_pessoal.py`, `estado-projeto.md`,
  nomes da família, nomes de bancos reais associados a contas reais, valores reais.
  Antes de cada push: `git status --short` e um grep aos ficheiros em stage.
- Dinheiro em cêntimos inteiros (`int`), nunca `float`.
- A base de dados fica fora de pastas sincronizadas (`db.connect` recusa caminhos com "onedrive").
  Por defeito: `%LOCALAPPDATA%\pwm\pwm.db`.
- Não inventar. O que não foi verificado escreve-se como "por confirmar".
- Mudanças de esquema: subir `SCHEMA_VERSION` em `app/db.py`, migração automática em `init_db`
  (via `_migrar`), testes de migração em `tests/test_migracao.py`, e rever `backup.TABELAS`
  e `restauro.TABELAS_OPCIONAIS` / `COLUNAS_OPCIONAIS` para cópias antigas continuarem a restaurar.
- Nunca tocar na base de dados real nem nas pastas `backup\` do dono. Mudanças de esquema chegam
  à base real pela migração automática, no arranque, depois do `git pull`.

## Fim da sessão (por esta ordem)
1. Todos os testes a passar; dizer o número.
2. Commit e push para `main`.
3. Atualizar `docs/registo-tecnico.md`: o que mudou, ficheiros, decisões, esquema.
4. Atualizar o `estado-projeto.md` na pasta do projeto do dono, com a estrutura de secções atual
   (objetivo, decisões, plataformas, dashboard, riscos, próximos passos, histórico), incluindo:
   hash do último commit e número de testes; separação entre o verificado (testes, ecrã, código lido)
   e o que ficou por confirmar; uma linha nova no histórico com título em kebab-case;
   próximos passos atualizados. Sem ligação ao computador: entregar como ficheiro para download.
5. Dizer ao dono os comandos para atualizar o computador (`git pull --ff-only` e, se mudarem as
   dependências, `pip install -r requirements.txt` no venv).

## Mapa rápido do código
- `app/db.py` — esquema, versão (`PRAGMA user_version`), migrações, regra do OneDrive, categorias Créditos e Casa (v8), tabelas do IPS e fiscal (v9),
  tabelas e categorias iniciais do extrato (v10), repetição na chave dos movimentos (v11),
  data de compra e condições dos créditos (v12).
- `app/calc.py` — conversão euros↔cêntimos, ganho do mês, formatação de meses.
- `app/checkin.py` — check-in mensal (saldos, aportes, data da leitura).
- `app/planos.py` — Desafio das 52 semanas e sugestões de aporte; ecrã `/planos` (Desafio e aportes do mês) em `app/rotas_planos.py`.
- `app/plataformas.py` — gestão de plataformas (criar, editar, desativar, apagar).
- `app/dashboard.py` — painel (património líquido, evolução, alocação, cobertura do fundo de liberdade, comparação com índices).
- `app/painel_blocos.py` — blocos do painel redesenhado (desde 11/12/2026): destaque, indicador do índice e "Precisa de atenção"
  (`destaque`, `indicador_indice`, `atencao`); especificação em `docs/especificacao-painel.md`.
- `app/configuracao.py` — valores editáveis guardados na base (despesa mensal de referência manual, plataforma da Conta Principal).
- `app/indices.py` — índices de referência e os seus valores mensais (a comparação está em `dashboard.py`).
- `app/aforro.py` — Certificados de Aforro: subscrições e simulação do valor no vencimento (cenários de taxa).
- `app/ips.py` — IPS mínimo (textos e alvos por classe), composição de cada plataforma por classe de ativo e alocação (v9).
- `app/fiscal.py` — custo de aquisição, ganho latente e imposto latente por plataforma (v9); taxa por tempo de detenção (v12).
- `app/plausibilidade.py` — avisos de variação fora do habitual (check-in e painel).
- `app/liquidez.py` — alvo da liquidez em meses de despesa (em `/ips`) e a despesa de referência usada no painel.
- `app/creditos.py` — simulação dos créditos: prestação com outra Euribor e amortizações (v12); ecrã `/creditos` em
  `app/rotas_creditos.py`.
- `app/extrato.py` — extrato da Conta Principal: leitura do `.xls` do banco (`ler_xls`, `interpretar`), pré-visualização e
  gravação sem duplicados (`pre_visualizar`, `gravar`); ecrã em `app/rotas_extrato.py`; ver `docs/especificacao-extratos.md`.
- `app/classificacao.py` — extrato, fase 3: categorias editáveis (Tipo › Grupo › Categoria; "Amortização de capital"
  protegida), regras (padrão normalizado, prioridade, só pendentes, nunca os manuais) e revisão (`classificar`, tudo ou
  nada); ecrãs `/extrato/categorias`, `/extrato/regras` e `/extrato/revisao` em `app/rotas_classificacao.py`.
- `app/extrato_resumo.py` — extrato, fase 4 (só leitura): meses completos, resumo do mês e taxa de poupança,
  despesa por categoria (mês anterior e média de até 6 meses completos) e evolução; ecrã em `/extrato?mes=AAAA-MM`.
  Fase 5: prestações dos créditos separadas em juros (despesa) e capital (poupança) com o check-in de M+1 (`creditos`);
  despesa de referência real (`despesa_referencia`, 6 meses completos com a prestação inteira), usada pela cobertura do painel;
  cartão "Último mês completo" no painel (`ultimo_mes_completo`).
- `app/extrato_conferencia.py` — extrato, fase 5: rotas (conta intermédia e plataformas de destino) e conferência do mês M
  com os aportes do check-in de M+1 (só lê) e saldo da Conta Principal (`saldo_conta`; a plataforma está em
  `configuracao.obter_conta_extrato`); aportes propostos no check-in (`aportes_do_extrato`); ecrã `/extrato/rotas` em `app/rotas_conferencia.py`, conferência em `/extrato`.
- `app/templates/_tema.html` — tema claro/escuro (escolha no browser, não na base); as cores estão só nas variáveis do
  `pwm.css`, nos blocos claro e escuro, e os gráficos leem-nas com `PWM.cor`.
- `app/web.py` — templates, filtros, avisos do ganho (`AVISOS`) e cópia depois de gravar, partilhados pelos ecrãs em
  `app/rotas_*.py` (ecrãs novos vão para um `rotas_<ecrã>.py` com `APIRouter`, incluído em `main.py`).
- `app/rotas_painel.py` (`/` e despesa de referência), `rotas_checkin.py`, `rotas_plataformas.py` (com `/categorias`),
  `rotas_indices.py`, `rotas_aforro.py` — os ecrãs que estavam em `main.py` (divididos a 11/12/2026).
- `app/backup.py` / `app/restauro.py` — cópias CSV com data e hora, e restauro.
- `app/copia_externa.py` — segunda cópia das cópias num disco externo (pasta `PWM-copias` na raiz de D: a Z:).
- `app/main.py` — arranque (`init_db`), inclusão dos routers, middleware que só aceita pedidos locais, `/static` e
  "Guardar e sair" (`/sair`). Sem ecrãs: `tests/test_rotas.py` confirma que só define `/sair`.
- `scripts/pwm.bat` — arranque no Windows (venv em `%LOCALAPPDATA%\pwm\venv`, backup, abre o browser).
- `scripts/atualizar_dependencias.ps1` — atualiza dependências: venv de teste (`%LOCALAPPDATA%\pwm\venv-teste`) com as
  versões mais recentes de `requirements-diretas.txt`, `pytest`, e só então reescreve `requirements.txt` (UTF-8 sem BOM).
  Uma dependência direta nova entra nos dois ficheiros.
