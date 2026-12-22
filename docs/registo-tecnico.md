# Registo técnico

Histórico das alterações relevantes ao código, uma entrada por commit (ou por sessão).
Serve para quem lê o repositório sem ter estado na sessão perceber o que mudou e porquê.
O que não foi verificado está marcado como "por confirmar".

Versão atual do esquema da base: **12** (`SCHEMA_VERSION` em `app/db.py`).

| Versão | Mudança | Migração |
|---|---|---|
| 1 | Tabelas `plataformas`, `registos_mensais`, `planos` | — |
| 2 | Coluna `registos_mensais.data_leitura` (AAAA-MM-DD, pode ser NULL) | `ALTER TABLE` em `_migrar` |
| 3 | Tabela `configuracao (chave TEXT PK, valor INTEGER)` | `CREATE TABLE IF NOT EXISTS` no arranque |
| 4 | Tabela `depositos_desafio (plataforma_id, domingo, valor_cent, mes)` | `CREATE TABLE IF NOT EXISTS` no arranque |
| 5 | Tabela `categorias (codigo PK, nome UNIQUE NOCASE, cor, ordem)`; `plataformas.categoria` passa de `CHECK` fixo a `REFERENCES categorias(codigo)` | Categorias de origem inseridas se a versão era < 5; tabela `plataformas` refeita em `_reconstruir_plataformas` (mesmos ids, transação, `foreign_keys` desligadas na troca e verificadas no fim) |
| 6 | Tabelas `indices (id, nome UNIQUE NOCASE, perimetro REFERENCES categorias NULL = património todo, ativo, ordem)` e `valores_indice (indice_id, mes, valor INTEGER > 0, em décimas de milésima)` | `CREATE TABLE IF NOT EXISTS` no arranque |
| 7 | Tabela `subscricoes_aforro (id, plataforma_id REFERENCES plataformas, serie, data_subscricao, unidades > 0, valor_unitario >= 100000 em centésimas de milésima, data_valor >= data_subscricao)`; chaves `aforro_e_taxa_base` e `aforro_e_taxa_base_data` em `configuracao` | `CREATE TABLE IF NOT EXISTS` no arranque |
| 8 | Categorias `credito` ("Créditos") e `imovel` ("Casa"), protegidas (não se apagam); sem tabelas novas | `garantir_categorias_v8` em `init_db` se a versão era < 8 (nome repetido ganha " (v8)"); o restauro chama-a depois de carregar `categorias.csv` |
| 9 | Tabelas `classes_plataforma (plataforma_id, classe, peso)`, `ips_alvos (classe, alvo, margem)`, `ips_textos (chave, texto)` e `fiscal_plataforma (plataforma_id, custo_cent, data_custo, taxa)`; pesos, alvos e taxas em centésimas de ponto (45 % = 4500) | `CREATE TABLE IF NOT EXISTS` no arranque; tabelas vazias; cópias anteriores restauram-se sem os quatro CSV |
| 10 | Extrato da Conta Principal: `extrato_importacoes`, `extrato_movimentos` (`UNIQUE` na chave natural com o saldo corrido), `extrato_grupos` (tipo fixo `receita`/`despesa`/`poupanca`/`interno`), `extrato_categorias`, `extrato_rotas`, `extrato_rota_destinos`, `extrato_regras`; grupos e categorias iniciais com nomes genéricos | `CREATE TABLE IF NOT EXISTS` no arranque; `garantir_categorias_extrato` em `init_db` se a versão era < 10 (só se não houver grupos); o restauro de uma cópia sem `extrato_grupos.csv` fica com os iniciais |
| 11 | Coluna `extrato_movimentos.repeticao` (≥ 1, por defeito 1), dentro do `UNIQUE` | Tabela refeita em `_reconstruir_movimentos` (mesmos ids, transação); `repeticao` em `COLUNAS_OPCIONAIS` do restauro |
| 12 | Coluna `fiscal_plataforma.detido_desde` (data, pode ser NULL); tabela `creditos_condicoes (plataforma_id, tan em milésimas de ponto, fim AAAA-MM, indexado 0/1)` | `ALTER TABLE` em `_migrar` e `CREATE TABLE IF NOT EXISTS`; `detido_desde` em `COLUNAS_OPCIONAIS` e a tabela em `TABELAS_OPCIONAIS` do restauro |

---

## Tema claro e escuro (22/12/2026, sessão 43)

**Porquê:** o dono usa a app em escuro através do browser (extensão ou modo escuro forçado) e a barra lateral ficava branca.
A coluna é pintada no `.app` com um gradiente, que esse escurecimento não apanhou; o texto claro ficava ilegível por cima.
**O que mudou:** a app tem um tema escuro próprio. Seletor "Tema" na barra lateral: Automático (o do sistema), Claro ou Escuro.
- As cores estão só nas variáveis do `pwm.css`; `:root[data-tema="escuro"]` troca-as. Cor nova: variável nos dois blocos
  (`test_cores_so_nas_variaveis` falha se aparecer uma cor fixa; `test_contraste_do_tema_escuro` exige 4,5:1 no texto).
- `app/templates/_tema.html` vai no `<head>` antes do CSS (senão a página abria clara e piscava). A escolha fica no
  `localStorage` do browser (`pwm-tema`), não na base: cada browser tem a sua e não entra nas cópias. Esquema sem alteração (v12).
- Gráficos: as cores são funções que leem o CSS (`PWM.cor`), por isso mudam sem recarregar a página.
- `color-scheme` declarado e `<meta name="darkreader-lock">`, para o browser e a extensão Dark Reader não mexerem nas cores.
- `sair.html` passa a pedir o CSS com versão, como os outros ecrãs.

**Verificado:** testes; painel, extrato, check-in, IPS, plataformas e créditos em escuro, painel em claro e em 375 px, com
dados fictícios. **Por confirmar:** no Brave do dono, que o escurecimento externo já não se sobrepõe; ecrã de saída em escuro.

## Sessão 22/12/2026 (continuação) — cinco-melhorias-v12-pwm
Esquema **v12** · 1065 testes (985 + 80), corridos pelo Claude no venv do Windows

**Objetivo:** as cinco melhorias propostas na revisão. A app continua a mostrar sem recomendar.

1. **Variação fora do habitual** (`app/plausibilidade.py`, sem esquema). Avisa depois de gravar o check-in e em "Precisa de
   atenção" quando o saldo muda mais do que o aporte e um mês normal explicam. Limites por mês, sobre saldo anterior +
   aporte: contas de juro e P2P 1 %, cripto 25 %, resto 5 %; juros de um crédito acima de 1 % da dívida; casa mais de 10 %;
   contas sem ganho cinco vezes mais ou menos (e 1.000 € de diferença). Nunca impede. Só vê subidas (as descidas já tinham
   o aviso de ganho negativo). Um depósito pequeno esquecido numa conta grande não se deteta: para isso há a conferência.
2. **Taxa por tempo de detenção** (`fiscal.py`, v12). Campo opcional "Detido desde": vazio = taxa fixa, como antes.
   Preenchido, o ganho divide-se por compras (o custo escrito e cada aporte), todas a render o mesmo que a plataforma em cada
   mês; as partes somam o ganho latente. Imposto = max(0, soma de ganho × (1 − exclusão)) × taxa. A tabela mostra o ganho por
   escalão, o imposto se todo o ganho lá estivesse e a próxima mudança. É uma estimativa (a venda real é FIFO por título). Com
   levantamentos depois da data do custo não estima e conta a taxa inteira.
3. **Liquidez em meses de despesa** (`liquidez.py`, chave `liquidez_alvo_centesimas_mes` em `configuracao`). Em `/ips`: alvo em
   meses, em euros e em % do património de hoje, e a diferença; o painel avisa só quando fica abaixo. Usa a mesma despesa da
   cobertura do fundo (`liquidez.despesa_usada`, tirada do `dashboard.py`). Não muda os alvos em %.
4. **Aportes a partir do extrato** (`extrato_conferencia.aportes_do_extrato`). No check-in de M+1, um botão escreve nos campos
   o que saiu em M para cada plataforma ligada; quem grava é o dono. Rota com vários destinos: só o total, para dividir à
   mão. Zero só com o mês completo. O Desafio fica de fora (depende dos domingos). As somas são as da conferência (`_saidas`).
5. **Créditos** (`/creditos`, `creditos.py`, `rotas_creditos.py`, v12). Com a TAN e o mês da última prestação: prestação a −1,
   +1, +2 e +3 p.p. e amortização a manter o prazo ou a prestação, com juros poupados e comissão. Prestação constante
   D·i ÷ (1 − (1+i)^−n) em `Decimal`; juros somados mês a mês em cêntimos. Seguros não entram.

**Correção depois do primeiro commit** (`extrato_resumo.creditos`): um crédito ainda sem nenhum registo pedia os juros a um
check-in já feito sem ele ("por confirmar no check-in de…"). Agora diz logo que falta o saldo do início, e o painel não o pede.

**Verificado:** testes; base de demonstração criada com o código v11 e migrada para a v12 (`integrity_check` ok); os cinco
ecrãs no browser com dados fictícios. Teto legal da comissão de reembolso antecipado (0,5 % com taxa variável, 2 % com taxa
fixa, Decreto-Lei n.º 74-A/2017) no portal do Banco de Portugal.
**Verificado depois na base do dono:** arranca na v12. A última cópia já é v12; essa e a anterior (v11) restauram-se numa base
temporária com o mesmo conteúdo. A mensagem ao sair e no arranque passa a "Cópia de segurança em dia", porque sem dados
novos a app mantém a cópia que já existe em vez de criar outra.
**Por confirmar:** publicação da lei que volta a isentar a comissão com taxa variável até ao fim de 2027
(aprovada no Parlamento em novembro de 2026, segundo a imprensa); texto final do Orçamento do Estado para 2027.

**Ficheiros:** novos `app/plausibilidade.py`, `app/liquidez.py`, `app/creditos.py`, `app/rotas_creditos.py`,
`app/templates/creditos.html`, `tests/esquema_v11.sql` e quatro ficheiros de testes; alterados `db.py`, `backup.py`,
`restauro.py`, `fiscal.py`, `checkin.py`, `dashboard.py`, `painel_blocos.py`, `extrato_conferencia.py`, `web.py`, `main.py`, três
`rotas_*.py`, quatro templates e testes.

---

## Sessão 22/12/2026 — revisao-geral-erros-e-melhorias-pwm
Esquema **v11** · 985 testes (959 + 26), corridos pelo Claude no venv do Windows

**Objetivo:** rever o projeto todo à procura de erros. Encontrados 13 (12 reproduzidos com valores fictícios em bases
temporárias) e corrigidos os 13, primeiro os três que importam antes do check-in de 01/01/2027.

**Corrigido:**
1. **Variação "no ano" do painel** (`painel_blocos.destaque`): partia do check-in de dezembro, que pela convenção da
   fotografia mostra o fim de novembro. Em 2027 somava ao ano a variação de dezembro e as plataformas criadas em janeiro
   (casa e créditos). Passa a partir do primeiro check-in do ano, como o gráfico "Este ano" e a comparação com índices
   já faziam; em janeiro não aparece. Substitui a regra da sessão de 11/12 (painel redesenhado).
2. **Euros com mais de duas casas decimais** (`calc.euros_para_cent`): `1,234` gravava 1,23 € sem aviso; agora é recusado
   e a mensagem diz como escrever milhares. Zeros a mais (`12,500`) continuam aceites. As percentagens do IPS e do
   fiscal continuam a arredondar a duas casas (`arredondar=True` em `ips.pct_para_peso`).
3. **Créditos com juros negativos:** aviso novo `calc.AVISO_JUROS_NEGATIVOS` no check-in e em "Precisa de atenção"
   quando a dívida desce mais do que o aporte explica. Avisa, não impede. `calcular_serie` recebe `credito` em vez de
   `avisar_ganho_negativo`. Um crédito a 0 % (ganho zero) não avisa.

Estes três estão no commit `50f5f2b`. Os outros dez, pedidos a seguir pelo dono, trazem o esquema **v11**:

4. **Mês completo** (`extrato_resumo.quebras`): além de um extrato gerado depois do fim do mês, os saldos dos movimentos
   têm de ligar entre si. Um buraco deixa parciais o mês antes e o mês depois dele (não se sabe em que dia está) e
   `/extrato` diz entre que dias faltam movimentos. Limites: um primeiro mês que comece a meio não se deteta, nem um
   buraco em que os movimentos em falta somem zero.
5. **Movimentos repetidos** (`extrato_movimentos.repeticao`, v11): −X, +X, −X no mesmo dia com o mesmo descritivo dava
   duas linhas iguais até no saldo e a segunda perdia-se. Cada repetição tem agora um número na chave; a pré-visualização
   avisa que existem. Carregar o mesmo ficheiro outra vez não duplica, e recupera uma linha perdida antes da v11.
6. **Cópia antes da migração** (`backup._conteudo`): o `pwm.bat` copia antes de a app migrar; numa base de versão
   anterior copiam-se as tabelas que existem. Na versão atual, uma tabela em falta continua a ser erro.
7. **Restauro** (`restauro._carregar_tabela`): um campo vazio numa coluna `TEXT NOT NULL` fica texto vazio, não NULL.
8. **Fiscal** (`LinhaFiscal.leitura_anterior`): aviso quando a data do custo não é a de um check-in, porque um depósito
   feito entre as duas datas conta duas vezes. Avisa, não corrige: a app não sabe o dia do depósito.
9. **Rentabilidade** (`dashboard._rentabilidades`): um levantamento (aporte negativo) conta no fim do mês; os aportes
   continuam no início. Base do mês = saldo anterior + aportes positivos.
10. **Créditos fora de "aporte abaixo do plano"** (`Cartao.em_falta`): a prestação muda com a Euribor. Em `/planos` uma
    prestação diferente do plano aparece como nota, sem contar como falta.
11. **Desafio em janeiro:** o ano anterior continua no painel e em `/planos` enquanto tiver semanas em falta ou por
    confirmar.
12. **Script do check-in:** marcar um domingo já soma a um aporte escrito como `1.000,00`. `1.234` (ambíguo, que o
    servidor recusa) fica como está.
13. **Juros por confirmar** (`Credito.sem_saldo_inicial`): se o crédito só entrou no check-in depois do mês, o ecrã diz que
    falta o saldo do início e o painel deixa de o pedir.

**Migração 10 → 11** (`db._reconstruir_movimentos`): a tabela é refeita numa transação, com os mesmos ids, categorias e
regras; se o número de movimentos não bater, volta tudo atrás. Cópias da v10 (sem a coluna) continuam a restaurar-se.

**Sugestões:** as cinco foram aceites pelo dono e feitas a seguir (secção de cima, esquema v12).

**Regras fiscais verificadas a 22/12/2026 no Portal das Finanças:** art. 72.º do CIRS (28 %; englobamento obrigatório
abaixo de 365 dias no último escalão); art. 43.º, n.º 5: títulos cotados e fundos abertos têm 10 % do ganho excluído
entre 2 e 5 anos, 20 % entre 5 e 8 e 30 % a partir de 8 (a 28 %: 25,2 %, 22,4 % e 19,6 %), que a app
mostra desde a v12; cripto detido 365 dias ou mais: art. 10.º, **n.º 22** (renumerado pelo Decreto-Lei n.º 97/2026). **Por
confirmar:** o texto final do Orçamento do Estado para 2027.

**Verificado:** testes; ecrãs do check-in e do painel pedidos ao servidor de testes com uma base temporária (mensagem
do valor recusado, os dois avisos, "desde 01-2026"). Uma base de demonstração criada com o código v10 (33 registos, 79
movimentos) foi copiada antes da migração e migrada para a v11 sem perder linhas; no browser, com essa base: soma do
domingo a `1.000,00`, aviso do buraco em `/extrato`, aviso da data em `/fiscal`. **Por confirmar:** a migração da base
real, no primeiro arranque do dono, e se os meses reais do extrato continuam completos.

**Ficheiros:** `app/calc.py`, `app/checkin.py`, `app/dashboard.py`, `app/ips.py`, `app/painel_blocos.py`, `app/web.py`,
`tests/test_calc.py`, `tests/test_creditos_casa.py`, `tests/test_painel_blocos.py`; na segunda parte `app/backup.py`,
`app/dashboard.py`, `app/db.py`, `app/extrato.py`, `app/extrato_resumo.py`, `app/fiscal.py`, `app/painel_blocos.py`,
`app/restauro.py`, quatro templates, nove ficheiros de testes, `tests/esquema_v10.sql` (novo), `CLAUDE.md`,
`docs/especificacao-extratos.md`, este registo.

---

