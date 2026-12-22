# Especificação — Extrato mensal da Conta Principal (receitas, despesas e poupança)

> Documento para o Claude Code construir a funcionalidade. Saiu de uma entrevista com o dono a 08/12/2026.
> **Não tem dados pessoais** (vai para o Git): descritivos, nomes e valores abaixo são fictícios ou genéricos.
> A correspondência entre os descritivos **reais** e as plataformas está no `estado-projeto.md` (fora do Git),
> secção "Extrato da Conta Principal". Ler também `CLAUDE.md` e `docs/registo-tecnico.md` antes de começar.

## 1. Objetivo

Todos os meses o dono carrega no PWM o extrato Excel da **Conta Principal** (a conta à ordem conjunta onde entram
os salários e saem as despesas). A app lê os movimentos, classifica-os (receitas, despesas, poupança e investimento,
movimentos internos), aprende com as correções e mostra:

1. **Resumo do mês:** receitas, despesas, poupança e **taxa de poupança**.
2. **Despesa por categoria**, comparada com o mês anterior e com a média dos últimos 6 meses.
3. **Evolução mensal:** receitas vs despesas vs poupança ao longo dos meses.
4. **Conferência com o check-in:** o dinheiro que saiu para as plataformas bate com os aportes gravados?
5. **Despesa de referência real** do fundo de liberdade (substitui o valor escrito à mão quando houver 6 meses).

## 2. Decisões do dono (fechadas na entrevista)

| Tema | Decisão |
|---|---|
| Onde vive | **Dentro do PWM**: mesma app, mesma base SQLite, barra lateral, cópias de segurança e pen |
| Contas | **Só a Conta Principal** |
| Formato | **Só Excel** (o `.xls` do homebanking). PDF fora de âmbito |
| Classificação | **Regras + revisão:** reconhece pelo descritivo; o que não reconhece fica pendente; ao classificar, a app propõe criar a regra |
| Categorias | **Três níveis:** Tipo › Grupo › Categoria. Lista inicial na secção 5, **editável no ecrã** |
| Dividir movimentos | **Não:** uma categoria por movimento (ver a única nuance na secção 8) |
| Histórico inicial | **Desde outubro de 2026** (alinhado com o início do PWM, 13/10/2026) |
| Mês de um movimento | **Mês civil da Data Operação** (os salários do fim do mês ficam nesse mês, mesmo que paguem o seguinte) |
| Prestações de crédito | **Separar juros e capital:** juros = despesa; capital amortizado = poupança (reduz dívida) |
| Taxa de poupança | **(Receitas − Despesas) ÷ Receitas** (despesas sem o capital amortizado) |
| Levantamentos multibanco | **Caso a caso** na revisão: movimento interno (vai para o "Numerário em casa") ou despesa |
| Cartão de crédito | Raríssimo; categoria própria "Pagamento do cartão de crédito", sem detalhe das compras |
| Despesa de referência real | **Média dos últimos 6 meses completos**, com a **prestação inteira** dos créditos (é o que sai da conta) |
| Substituir os 1.500 € à mão | **Automático quando houver 6 meses completos**; até lá continua o valor manual |
| Vistas | Resumo do mês, despesa por categoria com comparação, evolução mensal |
| Conferência | Conferir os movimentos para as plataformas com os aportes do check-in (mostrar diferenças, nunca alterar o check-in) |

## 3. Decisões confirmadas depois da entrevista (08/12/2026)

- **D1. Numerário recebido no trabalho e entregue ao empregador:** um titular recebe dinheiro em numerário no
  trabalho, deposita-o na Conta Principal ("Depósito <Local>") e transfere-o para o empregador (débito com descritivo
  de taxas, ex.: "Ap Fees …"). **Não é dinheiro do casal:** as duas pernas são movimentos internos (categoria
  Trabalho › Despesas a reembolsar) e não contam como receita, despesa nem poupança. As pernas nem sempre têm o mesmo
  valor nem o mesmo dia (diferenças de 1-2 € e débitos sem depósito no mesmo mês). O resumo do mês mostra o
  **saldo líquido** desta categoria como informação, sem o somar às despesas.
- **D2. Conferência com o check-in:** por **rota** (secção 8), confirmado. Os destinos diretos conferem-se por
  plataforma; o que passa por uma conta intermédia confere-se pelo total da rota. Não exige dividir movimentos.
