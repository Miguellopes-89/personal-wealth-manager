# Personal Wealth Manager (PWM)

Aplicação **local e offline** para acompanhar o património pessoal. No início de cada mês atualizas os saldos
num único ecrã e vês logo o resultado (ganho do mês, avisos), sem passar por folhas de cálculo.

Os dados ficam na tua máquina, numa base de dados SQLite. Não há contas, nem serviços externos, nem CDN.

> **Estado:** em uso desde outubro de 2026. Painel, check-in mensal, plataformas, cópias e restauro; fundo de
> liberdade, Desafio das 52 semanas, índices, Certificados de Aforro, créditos e casa, IPS e visão fiscal; e o
> extrato mensal da conta à ordem (receitas, despesas por categoria, taxa de poupança e conferência com o
> check-in). Metas de poupança adiadas.

![Painel](docs/capturas/painel.png)

| Check-in mensal | Extrato da conta à ordem |
|---|---|
| ![Check-in mensal](docs/capturas/checkin.png) | ![Extrato da conta à ordem](docs/capturas/extrato.png) |

| Plataformas | Janela estreita |
|---|---|
| ![Plataformas](docs/capturas/plataformas.png) | ![Painel numa janela estreita](docs/capturas/painel-telemovel.png) |

As capturas usam os dados fictícios da demonstração (ver abaixo).

## O que já faz

- **Painel** (`/`), em cinco blocos: (1) património líquido, variação face ao mês anterior dividida em dinheiro
  novo e rendimento, variação desde o início do ano e gráfico da evolução ("Este ano" / "Desde o início");
  (2) quatro indicadores com link para o detalhe: taxa de poupança do último mês completo, fundo de liberdade em
  meses de despesas, investimento vs índice e imposto latente; (3) contas agrupadas por categoria com a variação do
  mês; (4) alocação por classe de ativo contra os alvos do IPS; (5) "Precisa de atenção" (check-in por fazer,
  aportes abaixo do plano, movimentos por classificar, alocação fora da margem…). Em "Mais detalhe": de onde veio
  o crescimento (dinheiro novo vs rendimento, com barras por mês) e a cobertura do fundo de liberdade com a
  despesa mensal de referência editável. Gráficos com Chart.js guardado localmente.
- **Planos e Desafio** (`/planos`): aportes do mês das plataformas com plano (cumprido ou em falta) e o progresso
  do Desafio das 52 semanas (confirmados, em falta e por confirmar).
- **Check-in mensal** (`/checkin`): uma linha por plataforma, com o saldo do mês anterior só como
  referência e o aporte pré-preenchido pelo plano (no Desafio das 52 semanas, uma caixa por domingo em
  aberto, agrupadas por mês). Grava tudo ou nada, e mostra o ganho do mês e os avisos
  logo a seguir, incluindo variações fora do habitual. Um botão preenche os aportes com o que saiu no extrato do
  mês anterior. Regravar um mês atualiza-o, não duplica. Por baixo, o valor de cada índice de referência nesse mês.
- **Índices** (`/indices`): índices de referência (preço de um ETF, nível de um índice, inflação), cada um
  comparado com uma categoria ou com o património todo; criar, editar, desativar, apagar. A comparação mostra
  a rentabilidade da categoria ou do património todo, sem contar com os aportes, contra a variação de cada
  índice no mesmo período.
- **Certificados de Aforro** (`/aforro`): subscrições da série E como no extrato (data, unidades, valor
  unitário) e simulação do valor no vencimento, líquido de IRS, com a taxa base a 0 %, à atual e ao teto
  (3,5 %).