## Sessão 14/12/2026 — ips-composicao-e-custos-fiscais-pwm
Esquema **v10** (sem mudança) · 959 testes (corridos pelo Claude no venv do Windows no início; sem mudança de código)

**Objetivo:** preencher na app, com os dados reais, o que o código da v9 deixou à espera: composição das plataformas
por classe (`/ips`), custo de aquisição e taxa (`/fiscal`), textos e alvos do IPS. Os valores ficam na base real e no
`estado-projeto.md` (fora do Git); aqui ficam só as regras seguidas, válidas para quem repetir o exercício.

**Composição (`/ips`):**
- Corretoras: peso de cada posição pelo valor de mercado, com o dinheiro parado em "Liquidez" (faz parte do saldo do
  check-in). Fundo misto tipo LifeStrategy 80: 80 % ações, 20 % obrigações. ETF de CLO AAA em "Obrigações" (decisão do dono).
- PPR: alocação por classe da ficha mensal do fundo. "Monetário"/"Depósitos" → Liquidez; "Alternativos" e "Outros
  Fundos" → Outros. Ficha que soma 101 % por arredondamento: tira-se o ponto à maior classe (a app exige 100,00 %).

**Custo fiscal (`/fiscal`):**
- A data do custo deve ser a **data de leitura do último check-in**, e o custo o desse dia: `fiscal._aportes_depois` soma
  os aportes dos check-ins posteriores. Se o custo for lido dias depois, tiram-se os depósitos feitos depois da leitura,
  que entram pelo aporte do check-in seguinte (sem isso contam duas vezes).
- Corretoras: custo = valor atual − ganho não realizado (não o "Total L/P", que inclui vendas antigas já realizadas);
  o dinheiro parado entra pelo valor. PPR: soma das entregas.
- **Taxa do PPR verificada** no art. 21.º do EBF (versão consolidada de 17/08/2026 no Diário da República): reembolso
  nas condições da lei = 2/5 do rendimento à taxa autónoma de 20 % (**8 % efetivos**); fora delas, **21,5 %** e
  devolução das deduções majoradas em 10 % por ano (salvo 5 anos desde a entrega e uma situação da lei). Dedução à
  coleta: 20 % das entregas, até 400 € (< 35 anos), 350 € (35–50) ou 300 € (> 50). Isto resolve o "limites do PPR"
  marcado por confirmar em `docs/instrucao-analista.md` na sessão anterior (o ficheiro não foi alterado).
  A app mostra só o imposto sobre o ganho; a devolução das deduções não entra.

**IPS:** textos escritos pelo dono a partir das suas respostas; alvos provisórios = alocação atual arredondada, sem
margens (decisão do dono: a app e o Claude não propõem alvos). **Ideia para código, não feita:** alvo da liquidez em
meses de despesa (a reserva do casal é um valor em euros, e em percentagem o alvo desce à medida que o património cresce).

---

## Sessão 13/12/2026 — instrucao-analista-patrimonial-pwm
Esquema **v10** (sem mudança) · 959 testes (sem mudança de código; não corridos nesta sessão)

**Objetivo:** adaptar ao PWM uma instrução genérica de "analista CFA Nível III" trazida pelo dono, para usar em
conversas de análise patrimonial. Commit: `b59ba94`.

**Ficheiro novo:** `docs/instrucao-analista.md`. Decisões:
- Escala de família (casa com crédito à Euribor, fundo de liberdade, ETF, PPR, P2P, cripto, Certificados de Aforro),
  em vez de cliente HNWI; liga-se aos ecrãs da app (`/ips`, `/fiscal`, `/indices`, extrato).
- Analista que explica e compara, não consultor: as decisões são do casal (igual ao princípio "a app não sugere alvos").
- Sem Black-Litterman nem otimização média-variância, e sem rácios de risco como conclusão enquanto o histórico tiver
  menos de ~36 meses (dados desde 10/2026).
- Bandas de reequilíbrio = margem por classe do IPS; a regra 5/25 fica só como referência.
- Fiscalidade: acrescentado o englobamento obrigatório (desde 2023) de mais-valias de títulos com menos de 365 dias
  para o último escalão, juros do Aforro e PPR. **Por confirmar:** o número do art. 10.º do CIRS sobre cripto (o
  original dizia n.º 22) e os limites do PPR no ano em causa.
- Uma análise que vire funcionalidade segue o `CLAUDE.md` (cêntimos, testes fictícios, registo técnico).

**Verificado:** grep sem nomes da família, bancos ou valores em euros no ficheiro.

---

## Sessão 11/12/2026 (continuação) — aviso-sair-beforeunload-pwm
Esquema **v10** (sem mudança) · 959 testes (945 + 14), corridos pelo Claude no venv do Windows

**Objetivo:** fechar o que ficou fora da sessão de 21/10 (`aviso-sair-painel-plataformas-pwm`): sair da página pela
barra lateral, por um link, fechando o separador ou recarregando perdia os valores escritos sem aviso. Commit
anterior (divisão do `main.py`): `7b44e04`.

**Como** (`app/templates/base.html`, o mesmo script do "Guardar e sair"; nenhum ecrã muda):
- `beforeunload` pede a pergunta do browser quando um formulário com `data-avisar-sair` tem valores diferentes dos que
  vieram do servidor ou veio de um erro (`data-por-gravar`). Os browsers ignoram texto próprio: a pergunta é a deles.
- **O formulário que está a ser enviado não conta** (está a gravar): um ouvinte de `submit` no `document`, na fase de
  bolha, guarda o formulário enviado (`enviado`); um envio cancelado (`defaultPrevented`, ex.: "Cancelar" no
  `confirm` do "Guardar e sair") não conta. Os outros formulários marcados continuam a contar: carregar em "Abrir"
  no check-in com saldos escritos pergunta, porque esses valores perdem-se.
- **"Guardar e sair"** já pergunta com o `confirm` em português: depois de enviado, o `beforeunload` não pergunta outra vez.
- `pageshow` limpa `enviado` (voltar à página pelo "Anterior", a partir da cache do browser).
- Nenhum ecrã usa `form.submit()` nem navega por JavaScript (verificado por grep), por isso todos os envios passam
  pelo evento `submit`.

**Testes** (`tests/test_aviso_sair.py`, +14): o `beforeunload` está nos 13 ecrãs, uma só vez e depois do botão;
o script ignora o formulário enviado e os envios cancelados. O pytest não corre JavaScript.
**Verificado no browser** (demonstração, base temporária), com eventos `beforeunload` e `submit` de teste no
check-in de 09-2026: limpo → não pergunta; valor escrito → pergunta; "Abrir" enviado → pergunta; o próprio check-in
enviado → não pergunta; de volta (`pageshow`) → pergunta; "Guardar e sair" com Cancelar → pergunta, com OK → não
pergunta; valor reposto → não pergunta. Plataforma com nome repetido: volta com 422 e `data-por-gravar` → pergunta.
**Por confirmar:** a janela "Sair do site?" a aparecer de facto no browser do dono (o browser do Claude nunca mostra
essa janela).

**Ficheiros:** `app/templates/base.html`, `tests/test_aviso_sair.py`, `README.md`, `docs/registo-tecnico.md`.

---

## Sessão 11/12/2026 (continuação) — dividir-main-em-rotas-pwm
Esquema **v10** (sem mudança) · 945 testes (940 + 5), corridos pelo Claude no venv do Windows

**Objetivo:** tirar os ecrãs que ainda estavam em `app/main.py` (736 linhas) para ficheiros `rotas_*.py`, sem mudar o
comportamento. Commit anterior (capturas do README): `125af25`.

**Como:** os blocos de código foram copiados tal como estavam (por script, só `@app.` → `@router.`):
- `app/rotas_painel.py` — `/` e `POST /configuracao/despesa-mensal` (`_ecra_painel`);
- `app/rotas_checkin.py` — `/checkin` (GET e POST) e as funções de apoio (`_contexto`, `_linhas_indices`, datas);
- `app/rotas_plataformas.py` — `/plataformas…` e `/categorias…` (o mesmo ecrã);
- `app/rotas_indices.py` — `/indices…` (com a comparação);
- `app/rotas_aforro.py` — `/aforro…`.
`AVISOS` (textos dos avisos do ganho, usados no painel e no check-in) passou para `app/web.py`. `app/main.py` fica
com 92 linhas: `lifespan`, `include_router` de todos os ecrãs, `HOSTS_PERMITIDOS` e o middleware, `/static`,
`desligar` e `/sair` (ficam aqui porque os testes substituem `main.desligar` e `main.HOSTS_PERMITIDOS`).

**Ordem das rotas:** os routers novos são incluídos depois dos que já existiam, que era a ordem em que as rotas de
`main.py` eram registadas. A ordem importa em casos como `POST /aforro/taxa` antes de `POST /aforro/{subscricao_id}`.
**Verificado:** lista das 57 rotas (fora `/sair`) igual e pela mesma ordem antes e depois. Nota: no FastAPI 0.166
`app.routes` guarda cada router incluído num invólucro (`original_router`); para listar as rotas é preciso abri-lo.

**Testes:** `tests/test_rotas.py` (5): `main.py` só define `/sair`; todos os `rotas_*.py` estão incluídos; sem rotas
repetidas; os ecrãs principais existem; `/aforro/taxa` antes de `/aforro/{subscricao_id}`. `tests/test_comparacao.py`
importa `_pct` de `app.web` (deixou de passar por `main`). **Verificado também:** verificação com `ast` sem nomes em
falta nem imports a mais; browser com a demonstração numa base temporária: 15 ecrãs abrem com o título certo e gravar
a despesa de referência no painel funciona.

**Ficheiros:** `app/main.py`, `app/web.py`, `app/rotas_{painel,checkin,plataformas,indices,aforro}.py` (novos),
`tests/test_rotas.py` (novo), `tests/test_comparacao.py`, `CLAUDE.md`, `README.md`, `docs/registo-tecnico.md`.

---

## Sessão 11/12/2026 (continuação) — capturas-readme-painel-novo-pwm
Esquema **v10** (sem mudança) · 940 testes, corridos pelo Claude no venv do Windows

**Objetivo:** fase 5 de `docs/especificacao-painel.md` (capturas novas para o README).

**Capturas** (`docs/capturas/`): `painel.png` (1280×1000), `checkin.png` (check-in de 09-2026, 1280×820),
`plataformas.png` (1280×820), `painel-telemovel.png` (390×844) e a nova `extrato.png` (`/extrato`, 09-2026,
1280×820). Tiradas com o Edge sem janela (`--headless=new --screenshot`) sobre a demonstração (`seed_demo`) numa base,
pasta de cópias e pasta de cópia externa temporárias (`PWM_DB`, `PWM_BACKUP`, `PWM_COPIA_EXTERNA`), para o aviso do
disco externo não aparecer e nada tocar na base real nem na pen. O Edge sem janela não desce abaixo de ~500 px de
largura: a captura estreita tira-se com a página num `iframe` de 390 px e recorta-se a imagem.

**README:** tabela das capturas em 2×2 (check-in, extrato, plataformas, janela estreita); descrição do painel
reescrita para os cinco blocos e "Mais detalhe"; novo item `/planos`; a comparação com índices passa para o item
de `/indices`; o Aforro deixou de dizer "também no painel".

**Correção visual:** no check-in, a coluna "Mês anterior" partia o "€" para a linha de baixo (ex.: "2.185,00 / €").
`.checkin .ref` passa a `white-space: nowrap` (`app/static/css/pwm.css`). **Verificado:** browser a 1280 e 390 px,
sem scroll horizontal.

**Ficheiros:** `README.md`, `docs/capturas/*.png`, `app/static/css/pwm.css`, `docs/especificacao-painel.md`,
`docs/registo-tecnico.md`.

---

## Sessão 11/12/2026 — painel-redesenhado-e-ecra-planos-pwm
Esquema **v10** (sem mudança) · 940 testes (919 + 21), corridos pelo Claude no venv do Windows

**Objetivo:** implementar `docs/especificacao-painel.md` (fases 1 a 3 e parte da 4). Decisão do dono no início:
**os planos e o Desafio passam a ter um ecrã próprio.**

**Ecrã `/planos` ("Planos e Desafio", barra lateral).** Novos `app/rotas_planos.py` e `app/templates/planos.html`.
Só lê: usa `dashboard.construir_painel` (os mesmos números que o painel mostrava). Mostra o progresso do Desafio das
52 semanas (as quatro partes de sempre) e uma tabela com os aportes do mês das plataformas com plano (aporte, plano,
"cumprido" / "em falta: X" / "por registar neste mês"). A secção "Planos" saiu do painel.

**Painel em cinco blocos** (`app/templates/dashboard.html` reescrito; lógica nova em **`app/painel_blocos.py`**, para
o `dashboard.py` não crescer):
1. **Destaque:** património líquido; variação face ao mês anterior em valor e % (`destaque`), dividida em dinheiro
   novo + rendimento (+ "outros" = plataformas novas e reavaliação da casa, a mesma divisão de `Crescimento`);
   variação desde dezembro do ano anterior (ou desde o primeiro mês, se os registos começaram este ano); gráfico em
   área só com o total e o filtro "Este ano / Desde o início" (as séries por categoria saíram do gráfico).
2. **Quatro indicadores**, cada um um link: taxa de poupança do último mês completo (`/extrato?mes=`), fundo de
   liberdade em meses (para a secção da despesa de referência), perímetro vs índice (`indicador_indice`: prefere um
   índice com perímetro e o ano civil; sem dois valores no ano usa "desde o início") e imposto latente com o património
   depois de impostos (`/fiscal`). Sem dados, o cartão diz porquê (nunca 0).
3. **Contas** agrupadas por categoria (total do grupo; por plataforma a variação do mês e o saldo). Campo novo
   `Cartao.variacao_cent` em `dashboard.py` (saldo do mês − saldo do mês anterior; None no primeiro registo). Ganho,
   aporte e plano de cada conta deixam o painel (estão no check-in e em `/planos`).
4. **Alocação** por classe de ativo: barra empilhada e legenda com % e alvo ("sem alvo" quando não há); detalhe em `/ips`.
5. **Precisa de atenção** (`atencao`): avisos primeiro (check-in por fazer, plataformas sem registo no mês, ganho
   negativo, aportes abaixo do plano, semanas do Desafio em falta, movimentos por classificar com link para o mês a
   rever, alocação fora da margem do IPS) e informação no fim (juros por confirmar, valor sem classe de ativo, data do
   próximo check-in). Sem avisos: "Nada pendente". O banner "O último check-in é de…" passou a ser este item.

Botão "Fazer o check-in" no cabeçalho. Banners da cópia de segurança, da cópia externa e das mensagens sem mudança.

**O que saiu do painel e onde ficou** (regra da secção 3 da especificação): comparação com índices → **`/indices`**
(bloco novo `_comparacao.html`, com os botões de período); alocação por classe com o detalhe → `/ips` (já lá estava);
impostos latentes → `/fiscal`; Certificados de Aforro → `/aforro`; cartão "Último mês completo" → indicador + `/extrato`;
donut por categoria → substituído pelas contas agrupadas; planos e Desafio → `/planos`.
**Ficam no painel, em "Mais detalhe" (decisão do dono, 11/12/2026):** o gráfico "De onde veio o crescimento" e a
cobertura do fundo de liberdade com o campo da despesa mensal de referência.

**Testes:** `tests/test_painel_blocos.py` (16) e `tests/test_main_planos.py` (5); testes do painel antigo atualizados
(comparação em `/indices`, Aforro em `/aforro`, indicadores no lugar do cartão do último mês, IPS e fiscal).
**Verificado:** browser com a base de demonstração (`seed_demo`, base temporária) a 1280 e 420 px, sem scroll
horizontal nem erros de JavaScript em `/`, `/planos` e `/indices`; o "€" já não parte para a linha de baixo nas
tabelas de `/planos` e da comparação. **Por confirmar:** o aspeto com os dados reais.

**Commits** (confirmados com `git log` na sessão de 11/12, continuação): `b40a937` (painel em 5 blocos, `/planos`,
comparação em `/indices`) e `1fa4612` ("Mais detalhe" fica no painel).

---

## Sessão 10/12/2026 (continuação) — agente-ia-descartado-e-proposta-visual-painel-pwm
Esquema **v10** (sem mudança) · sem alterações de código; testes não corridos nesta sessão (último número: 919)