- **D3. Ficheiro original:** a app **não guarda cópia** do Excel. O dono guarda os ficheiros em `data/extratos/`
  (já no `.gitignore`, fora das cópias de segurança). A app não lê essa pasta sozinha: o ficheiro escolhe-se no
  carregamento.
- **D4. Cópias de segurança e pen (por decidir mais tarde):** os movimentos entram nas cópias CSV e na pen como as
  outras tabelas. A pen **não tem cifra** e passa a ter o detalhe de cada compra. **Nada a fazer no código por agora.**
- **D5. Veículos:** o carro **não entra no património**; só a dívida do crédito automóvel (plataforma de Créditos).

## 4. O ficheiro do banco (estrutura lida num extrato real a 08/12/2026)

- `.xls` antigo (BIFF / CDFV2, não é `.xlsx` nem HTML disfarçado). Ler com **`xlrd` 2.x** (dependência nova:
  acrescentar a `requirements.txt`, regenerado com `pip freeze | Out-File -Encoding utf8 requirements.txt`).
- Uma folha, chamada "Saldos e movimentos". 5 colunas.
- Linhas de topo antes da tabela:
  - linha 1: data de geração por extenso (ex.: "Terça-feira, 8 de Dezembro de 2026");
  - linha 2: **nome do titular**: nunca ler para a base, nunca mostrar, nunca registar em logs;
  - linhas seguintes: títulos ("Saldos e movimentos", "Listagem de Movimentos").
- Cabeçalho (na 7.ª linha do exemplo, mas **detetar procurando a linha que começa por "Data Operação"**, comparando
  sem acentos nem maiúsculas):
  `Data Operação | Data valor | Descrição | Montante( EUR ) | Saldo Contabilístico( EUR )`
- Dados:
  - datas em **texto** `DD-MM-AAAA` (não são datas do Excel);
  - montante e saldo como **número** (float do Excel). Converter para cêntimos com
    `int((Decimal(repr(x)) * 100).quantize(Decimal(1), ROUND_HALF_UP))` ou equivalente, **nunca** somar floats;
  - montante **negativo = saída**, positivo = entrada;
  - ordem **decrescente** (o mais recente primeiro);
  - Data Operação e Data valor podem diferir (ex.: depósito com valor dois dias antes).
- Não há identificador único do movimento, nem número de conta nem período no ficheiro.
- **Invariante útil:** o saldo contabilístico é corrido. Por ordem cronológica, `saldo_anterior + montante = saldo`.
  Serve para validar a leitura, a continuidade entre extratos e o saldo do check-in (secção 9).
- Descritivos observados, por tipo (exemplos fictícios com a mesma forma):
  - comerciante simples: `Supermercado X Cidade`, `Farmacia Y`;
  - compra com cartão: `Compra *1234 Loja Z Cidade`;
  - débitos diretos: `Empresa De Energia`, `Servicos Municip`, `Operadora De Comunicacoes`;
  - salários: `Ordenado de Empresa A` (há espaços repetidos e sufixos numéricos);
  - transferências: `Transferência para <Nome Próprio>`, `Transferência de <Nome Próprio>`, `Transferencia` (sem
    destino), `Trf. MB WAY para <Nome>`;
  - numerário: `Levantamento <Local>`, `Depósito <Local>`;
  - créditos: `Credito Habitacao Geral (65/480)`, `Credito Consumo C/hipoteca (6/60)` (contador de prestações),
    o crédito automóvel aparece com o nome da financeira;
  - banco: `Comissão de manutenção de conta pacote`, `Imposto do Selo sobre comissão`, `Pagamento de conta cartão`;
  - referências opacas: `12345678 Gg0000000-E00000000` (débito semanal de uma plataforma de investimento: a parte
    final muda em cada movimento), `Ab123 C4567 C8910`.

## 5. Categorias iniciais (aprovadas pelo dono)

Tipos **fixos no código** (o painel faz contas com eles): `receita`, `despesa`, `poupanca` (Poupança e investimento),
`interno` (Movimentos internos). Grupos e categorias ficam **numa tabela editável** (criar, renomear, desativar,
reordenar dentro do grupo). Não se apaga uma categoria com movimentos ou regras: desativa-se.