- **IPS e classes de ativo** (`/ips`): um IPS mínimo (objetivos, horizonte, tolerância ao risco, regras de
  decisão, com a data da última revisão) e, por classe de ativo (ações, obrigações, ouro, liquidez, crédito P2P,
  cripto, outros), um alvo em % com margem opcional. A composição de cada plataforma escreve-se em % (ex.: uma
  corretora com 80 % ações e 20 % ouro); sem composição vale a classe da categoria (contas = liquidez, P2P =
  crédito P2P...) ou fica "por classificar". O painel mostra a alocação real por classe contra os alvos e avisa
  quando uma classe sai da margem. A liquidez pode ter também um alvo em meses de despesa. A app não sugere alvos.
- **Créditos** (`/creditos`): prestação com a Euribor 1 p.p. abaixo e 1, 2 ou 3 p.p. acima, e simulação de uma
  amortização (manter o prazo ou a prestação), com juros poupados e comissão.
- **Fiscal** (`/fiscal`): custo de aquisição de cada plataforma numa data e a taxa de imposto; os aportes
  seguintes somam-se ao custo. Mostra o ganho ainda não realizado, o imposto latente e, no painel, o património
  líquido depois de impostos. Nos ETF e fundos abertos pode contar com a descida da taxa a partir de 2 anos. É uma
  estimativa, não uma declaração de IRS.