**Agente de IA para o extrato e o check-in: estudado e posto de lado (decisão do dono).** Ideia: um "administrativo"
na app que lesse e classificasse os extratos e levasse os dados ao check-in. Conclusões: ler o `.xls` e aplicar regras
já é código determinístico (fases 1 a 3) e uma IA não melhoraria; o extrato da Conta Principal só traz aportes e
prestações, não os saldos das outras plataformas (a maior parte do check-in); uma IA com qualidade obrigaria a quebrar
o funcionamento offline (API externa, chave, custo, respostas variáveis) ou a usar um servidor MCP local fora da app.
Se voltar: a IA nunca produz valores, só rótulos, e nada grava sem aprovação. Fica como ideia sem prioridade um botão
determinístico "Pré-preencher aportes a partir do extrato" no check-in (respeitando a convenção da fotografia).

**Refinamento visual do painel: especificado, por implementar.** Novos `docs/especificacao-painel.md` (estrutura em 5
blocos: destaque, 4 indicadores, contas agrupadas por categoria, barra de alocação contra os alvos do IPS, "Precisa de
atenção"; o que sai do painel e a regra para o tirar; fases) e `docs/maquetes/painel-redesenhado.dc.html` (maquete de
referência com valores fictícios; formato de editor de design, não é template Jinja). Sem mudança de esquema prevista.

---

## Sessão 10/12/2026 — acertos-dados-reais-demo-e-dependencias-pwm
Esquema **v10** (sem mudança) · 919 testes (910 + 9), corridos pelo Claude no venv do Windows

**Objetivo:** resolver por fases os pendentes da sessão 32: conferir com os dados reais o que as fases 5 fizeram,
corrigir o que aparecesse, fase 6 do extrato e rotina de dependências.

**Fase 1 — dados reais (sem código).** Com as capturas do dono: o crédito habitação mostrava 506,24 € (= 465,94 € +
40,30 € do "Credito Consumo C/hipoteca", que é o Seguro Multifunções), e o Seguro Multifunções tinha o seguro
multirriscos da casa (29,39 €). O dono corrigiu as duas regras, criou a categoria "Seguro da casa" (sem ligação) e
reclassificou os movimentos de 10 e 11-2026. Sem isto, a partir do check-in de 02-2027 os juros sairiam errados (um
com +40,30 €, o outro negativo). "Juros por confirmar" em 10 e 11-2026 é o esperado: os créditos só entram no check-in
a partir de 01-2027. As diferenças de outubro na conferência vêm provavelmente do primeiro check-in (13/10) (deduzido).

**Fase 2 — commit `76e29a6`.** `extrato_conferencia.saldo_conta`: quando o saldo do check-in não bate com o fim do dia
anterior à leitura, `_lancados_depois` segue a cadeia do saldo corrido pelos movimentos até `DIAS_LANCAMENTO_TARDIO` (4)
dias depois da leitura (no máximo `MAX_TARDIOS`, 30); se chegar exatamente ao saldo do check-in, `SaldoConta` ganha
`tardios`, `tardios_cent`, `tardios_ate` e `explicada`. O ecrã mostra "bate · depois de DD-MM-AAAA" e explica (compras
que o banco já descontava no saldo lido mas só lançou no dia útil seguinte). Cadeia partida ou sem chegar ao alvo: a
diferença continua a vermelho. Caso real: o check-in de 01/11 (1.640,58 €) é o saldo depois de 5 movimentos lançados a
02/11 (−98,78 €), verificado com os extratos reais numa base em memória. Testes (+5) em
`test_extrato_saldo_referencia.py`.

**Fase 3 — commit `31a212f` (fase 6 da especificação).** `scripts/seed_demo.py`: extrato fictício da Conta Corrente de
07 a 09-2026 (gerado a 01/10), 22 regras, categorias ligadas às plataformas da demo, rota "Corretoras" pela Conta
Trânsito, Conta Principal escolhida. A mercearia do dia 20 de agosto e setembro acerta o saldo do fim do mês (o de julho
é fixo); um teste mantém-na entre −300 € e −800 €. Julho e agosto conferem com os check-ins (julho com um movimento
tardio a 02/08, para mostrar a fase 2); setembro fica sem check-in e com 2 movimentos por classificar. Os registos só de
saldo da demo passam a ter `data_leitura`. Movimentos fixos nunca nos dias 1-2 (iam antes do tardio na cadeia). README
com o extrato. Testes (+4) em `test_seed_demo.py`. Verificado no browser com uma base de demonstração temporária.

**Fase 4 — commit a seguir a `bc05a80`** (no fecho, o `git status` mostrou que a fase 4 ainda não tinha commit; o
registo técnico seguiu antes dela). O aviso `StarletteDeprecationWarning` vinha do
`starlette.testclient`, que prefere `httpx2` (autor do `httpx`, repositório `pydantic/httpx2`; está nos extras "full"
do Starlette). Novo `requirements-diretas.txt` (7 dependências diretas, sem versão) e
`scripts/atualizar_dependencias.ps1` (PowerShell 5.1, ficheiro com BOM por causa dos acentos): venv de teste em
`%LOCALAPPDATA%\pwm\venv-teste`, versões mais recentes, `pytest`, e só com tudo a passar reescreve `requirements.txt`
(UTF-8 sem BOM, antes tinha BOM) e mostra o que mudou. Corrida nesta sessão: 19 versões novas (FastAPI 0.166.0,
Starlette 1.10.0, Uvicorn 0.56.0, `httpx`/`httpcore` → `httpx2`/`httpcore2`, `certifi` sai, `truststore` entra). Num
venv novo com o `requirements.txt` novo: 919 passed, sem avisos.

**Por confirmar:** o `pytest -q` no venv da app depois do `pip install -r requirements.txt`; os 97,57 € de 11-2026 explicados quando houver o extrato de dezembro; as capturas do
README (antigas, sem o extrato).

**Ficheiros:** `app/extrato_conferencia.py`, `app/templates/extrato.html`, `tests/test_extrato_saldo_referencia.py`,
`scripts/seed_demo.py`, `tests/test_seed_demo.py`, `README.md`, `requirements.txt`, `requirements-diretas.txt` (novo),
`scripts/atualizar_dependencias.ps1` (novo), `CLAUDE.md`, este registo.

---

## Sessão 09/12/2026 — extrato-fase-5-cartao-ultimo-mes-pwm
Esquema **v10** (sem mudança) · 910 testes (907 + 3), corridos pelo Claude num venv à parte (Windows)

**Objetivo:** fechar a fase 5 de `docs/especificacao-extratos.md` com o cartão **"Último mês completo"** no painel
(secção 9).

**O que mudou:** `extrato_resumo.ultimo_mes_completo(conn)` devolve o `ResumoMes` do mês completo mais recente (None sem
nenhum). O painel (`main._ecra_painel`, contexto `ultimo_mes`) mostra, antes do "Fundo de liberdade": receitas,
despesas e taxa de poupança, o mês, o capital amortizado tirado das despesas (quando há), os pendentes por classificar
e os juros por confirmar (quando há), e o link para `/extrato?mes=AAAA-MM`. Os números são os mesmos do resumo do mês
em `/extrato`: a mesma função, sem contas novas. Sem mês completo, o cartão não aparece. CSS: `.ultimo-mes`.

**Testes:** em `tests/test_extrato_saldo_referencia.py` (+3): sem mês completo e com o último completo a seguir a um
mês parcial; ecrã com juros separados (despesas = mercearia + juros, capital à parte); sem mês completo, sem cartão.

**Verificado:** 910 testes. No browser, com uma base fictícia temporária: o cartão com 11-2026 (2.000,00 €,
850,00 €, 57,5 %, os mesmos números de `/extrato?mes=2026-11`) e "juros por confirmar no check-in de 12-2026"; sem
scroll horizontal a 420 px e sem erros de JavaScript.

**Por confirmar:** `pytest -q` no Windows do dono; o cartão com a base real.

**Fase 5 completa.** A seguir vem a fase 6 (`seed_demo` com extrato fictício, README).

**Ficheiros:** alterados `app/extrato_resumo.py`, `app/main.py`, `app/templates/dashboard.html`,
`app/static/css/pwm.css`, `tests/test_extrato_saldo_referencia.py`, `docs/especificacao-extratos.md`, `CLAUDE.md`,
este registo.

---

## Sessão 08/12/2026 (continuação) — extrato-fase-5-saldo-e-despesa-de-referencia-pwm
Esquema **v10** (sem mudança) · 907 testes (888 + 19), corridos pelo Claude num venv à parte (Windows)

**Objetivo:** mais duas partes da fase 5 de `docs/especificacao-extratos.md` (secção 9): o saldo da Conta Principal
vs check-in e a despesa de referência automática. **Sem migração**: a plataforma da Conta Principal guarda-se na tabela
`configuracao` (chave nova `extrato_conta_id`; a tabela não tem CHECK na chave e já entra nas cópias e no restauro,
que preserva os ids das plataformas).

**Conta Principal (`app/configuracao.py`):** `obter_conta_extrato` / `definir_conta_extrato`. Recusa plataforma
inexistente ou de Créditos. Se a plataforma for apagada, conta como não escolhida (o JOIN não a encontra). Escolhe-se no
ecrã `/extrato/rotas`, secção "Conta Principal no check-in" (`POST /extrato/conta`, com cópia de segurança).

**Saldo (`app/extrato_conferencia.py`):** `saldo_conta(conn, mes)` → `SaldoConta`. Usa o registo **M+1** da conta e
compara o saldo lido com o saldo corrido do extrato no **fim do dia anterior à data da leitura**
(`saldo_no_fim_do_dia`: o último dia com movimentos até lá). Dentro de um dia, o último movimento é o que deixa um saldo
de que nenhum outro desse dia parte. A ordem do ficheiro não fica gravada e os ids não chegam: uma importação
sobreposta pode gravar movimentos antigos depois. Não compara (diz porquê) sem registo, sem data da leitura, ou quando
nenhum extrato carregado foi gerado no dia da leitura ou depois (podiam faltar movimentos). Diferença = extrato −
check-in, é só aviso. Faz parte da `Conferencia` (`saldo`) e aparece em `/extrato` por baixo da conferência. A conta
deixa de aparecer nos "aportes sem ligação ao extrato".

**Despesa de referência (`app/extrato_resumo.py`):** `despesa_referencia(conn)` → `ReferenciaReal` com a média dos
últimos **6 meses completos** (ou dos que houver) de `despesas + capital amortizado`, isto é, com a **prestação
inteira** (decisão do dono, secção 2 da especificação). Arredondamento com `arredondar` (metades para longe do zero).
`automatica` só com 6 meses e média > 0.

**Painel (`app/dashboard.py`):** `Cobertura` ganha `manual_cent`, `real` e `automatica`. `despesa_mensal_cent` passa a
ser a que conta: a média real com 6 meses, senão a manual. O valor manual fica gravado e o formulário do painel edita
sempre o manual (`main.py` lê-o de `configuracao`, já não da cobertura). O cartão diz de onde vem a despesa: "Despesa de
referência real: média de MM-AAAA a MM-AAAA" ou "Média real no extrato: X por mês, ainda com N meses completos".

**CSS:** valores das tabelas de créditos e da conferência sem partir o "€" (`white-space: nowrap`). Já partia na
conferência da sessão anterior, numa janela estreita.

**Testes:** `tests/test_extrato_saldo_referencia.py` (19): configuração da conta (escolher, apagar, recusas,
plataforma apagada); saldo a bater, dia anterior à leitura, dia sem movimentos, dois movimentos no mesmo dia gravados ao
contrário, sem registo, sem data, extrato curto; a conta fora dos aportes sem ligação; nunca altera o check-in;
referência sem meses completos, com 6 (prestação inteira e mês parcial de fora), com 5, só os últimos 6 com
arredondamento; painel com 6, com 5 e sem extrato; ecrãs.

**Verificado:** 907 testes. No browser, com uma base fictícia temporária: escolher a conta em `/extrato/rotas`; em
`/extrato?mes=2026-10`, extrato 1.770,00 € vs check-in 1.760,00 €, diferença +10,00 € (calculado à mão); painel com
"Média real no extrato: 875,00 € por mês, ainda com 2 meses completos" ((900 + 850) ÷ 2, prestação inteira). Sem scroll
horizontal a 420 px em `/extrato`, `/extrato/rotas` e no painel, e sem erros de JavaScript.

**Por confirmar:** `pytest -q` no Windows do dono. Com a base real: escolher a Conta Principal e ver se o saldo de
10-2026 e 11-2026 bate. A regra "mês completo" da fase 4 só olha para o fim do mês: um primeiro extrato que comece a
meio de um mês conta esse mês como completo. Com o histórico a começar a 1 de outubro não afeta a referência, mas está
por confirmar com os dados reais.

**Fica para depois:** cartão "Último mês completo" no painel (resto da fase 5) e a fase 6.

**Ficheiros:** novo `tests/test_extrato_saldo_referencia.py`; alterados `app/configuracao.py`,
`app/extrato_conferencia.py`, `app/extrato_resumo.py`, `app/dashboard.py`, `app/main.py`, `app/rotas_conferencia.py`,
`app/templates/extrato.html`, `app/templates/extrato_rotas.html`, `app/templates/dashboard.html`,
`app/static/css/pwm.css`, `CLAUDE.md`, `docs/especificacao-extratos.md`, este registo.

---

## Sessão 08/12/2026 — extrato-fase-5-creditos-e-conferencia-pwm
Esquema **v10** (sem mudança) · 888 testes (864 + 24), corridos pelo Claude num venv à parte (Windows, Python 3.14.6)

**Objetivo:** a parte da fase 5 de `docs/especificacao-extratos.md` pedida pelo dono: créditos (juros e capital) e
conferência com o check-in (secções 7 e 8). As tabelas e ligações já vinham da v10: **sem migração**.

**Créditos (`app/extrato_resumo.py`):**
- Prestação = o que saiu nas categorias de **despesa** ligadas a uma plataforma da categoria `credito`.
- Juros da prestação do mês M = `−ganho` do registo dessa plataforma em **M+1**:
  `−(saldo(M+1) − saldo(M) − aporte(M+1))` (saldo guardado negativo). Exige os registos de M **e** de M+1 (um registo
  mais antigo daria juros de dois meses); sem eles, `falta` diz qual e a prestação conta inteira como despesa.
- Juros negativos ou maiores do que a prestação (ou prestação ≤ 0): `aviso` e a prestação conta inteira como despesa
  (não se inventa um capital com dados errados).
- Capital = prestação − juros: sai das despesas e entra na poupança do mês (`ResumoMes.capital_cent`,
  `juros_cent`, `creditos`, `creditos_por_confirmar`, `mes_seguinte`). A identidade "nenhum cêntimo perdido" mantém-se.
- Despesa por categoria: a linha da prestação mostra só os juros (no mês, no anterior e na média), com
  `LinhaDespesa.capital_cent` para o ecrã dizer quanto passou para a poupança; a linha fica visível mesmo a 0 € (crédito
  a 0 %). Com várias categorias no mesmo crédito, o capital reparte-se pela proporção da prestação (o arredondamento
  fica na última). A evolução e o gráfico já usam os valores separados.

**Conferência (`app/extrato_conferencia.py`, novo):**
- **Rotas:** criar, editar (nome, conta intermédia opcional, destinos) e apagar (só sem categorias ligadas). Nome
  único sem contar acentos nem maiúsculas; **uma plataforma só pode ser destino de uma rota**. Créditos não aparecem
  como destino.
- **Conferência do mês M** com os aportes do registo **M+1**: uma linha por rota (o que saiu para a rota + o que foi
  direto a plataformas da rota, ex.: um levantamento que volta, vs soma dos aportes dos destinos com registo; os sem
  registo listados), uma por plataforma ligada fora de rotas, e os créditos (prestação vs aporte). Diferença =
  extrato − check-in. À parte, os aportes do check-in de plataformas sem ligação ao extrato. Só lê: nunca altera o
  check-in (testado).
- Categorias: `classificacao.editar_categoria(..., rota_id=)`, plataforma **ou** rota (recusa as duas). No ecrã, o
  campo "plataforma" aceita `r<id>` para uma rota (a lista tem dois grupos, Plataformas e Rotas); o valor numérico
  continua a ser plataforma (compatível com a fase 3).

**Ecrãs:** `/extrato/rotas` (novo, `app/rotas_conferencia.py` + `extrato_rotas.html`, link "Rotas" no cabeçalho do
extrato); em `/extrato`, tabela "Créditos" no resumo (prestação, juros, capital, "juros por confirmar no check-in de
MM-AAAA" ou aviso) e secção **"Conferência com o check-in"** (tabela, "bate" a verde, causas normais de diferença, aviso
quando ainda não há check-in de M+1). Sai o aviso provisório da fase 4.

**Fica para depois (resto da fase 5 da especificação):** saldo da Conta Principal vs check-in, despesa de referência
automática (6 meses completos) e cartão "Último mês completo" no painel.