**Receitas**
- Trabalho › Salário 1 · Salário 2 · Subsídios/prémios *(os nomes reais dão-se no ecrã, nunca no Git)*
- Estado › Reembolso de IRS · Abono de família
- Outras › Reembolsos · Transferências recebidas · Outras receitas

**Despesas**
- Habitação › Prestação crédito habitação · Seguro multifunções · Condomínio · IMI · Manutenção/obras
- Utilidades › Luz · Gás · Água · Net+TV+telemóveis
- Alimentação › Mercearia · Restaurantes e cafés · Takeaway/entregas
- Transportes › Prestação crédito automóvel · Combustível · Portagens/Via Verde · Estacionamento · Seguro/IUC/manutenção auto · Transportes públicos
- Saúde › Farmácia · Consultas e exames · Seguro de saúde
- Filhos › Creche/escola · Atividades · Roupa e outros *(no seed pessoal o grupo chama-se pelo nome da filha)*
- Pessoal › Vestuário · Cuidados pessoais · Desporto
- Lazer › Viagens · Subscrições · Saídas e cultura · Ofertas
- Casa e equipamento › Mobiliário · Eletrodomésticos · Compras online
- Finanças › Comissões bancárias · Impostos · Pagamento do cartão de crédito
- Outros › Outras despesas

**Poupança e investimento** (cada categoria pode estar ligada a uma plataforma do PWM ou a uma rota, secção 8)
- Investimento › Degiro · XTB
- Reforma › PPR SGF Stoik · PPR+ Crescimento
- Poupança › Go & Grow | Bondora · Trade Republic · Certificados de Aforro · Revolut (viagens)
- Dívida › Amortização de capital *(criada pela app a partir das prestações, secção 7; não se escolhe à mão)*

**Movimentos internos** (não contam como receita, despesa nem poupança)
- Contas próprias › Para ActivoBank · Para Revolut · De outras contas próprias
- Numerário › Levantamento para casa · Depósito de numerário
- Trabalho › Despesas a reembolsar (D1)

Notas:
- "Prestação crédito habitação", "Prestação crédito automóvel" e "Seguro multifunções" (o financiamento do seguro
  do crédito habitação, que no PWM é uma plataforma de Créditos) ficam **ligadas à plataforma de crédito**
  correspondente (secção 7). *Por confirmar no ecrã:* o débito "Seguro multi-riscos" (seguro da casa) é diferente
  do financiamento do seguro; não confundir.
- Os nomes das plataformas acima são os que o dono vai usar depois das renomeações de 08/12 (secção 12).
- Um movimento **sem categoria** fica "Por classificar" e não entra nas contas do mês até ser classificado; o mês
  mostra quantos faltam.

## 6. Importação e classificação

**Fluxo no ecrã `/extrato`** (novo `app/rotas_extrato.py` com `APIRouter`, lógica em `app/extrato.py`; o `main.py`
não cresce):
1. Escolher o ficheiro e "Carregar" (upload `multipart`, já suportado por `python-multipart`). Tamanho máximo
   razoável (ex.: 2 MB); extensão `.xls`; ler em memória, **não gravar o ficheiro em disco** (D3).
2. Pré-visualização: período (primeira e última Data Operação), n.º de linhas, **novas vs já existentes**,
   verificação do saldo corrido. Botão "Gravar" (tudo-ou-nada, como o check-in).
3. Depois de gravar: aplicar as regras aos novos e abrir a **revisão** dos pendentes.

**Validações** (recusar o ficheiro inteiro com uma mensagem clara):
- folha ou cabeçalho não encontrados; colunas diferentes das esperadas;
- data inválida; montante ou saldo não numéricos;
- saldo corrido inconsistente dentro do ficheiro (indica leitura errada).

**Duplicados e sobreposição:** chave natural `(data_operacao, data_valor, descricao, montante_cent, saldo_cent)`
com `UNIQUE`, mais o número da repetição desde a v11. O saldo corrido distingue duas compras iguais no mesmo dia; a
repetição distingue uma saída, a sua devolução e a mesma saída outra vez (iguais até no saldo). Carregar o mesmo ficheiro duas vezes, ou
extratos que se sobrepõem, não duplica nada. Avisar (sem bloquear) se houver um **buraco** entre o último movimento
já gravado e o primeiro do ficheiro (`saldo_anterior + montante ≠ saldo` na fronteira).

