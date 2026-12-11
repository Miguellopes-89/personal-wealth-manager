# Especificação — refinamento visual do painel (estilo Monarch)

> Escrita a 10/12/2026 (sessão 34), para a sessão do Claude Code que vai implementar.
> Sem código nem mudanças de esquema nesta sessão. Maquete de referência: `docs/maquetes/painel-redesenhado.dc.html`
> (valores fictícios; é o formato de um editor de design, **não** é um template Jinja: serve para ler a estrutura,
> as medidas e as cores, não para copiar tal como está).

## 1. Porquê

O painel tem cerca de 12 secções empilhadas (`app/templates/dashboard.html`) e todas pesam o mesmo, por isso nada se
destaca. A direção é a da Monarch: o painel responde a **uma pergunta** ("estamos melhor do que no mês passado e
porquê?") e o resto fica a um clique, no ecrã de cada tema.

A identidade visual **mantém-se**: IBM Plex Sans local, azul-petróleo `--acento: #1e5a6e`, verde e vermelho atuais.
Muda a hierarquia, não a marca.

## 2. Estrutura nova do painel (de cima para baixo)

| # | Bloco | Conteúdo | Origem dos dados (a confirmar no código) |
|---|---|---|---|
| 1 | Destaque | Património líquido em grande; variação do mês (valor e %), separada em dinheiro novo + rendimento; variação desde janeiro; gráfico de evolução em área com o filtro "Este ano / Desde o início" | `dashboard.py` (totais, evolução, "De onde veio o crescimento"): junta três secções atuais |
| 2 | Quatro indicadores | Taxa de poupança do último mês completo; fundo de liberdade em meses com barra; investimento vs índice (ano); imposto latente e património depois de impostos | `extrato_resumo.ultimo_mes_completo`, cobertura do fundo, comparação com índices, `fiscal.py`. Cada indicador é um link para o ecrã do tema. Sem dados: o cartão diz porquê (ex.: "sem custos escritos em /fiscal"), nunca mostra 0 |
| 3 | Contas | Lista agrupada; por grupo o total; por plataforma a variação do mês e o saldo | Cartões atuais por plataforma. **Agrupar por categoria** (tabela `categorias`, já existe). A maquete junta várias categorias em "Liquidez": isso exigiria um campo novo (mudança de esquema), por isso fica fora da v1 |
| 4 | Alocação | Uma barra horizontal empilhada e uma legenda com % atual e alvo | Alocação por classe de ativo contra `ips_alvos` (v9). Sem alvos escritos: mostrar "sem alvo" e um link para `/ips` (a app não sugere alvos) |
| 5 | Precisa de atenção | Lista curta de links: movimentos por classificar, juros por confirmar, dias até ao próximo check-in, check-in em atraso | `classificacao` (pendentes), `extrato_resumo.creditos`, data do último check-in. Vazio: "Nada pendente" |

O botão principal "Fazer o check-in" fica no cabeçalho do painel, ao lado do título.
Os avisos atuais (cópia de segurança, cópia externa, mensagens) continuam como banners por cima de tudo, sem mudar.

## 3. O que sai do painel

Comparação detalhada com índices, alocação por classe com o detalhe, impostos latentes com o detalhe, Certificados de
Aforro, planos e Desafio das 52 semanas, cobertura com o detalhe da despesa de referência.

**Regra:** antes de tirar uma secção, confirmar no código que o mesmo conteúdo existe noutro ecrã (`/indices`,
`/ips`, `/fiscal`, `/aforro`…). O que não tiver casa (provavelmente os **planos e o Desafio**, e o campo da despesa
mensal manual) muda-se primeiro para o ecrã mais próximo e só depois sai do painel. Onde colocar os planos e o
Desafio: **decisão do dono**, a perguntar no início da sessão de implementação.

## 4. Regras que se mantêm

- Tudo offline: nada de CDN. A maquete carrega a letra da internet; a app continua com `app/static/vendor/fonts`.
  O gráfico continua em Chart.js local (ou SVG gerado no servidor, se for mais simples).
- Dinheiro em cêntimos `int`; formatação pelos filtros atuais de `app/web.py`.
- 420 px sem scroll horizontal; a barra lateral empilha em ecrãs estreitos; sem erros de JavaScript.
- Acessibilidade: links e botões reais, contraste de 4,5:1 no texto, cores da alocação que também se distinguem pela
  luminosidade.
- Sem mudança de esquema: se aparecer a necessidade, parar e falar com o dono.
- CSS com a versão no endereço (`pwm.css?v=…`), para o browser não guardar o antigo.

## 5. Fases sugeridas (um commit por fase, testes novos em cada uma)

1. Destaque + quatro indicadores (menos risco, mais ganho).
2. Contas agrupadas por categoria + barra de alocação.
3. "Precisa de atenção".
4. Retirar as secções que passaram para outros ecrãs (regra da secção 3).
5. Capturas novas para o README com `scripts/seed_demo.py`.

Em cada fase: `pytest` (o número do dono no Windows é o que conta), browser com a base de demonstração a 1280 e
420 px, e grep sem dados pessoais.

## 6. Estado da implementação (11/12/2026)

- **Feito:** fases 1 a 4 (cinco blocos; lógica em `app/painel_blocos.py`). Planos e Desafio
  em `/planos` (decisão do dono); comparação com índices em `/indices`. Detalhe no registo técnico.
- **Decidido pelo dono:** o gráfico "De onde veio o crescimento" e a cobertura do fundo com o campo da despesa de
  referência ficam no painel, numa secção "Mais detalhe" no fim.
- **Feito a 11/12/2026 (continuação):** fase 5, capturas do README com a demonstração (`docs/capturas/`, com
  `extrato.png` nova).
- O indicador do índice usa o ano civil e, sem dois valores do índice no ano, "desde o início".

## 7. Por confirmar

- Os nomes exatos das funções e dos campos da tabela da secção 2: deduzidos do mapa do `CLAUDE.md`; o código não foi
  lido nesta sessão.
- Se o indicador "investimento vs índice" deve usar o ano civil ou desde o início (hoje o painel tem as duas vistas).
- O aspeto com os dados reais (só visto com valores fictícios).