**Testes:** `tests/test_extrato_creditos.py` (12: sem e com check-in de M+1 calculado à mão, nenhum cêntimo perdido,
falta o registo de M, juros impossíveis, crédito a 0 %, plataforma que não é crédito, despesa por categoria só com
juros, duas categorias no mesmo crédito, evolução, ecrã) e `tests/test_extrato_conferencia.py` (12: rotas, validações,
apagar, categoria com rota, conferência sem check-in, a bater, com diferenças e sem registo, nunca altera o check-in,
aporte sem movimento, ecrãs).

**Verificado:** 888 testes; no browser com uma base fictícia temporária: juros 150,00 € / capital 450,00 € no resumo,
conferência com rota +100,00 €, plataforma −25,00 €, crédito "bate"; 11-2026 com "juros por confirmar no check-in de
12-2026"; `/extrato`, `/extrato/rotas` e `/extrato/categorias` sem scroll horizontal a 420 px; sem erros de JavaScript.

**Por confirmar:** `pytest -q` no venv do Windows do dono; com a base real: ligar as prestações aos créditos, criar as
rotas (Revolut, ActivoBank) e conferir 10-2026 e 11-2026 com os check-ins de 11 e 12-2026.

**Ficheiros:** novos `app/extrato_conferencia.py`, `app/rotas_conferencia.py`, `app/templates/extrato_rotas.html`,
`tests/test_extrato_creditos.py`, `tests/test_extrato_conferencia.py`; alterados `app/extrato_resumo.py`,
`app/classificacao.py`, `app/rotas_classificacao.py`, `app/rotas_extrato.py`, `app/main.py`,
`app/templates/extrato.html`, `app/templates/extrato_categorias.html`, `app/static/css/pwm.css`, `CLAUDE.md`,
`docs/especificacao-extratos.md`, este registo.

---

## Sessão 08/12/2026 (continuação) — despesa por categoria simplificada
Esquema **v10** (sem mudança) · 864 testes (861 + 3), corridos pelo Claude num venv à parte (Windows)

**Problema (visto pelo dono no ecrã com os dados reais, depois de `7b4441c`):** a tabela misturava linhas de grupo
(Habitação, Alimentação, Transportes = soma das categorias por baixo) com as categorias, sem se perceber que eram somas;
não havia forma de ver que movimentos davam cada valor; a "Média" (um só mês completo) repetia o mês anterior. Nas
capturas do dono o negrito e o recuo das linhas de grupo não apareciam: causa provável, o browser a usar o `pwm.css`
antigo (o `StaticFiles` não manda `Cache-Control`). Por confirmar: não foi reproduzido.

**Decisões do dono (08/12):** lista simples por categoria, com os movimentos ao carregar; gráfico da evolução com os
últimos 12 meses.

**Mudanças:**
- `despesa_por_categoria` devolve `categorias` (lista sem grupos, da que gastou mais no mês para a que gastou menos;
  empate pelo mês anterior) e cada linha traz os `movimentos` do mês (data, descritivo, montante com o sinal do extrato).
  **Diferença passa a ser mês − mês anterior** (as duas colunas ao lado). A média só se mostra com **3 ou mais meses
  completos** antes do mês (`mostra_media`, `MINIMO_MESES_MEDIA`); continua calculada até 6.
- Ecrã: cada categoria é um `<details>` (abre sem JavaScript); a 420 px ficam nome, mês e diferença.
- `dados_grafico` usa só os últimos 12 meses (`MESES_GRAFICO`); a tabela da evolução tem todos.
- `base.html`: `pwm.css?v=<data do ficheiro>` (`versao_css` em `web.py`), para o browser buscar o CSS novo depois de
  cada `git pull`. `test_layout.py` ajustado.

**Verificado:** 864 testes; no browser com dados fictícios: 1280 e 420 px sem scroll horizontal, o clique abre os
movimentos, sem erros de JavaScript. **Por confirmar:** o ecrã com os dados reais.

**Ficheiros:** `app/extrato_resumo.py`, `app/web.py`, `app/templates/base.html`, `app/templates/extrato.html`,
`app/static/css/pwm.css`, `tests/test_extrato_resumo.py`, `tests/test_layout.py`, este registo.

---

## Sessão 08/12/2026 — extrato-fase-4-resumo-despesa-por-categoria-pwm
Esquema **v10** (sem mudança) · 861 testes (833 + 28), corridos pelo Claude num venv à parte (Windows, Python 3.14)

**Objetivo:** fase 4 de `docs/especificacao-extratos.md`: resumo do mês, despesa por categoria com comparação e
evolução mensal. Só leitura: **sem migração**.

**`app/extrato_resumo.py` (novo, lógica sem web):**
- **Mês completo** (`meses_completos`): há um extrato com data de geração **depois** do último dia do mês (gerado no
  próprio dia 30/31 ainda não conta). Só meses com movimentos.
- **Resumo** (`resumo_mes`, `ResumoMes`): receitas = soma das entradas das categorias de receita; despesas e poupança
  = o que saiu (positivo), com estornos e levantamentos a abater; internos e por classificar à parte, com sinal.
  `taxa_poupanca = (receitas − despesas) ÷ receitas` em `Fraction`, `None` sem receitas; `percentagem_texto` arredonda
  a uma casa só na apresentação (metades para longe do zero, `arredondar`). Detalhe dos internos por categoria (saldo
  líquido; cobre o D1 sem depender do nome da categoria). Garantia testada: receitas − despesas − poupança + internos +
  pendentes = soma dos montantes do mês = variação do saldo da conta.
- **Despesa por categoria** (`despesa_por_categoria`): por grupo e categoria (só despesas), mês, mês anterior, média e
  diferença (mês − média). A média usa **até 6 meses completos antes do mês escolhido** (o próprio mês fica de fora);
  um mês sem despesa numa categoria conta como zero; arredondada ao cêntimo no fim. Sem meses completos antes: sem
  média ("—"). Categorias inativas contam na mesma (os movimentos existem).
- **Evolução** (`evolucao`, `dados_grafico`): um resumo por mês, com a marca "parcial".
- **Mês por defeito:** o último completo; sem nenhum, o mais recente.

**Ecrã `/extrato?mes=AAAA-MM`** (`rotas_extrato._resumo`, `extrato.html`): seletor de meses (links, sem JavaScript);
avisos de mês parcial e de pendentes (com link para a revisão); caixa do resumo; tabela da despesa por categoria
(grupo em negrito, diferença a vermelho quando gastou mais do que a média); gráfico de barras (Chart.js local) e tabela
da evolução. Um mês inválido ou sem movimentos no endereço cai no mês por defeito. Filtro novo `percentagem` em
`web.py`. A 420 px esconde-se a coluna "mês anterior" da despesa e a "Poupança" da evolução (está no gráfico).

**Decisão provisória (até à fase 5):** as prestações dos créditos contam **inteiras como despesa**; o ecrã diz que o
capital amortizado ainda não é separado. A fase 5 separa juros/capital com o check-in de M+1.

**Testes:** `tests/test_extrato_resumo.py` (28: datas e arredondamentos, mês completo na fronteira, resumo de um mês
calculado à mão, nenhum cêntimo perdido, estornos, taxa negativa e sem receitas, médias com 0, 1, 2 e no máximo 6
meses, soma das categorias = despesa do mês, ecrã com mês por defeito, pendentes, internos, parcial, meses inválidos).

**Verificado:** 861 testes; no browser, base temporária com movimentos fictícios: 1280 e 420 px sem scroll horizontal,
gráfico desenhado, sem erros de JavaScript.

**Por confirmar:** `pytest -q` no venv do Windows do dono; os números com os extratos reais de outubro e novembro
(depois de classificados). O primeiro mês carregado pode começar a meio (o extrato não cobre o dia 1): a regra da
especificação considera-o completo na mesma; confirmar no ecrã se outubro de 2026 começa no dia 1.

**Ficheiros:** novos `app/extrato_resumo.py`, `tests/test_extrato_resumo.py`; alterados `app/rotas_extrato.py`,
`app/web.py`, `app/templates/extrato.html`, `app/static/css/pwm.css`, `CLAUDE.md` (mapa do código), este registo.

---

## Sessão 08/12/2026 — extrato-fase-3-categorias-regras-revisao-pwm
Esquema **v10** (sem mudança) · 833 testes (774 + 59), corridos pelo Claude num venv à parte (Windows, Python 3.14.6)

**Objetivo:** fase 3 de `docs/especificacao-extratos.md`: categorias editáveis, regras e revisão dos movimentos por
classificar. As tabelas já vinham da v10: **sem migração**.

**`app/classificacao.py` (novo, lógica sem web):**
- **Categorias:** árvore Tipo › Grupo › Categoria (`arvore`, `categorias`); criar, renomear, subir/descer e apagar
  grupos (só vazios); criar categorias, editar (nome, grupo de qualquer tipo, plataforma ligada, ativa), subir/descer e
  apagar (só sem movimentos nem regras: senão desativa-se). Nomes únicos no grupo sem contar acentos nem maiúsculas,
  máximo 40 caracteres. Mudar de grupo põe a categoria no fim do grupo novo.
- **"Amortização de capital" (Poupança) protegida:** reconhecida pelo tipo + nome normalizado (sem coluna nova); não se
  edita, não se apaga, fica fora da revisão e das regras, e o nome fica reservado em Poupança. É a fase 5 que a calcula.
- **Regras:** `padrao` guardado normalizado (`extrato.normalizar`), condição "contém"; `sinal` e `montante_cent` (com
  sinal) opcionais; montante exige sentido; regra igual (padrão + sinal + montante) recusada. Prioridade em SQL:
  com montante, padrão mais longo, mais recente. Só classificam pendentes; regras de categorias inativas não se
  aplicam. **Editar ou apagar** uma regra devolve os movimentos que ELA classificou a "por classificar" e volta a
  aplicar as regras (os manuais nunca mudam). `vezes_aplicada` é cumulativo; o ecrã mostra também quantos tem agora.
- **Proposta de padrão** (`propor_padrao`): tira palavras só de algarismos/pontuação no início e no fim e os
  algarismos no fim da última palavra (`12345678 gg0000000-e00000000` → `gg0000000-e`; `(65/480)` sai). O resultado é
  sempre um pedaço contínuo do descritivo, por isso apanha o movimento de onde nasceu. Transferências, "Trf",
  levantamentos e depósitos vêm **sem** regra marcada (`propor_regra_por_defeito`).
- **Revisão** (`classificar`): tudo ou nada; primeiro as escolhas manuais (origem `manual`, também para corrigir um
  movimento classificado por regra), depois as regras pedidas (sentido = o do movimento; montante exato opcional; o
  texto tem de aparecer no descritivo desse movimento), que classificam os outros pendentes. Duas linhas com a mesma
  regra criam uma. Um movimento posto de volta em "por classificar" não é reclassificado no mesmo instante. Um pedido
  de regra numa linha deixada sem categoria é ignorado (a caixa vem marcada por defeito; visto no browser: sem isto,
  gravar uma revisão parcial falhava).

**Ecrãs (`app/rotas_classificacao.py`, novo; `APIRouter` registado no `main.py`):**
- `/extrato/categorias` (`extrato_categorias.html`): um bloco por grupo, uma linha por categoria (nome, grupo,
  plataforma, ativa, Gravar, ↑ ↓, Apagar se não estiver em uso), criar categoria e grupo; erro junto da linha com o
  que foi escrito.
- `/extrato/regras` (`extrato_regras.html`): nova regra e lista pela ordem de prioridade, editar e apagar.
- `/extrato/revisao?mes=AAAA-MM[&todos=1]` (`extrato_revisao.html`): meses com o número por classificar (por defeito
  o mais antigo com pendentes), lista empilhada (cabe a 420 px), categoria numa lista agrupada Tipo › Grupo, "Criar
  regra" com o texto proposto e "só com este montante"; com `todos=1` mostra os classificados (origem e regra) para
  corrigir ou desfazer. Uma categoria inativa já escolhida aparece na lista como "(inativa)", para o movimento não a
  perder ao gravar a página. Barra "Gravar a revisão" fixa no fundo.
- `/extrato`: depois de "Gravar" aplica as regras aos pendentes e diz quantos classificou; nova tabela
  "Classificação" (movimentos e por classificar por mês, com link para a revisão) e links para os três ecrãs.
- Cada gravação faz a cópia de segurança (as tabelas já estavam em `backup.TABELAS` desde a v10).

**Testes:** `tests/test_classificacao.py` (42: categorias, proteção, propostas de padrão, prioridade, sinal e montante,
editar/apagar regras, revisão tudo-ou-nada, revisão parcial, soma por tipo + pendentes = total, `foreign_key_check`),
`tests/test_main_classificacao.py` (17: os três ecrãs, erros com o que foi escrito, cópia feita, regra aplicada ao
gravar o `.xls` fictício).

**Verificado:** 833 testes; no browser, base temporária com o `.xls` fictício: revisão (gravar com regra, mensagem,
"ver todos"), regras e categorias; 420 px sem scroll horizontal nos quatro ecrãs do extrato; sem erros de JavaScript.
Grep sem dados pessoais nos ficheiros novos.

**Por confirmar:** `pytest -q` no venv do Windows do dono; a revisão dos 138 movimentos reais (outubro e novembro) no
ecrã, com a base real. Fica para a fase 5: ligar categorias às **rotas** (tabelas já existem, sem ecrã).

**Ficheiros:** novos `app/classificacao.py`, `app/rotas_classificacao.py`, `app/templates/extrato_categorias.html`,
`extrato_regras.html`, `extrato_revisao.html`, `tests/test_classificacao.py`, `tests/test_main_classificacao.py`;
alterados `app/main.py`, `app/rotas_extrato.py`, `app/templates/extrato.html`, `app/static/css/pwm.css`, `CLAUDE.md`
(mapa do código), este registo.

---

## Sessão 08/12/2026 (continuação) — limpeza de cópias "só de leitura"
Esquema **v10** (sem mudança) · 774 testes (770 + 4), corridos pelo Claude num venv à parte (Windows)

**Problema (visto no ecrã do dono ao gravar o extrato):** "Gravado, mas a cópia de segurança falhou (PermissionError:
[WinError 5] Acesso negado: '…\backup\2026-10-21_200808')". A cópia nova estava feita e completa. Falhava a
limpeza das antigas (37 cópias > 30): as 15 cópias de 21/10 a 01/11 têm o atributo "só de leitura" do Windows (vieram
do computador antigo; as feitas neste não o têm). O `shutil.rmtree` apaga os CSV mas não consegue apagar a pasta, e a
exceção subia de `exportar_csv` como se a cópia tivesse falhado. Reproduzido com uma pasta temporária.

**Correção (`app/backup.py`):**
- `_apagar_pasta` usa `rmtree(..., onexc=_tirar_so_leitura)`: tira o atributo (`os.chmod(S_IWRITE)`) e tenta outra vez.
  Só atua dentro das pastas que a limpeza já ia apagar (padrão de nome das cópias, fora da última de cada mês).
- `_limpar_antigas` continua quando uma pasta falha e devolve as que ficaram. `exportar_csv` levanta então
  `LimpezaIncompleta` (com `copia`, `pastas` e `erro`), **depois** de a cópia nova estar completa.
- `web.backup_depois_de_mudar` devolve um `AvisoCopia` (texto com `grave`): limpeza falhada → aviso amarelo
  "a cópia de segurança foi feita…, mas não foi possível apagar N cópia(s) antiga(s)"; cópia falhada → vermelho, como
  antes. Os oito ecrãs escolhem a cor por `aviso_backup.grave`. O check-in passou a usar o mesmo helper (o texto era
  igual). `/sair` e `python -m app.backup` tratam `LimpezaIncompleta` como cópia feita (a app fecha na mesma).

**Efeito na primeira cópia depois do `git pull`:** a app apaga as cópias a mais pela regra de sempre (30 mais
recentes + última de cada mês): com 38 cópias, as 8 mais antigas (de 21/10 às 20:08 a 22/10 às 12:30, incluindo a
pasta vazia). As outras sete "só de leitura" saem uma a uma nas cópias seguintes.

**Testes:** `tests/test_backup.py` (+3: cópia só de leitura apagada, só no Windows; pasta presa não trava as outras e
a cópia fica completa; gravidade dos dois avisos), `tests/test_sair.py` (+1: limpeza falhada fecha na mesma).

**Ficheiros:** `app/backup.py`, `app/web.py`, `app/main.py`, `app/templates/{aforro,checkin,dashboard,extrato,fiscal,
indices,ips,plataformas}.html`, `tests/test_backup.py`, `tests/test_sair.py`.