**Mês completo:** um mês conta para médias e comparações só quando estiver completo, ou seja, quando existir uma
importação cuja **data de geração** (linha 1 do ficheiro) seja posterior ao último dia desse mês e os saldos dos
movimentos ligarem entre si (um buraco entre extratos deixa o mês parcial). Guardar a data de
geração por importação. O mês corrente aparece como "parcial".

**Regras:**
- Normalização para comparar: minúsculas, sem acentos, espaços repetidos colapsados.
- Uma regra tem: `padrao` (texto que o descritivo normalizado **contém**), `sinal` opcional (entrada/saída),
  `montante_cent` opcional (exato), categoria e, se aplicável, plataforma ou rota.
- Ordem: regras com montante primeiro, depois as de padrão mais longo, depois a mais recente.
- Ao classificar um pendente, a app **propõe** criar a regra com o padrão = descritivo normalizado sem sequências
  de algarismos variáveis no fim (ex.: `12345678 gg0000000-e00000000` → `gg0000000-e`). O dono edita antes de
  gravar. Ao gravar uma regra, aplicá-la aos pendentes que lhe correspondam (nunca a movimentos classificados à mão).
- Uma classificação manual **nunca** é alterada por uma regra. Mostrar a origem: "regra" ou "manual".
- Ecrã de regras: lista (padrão, condições, categoria, vezes aplicada), editar, apagar.
- **Sem regra automática por defeito** (vão sempre à revisão, salvo regra com montante criada pelo dono):
  - transferências com o nome de um titular (`Transferência para/de <Nome>`) e `Transferencia` sem destino: o
    destino real (Revolut, ActivoBank, Trade Republic…) não se lê no descritivo;
  - levantamentos e depósitos de numerário (decisão caso a caso).
- **Revisão:** lista dos pendentes do mês (data, descritivo, montante), com escolha da categoria numa lista agrupada
  por Tipo › Grupo, e, para movimentos de poupança, a plataforma ou rota. Gravar vários de uma vez.

## 7. Créditos: separar juros e capital

O PWM já tem as dívidas como plataformas da categoria Créditos (v8): saldo = capital em dívida (escrito em positivo,
guardado negativo), aporte = prestação, ganho = −juros. O extrato não traz juros; vêm do check-in.

- Os movimentos de prestação ficam numa categoria de despesa ligada à plataforma de crédito.
- Pela convenção da "fotografia" (o check-in do dia 1 mostra o mês anterior), os juros da prestação debitada no mês
  **M** são `−ganho` do registo da plataforma de crédito no mês **M+1**.
- Nas contas do mês M: **juros = despesa**; **capital = prestação − juros = poupança** (grupo Dívida › Amortização de
  capital). Calculado na apresentação, sem duplicar movimentos na base.
- Enquanto o check-in de M+1 não existir, a prestação inteira conta como despesa e o mês mostra
  "juros por confirmar no próximo check-in".
- Crédito a 0 % (financiamento do seguro): juros 0, prestação toda é capital.
- Se uma prestação incluir serviços ou seguros, ficam dentro dos "juros" (é custo, o que é correto para a taxa de
  poupança). Escrever isto no ecrã como nota.
- Validar a soma: se `|juros|` for maior do que a prestação, ou negativo, mostrar aviso (dados do check-in errados).

## 8. Conferência com o check-in (D2)

**Rota:** caminho do dinheiro desde a Conta Principal até às plataformas. Configurável numa tabela (não fixo no
código). Fluxo real descrito pelo dono:

| Rota (sai da Conta Principal para…) | Plataformas que abastece |
|---|---|
| Revolut | XTB (direto do Revolut), Degiro (Revolut → ActivoBank → Degiro), a própria Revolut (viagens) |
| ActivoBank | Trade Republic (a ActivoBank é só trânsito) |
| Direto | Go & Grow (Bondora), PPR SGF Stoik, PPR+ Crescimento: um movimento por plataforma |

Valores do fluxo do dono (100 € para o Revolut, dos quais 50 € para a XTB e 50 € para a Degiro; 20 € para viagens
ao dia 28) estão no `estado-projeto.md`. A rota é que conta, não os valores.