- **Extrato da conta à ordem** (`/extrato`): carrega o extrato `.xls` do banco (o ficheiro não fica guardado),
  sem duplicar movimentos já gravados e com aviso de buracos entre extratos. Cada movimento recebe uma categoria
  (Tipo › Grupo › Categoria, editáveis em `/extrato/categorias`) por regras (`/extrato/regras`, "o descritivo
  contém…") ou à mão na revisão (`/extrato/revisao`). Por mês: receitas, despesas, **taxa de poupança** =
  (receitas − despesas) ÷ receitas, despesa por categoria contra o mês anterior e a média, e evolução. As
  prestações dos créditos separam-se em juros (despesa) e capital (poupança) com o check-in seguinte. A
  **conferência** compara o que saiu para cada plataforma (ou rota, `/extrato/rotas`, quando o dinheiro passa por
  uma conta intermédia) com os aportes do check-in, e o saldo lido no check-in com o do extrato (reconhece as
  compras que o banco só lança depois da leitura). Nunca altera o check-in. Com 6 meses completos, a média das
  despesas passa a ser a despesa de referência do fundo de liberdade; o painel mostra a taxa de poupança do último mês completo.
- **Plataformas** (`/plataformas`): criar, editar, desativar e reativar (com o plano mensal ou o Desafio das
  52 semanas). Só se desativa uma conta fechada: primeiro grava-se no check-in o saldo 0, com o levantamento
  como aporte negativo (e o mesmo valor como aporte no destino). O histórico fica no painel. Só se apaga uma
  plataforma sem registos.
- **Categorias** (no mesmo ecrã): criar, renomear e apagar. Renomear não mexe no histórico; nomes iguais sem
  contar maiúsculas nem acentos são recusados; só se apaga uma categoria sem plataformas, e a do fundo de
  liberdade nunca se apaga (é a base da cobertura em meses).
- **Créditos e casa** (categorias "Créditos" e "Casa", que também não se apagam): o painel mostra o
  **património líquido** (ativos − dívidas). Num crédito, o check-in pede o capital em dívida em positivo, como
  o banco o mostra (a app guarda-o negativo), e o aporte é a prestação paga: o ganho do mês sai negativo e é o
  custo dos juros. A casa entra com um valor estimado; a reavaliação aparece à parte e não conta como ganho.
  Nenhum dos dois entra na alocação nem na comparação "Património todo" com os índices.
- **Ganho do mês** = saldo − saldo do mês anterior − aporte. Plataformas como contas correntes ou
  numerário (onde salários e transferências não são lucro) ficam só com saldo, sem ganho.
- **Avisos**: ganho negativo e mês em falta.
- **Desafio das 52 semanas**: plano de depósitos semanais (1 €, 2 €, … 52 €, ao domingo). No check-in, cada
  domingo em aberto tem uma caixa: marcados entram no aporte e ficam registados como depositados; um domingo
  desmarcado volta no check-in seguinte ("em atraso"). Depois de gravar, a app avisa se o rendimento
  anualizado sair de uma faixa plausível (3–8 %) ou se o aporte não bater com as caixas marcadas.
- **Cópia de segurança** em CSV (`;`, UTF-8 com BOM, abre direto no Excel): no arranque, depois de cada
  gravação e no botão "Guardar e sair". Nunca sobrescreve, não duplica cópias iguais, mantém as 30 mais
  recentes e a última de cada mês.
- **Aviso antes de perder valores:** com valores escritos e ainda não gravados (ou um ecrã que voltou com erro),
  "Guardar e sair" pergunta antes de fechar, e mudar de ecrã, fechar o separador ou recarregar mostra a pergunta
  do próprio browser ("Sair do site?"). Gravar não pergunta.
- **Restauro** para uma base nova ao lado, sem tocar na atual, com validação dos dados.
- **Formatos portugueses no ecrã:** valores em `1.234,56 €`, meses em `09-2026`, datas em `19-10-2026`.
- **Ecrãs que se adaptam** a janelas estreitas (a captura "Janela estreita" mostra a mesma página com 390 px de
  largura). O servidor só aceita pedidos da própria máquina, por isso a app não se abre noutro dispositivo.

## Decisões de desenho

- **Dinheiro em cêntimos inteiros** em toda a aplicação, nunca `float`.
- **A base de dados vive fora de pastas sincronizadas** (OneDrive e semelhantes): o SQLite em pastas
  sincronizadas pode corromper-se, e o código recusa abrir um `.db` aí.
- **O saldo anterior nunca vem pré-preenchido**, para não gravar por engano um valor antigo.
- A lógica de dinheiro está fora da camada web (`app/checkin.py`, `app/calc.py`, `app/dashboard.py`) e é
  testável sem servidor.
- **Só aceita pedidos da própria máquina:** o servidor escuta em `127.0.0.1`, recusa outros `Host`
  (DNS rebinding) e recusa formulários submetidos a partir de outros sites (CSRF).

## Instalação (Windows)

Desenvolvido e testado com Python 3.14.

```powershell
python -m venv "$env:LOCALAPPDATA\pwm\venv"
& "$env:LOCALAPPDATA\pwm\venv\Scripts\Activate.ps1"
pip install -r requirements.txt
```

O ambiente virtual fica fora da pasta do projeto, onde o `scripts\pwm.bat` o procura.

**Atualizar as dependências** (de vez em quando, nunca com pressa):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\atualizar_dependencias.ps1
```

Instala as versões mais recentes das dependências diretas (`requirements-diretas.txt`) num venv de teste à
parte, corre os testes e só reescreve o `requirements.txt` se passarem todos, mostrando o que mudou. O venv da
app só muda depois, com `pip install -r requirements.txt`.

## Utilização

```powershell
scripts\pwm.bat
```

Faz a cópia de segurança do estado anterior, arranca o servidor em `http://127.0.0.1:8000` e abre o browser.
Para fechar, usa o botão **Guardar e sair** da aplicação. Faz a cópia de segurança mas não grava formulários:
se houver valores escritos e por gravar (check-in, despesa mensal ou plataforma), pede confirmação antes de sair.

A base de dados fica em `%LOCALAPPDATA%\pwm\pwm.db`. Variáveis de ambiente:

| Variável | Para quê |
|---|---|
| `PWM_DB` | caminho de outra base de dados |
| `PWM_BACKUP` | pasta das cópias de segurança (por defeito, `backup\` no projeto) |
| `PWM_COPIA_EXTERNA` | pasta da cópia externa (por defeito, procura `PWM-copias` na raiz dos discos D: a Z:) |

### Experimentar com dados de demonstração

A demonstração usa plataformas e valores fictícios, numa base e numa pasta de cópias à parte: três check-ins
(07 a 09-2026) e um extrato de julho a setembro já classificado por regras, com a conferência a bater em julho e
agosto e dois movimentos de setembro por classificar na revisão. O script recusa-se a correr sem estas duas
variáveis, para nunca misturar a demo com dados reais:

```powershell
$env:PWM_DB = "$env:LOCALAPPDATA\pwm\demo.db"
$env:PWM_BACKUP = "$env:LOCALAPPDATA\pwm\demo-backup"
python -m scripts.seed_demo
python -m uvicorn app.main:app
# no fim, na mesma janela:
Remove-Item Env:PWM_DB, Env:PWM_BACKUP
```

### Cópia de segurança e restauro

```powershell
python -m app.backup                                   # cópia manual
python -m app.restauro [cópia] [--destino ficheiro.db] # cria uma base nova, nunca sobrescreve
$env:PWM_DB = "<ficheiro.db>"                          # para usar a base restaurada
python -m app.copia_externa                            # cópia para o disco externo, se estiver ligado
```

**Cópia no disco externo.** As cópias de `backup\` ficam no mesmo disco que a base. Para ter uma segunda
cópia, cria uma vez a pasta `PWM-copias` na raiz de uma pen ou disco USB. A partir daí, o `pwm.bat` (no
arranque) e o "Guardar e sair" copiam para lá as cópias que faltam, confirmam-nas byte a byte e nunca apagam
nada no disco externo. Sem a pen ligada, só informam. O painel avisa quando a última cópia externa tem mais
de 35 dias. Os ficheiros na pen não são cifrados.

## Testes

```powershell
pytest
```

Os testes não escrevem na pasta de cópias real: cada teste usa uma pasta temporária.

## Estrutura

```
app/
  main.py        arranque, proteção de pedidos locais e "Guardar e sair" (FastAPI)
  dashboard.py   lógica do painel, sem web
  checkin.py     lógica do check-in mensal, sem web
  plataformas.py gestão das plataformas, sem web
  calc.py        cálculo do ganho e dos avisos
  planos.py      Desafio das 52 semanas e verificação do rendimento
  configuracao.py valores editáveis na app (despesa mensal de referência, conta do extrato)
  ips.py         IPS, classes de ativo e alocação por classe, sem web
  fiscal.py      custo de aquisição e imposto latente, sem web
  plausibilidade.py avisos de variação fora do habitual, sem web
  liquidez.py    alvo da liquidez em meses de despesa, sem web
  creditos.py    simulação da prestação e de amortizações, sem web
  extrato.py     leitura do .xls do banco e gravação sem duplicados, sem web
  classificacao.py categorias, regras e revisão dos movimentos, sem web
  extrato_resumo.py resumo do mês, despesa por categoria, créditos e despesa de referência, sem web
  extrato_conferencia.py rotas e conferência com o check-in (aportes e saldo), sem web
  web.py         templates e filtros partilhados pelos ecrãs
  rotas_*.py     um ficheiro por ecrã (painel, check-in, plataformas, índices, Aforro, planos, IPS, créditos, fiscal, extrato)
  db.py          ligação, esquema e migrações (SQLite)
  backup.py      cópia de segurança em CSV
  copia_externa.py segunda cópia num disco externo (pasta PWM-copias)
  restauro.py    restauro para uma base nova
  templates/     páginas HTML (Jinja2); base.html tem a barra lateral
  static/        estilo (css/pwm.css), Chart.js e o tipo de letra, tudo local
scripts/
  pwm.bat        arranque no Windows
  seed_demo.py   dados de demonstração
  atualizar_dependencias.ps1 versões novas testadas num venv à parte antes de mudar requirements.txt
tests/           testes (pytest)
docs/capturas/   capturas de ecrã para este README
```

## Licença

[MIT](LICENSE). Inclui o Chart.js (MIT) e o tipo de letra IBM Plex Sans (SIL Open Font License 1.1,
`app/static/vendor/fonts/OFL-IBM-Plex-Sans.txt`).