**Por confirmar:** `pytest -q` no Windows do dono; na próxima gravação, nenhum aviso e 30 cópias em `backup\`.

---

## Sessão 08/12/2026 — extrato-fase-2-importacao-v10-pwm
Esquema **v10** · 770 testes (721 + 49), corridos pelo Claude num venv à parte (Windows, Python 3.14.6)

**Objetivo:** fase 2 de `docs/especificacao-extratos.md`: esquema v10, importação sem duplicados e ecrã de carregar
com pré-visualização. Categorias, regras e revisão ficam para a fase 3 (as tabelas já existem).

**Esquema v10 (`app/db.py`):** as sete tabelas da secção 11 da especificação, todas de uma vez, para as fases 3 a 5
não precisarem de outra migração. Diferenças face à sugestão: `CHECK` de datas reais em todas as datas (como nas outras
tabelas), `importado_em` e `criada_em` em `AAAA-MM-DD HH:MM:SS`, `linhas_novas <= linhas_lidas`, uma categoria liga-se
a uma plataforma **ou** a uma rota (nunca às duas), `categoria_id` e `origem` são NULL juntos, `regra_id` passa a NULL
se a regra for apagada, índice por `data_operacao`. Categorias e regras com movimentos não se apagam (`RESTRICT`).
**Categorias iniciais com nomes genéricos** ("Corretora A", "PPR A", "Plataforma P2P", "Para conta intermédia A"…) em
vez dos nomes de plataformas e bancos da secção 5 da especificação: regra do `CLAUDE.md` (nada de bancos reais ligados
a contas reais no Git); o dono renomeia-as no ecrã da fase 3. Um teste garante que os nomes reais não aparecem.

**Importação (`app/extrato.py`):**
- `pre_visualizar(conn, extrato)`: período, linhas, novas vs já gravadas (pela chave natural), contagem por mês, saldo
  antes e depois, e avisos que não bloqueiam: buraco antes do ficheiro (o saldo inicial não é o saldo de nenhum
  movimento do último dia gravado anterior), buraco depois (o saldo final não liga ao primeiro dia gravado a seguir),
  movimentos gravados no período que faltam no ficheiro, e data de geração não lida. Quando o primeiro (ou o último)
  movimento do ficheiro já está gravado, os extratos sobrepõem-se e não há buraco desse lado.
- `gravar(conn, extrato)`: uma transação; regista sempre a importação (mesmo com 0 novas: a data de geração é o que
  vai tornar um mês completo) e faz `INSERT OR IGNORE` dos movimentos; devolve (id, novas). Um movimento já gravado
  fica com a categoria que tinha.
- **Entre a pré-visualização e o "Gravar"** o ficheiro não fica em disco nem na memória do servidor (D3): os movimentos
  já lidos vão num campo escondido em JSON (`para_json`) e voltam com `de_json`, que repete as validações (datas reais,
  cêntimos inteiros sem `bool`/`float`, saldo corrido). O titular nunca chega à página porque nunca chegou ao `Extrato`.
- `importacoes(conn)`: lista para o ecrã. `_validar_saldo_corrido` separado de `interpretar` para servir as duas.

**Ecrã `/extrato` (`app/rotas_extrato.py`, `app/templates/extrato.html`):** barra lateral "Extrato"; carregar
(`multipart`, só `.xls`, máximo 2 MB, lido em memória), pré-visualização com "Gravar N movimento(s)" (formulário com
`data-avisar-sair data-por-gravar`), mensagem com novas e já gravadas, cópia de segurança depois de gravar, lista dos
extratos carregados. Filtro novo `dia` em `app/web.py` (AAAA-MM-DD → DD/MM/AAAA).

**Cópias e restauro:** as sete tabelas em `backup.TABELAS` (ordem de carga respeita as chaves estrangeiras) e em
`restauro.TABELAS_OPCIONAIS`; com `extrato_grupos.csv` na cópia, o restauro troca os grupos e categorias iniciais pelos
da cópia (como já fazia com `categorias`).

**Testes:** `tests/test_extrato_importacao.py` (29: sobreposição, mesmo ficheiro duas vezes, buracos dos dois lados,
compras iguais no mesmo dia, categoria preservada, tudo-ou-nada, JSON estragado), `tests/test_main_extrato.py` (14:
ecrã, titular fora da página, da base e das cópias CSV, ficheiros errados, dados estragados), 5 novos em
`tests/test_migracao.py` com o esquema exato da v9 em `tests/esquema_v9.sql` (gerado pelo `app/db.py` de `ed6f6db`),
e ajustes em `test_restauro.py`, `test_layout.py`. A asserção `SCHEMA_VERSION == 9` do teste da v9 passou a não fixar
a versão.

**Verificado:** 770 testes; no browser, base temporária com o `.xls` fictício: pré-visualização, "Gravar", mensagem,
lista; 420 px sem scroll horizontal; sem erros de JavaScript. Extratos reais de outubro e novembro (`data/extratos/`,
fora do Git) lidos por `interpretar` + `pre_visualizar` + `gravar` numa base em memória, mostrando só contagens: ambos
aceites, 0 novas na segunda gravação, 0 avisos, e o saldo final de outubro liga ao inicial de novembro.

**Por confirmar:** `pytest -q` no venv do Windows do dono; carregar os extratos reais **no ecrã** com a base real.
Atualizar o ecrã depois de "Gravar" (F5) volta a enviar o formulário: não duplica movimentos, mas regista outra
importação com 0 novas (como os outros ecrãs, sem redirecionamento).

**Ficheiros:** `app/db.py`, `app/extrato.py`, `app/backup.py`, `app/restauro.py`, `app/web.py`, `app/main.py`,
`app/templates/base.html`; novos `app/rotas_extrato.py`, `app/templates/extrato.html`, `tests/esquema_v9.sql`,
`tests/test_extrato_importacao.py`, `tests/test_main_extrato.py`; testes ajustados `test_migracao.py`,
`test_restauro.py`, `test_layout.py`; `CLAUDE.md` (mapa do código).

---

## Sessão 08/12/2026 — extrato-fase-1-leitura-xls-pwm
Esquema **v9** (sem mudança) · 721 testes (658 + 63), corridos no Windows (Python 3.14.6) num venv à parte com o `xlrd`

**Objetivo:** fase 1 de `docs/especificacao-extratos.md` (secção 13): ler o `.xls` do banco da Conta Principal. Sem
base, sem ecrã: isso é a fase 2.

**`app/extrato.py` (novo):**
- `ler_xls(bytes) -> linhas`: fina, abre em memória com `xlrd` 2.x (nada em disco), procura a folha
  "Saldos e movimentos" sem acentos nem maiúsculas, e devolve as linhas. Avisos do `xlrd` vão para um buffer
  descartado. Qualquer erro de leitura (xlsx, HTML, ficheiro truncado) vira `ErroExtrato` com mensagem clara.
- `interpretar(linhas) -> Extrato`: encontra o cabeçalho pela linha que começa por "Data Operação" (não por uma linha
  fixa), exige exatamente as 5 colunas, converte datas DD-MM-AAAA para AAAA-MM-DD, montante e saldo para cêntimos
  por `Decimal(repr(x))` (o número que o banco escreveu, sem erro de float), inverte para ordem cronológica e
  valida o saldo corrido (`saldo_anterior + montante = saldo`). Linhas vazias ignoradas.
- Recusa o ficheiro inteiro (`ErroExtrato`, subclasse de `ValueError`): cabeçalho ou colunas diferentes, data
  inválida (incluindo datas do Excel em número, que o banco não usa), montante/saldo não numéricos, coluna a mais
  preenchida, nenhum movimento, saldo corrido inconsistente (apanha também ordem trocada e linha em falta).
- `Extrato`: `data_geracao` (linha 1 por extenso → AAAA-MM-DD; `None` se não for reconhecível; a fase 2 trata esse
  caso como mês não completo), `movimentos`, `data_min`, `data_max`, `saldo_inicial_cent`, `saldo_final_cent`.
  `Movimento.mes` = mês civil da Data Operação.
- **Titular (linha 2):** `interpretar` só olha para a linha 1 e para as linhas a partir do cabeçalho; o nome nunca
  entra no `Extrato` nem nas mensagens de erro (há testes para as duas coisas).
- `normalizar(texto)`: minúsculas, sem acentos, espaços colapsados; será usada pelas regras na fase 3.

**Testes:** `tests/test_extrato.py` (63), quase todos sobre `interpretar` com linhas fictícias. Para `ler_xls`,
`tests/dados/extrato_ficticio.xls` (7 movimentos inventados, formato CDFV2 como o do banco) e
`tests/dados/extrato_outra_folha.xls`, gerados por `tests/dados/gerar_extrato_ficticio.py` com `xlwt`
(`xlwt` só serve para refazer estes ficheiros; **não** é dependência da app nem dos testes).

**Dependência nova:** `xlrd==2.0.2` em `requirements.txt` (linha acrescentada à mão em vez de `pip freeze`, para
não arrastar o `xlwt` do venv de trabalho).

**Ficheiros:** `app/extrato.py`, `tests/test_extrato.py`, `tests/dados/*` (novos); `requirements.txt`, `CLAUDE.md`
(mapa do código).

**Por confirmar:** `pip install -r requirements.txt` e `pytest -q` no venv do Windows do dono; leitura do extrato real
de outubro (só na fase 2, com o ecrã de carregar).

---

## Sessão 07/12/2026 — ips-classes-e-visao-fiscal-pwm
Esquema **v9** · 658 testes (606 + 52), corridos no Windows (Python 3.14.6)

**Objetivo:** os pontos (3) e (4) das prioridades de 06/12: IPS mínimo com alocação por classe de ativo, e visão fiscal.

**IPS e classes (`app/ips.py`, ecrã `/ips`):**
- Classes fixas no código: ações, obrigações e dívida pública, ouro, liquidez, crédito P2P, cripto, outros (mais
  "por classificar"). Ficam no código e não numa tabela editável porque o IPS compara-se com elas e uma classe nova
  sem significado estragava a comparação; uma classe nova é uma linha em `ips.CLASSES`, sem migração.
- Composição por plataforma em % (soma exatamente 100 %). Sem composição escrita vale a classe por defeito da
  categoria (`CLASSE_POR_CATEGORIA`: contas, trânsito, fundo de liberdade, viagens e numerário = liquidez; P2P;
  cripto; poupança = obrigações). Investimento, reforma e categorias criadas na app ficam "por classificar", para
  o painel nunca inventar uma classe a uma carteira mista.
- O saldo divide-se pelas classes sem perder cêntimos (maiores restos). Percentagens e bandas em frações exatas.
- Perímetro = património financeiro (sem créditos nem casa), todas as ativas com saldo positivo, independentemente
  da caixa "entra na alocação" (que continua a servir só o donut por categoria).
- IPS: quatro textos livres, data de revisão gravada sozinha, alvo por classe (somam 100 %) e margem opcional. O painel
  diz "dentro/acima/abaixo da margem" só quando há margem. **A app não sugere alvos** (decisão do dono).

**Fiscal (`app/fiscal.py`, ecrã `/fiscal`):** custo de aquisição numa data + taxa, por plataforma. Custo atual = custo
escrito + aportes das leituras posteriores à data (registos sem data de leitura contam pelo mês). Imposto latente =
ganho positivo × taxa, ao cêntimo; perdas não dão imposto. "Diferença face a 28 %" mostra o que uma taxa mais baixa
(ex.: um PPR) poupa. Um aporte negativo depois da data marca a linha "a atualizar" (um levantamento tira custo na
proporção do vendido, não pelo valor). O painel mostra "Impostos latentes" e o património líquido depois de impostos
quando há pelo menos um custo escrito. A app não decide o regime fiscal: a taxa é escrita pelo dono (por defeito 28 %).

**Organização:** `app/web.py` (templates, filtros, cópia depois de gravar) e um `APIRouter` por ecrã novo
(`rotas_ips.py`, `rotas_fiscal.py`), para o `main.py` deixar de crescer. O `main.py` reexporta os nomes antigos
(`_backup_depois_de_mudar`, `_form_texto`, `templates`), por isso o resto do código e os testes não mudaram.

**Ficheiros:** `app/db.py`, `app/backup.py`, `app/restauro.py`, `app/dashboard.py`, `app/main.py`, `app/ips.py` (novo),
`app/fiscal.py` (novo), `app/web.py` (novo), `app/rotas_ips.py` (novo), `app/rotas_fiscal.py` (novo),
`app/templates/{ips,fiscal,_classes}.html` (novos), `base.html`, `dashboard.html`, `app/static/css/pwm.css`,
`README.md`, `CLAUDE.md`, `.gitignore` (`estado-projeto*.md`); testes `test_ips.py`, `test_fiscal.py`,
`test_main_ips_fiscal.py` (novos), `test_migracao.py` (+3, com `tests/esquema_v8.sql`), ajustes em
`test_creditos_casa.py`, `test_restauro.py`, `test_layout.py`.

**Verificado:** 658 testes no Windows; no browser, numa base de demonstração fictícia: `/ips` com a alocação e as
plataformas "por defeito"/"por classificar", composição 80/20 gravada, alvos gravados e o painel com a barra por classe,
"abaixo da margem" e o aviso de "por classificar"; `/fiscal` com custo gravado e o imposto certo (230,99 € × 28 % =
64,68 €); sem scroll horizontal a 420 px em `/`, `/ips` e `/fiscal/…`; sem erros de JavaScript.
**Por confirmar:** a migração da base real para a v9 (no primeiro arranque depois do pull).

---

## Sessão 06/12/2026 (2) — creditos-e-casa-patrimonio-liquido-pwm
Esquema **v8** · 606 testes (587 + 19 em `tests/test_creditos_casa.py`), corridos no Windows (Python 3.14.6)

**Objetivo:** o painel passa a mostrar o património líquido (ativos − dívidas), com os créditos e a casa.

**Decisão de desenho:** créditos e casa são plataformas em duas categorias novas, sem tabelas novas. Assim o check-in,
as cópias de segurança, o restauro, o gráfico da evolução e o histórico servem sem mudanças. As regras dependem do
**código** da categoria (`credito`, `imovel`), nunca do nome, por isso as duas categorias não se apagam.
- **Crédito:** saldo guardado negativo. No check-in escreve-se o capital em dívida em positivo, como no banco (um valor
  negativo é recusado, para o sinal nunca ficar trocado); o aporte é a prestação paga (o plano mensal pré-preenche-a).
  Ganho = saldo − anterior − aporte = **−juros**; sem aviso "ganho negativo" (`calc.calcular_serie(avisar_ganho_negativo=False)`).
  Calcula sempre ganho e nunca entra na alocação (`plataformas.validar` ignora as caixas).
- **Casa:** valor estimado (decisão do dono: começa no preço de compra). Nunca calcula ganho nem entra na alocação. A
  variação do valor aparece em "De onde veio o crescimento" como **reavaliação da casa** (5.ª parte; as partes
  continuam a somar a variação).
- **Painel:** `Totais.dividas_cent`, `casa_cent` e `ativos_cent`; o título passa a "Património líquido" quando há
  créditos ou casa. A alocação deixa-os de fora, e o perímetro "Património todo" da comparação com índices passa a
  ser só o financeiro (`categorias.FORA_DO_FINANCEIRO`): juros e uma casa avaliada à mão baralhavam a rentabilidade.
- **Restauro:** uma cópia anterior à v8 não traz as duas categorias; `restauro.restaurar` acrescenta-as
  (`db.garantir_categorias_v8`, sem commit próprio, dentro da transação). `backup.TABELAS` não muda.
- Ficou de fora: Euribor como índice (a comparação mede rentabilidades; a Euribor é uma taxa) e os dados do contrato
  (taxa, prazo, prestação) para simular a amortização: ficam para uma versão seguinte, se forem precisos.

**Ficheiros:** `app/db.py`, `app/categorias.py`, `app/plataformas.py`, `app/checkin.py`, `app/calc.py`,
`app/dashboard.py`, `app/restauro.py`, `app/templates/{dashboard,checkin,plataformas}.html`, `README.md`, `CLAUDE.md`,
testes (`test_creditos_casa.py` novo; `test_categorias.py`, `test_migracao.py`, `test_restauro.py`, `test_crescimento.py`
ajustados às duas categorias novas).

**Verificado:** 606 testes no Windows; no browser, numa base de demonstração fictícia: painel com "Património líquido",
ativos/casa/dívidas e a reavaliação da casa; check-in de um crédito (capital em positivo → gravado negativo, ganho = −juros,
sem aviso). **Verificado no computador do dono (capturas, 06/12):** a base real migrou para a v8 no arranque ("Créditos" e "Casa" na lista, "não se apaga"); as plataformas criadas nas duas categorias ficaram com as caixas impostas (crédito: ganho sim, alocação não; casa: não, não). Commits `056aed8` (código) e `c96407b` (docs).

---

## Sessão 06/12/2026 — revisao-geral-e-copia-externa-pwm
Sem mudança de esquema (continua v7) · 587 testes (561 + 26 novos), confirmados no Windows

**Revisão geral do projeto.** Principal risco encontrado: desde que o projeto saiu do OneDrive (29/11), as cópias
de segurança vivem só em `backup\`, no mesmo disco que a base. Uma avaria ou um roubo levava as duas.

**O que mudou:**
- `app/copia_externa.py` (novo): copia para `<disco>:\PWM-copias` as pastas de `backup\` que lá faltam. Cada uma
  passa por `.tmp` + rename e é comparada byte a byte com a original. Nunca apaga nada no disco externo, por isso o
  histórico completo fica lá. Procura a pasta nas letras D: a Z:, porque a letra da pen muda. `PWM_COPIA_EXTERNA`
  substitui a procura. A procura salta o disco onde estão as cópias locais. Grava a data em
  `backup\copia-externa.txt`.
- `scripts/pwm.bat`: corre `python -m app.copia_externa` depois do backup do arranque.
- `POST /sair`: depois do backup, faz a cópia externa se a pen estiver ligada. Nunca bloqueia o fecho: só informa
  no ecrã final.
- Painel: aviso quando nunca houve cópia externa ou quando a última tem mais de 35 dias (`DIAS_AVISO`).
- `tests/conftest.py`: `PWM_COPIA_EXTERNA` aponta sempre para uma pasta inexistente, para os testes nunca
  escreverem numa pen real ligada ao computador do dono.

**Decisões do dono (06/12):** cópia em disco externo ou pen, **sem cifra**. O `estado-projeto.md` da pasta é a
fonte da verdade (a cópia nos documentos do Projeto claude.ai foi apagada). O Claude corre o `pytest` e o dono faz
o git.

**Correção no mesmo dia:** a primeira versão recusava em `sincronizar` qualquer destino na mesma letra das cópias
locais. No Windows os testes usam pastas temporárias em C:, por isso 8 testes falharam no `pytest` do dono (579 passaram).
A regra passou para a procura automática (`encontrar_destino` salta esse disco); um destino dado em `PWM_COPIA_EXTERNA`
é uma escolha explícita e não é filtrado.

**Verificado:** 583 passam e 4 falham na shell Linux do Claude (Python 3.10, SQLite 3.37). As 4 falhas são de
`test_migracao.py` e já existiam antes desta mudança: esse SQLite aceita `2026-02-30` nos `CHECK` com `date()`.
**Verificado no Windows (sessão 22, 06/12):** `pytest -q` no venv do dono (Python 3.14.6): 587 passam, 1 aviso conhecido.
**Por confirmar:** a cópia real numa pen no `pwm.bat` e no "Guardar e sair".

---

## Sessão 30/11/2026 — correcao-dados-11-2026-pwm
Sem alterações ao código · 561 testes (sem alterações)

**O que mudou:** nada no código nem no esquema. Foram corrigidos pelo ecrã os dados do check-in de 11-2026 que a sessão anterior tinha marcado como anomalias.

**Causas (todas de dados, nenhuma do código):**
- Aporte pré-preenchido gravado sem o depósito estar no saldo da leitura (o depósito foi feito depois da data da leitura): dá um ganho negativo artificial. Afetou três plataformas.
- Um levantamento não registado como aporte negativo: dá um ganho negativo igual ao valor levantado.
- Um valor de índice de preços mal escrito: dá uma variação impossível.

**Decisões**
- Regra de uso mantida: o aporte pré-preenchido só vale se o depósito já estiver no saldo lido; confirmar cada linha com o extrato antes de gravar. Uma proposta de gravar o aporte a 0 por defeito foi discutida e **não adotada** (os aportes de cada mês estão feitos antes da leitura do mês seguinte).
- Um depósito feito depois da data da leitura pertence ao mês seguinte.
- Índice de inflação: escreve-se o último valor publicado à data da leitura (o INE publica o do mês anterior por volta do dia 10–13).

**Por confirmar:** o valor de setembro do índice de preços no INE (a dedução assenta no valor de outubro e na variação homóloga); a situação de uma conta de reforma de terceiro (sem acesso à informação).

**Verificado no Windows (output e ecrã do dono):** `git status --short` vazio; `git pull --ff-only` "Already up to date"; `pytest -q` 561 passed, 1 aviso conhecido; painel e `/indices` com os valores corrigidos.

**Esquema:** sem alterações (versão 7).

---

## Sessão 29/11/2026 — migracao-para-este-computador-pwm
Commit `26498cc` (só `CLAUDE.md`) · 561 testes (sem alterações ao código)

**O que mudou:** o projeto passa a viver em `C:\Users\User\Projetos\personal-wealth-manager`, fora do OneDrive,
e o modelo de trabalho muda: o Claude (conversa com ligação ao computador) edita os ficheiros pelo filesystem e o
dono corre `pytest` e `git` nos comandos que o Claude dá. Substitui o modelo de 21/10 (Claude Code na cloud, pasta
local só com `git pull`).

**Ficheiros:** `CLAUDE.md` (secção "Modelo de trabalho"; passos 1 e 3 do início da sessão).

**Decisões**
- O Claude não corre comandos no computador do dono, por isso nunca dá testes por passados sem o output dele.
- Antes de cada commit: `git status --short` e `git diff --stat`, para confirmar que só mudou o que devia.
- Se o `git pull --ff-only` falhar por alterações locais: parar e perguntar; nunca `reset --hard` nem `push --force`.
- Identidade do Git definida só neste repositório (sem `--global`), a mesma dos commits anteriores.
- A base real foi recriada com `python -m app.restauro` a partir da cópia de 01/11 (a base de 21/10 ficou à parte).

**Verificado no Windows (output do dono):** `pip install -r requirements.txt` sem erros; 561 testes a passar no
Python 3.14 (1 aviso conhecido); restauro sem erros; `pwm.bat` arranca e `/`, `/indices` e `/aforro` respondem 200;
"Guardar e sair" fecha a app; `git pull --ff-only` "Already up to date"; `git push` para `main` funciona.
No ecrã (capturas do dono): painel, `/indices` e `/aforro` com os dados de 01/11; o total do painel é a soma exata das
12 plataformas da cópia. **Por confirmar:** três anomalias nos dados de 11-2026 (não são erros do código): variação de
−4,17 % no índice de inflação, ganho de −495,86 € na Trade Republic com aporte 0, e XTB/Degiro muito abaixo do IWDA.

**Esquema:** sem alterações (versão 7).

---

## Sessão 01/11/2026 — simulacao-certificados-aforro-pwm
Commits `461c199` (esquema v7 e motor), `bfb55ce` (ecrã e painel) · 561 testes (+42; 519 antes)

**Pedido:** ver a previsão do valor final dos Certificados de Aforro (opção B escolhida pelo dono: simulação por
subscrição, em vez de uma estimativa a partir do saldo).

**Decisões**
- **Regras da série E** da Portaria n.º 329-A/2017: taxa base = Euribor 3M + 1 p.p., entre 0 % e 3,5 %; taxa do
  trimestre = taxa base no início do trimestre + prémio (0,5 p.p. do 2.º ao 5.º ano, 1 p.p. do 6.º ao 10.º);
  juros trimestrais no dia da subscrição (dia inexistente → dia 1 do mês seguinte), capitalizados líquidos de IRS
  (28 %); reembolso no 10.º aniversário.
- **Cenários, não previsão:** o valor final depende da Euribor futura. Mínimo (taxa base 0 %) e máximo (3,5 %) são
  limites das regras; o do meio usa a taxa base atual escrita pelo dono (constante até ao fim).
- **Parte do valor unitário do último extrato** (não do histórico de taxas, que a app não tem). Os vencimentos até
  à data do extrato, inclusive, contam como capitalizados.
- **Por confirmar:** juro do trimestre = taxa anual ÷ 4 e valor unitário arredondado às 5 casas em cada
  vencimento (a Portaria não diz). O ecrã mostra o valor unitário previsto para o próximo vencimento, para comparar
  com o extrato seguinte. O arredondamento pesa menos de 1 € no total.
- **A série valida-se no código**, não num CHECK: acrescentar a série F não obriga a refazer a tabela.
- Sem ligação ao saldo do check-in: o saldo da plataforma continua a ser o que conta para o património.
- Contas em `Fraction`; dinheiro em cêntimos; valor unitário em centésimas de milésima; taxas em milésimas de p.p.

**O que mudou**
- `app/db.py`: esquema v7. `app/backup.py`: `subscricoes_aforro.csv`. `app/restauro.py`: tabela opcional.
- `app/aforro.py` (novo): regras da série, datas de vencimento, capitalização, cenários, validação, gravação,
  taxa base atual (em `configuracao`).
- `app/main.py`: rotas `/aforro` (lista, criar, editar, apagar, `/aforro/taxa`); filtros `data`, `inteiro`, `vu`,
  `taxa`; o painel recebe `aforro`.
- `app/templates/aforro.html` e `_aforro_resumo.html` (novos); `dashboard.html` (secção antes de "Planos");
  `base.html` (ligação na barra lateral); `pwm.css`.
- `scripts/seed_demo.py`: uma subscrição fictícia e taxa base 2,8 %.
- Testes: `tests/test_aforro.py` (novo), `tests/test_main_aforro.py` (novo), `tests/test_migracao.py` (+3, com o
  esquema exato da v6 em `tests/esquema_v6.sql`), `tests/test_seed_demo.py` (+1), `tests/test_restauro.py`.

**Verificado:** 561 testes (Python 3.13, cloud). No Chromium com a demo: `/aforro` e painel sem erros de
JavaScript e sem scroll horizontal a 1280 e 420 px; "Guardar e sair" pergunta com a taxa base alterada.
**Por confirmar no Windows:** migração 6 → 7 no arranque e `subscricoes_aforro.csv` na cópia de segurança.

---

## Sessão 22/10/2026 — comparacao-com-indices-pwm
Commits `313445a` (esquema v6), `e51be38` (índices e check-in), `96bd809` (painel), `8fc1d7e` (ecrã estreito)
· 519 testes (+58; 461 antes)

**Pedido:** comparar o património com índices de referência (opção escolhida pelo dono: índices definidos por
ele, valor escrito à mão no check-in). A app continua offline: nada é descarregado.

**Decisões**
- **Rentabilidade ponderada no tempo** (sem contar com os aportes), porque a variação do saldo mistura dinheiro
  novo com rendimento. Por mês: `soma dos ganhos ÷ dinheiro em jogo no início do mês`, encadeado entre os dois
  meses com valor do índice (`dashboard._rentabilidades` e `_comparar`). Dinheiro em jogo: saldo anterior +
  aporte nas plataformas com ganho registadas no mês (os aportes fazem-se no início do mês); saldo anterior nas
  não registadas (rende 0 nesse mês; o ganho aparece todo quando voltam) e nas sem ganho (o dinheiro parado conta
  e rende 0). Os salários entram depois da leitura e não contam como dinheiro em jogo, por isso o aporte de um
  mês não é contado duas vezes (conta à ordem + plataforma).
- **Perímetro por índice:** uma categoria ou o património todo. Comparar um índice de ações com o património
  todo (PPR, certificados, contas à ordem) seria injusto; a inflação compara-se com o património todo.
- **Um índice é qualquer série:** nível de um índice, preço de um ETF de acumulação (já inclui dividendos e
  custos) ou índice de preços. Só as variações contam. A inflação sai com atraso: escreve-se o último valor
  publicado; o desfasamento é constante, as variações continuam comparáveis.
- **Valores como inteiros** em décimas de milésima (`indices.ESCALA = 10 000`), como o dinheiro em cêntimos. As
  variações calculam-se com `Fraction` (exatas) e só passam a `float` na apresentação.
- **Anualização só a partir de 12 meses**; com menos, a diferença é sobretudo ruído e o ecrã diz isso. Métricas
  ajustadas ao risco (volatilidade, Sharpe, tracking error) ficam de fora: com dados mensais precisam de 24 a 36
  meses para dizerem alguma coisa.
- **"Este ano"** começa no primeiro mês do ano com valor do índice, a mesma regra da variação do período.
- **Valores no check-in**, na mesma gravação tudo-ou-nada; em branco não mexe. Para corrigir, regrava-se o mês;
  apagar um valor faz-se em `/indices` (para um valor escrito no mês errado).
- Índice com valores não se apaga: desativa-se (sai do check-in e do painel, guarda o histórico).

**O que mudou**
- `app/db.py`: esquema v6 (tabelas novas, vazias numa base antiga). `app/backup.py`: `indices.csv` e
  `valores_indice.csv`. `app/restauro.py`: as duas tabelas são opcionais (cópias v5 restauram-se).
- `app/indices.py` (novo): validação dos valores, criar/editar/desativar/apagar, valores por mês.
- `app/calc.py`: `texto_para_decimal` separado de `euros_para_cent` (mesmas regras para euros e índices; a
  mensagem do valor ambíguo passa a dizer "casas decimais").
- `app/checkin.py`: `gravar_checkin(..., valores_indices=)`, `Resultado.erros_indices` e `indices_gravados`.
- `app/categorias.py`: uma categoria usada como perímetro de um índice não se apaga.
- `app/dashboard.py`: `ComparacaoPeriodo`, `Comparacao`, `Painel.comparacoes`, `_rentabilidades`, `_comparar`.
- `app/main.py`: rotas `/indices` (lista, criar, editar, desativar, reativar, apagar, apagar valor), campos
  `indice_<id>` no check-in, filtros Jinja `pct` e `pp`.
- Templates: `indices.html` (novo), secção no check-in, secção "Comparação com índices" no painel (ligada aos
  botões do período), link "Índices" na barra lateral. `pwm.css`: abaixo de 600 px o período passa para baixo
  do nome, para a diferença ficar à vista.
- `scripts/seed_demo.py`: dois índices fictícios com três valores.

**Testes:** `tests/test_indices.py` (32), `tests/test_main_indices.py` (7), `tests/test_comparacao.py` (13, contas
à mão em frações exatas: categoria, património todo, aportes não são rendimento, mês não registado, perímetro
sem dinheiro no início, "Este ano", anualização, formato), `tests/test_migracao.py` (+5, com o esquema exato da
v5 em `tests/esquema_v5.sql`), `tests/test_seed_demo.py` (+1).

**Verificado no Chromium** (cloud, `seed_demo`): valores no ecrã iguais aos de Python (+1,03 % vs +0,40 %,
+0,63 p.p.; +0,64 % vs +0,42 %, +0,22 p.p.); "Este ano" troca a tabela; índices pré-preenchidos no check-in; valor
inválido devolve o erro com o texto escrito; "Guardar e sair" pergunta com um valor de índice alterado e não
pergunta sem alterações ou com o valor reposto; sem erros de JavaScript; sem scroll horizontal a 420 e 1280 px
no painel, check-in e `/indices`. **Ensaio da migração:** base criada pelo código de `b12afdd` com o `seed_demo`,
aberta pelo novo: versão 5 → 6, dados das 6 tabelas iguais, `foreign_key_check` vazio, `integrity_check` ok.
**Por confirmar:** no Windows com a base real.

---

## Sessão 21/10/2026 — origem-crescimento-patrimonio-pwm
Commits `3cf2d33` (cálculo) e `f7db468` (ecrã) · 461 testes (+13; 448 antes)

**Pedido:** mostrar de onde vem o crescimento do património: quanto vem dos aportes e quanto do rendimento.

**Decisão de modelo:** "aportes + ganho" sozinho não explica a variação. Os aportes saem das contas à ordem
(plataformas sem ganho): são transferências internas, e o salário que fica na conta (ou a despesa que sai dela)
mexe no património sem ser aporte nem ganho. Por isso cada mês divide-se em quatro partes que **somam sempre a
variação do total, ao cêntimo** (`dashboard.Crescimento`):
- `aportes_cent`: aportes (e levantamentos) registados nas plataformas com ganho;
- `liquidez_cent`: variação do saldo das plataformas sem ganho (contas à ordem, numerário, cripto);
- `rendimento_cent`: soma dos ganhos do mês (pode ser negativo);
- `novas_cent`: saldo do primeiro registo de uma plataforma registada depois do primeiro mês (uma conta que já
  existia não passa por poupança).
No ecrã, aportes + liquidez chamam-se **"Dinheiro novo"** (o que ficou de lado dos salários). Não se usou
"Poupança" porque já é o nome de uma categoria.

**O que mudou**
- `app/dashboard.py`: `Crescimento`, `_crescimento` (usa os mesmos saldos do gráfico da evolução: uma plataforma
  não tocada num mês não muda, e o aporte e o ganho de vários meses aparecem no mês em que volta a ser
  registada), `Painel.crescimento` (um por mês, `None` no primeiro) e `dados_graficos()["crescimento"]`.
- `app/templates/dashboard.html`, `app/static/css/pwm.css`: secção "De onde veio o crescimento" por baixo da
  evolução, ligada aos mesmos botões "Este ano" / "Desde o início". Soma os meses depois do primeiro do período
  (a mesma regra da variação do período, por isso os números batem). Totais à esquerda (dinheiro novo com o
  detalhe aportes / contas sem ganho, rendimento, plataformas novas só se houver), barras empilhadas por mês à
  direita com a variação no rodapé da tooltip. Percentagens "% do crescimento" só quando todas as partes vão no
  mesmo sentido e o total é positivo (com rendimento negativo, uma parte passaria de 100 %). Com um só mês no
  período mostra uma frase em vez das partes. Fora dos formulários com `data-avisar-sair`.
- `README.md`: linha do painel.
- Sem mudança de esquema (versão 5).

**Testes:** `tests/test_crescimento.py` (13): separação das partes, dinheiro novo negativo, rendimento negativo,
levantamento, plataformas novas (com e sem ganho), mês não tocado, conta fechada, soma igual à variação em
dados aleatórios (8 plataformas, 22 meses), dados para o gráfico e página.

**Verificado no Chromium** (cloud, `seed_demo` + um mês 12-2025 fictício + uma plataforma nova em 09-2026):
valores no ecrã iguais aos de Python nos dois períodos (+2.669,24 €: dinheiro novo +957,00 €, rendimento
+1.212,24 €, plataformas novas +500,00 €); com rendimento negativo as percentagens desaparecem; base com um só
mês mostra a frase; "Guardar e sair" não pergunta depois de usar o filtro; sem erros de JavaScript; sem scroll
horizontal a 420 px e 1280 px. **Por confirmar:** no Windows com a base real (só tem 10-2026: deve aparecer a
frase do mês único até ao check-in de novembro).

**Limite conhecido:** um mês sem registo numa plataforma com ganho junta o aporte e o ganho de vários meses no
mês seguinte (a barra desse mês fica maior). É o mesmo comportamento do aviso "mês em falta" do ganho.

---

## Sessão 21/10/2026 — posicao-plataformas-por-lista-pwm
Commit `2c01bd2` · 448 testes (+23: 22 novos e +1 líquido nos ajustes; 425 antes)

**Pedido do dono:** escolher a "Ordem no ecrã" numa lista com a ordem atual, em vez de escrever um número.

**Decisão de desenho:** a lista "Posição" mostra só as plataformas **ativas da mesma categoria** ("No início da
categoria", "Depois de X", "No fim da categoria"), porque o painel agrupa por categoria. Mas a coluna `ordem`
continua **global**: o check-in e a tabela de `/plataformas` mostram uma lista única, e uma numeração por
categoria (1, 2, 3 em cada uma) intercalaria categorias diferentes no check-in. Por isso, ao gravar, a plataforma
é posta no sítio escolhido da ordem global e todas são renumeradas 10, 20, 30…, sem mudar a ordem relativa das
outras. As inativas ficam fora da lista (o check-in não as mostra).

**O que mudou** (`app/plataformas.py`, `app/main.py`, `app/templates/plataformas.html`)
- `Dados.ordem` (int) passa a `Dados.posicao` (texto): `""` (fim), `"inicio"` ou `"depois:<id>"`. Saíram
  `LIMITE_ORDEM` e `proxima_ordem`; o campo `ordem` do formulário é ignorado.
- `posicao_atual(conn, id)`: valor inicial no formulário de edição. `opcoes_posicao(conn)`: ativas pela ordem.
- `_posicionar` corre dentro da transação de `criar`/`atualizar`. Uma posição de outra categoria, inativa,
  inexistente ou a própria levanta `PosicaoInvalida` (subclasse de `ValueError`): nada é gravado e a rota
  mostra o erro no campo "Posição" (`_campo_do_erro` em `main.py`).
- Regras: gravar com a posição que já tinha não move a plataforma (mesmo que esteja intercalada com outra
  categoria); mudar de categoria põe-na no fim da nova; "início"/"fim" numa categoria sem outras ativas deixa-a
  onde estava (ou no fim de tudo, se for nova).
- Ecrã: um script esconde as opções de outras categorias e, se a escolhida deixar de servir ao mudar de
  categoria, volta a "No fim da categoria". Sem JavaScript, o servidor recusa.
- A primeira gravação depois do pull renumera a base real (10, 20, 30…) mantendo a ordem que se vê hoje; cria
  uma cópia de segurança nova, como qualquer gravação. Sem mudança de esquema.

**Testes:** `tests/test_posicao.py` (22: criar, editar, mudar de categoria, posições recusadas sem gravar nada,
inativas, check-in, ecrã) e ajustes ao campo antigo em `test_plataformas.py`, `test_main.py`, `test_aviso_sair.py`.

**Verificado no Chromium** (cloud, base do `seed_demo`, `/sair` intercetado): a editar "Corretora ETF B" a lista
mostra só "Depois de Corretora ETF A" e vem nela escolhida; sem alterações o "Guardar e sair" não pergunta; ao
mudar a categoria para Reforma aparecem só as duas PPR, a posição volta ao fim e o "Guardar e sair" pergunta;
"No início" gravado põe a ETF B antes da ETF A na tabela e no check-in; sem erros de JavaScript; sem scroll
horizontal a 420 px e 1280 px. **Por confirmar:** no Windows com a base real.

---

## Sessão 21/10/2026 — categorias-editaveis-pwm
Commits `07f14ca` (esquema) e `c27d067` (ecrã) · 425 testes (+38)

**Pedido:** poder acrescentar categorias (ex.: uma futura conta de rendimento de um side hustle). Escolhida a
opção A de três (A: lista editável numa tabela; B: texto livre com sugestões; C: acrescentar à lista fixa só
quando for preciso). Texto livre puro recusado: as categorias agrupam a alocação e a evolução e definem o fundo
de liberdade, e "Poupança"/"poupanca" passariam a ser duas categorias.

**Esquema v5** (`app/db.py`, `07f14ca`)
- Tabela `categorias`. O `codigo` é interno e nunca muda; o `nome` é o do ecrã. `db.CATEGORIAS_BASE` guarda as
  10 de origem (código, nome, cor); só são inseridas quando a versão da base era < 5, para uma categoria de
  origem apagada na app não voltar no arranque seguinte.
- `plataformas.categoria` liga-se a `categorias(codigo)` com `ON DELETE RESTRICT`. A migração reconhece a tabela
  antiga pela **falta** dessa ligação (não pela presença do `CHECK`, que as primeiras bases nem tinham) e refá-la.
  Se alguma plataforma tiver uma categoria fora da lista, aborta com `RuntimeError` e desfaz a troca.
- Backup: `categorias.csv` (primeiro em `backup.TABELAS`, por causa da ligação). Restauro: se a cópia tem o CSV,
  apagam-se as categorias de origem da base nova antes de carregar; cópias antigas sem ele ficam com as de origem
  (as únicas que existiam até à v4). **A primeira cópia depois do pull cria uma pasta nova** (passa a ter
  `categorias.csv`), uma vez, como na v3 e na v4.
- Testes: `tests/test_migracao.py` (+6) com o esquema exato da v4 em `tests/esquema_v4.sql`.

**Categorias no ecrã** (`app/categorias.py` novo, `main.py`, `plataformas.html`, `dashboard.py`, `checkin.py`)
- Secção "Categorias" no fim de `/plataformas`: renomear e apagar em cada linha, e criar uma nova. Rotas
  `POST /categorias`, `POST /categorias/{codigo}` e `POST /categorias/{codigo}/apagar`, com backup depois de cada.
- Regras: nome sem espaços a mais, até 40 caracteres; repetidos recusados comparando sem maiúsculas, acentos nem
  símbolos; código novo tirado do nome (com sufixo `_2` se estiver ocupado); cor nova da lista `CORES_NOVAS`
  (a primeira livre); fica no fim da ordem. Só se apaga sem plataformas (inativas incluídas); `emergencia` nunca.
- O painel, o check-in e o formulário de plataformas leem nomes, cores e ordem da base: saíram
  `dashboard.ROTULOS_CATEGORIA`, o filtro Jinja `categoria` e as cores fixas do `dashboard.html`.
- `plataformas.validar(form, categorias_validas)`: a web passa os códigos da base; sem eles valem os de origem.
- Os formulários das categorias entram no aviso do "Guardar e sair" (`data-avisar-sair`). A página desce para a
  secção depois de criar, renomear ou apagar, e com erro.
- Limite conhecido: criar uma categoria a meio de editar uma plataforma recarrega a página e perde o que estava
  escrito nessa plataforma (o ecrã diz para gravar primeiro). Não há forma de mudar a ordem nem a cor no ecrã.

**Verificado:** base criada pelo código da v4 (`ecfd01b`) com o `seed_demo`, aberta pelo código novo: versão 5,
dados das 5 tabelas iguais, `foreign_key_check` vazio, `integrity_check` ok; painel, check-in e plataformas sem
erro; categoria criada, atribuída a uma plataforma e visível no painel (com a cor nova) e no check-in.
**Por confirmar no ecrã:** o aspeto da secção "Categorias" (sem Chromium na cloud nesta sessão).

---

## Sessão 21/10/2026 — editar-plataforma-salta-formulario-pwm
387 testes (+3)

**Problema relatado:** em `/plataformas`, carregar em "Editar" parecia não fazer nada. Na verdade o endereço
mudava para `/plataformas/<id>` e o formulário de edição abria, mas fica **por baixo da tabela**: com 12
plataformas está fora do ecrã e a página não se mexia. O servidor estava certo (verificado: as 11
plataformas da demo abertas em edição e gravadas sem alterações deixam a base igual).

**O que mudou** (`app/templates/plataformas.html`, `app/static/css/pwm.css`)
- O link "Editar" passa a `/plataformas/<id>#formulario` e o título do formulário tem `id="formulario"`:
  o browser salta logo para lá, sem JavaScript.
- A linha da plataforma em edição fica destacada na tabela (classe `a-editar`).
- Ecrã devolvido com erro num campo (o endereço do POST não leva âncora): um script curto faz
  `scrollIntoView` do formulário, para o erro não ficar escondido.
- Sem mudança de esquema.

**Testes:** `tests/test_plataformas.py` (âncora no link, linha destacada só na plataforma em edição,
salto no ecrã com erro). Os testes não executam JavaScript: o salto no browser está **por confirmar** no ecrã
(nesta sessão não havia Chromium na cloud).

---

## Sessão 21/10/2026 — grafico-evolucao-linha-filtro-pwm
Commit `edf0f1f` · 384 testes (+4)

**Pedido:** gráfico da evolução em linha, com filtro "este ano" / "desde o início". Escolhido o meio-termo:
linha do total com categorias opcionais e dois períodos, sem zoom nem intervalos à medida.

**O que mudou**
- O gráfico de barras empilhadas por categoria passa a **linha**. O património total é a linha principal
  (com área preenchida); cada categoria é uma linha fina, **escondida por defeito**, que se liga clicando
  na legenda. Tooltip mostra todos os valores visíveis do mês.
- Botões **"Este ano"** e **"Desde o início"** (padrão: desde o início). O filtro corre no browser, sem novo
  pedido ao servidor: os dados de todos os meses já vêm na página.
- Por cima do gráfico: variação do período (primeiro → último mês visível) em euros e percentagem. Com um só
  mês no período, explica que a variação aparece a partir do segundo.
- `dashboard.dados_graficos` envia `total_cent` (soma das categorias por mês, cêntimos inteiros) e
  `inicio_ano` (posição do primeiro mês do ano do **último mês com registos**, não do dia de hoje).

**Ficheiros:** `app/dashboard.py`, `app/templates/dashboard.html`, `app/static/css/pwm.css`, `README.md`;
testes em `test_dashboard.py`.

**Decisões**
- "Este ano" começa em janeiro do ano do painel, sem dezembro do ano anterior como ponto de partida: a variação
  mede-se de janeiro ao último mês. Se se quiser o valor de fecho do ano anterior como base, é mudar `inicio_ano`
  para uma posição antes.
- A variação inclui aportes (é variação do património, não rendimento). O ganho continua no cartão do mês.
- Os botões do filtro estão fora dos formulários com `data-avisar-sair`: mudar de período não dispara o aviso.

**Verificado:** 384 testes; Chromium na cloud com base fictícia (`seed_demo` + 11 meses anteriores inventados,
08-2025 a 09-2026): tipo linha, 14 meses em "Desde o início", 9 em "Este ano", botões trocam `aria-pressed`,
variações iguais às calculadas em Python (+4.895,89 € / +24,7 %; +3.117,64 € / +14,4 %), categoria ligada
mantém-se ao mudar de período, "Guardar e sair" sem pergunta depois de usar o filtro, sem erros de JavaScript,
layout a 420 px de largura. **Por confirmar:** no Windows com a base real (só tem 10-2026: um ponto e a frase
do mês único).

**Esquema:** sem alterações (versão 4).

---

## Sessão 21/10/2026 — aviso-sair-painel-plataformas-pwm
Commit `a5eafd0` · 380 testes (+12)

**Problema que motivou a mudança:** "Guardar e sair" faz a cópia de segurança e fecha a aplicação, mas não
grava formulários. Só o check-in avisava; a despesa mensal do painel e o formulário de plataformas perdiam
o que estava escrito sem aviso.

**O que mudou**
- Um só script em `base.html` (a seguir à barra lateral) trata do aviso em todos os ecrãs. Verifica os
  formulários marcados com `data-avisar-sair`: check-in, despesa mensal do painel e formulário de plataforma
  (criar e editar).
- Cada campo compara-se com o valor que o servidor escreveu na página (`defaultValue`, `defaultChecked`,
  e para listas a opção marcada por defeito, ou a primeira se nenhuma estiver). Escrever e repor o valor
  original não avisa. Campos escondidos e botões não contam.
- Um ecrã devolvido com erro (422) leva `data-por-gravar` no formulário e avisa sempre: os valores no ecrã
  foram escritos mas nunca gravados. No check-in, `_contexto` passa `por_gravar` quando há erros por linha.
  Antes, o check-in devolvido com erro não avisava.
- O script próprio do check-in para o aviso saiu (com os dois ativos haveria duas confirmações seguidas).
  O script das caixas do Desafio fica igual.

**Ficheiros:** `app/templates/base.html`, `app/templates/checkin.html`, `app/templates/dashboard.html`,
`app/templates/plataformas.html`, `app/main.py`; testes em `test_aviso_sair.py` (novo).

**Decisões**
- Marcar formulários com um atributo em vez de vigiar todos: o formulário "Abrir" do check-in (GET, mês e data)
  e os botões desativar/reativar/apagar não gravam valores escritos, logo não devem avisar.
- Comparar com os valores por defeito do HTML em vez de guardar uma cópia ao carregar a página: dá o mesmo
  resultado e funciona para qualquer formulário marcado, sem código por ecrã.
- Fora do âmbito: sair da página pelos links da barra lateral (Painel, Check-in, Plataformas) continua a
  perder valores sem aviso. Resolve-se com `beforeunload`, que tem de ser desligado no envio do próprio
  formulário; fica como ideia.

**Verificado:** 380 testes. No Chromium (cloud, base do `seed_demo`), com `/sair` intercetado: 15 casos certos
— sem alterações sai sem perguntar; despesa escrita, nome escrito, categoria mudada, caixa "entra na alocação"
mudada, saldo escrito e caixa do Desafio desmarcada perguntam e ficam na página; despesa escrita e reposta,
nova plataforma intacta (lista em "—") e só a data do topo do check-in mudada não perguntam; os três ecrãs
devolvidos com erro perguntam.
**Por confirmar:** no Windows, com a base real.

**Esquema:** sem alterações (versão 4).

---

## Sessão 21/10/2026 — registo-depositos-desafio-pwm
Commits `9a6ce74`, `a851296`, `c51319d` · 368 testes (+44)

**Problema que motivou a mudança:** a sugestão do aporte da Bondora somava os domingos entre a leitura anterior
e a atual. Um depósito que ainda não estivesse no saldo no dia da leitura (ex.: domingo 1/11 com leitura a 1/11)
e fosse retirado do aporte nunca mais era sugerido: a leitura seguinte começava depois desse domingo, e quando
o dinheiro entrasse contava como **ganho**. O painel também só mostrava o plano, não o que foi depositado.

**O que mudou**
- `9a6ce74` — esquema v4: tabela `depositos_desafio` (um domingo confirmado por plataforma, com o valor e o mês
  do check-in em que entrou). `domingo` tem de ser uma data válida e um domingo; FK composta para
  `registos_mensais(plataforma_id, mes)`. Entra em `backup.TABELAS` e em `restauro.TABELAS_OPCIONAIS`.
- `a851296` — check-in: uma caixa por domingo em aberto (marcadas por defeito; num mês já gravado, marcadas só
  as confirmadas). Marcar/desmarcar soma/tira o valor ao aporte (JavaScript; o aporte continua editável).
  Os marcados ficam em `depositos_desafio`; regravar o mês substitui-os. Um desmarcado volta no check-in
  seguinte com "em atraso". Aviso depois de gravar se o aporte não bater com a soma das caixas.
  "Guardar e sair" também avisa com caixas alteradas. Demo (`seed_demo`) com os depósitos confirmados.
- `c51319d` — painel: o previsto do ano até hoje divide-se em anteriores ao registo, confirmados, em falta
  (com semana e data) e por confirmar no próximo check-in; as quatro partes somam sempre o previsto.

**Ficheiros:** `app/db.py`, `app/backup.py`, `app/restauro.py`, `app/planos.py` (`Semana.em_atraso`,
`sugerir_desafio(excluir=, atraso_ate=)`), `app/checkin.py` (`domingos_em_aberto`, `confirmados`,
`_gravar_depositos`, `Entrada.domingos`, `Linha.domingos_marcados`), `app/main.py`, `app/dashboard.py`,
`app/templates/checkin.html`, `app/templates/dashboard.html`, `app/static/css/pwm.css`, `scripts/seed_demo.py`,
`README.md`; testes em `test_depositos_desafio.py` (novo), `test_migracao.py`, `test_restauro.py`,
`test_checkin_plano.py`, `test_main_plano.py`, `test_dashboard.py`, `test_seed_demo.py`.

**Decisões**
- Domingos em aberto = domingos do plano **depois da primeira leitura datada** da plataforma e até à leitura
  atual, menos os confirmados noutros meses. Os anteriores à primeira leitura estão no saldo inicial: não se
  pedem nem se dão como verificados ("anteriores ao registo" no painel).
- O formulário manda um campo escondido `desafio_<id>` quando a linha tem caixas (as desmarcadas não vão no
  POST). Sem esse campo (`Entrada.domingos = None`, ex.: chamadas antigas), todos os domingos em aberto contam
  como confirmados, que era o significado do aporte sugerido antes da v4.
- A validação das caixas corre dentro da transação e usa a data da leitura **efetivamente gravada** (uma linha
  regravada igual mantém a sua data); uma caixa inválida desfaz a gravação toda.
- O valor de cada depósito é sempre o do plano (n €); um depósito diferente do plano vai no aporte e gera o
  aviso de diferença.
- Limitação conhecida: uma base com vários meses gravados **antes** da v4 mostraria os domingos desses meses
  como "em atraso" (não há confirmações). A base real só tinha o saldo inicial de outubro: não se aplica.
  Também: um mês gravado com todas as caixas desmarcadas reabre com todas marcadas (sem confirmações não se
  distingue de um mês anterior à v4); o aviso de diferença no aporte apanha uma regravação por engano.
- Efeito no backup: a primeira cópia depois do `git pull` cria uma pasta nova (passa a ter
  `depositos_desafio.csv`), tal como aconteceu com o `configuracao.csv` a 20/10.

**Verificado:** 368 testes; no Chromium (Playwright, base fictícia na cloud): desmarcar/marcar acerta o
aporte, gravação, partes do painel (703 + 117 + 41 + 42 = 903 € = semanas 1 a 42), e o aviso do
"Guardar e sair" no check-in (sem alterações sai; com caixa desmarcada ou saldo escrito pergunta e fica).
**Por confirmar:** o ecrã no Windows com a base real depois do `git pull` (migração v3 → v4 no arranque).

**Esquema:** **subiu de 3 para 4.** Migração: `CREATE TABLE IF NOT EXISTS` no arranque (`init_db`); bases v3
abrem sem perder dados. Testado em `test_migracao.py`.

---

## Sessão 21/10/2026 — novo-modelo-de-trabalho-pwm
324 testes (sem alterações ao código)

**O que mudou:** o modelo de trabalho. O Claude Code passa a ser o responsável principal pela arquitetura
e pela programação; desenvolve num clone na cloud e faz push para `main`. A app passa a correr com os dados
reais num computador Windows novo, cuja pasta do projeto é um clone Git que só recebe `git pull --ff-only`.
O computador antigo (pasta no OneDrive) deixa de fazer parte do fluxo depois da migração dos dados.

**Ficheiros:** `CLAUDE.md` (secção "Modelo de trabalho"; início e fim da sessão ajustados).

**Decisões:**
- O `estado-projeto.md` continua fora do Git (dados pessoais), mas passa a viver na pasta do projeto do
  computador do dono; o Claude lê-o e atualiza-o pela ligação ao computador, em vez de copiar e colar.
- A recusa de bases no OneDrive mantém-se: não custa nada e protege contra corrupção por sincronização.
- Migração dos dados: copiar a pasta de cópia de segurança mais recente para `backup\` do novo clone e
  correr `python -m app.restauro --destino "%LOCALAPPDATA%\pwm\pwm.db"` (o restauro nunca sobrescreve,
  por isso só funciona enquanto essa base não existir).

**Verificado no computador novo (21/10/2026):** clone Git em `%USERPROFILE%\Projetos\personal-wealth-manager`,
venv em `%LOCALAPPDATA%\pwm\venv` com Python 3.14.8, 324 testes a passar; restauro da cópia mais recente
(12 plataformas, 11 registos, 1 plano, configuração vazia); `pwm.bat` arranca, serve o painel e os ficheiros
locais, e "Guardar e sair" fecha a app. Pedido a `/favicon.ico` dá 404 (sem impacto).

**Esquema:** sem alterações (versão 3).

---

## Sessão 21/10/2026 — registo-tecnico-retroativo-e-claude-md
Commits `a9b43c9` e `792ed71` · 324 testes (sem alterações ao código)

**O que mudou:** criados `CLAUDE.md` (regras permanentes das sessões, sem dados pessoais) e este
`docs/registo-tecnico.md`, preenchido a partir do código e do histórico Git para os commits 8a4a9dc a 0e71688.

**Ficheiros:** `CLAUDE.md` (novo), `docs/registo-tecnico.md` (novo).

**Decisões:** o registo fica no repositório para a conta que acompanha o projeto o poder ler via GitHub.
A explicação da cópia de 20/10 foi verificada por simulação, não com os ficheiros reais.

**Esquema:** sem alterações (versão 3).

---

## 0e71688 — Revisão: limites de valores e caminho da base resolvido
19/10/2026 · 324 testes (+9)

**O que mudou**
- `calc.euros_para_cent` recusa valores acima de 10 mil milhões de euros (`LIMITE_CENT = 10**12`).
  Antes, um número gigante passava a validação e rebentava no SQLite com `OverflowError` (erro 500).
- `plataformas.validar` limita o campo "ordem" a ±1.000.000, pelo mesmo motivo.
- `db.connect` passa o caminho por `expanduser().resolve()` antes de verificar a regra do OneDrive.
  Um `PWM_DB` relativo (ex.: `pwm.db`) corrido dentro da pasta do projeto, ou uma ligação simbólica,
  apontava para o OneDrive sem a palavra aparecer no texto e escapava à regra.
- `restauro` recusa inteiros fora do intervalo do SQLite (±2^63) com `ValueError` legível.

**Ficheiros:** `app/calc.py`, `app/db.py`, `app/plataformas.py`, `app/restauro.py`;
testes em `test_calc.py`, `test_db.py`, `test_main.py`, `test_plataformas.py`, `test_restauro.py`.

**Decisões:** limites altos o suficiente para nunca incomodar um património real e baixos o suficiente
para nunca chegar ao limite do SQLite. Erros de validação em vez de erro 500.

**Esquema:** sem alterações (continua na versão 3).

---

## 09a5111 — v2: cobertura do fundo de liberdade no painel
19/10/2026 · 315 testes (+25)

**O que mudou**
- Nova tabela `configuracao` (chave/valor inteiro) para valores editáveis na app.
- Novo módulo `app/configuracao.py` com a despesa mensal de referência (em cêntimos).
  Campo em branco apaga a referência; 0 ou negativo é recusado.
- Painel: nova caixa "Fundo de liberdade" com a cobertura em meses =
  saldo da categoria `emergencia` no mês do painel ÷ despesa mensal de referência.
  O campo da referência edita-se no próprio painel (`POST /configuracao/despesa-mensal`),
  e cada gravação faz cópia de segurança.
- `backup.TABELAS` passa a incluir `configuracao` (novo `configuracao.csv` em cada cópia).
- `restauro` aceita cópias antigas sem `configuracao.csv` (`TABELAS_OPCIONAIS`): a tabela fica vazia.
- `seed_demo` com uma referência fictícia; README atualizado.

**Ficheiros:** `README.md`, `app/backup.py`, `app/configuracao.py` (novo), `app/dashboard.py`, `app/db.py`,
`app/main.py`, `app/restauro.py`, `app/static/css/pwm.css`, `app/templates/dashboard.html`,
`scripts/seed_demo.py`; testes em `test_configuracao.py` (novo), `test_dashboard.py`, `test_db.py`,
`test_migracao.py`, `test_restauro.py`.

**Decisões**
- A despesa de referência fica na base de dados e não no código: é um dado pessoal, o repositório é público,
  e assim entra nas cópias de segurança como o resto.
- A tabela `configuracao` não tem `CHECK` na chave: uma chave nova não obriga a refazer a tabela.
  As chaves válidas vivem em `configuracao.py`.
- A cobertura usa a mesma regra do património: plataformas desativadas contam até ao último registo.
  O valor em meses é `float` só para mostrar (uma casa decimal); os valores guardados são cêntimos.
- Sem referência definida, o painel mostra só o saldo do fundo. Sem nenhuma plataforma na categoria
  `emergencia`, a caixa não aparece.

**Esquema:** **subiu de 2 para 3.** Migração: a tabela é criada pelo `CREATE TABLE IF NOT EXISTS`
do esquema no arranque (`init_db`); bases v2 abrem sem perder dados. Testado em `test_migracao.py`.

---

## 18c28e5 — Design: barra lateral, estilo comum e tipo de letra local; README com capturas
19/10/2026 · 290 testes (+7)

**O que mudou**
- `base.html` novo, partilhado pelos ecrãs: navegação lateral (vira barra no topo em janelas estreitas)
  e um único botão "Guardar e sair".
- `app/static/css/pwm.css`: estilo comum dos quatro ecrãs; azul-petróleo como cor de ação.
- Tipo de letra IBM Plex Sans guardado localmente (licença OFL 1.1 incluída); números tabulares.
- Painel: resumo do património, gráficos em caixas, plataformas numa lista agrupada por categoria
  (subtotal só com mais de uma conta); legenda do donut com valor e percentagem.
- Check-in: barra de gravação fixa no fundo; tabela empilhada em janelas estreitas.
- README com estado atualizado e capturas da demonstração em `docs/capturas/`.
- `tests/test_layout.py`: navegação, estilo, fontes locais e nenhum recurso externo.

**Ficheiros:** `README.md`, `app/static/css/pwm.css` (novo), `app/static/vendor/fonts/*` (novos),
`app/templates/base.html` (novo), `checkin.html`, `dashboard.html`, `plataformas.html`, `sair.html`,
`docs/capturas/*.png` (novos), `tests/test_layout.py` (novo).

**Decisões:** tudo local (fontes e CSS), nada de CDN, para a app continuar a funcionar offline.
As capturas usam os dados fictícios da demo (por confirmar visualmente que não há dados reais nas imagens;
as imagens não foram abertas nesta revisão).

**Esquema:** sem alterações (versão 2).

---

## 8a4a9dc — Ajustes da demo: fundo de liberdade, meses MM-AAAA, desafio por mês, aviso ao sair
19/10/2026 · 283 testes (+12)

**O que mudou**
- A categoria interna `emergencia` passa a aparecer no ecrã como "Fundo de liberdade"
  (antes "Fundo de emergência"). O código guardado na base não mudou.
- Check-in mostra o nome da categoria em vez do código (filtro `categoria` no Jinja).
- Meses no ecrã em MM-AAAA (novo `calc.formatar_mes`); dados e formulários continuam em AAAA-MM.
- Desafio das 52 semanas no check-in agrupado por mês (`planos.Sugestao.por_mes`, `GrupoMes`),
  com o detalhe das semanas ao clicar.
- Plano mensal 0 aparece como "—" em /plataformas.
- Donut sem a legenda do Chart.js (fica a lista por baixo).
- "Guardar e sair" no check-in pede confirmação se houver valores escritos e ainda não gravados.

**Ficheiros:** `app/calc.py`, `app/checkin.py`, `app/dashboard.py`, `app/main.py`, `app/planos.py`,
`app/plataformas.py`, `app/templates/checkin.html`, `dashboard.html`, `plataformas.html`, `scripts/seed_demo.py`;
testes em `test_calc.py`, `test_dashboard.py`, `test_main_plano.py`, `test_planos.py`.

**Decisões:** mudar só o rótulo, não o código interno, evita migrar dados e mantém as cópias antigas compatíveis.
O formato do mês muda só na apresentação para não mexer em validações nem na ordenação (AAAA-MM ordena bem como texto).

**Esquema:** sem alterações (versão 2).

---

## Dúvidas respondidas (revisão retroativa de 21/10/2026)

### `app/configuracao.py`: o que guarda e onde?
Guarda **apenas a despesa mensal de referência**, em cêntimos inteiros, na chave `despesa_mensal_cent`.
Fica na **base de dados SQLite**, tabela `configuracao` (a mesma base de tudo o resto, por defeito
`%LOCALAPPDATA%\pwm\pwm.db`, fora do OneDrive). Não há ficheiro de configuração no disco nem valor no código.
Entra nas cópias de segurança como `configuracao.csv`. Verificado: código lido e testes em `test_configuracao.py`.

### Há ligação entre o fundo de liberdade e a categoria "Fundo de emergência"?
Sim: **são a mesma coisa**. "Fundo de liberdade" é o rótulo de ecrã da categoria interna `emergencia`,
que antes do commit 8a4a9dc se chamava "Fundo de emergência" no ecrã. Não existe uma categoria separada.
A cobertura do painel (09a5111) soma todas as plataformas com categoria `emergencia`
(`dashboard.CATEGORIA_FUNDO`). Consequência prática: qualquer conta classificada como fundo de liberdade
entra no cálculo da cobertura; se um dia se quiser distinguir "emergência" de "liberdade", é preciso uma
categoria nova (mudança de `CHECK` no esquema, logo migração).

### O que mudou em "aviso ao sair"?
- **8a4a9dc:** o botão "Guardar e sair" do check-in ganhou um aviso (`confirm` no browser) quando há
  valores de saldo ou aporte escritos que ainda não foram gravados. Motivo: "Guardar e sair" faz a cópia
  de segurança e fecha a app, mas **não grava o check-in**, e os valores perdiam-se sem aviso.
- **18c28e5:** o botão passou para a barra lateral (`base.html`, um só em toda a app). O script do check-in
  continua ligado ao mesmo formulário (`id="form-sair"`), por isso o aviso mantém-se.
- Limites: o aviso só existe no ecrã de check-in. No formulário de plataformas e no campo da despesa
  mensal do painel não há aviso. O teste (`test_main_plano.py`) confirma que o script está na página,
  mas não executa JavaScript: o comportamento no browser está **por confirmar** no ecrã.

### Porque é que o backup de 20/10 criou uma cópia nova?
A cópia de segurança só cria uma pasta nova se o conteúdo for diferente da última cópia
(`backup._igual` compara ficheiro a ficheiro). O commit 09a5111 acrescentou `configuracao.csv` às cópias.
A última cópia anterior (feita com a versão antiga) não tinha esse ficheiro, logo a comparação falha
e é criada uma cópia nova, **mesmo sem nenhum saldo alterado**. Isto acontece uma única vez; as cópias
seguintes sem alterações voltam a reutilizar a última.
Verificado: simulação com uma cópia sem `configuracao.csv` cria cópia nova; uma terceira exportação sem
alterações devolve a mesma pasta. Bate com o histórico do projeto: até 20/10 o backup devolvia sempre a
cópia de 15/10; a 20/10 o código foi atualizado para `0e71688` (esquema v3) e a despesa mensal ainda não
estava definida. **Por confirmar** com os ficheiros reais: a cópia de 20/10 deve ter um `configuracao.csv`
só com o cabeçalho e os outros três CSV iguais aos da cópia de 15/10. Se algum CSV diferir, houve também
uma alteração de dados nesse período.