Para cada mês **M** do extrato, comparar com os **aportes do registo M+1** (fotografia):
- **Direto:** soma dos movimentos da categoria ligada à plataforma vs aporte dessa plataforma.
- **Rota:** soma dos movimentos para a conta intermédia vs soma dos aportes das plataformas da rota.
- **Levantamentos de uma plataforma** que voltam à Conta Principal (ex.: transferência de entrada vinda da Trade
  Republic) classificam-se como poupança negativa ligada à plataforma e comparam-se com o aporte negativo.
- Mostrar uma tabela: plataforma/rota, extrato, check-in, diferença. **Nunca alterar o check-in.** Explicar no ecrã
  as causas normais de diferença: depósito feito depois da data da leitura (entra no mês seguinte), débito semanal
  ao domingo que só aparece na segunda-feira, dinheiro parado na conta intermédia.

## 9. Ligações ao resto do PWM

- **Saldo da Conta Principal:** o check-in do mês M+1 tem o saldo lido na data da leitura. Mostrar ao lado o saldo
  corrido do extrato no fim do dia anterior à leitura e a diferença (aviso, não bloqueio). É a melhor verificação de
  que o extrato está completo.
- **Despesa de referência (fundo de liberdade):** média dos últimos **6 meses completos** de
  `despesas (sem separar juros) + capital amortizado`, isto é, a saída real de dinheiro para despesas e prestações.
  Com menos de 6 meses completos, o painel continua a usar o valor de `configuracao.despesa_mensal_cent` e mostra a
  média real ao lado ("ainda com N meses"). Com 6 ou mais, passa a usar a média e diz isso. O valor manual
  mantém-se gravado (para o caso de não haver extratos durante um tempo).
- **Painel:** um cartão "Último mês completo": receitas, despesas, taxa de poupança, com link para `/extrato`.
- **Classes, IPS e fiscal:** sem ligação.

## 10. Ecrãs

- `/extrato` (barra lateral: "Extrato"): carregar, lista das importações (data de geração, período, linhas novas),
  seletor de mês, **resumo do mês** (receitas, despesas com juros, capital amortizado, poupança, taxa de poupança,
  pendentes por classificar), **despesa por grupo e categoria** (mês, mês anterior, média dos últimos 6 meses
  completos, diferença), **evolução** (gráfico Chart.js local: receitas, despesas e poupança por mês) e
  **conferência**.
- `/extrato/revisao?mes=AAAA-MM`: pendentes.
- `/extrato/categorias`: árvore editável.
- `/extrato/regras`: regras.
- Meses no ecrã em MM-AAAA, valores em euros com vírgula, estilo `pwm.css`. Aviso de "Guardar e sair" nos
  formulários com `data-avisar-sair`. Sem scroll horizontal a 420 px.

## 11. Esquema (v10), sugestão

Subir `SCHEMA_VERSION` para 10, `CREATE TABLE IF NOT EXISTS` no arranque, testes em `tests/test_migracao.py` (com o
esquema exato da v9 em `tests/esquema_v9.sql`), e acrescentar as tabelas a `backup.TABELAS` e a
`restauro.TABELAS_OPCIONAIS` (cópias antigas restauram sem elas).

- `extrato_importacoes (id, data_geracao, data_min, data_max, linhas_lidas, linhas_novas, importado_em)`, sem o
  nome do ficheiro (pode ter dados pessoais).
- `extrato_grupos (id, tipo CHECK IN ('receita','despesa','poupanca','interno'), nome, ordem, UNIQUE(tipo, nome NOCASE))`
- `extrato_categorias (id, grupo_id REFERENCES extrato_grupos, nome, plataforma_id REFERENCES plataformas NULL,
  rota_id REFERENCES extrato_rotas NULL, ativa, ordem, UNIQUE(grupo_id, nome NOCASE))`
- `extrato_rotas (id, nome, conta_intermedia_id REFERENCES plataformas)` e
  `extrato_rota_destinos (rota_id, plataforma_id, PRIMARY KEY (rota_id, plataforma_id))`
- `extrato_movimentos (id, importacao_id, data_operacao, data_valor, descricao, montante_cent INTEGER,
  saldo_cent INTEGER, categoria_id NULL, origem CHECK IN ('regra','manual') NULL, regra_id NULL,
  UNIQUE(data_operacao, data_valor, descricao, montante_cent, saldo_cent))`
- `extrato_regras (id, padrao, sinal NULL, montante_cent NULL, categoria_id, criada_em, vezes_aplicada)`
- Categorias iniciais (secção 5) inseridas na migração com os nomes genéricos; os nomes pessoais (salários, filha)
  dão-se no ecrã. Rotas criadas vazias: o dono liga-as às plataformas no ecrã (os ids reais não se conhecem no código).

Dinheiro sempre em cêntimos inteiros. Percentagens (taxa de poupança) calculadas em frações exatas e arredondadas
só na apresentação.

## 12. O que o dono faz na app (sem código), antes ou durante a construção

1. ~~Renomear "Bondora Go & Grow" para "Go & Grow | Bondora" e "PPR Golden SGF Stoik" para "PPR SGF Stoik"~~
   feito a 08/12.
2. ~~Criar "Crédito automóvel" em Créditos~~ feito a 08/12 (o primeiro saldo entra no check-in de 01/01/2027).
3. Depois da construção: carregar os extratos de outubro e novembro de 2026, classificar os pendentes (as regras
   nascem aqui), ligar as rotas e conferir com os check-ins de 11-2026 e 12-2026.

## 13. Fases e commits sugeridos (um tema por commit, testes a passar em cada um)

1. **Leitura do ficheiro** (`app/extrato.py`): `ler_xls(bytes) -> linhas` (fina, usa `xlrd`) e
   `interpretar(linhas) -> Extrato` (deteção do cabeçalho, datas, cêntimos, saldo corrido, data de geração). Testes
   sobretudo em `interpretar`, com linhas fictícias; para `ler_xls`, um `.xls` **fictício** em `tests/dados/`
   (gerado com dados inventados; nunca o extrato real).
2. **Esquema v10, importação, duplicados** e ecrã de carregar com pré-visualização.
3. **Categorias, regras e revisão.**
4. **Resumo do mês, despesa por categoria com comparação e evolução.**
5. **Créditos (juros/capital), conferência por rota, saldo da Conta Principal, despesa de referência automática e
   cartão no painel.**
   *Feita a 08 e 09/12/2026:* créditos (juros/capital), conferência por rota (com o ecrã `/extrato/rotas`), saldo da
   Conta Principal (a plataforma escolhe-se em `/extrato/rotas`), despesa de referência automática e cartão "Último
   mês completo" no painel.
6. `scripts/seed_demo.py` com um extrato fictício de 3 meses; README e registo técnico.

## 14. Critérios de aceitação

- Carregar o mesmo ficheiro duas vezes → 0 linhas novas na segunda.
- Dois extratos sobrepostos → nenhum duplicado; buraco entre extratos → aviso.
- Um saldo corrido inconsistente → ficheiro recusado, nada gravado.
- O nome do titular (linha 2) não aparece na base, nas cópias CSV nem no ecrã.
- Uma regra nova classifica os pendentes correspondentes e não toca nos manuais.
- Soma das categorias do mês = soma dos montantes do mês (contando internos e pendentes à parte): nenhum cêntimo perdido.
- Taxa de poupança de um mês fictício calculada à mão igual à do ecrã, com e sem check-in do mês seguinte (juros).
- Despesa de referência: com 5 meses completos usa o manual; com 6 usa a média; um mês parcial não conta.
- Conferência de um mês fictício com uma rota e um destino direto, com e sem diferença.
- Migração v9 → v10 numa base criada pelo código atual: dados iguais, `integrity_check` e `foreign_key_check` ok.
- Cópia de segurança e restauro com as tabelas novas; cópia antiga (v9) restaura sem elas.
- Ecrãs sem erros de JavaScript e sem scroll horizontal a 420 e 1280 px.
- **Por confirmar no Windows (dono):** `pytest -q`, `pip install -r requirements.txt` com `xlrd`, carregamento do
  extrato real de outubro e o saldo final igual ao do extrato.

## 15. Fora de âmbito (por agora)

PDF; outras contas (contas intermédias, conta pessoal de cada titular); orçamento por categoria e alertas; dividir um movimento
por várias categorias; ligação ao banco (a app é offline); categorização por IA; cifra das cópias.
