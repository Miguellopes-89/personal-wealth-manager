"""Base de dados SQLite do PWM.

A base de dados vive FORA do OneDrive (por defeito em %LOCALAPPDATA%\\pwm\\pwm.db):
sincronizar um .db aberto pode gerar conflitos ou corrupção.
"""
from __future__ import annotations

import os
import sqlite3
import unicodedata
from pathlib import Path

SCHEMA_VERSION = 12
# 2: registos_mensais.data_leitura; 3: tabela configuracao; 4: tabela depositos_desafio;
# 5: tabela categorias (editáveis na app) e plataformas.categoria passa a apontar para ela;
# 6: tabelas indices e valores_indice (comparação com índices de referência)
# 7: tabela subscricoes_aforro (simulação do valor dos Certificados de Aforro no vencimento)
# 8: categorias `credito` (Créditos) e `imovel` (Casa): património líquido = ativos - dívidas (sem tabelas novas)
# 9: IPS e classes de ativo (classes_plataforma, ips_alvos, ips_textos) e visão fiscal (fiscal_plataforma)
# 10: extrato da Conta Principal (extrato_importacoes, extrato_movimentos, extrato_grupos, extrato_categorias,
#     extrato_rotas, extrato_rota_destinos, extrato_regras) e categorias iniciais do extrato
# 11: extrato_movimentos.repeticao, na chave natural: dois movimentos iguais no mesmo dia com o mesmo saldo
# 12: fiscal_plataforma.detido_desde (taxa por tempo de detenção) e tabela creditos_condicoes (simulação dos créditos)

# Categorias criadas com a base (ou na migração para a v5): (código, nome no ecrã, cor).
# Depois disso vivem na tabela `categorias` e editam-se na app; o código nunca muda.
CATEGORIAS_BASE = (
    ("conta_corrente", "Conta corrente", "#8a94a0"),
    ("transito", "Trânsito", "#b8c0c8"),
    ("emergencia", "Fundo de liberdade", "#e0a030"),
    ("viagens", "Viagens", "#2fa4c9"),
    ("p2p", "P2P", "#7a5bd6"),
    ("investimento", "Investimento", "#2e8b57"),
    ("poupanca", "Poupança", "#d2692e"),
    ("reforma", "Reforma", "#2f5fb3"),
    ("numerario", "Numerário", "#a98467"),
    ("cripto", "Cripto", "#c0508a"),
)
CATEGORIAS = tuple(c for c, _, _ in CATEGORIAS_BASE)  # códigos de origem (não inclui as criadas na app)

# Categorias com regras próprias no painel e no check-in (v8), criadas com a base nova ou na migração para a v8.
# Créditos: saldo guardado NEGATIVO (no check-in escreve-se o capital em dívida em positivo); aporte = prestação paga;
# ganho = -juros. Casa: valor estimado, fora do ganho, da alocação e da comparação com índices.
CATEGORIAS_V8 = (
    ("credito", "Créditos", "#9b3d3d"),
    ("imovel", "Casa", "#6d6875"),
)

# Categorias iniciais do extrato (v10, docs/especificacao-extratos.md secção 5): (tipo, grupo, categorias).
# Os tipos são fixos (o painel faz contas com eles); grupos e categorias editam-se na app. Nomes GENÉRICOS:
# os nomes reais (salários, filhos, plataformas e bancos de cada um) dão-se no ecrã e nunca entram no Git.
TIPOS_EXTRATO = ("receita", "despesa", "poupanca", "interno")
EXTRATO_CATEGORIAS_BASE = (
    ("receita", "Trabalho", ("Salário 1", "Salário 2", "Subsídios/prémios")),
    ("receita", "Estado", ("Reembolso de IRS", "Abono de família")),
    ("receita", "Outras", ("Reembolsos", "Transferências recebidas", "Outras receitas")),
    ("despesa", "Habitação", ("Prestação crédito habitação", "Seguro multifunções", "Condomínio", "IMI",
                              "Manutenção/obras")),
    ("despesa", "Utilidades", ("Luz", "Gás", "Água", "Net+TV+telemóveis")),
    ("despesa", "Alimentação", ("Mercearia", "Restaurantes e cafés", "Takeaway/entregas")),
    ("despesa", "Transportes", ("Prestação crédito automóvel", "Combustível", "Portagens/Via Verde", "Estacionamento",
                                "Seguro/IUC/manutenção auto", "Transportes públicos")),
    ("despesa", "Saúde", ("Farmácia", "Consultas e exames", "Seguro de saúde")),
    ("despesa", "Filhos", ("Creche/escola", "Atividades", "Roupa e outros")),
    ("despesa", "Pessoal", ("Vestuário", "Cuidados pessoais", "Desporto")),
    ("despesa", "Lazer", ("Viagens", "Subscrições", "Saídas e cultura", "Ofertas")),
    ("despesa", "Casa e equipamento", ("Mobiliário", "Eletrodomésticos", "Compras online")),
    ("despesa", "Finanças", ("Comissões bancárias", "Impostos", "Pagamento do cartão de crédito")),
    ("despesa", "Outros", ("Outras despesas",)),
    ("poupanca", "Investimento", ("Corretora A", "Corretora B")),
    ("poupanca", "Reforma", ("PPR A", "PPR B")),
    ("poupanca", "Poupança", ("Plataforma P2P", "Conta poupança", "Certificados de Aforro", "Conta de viagens")),
    ("poupanca", "Dívida", ("Amortização de capital",)),
    ("interno", "Contas próprias", ("Para conta intermédia A", "Para conta intermédia B",
                                    "De outras contas próprias")),
    ("interno", "Numerário", ("Levantamento para casa", "Depósito de numerário")),
    ("interno", "Trabalho", ("Despesas a reembolsar",)),
)

# Desde a v5 a coluna categoria aponta para a tabela categorias; sem isto, a tabela plataformas é antiga
# (até à v4 era uma lista fixa num CHECK; nas primeiras bases nem isso) e é refeita na migração.
_MARCA_V5 = "REFERENCES categorias(codigo)"

# Dia (AAAA-MM-DD) em que o saldo foi lido: o ganho e o aporte semanal da Bondora dependem do dia, não só do mês.
# NULL = registo anterior à versão 2 do esquema. `date(x) = x` rejeita datas impossíveis ('2026-02-30') e
# outros formatos ('13/10/2026', '2026-10-13 10:00'); o COALESCE trata o NULL que date() devolve para lixo.
_COLUNA_DATA_LEITURA = (
    "data_leitura TEXT CHECK (data_leitura IS NULL OR COALESCE(date(data_leitura) = data_leitura, 0))"
)


# Data de compra do que já estava no custo escrito. Preenchida = títulos cotados ou fundos abertos (art. 43.º do CIRS).
_COLUNA_DETIDO_DESDE = (
    "detido_desde TEXT CHECK (detido_desde IS NULL OR COALESCE(date(detido_desde) = detido_desde, 0))"
)


def _sql_movimentos(tabela: str) -> str:
    return f"""CREATE TABLE IF NOT EXISTS {tabela} (
    id            INTEGER PRIMARY KEY,
    importacao_id INTEGER NOT NULL REFERENCES extrato_importacoes(id) ON DELETE RESTRICT,
    data_operacao TEXT    NOT NULL CHECK (COALESCE(date(data_operacao) = data_operacao, 0)),
    data_valor    TEXT    NOT NULL CHECK (COALESCE(date(data_valor) = data_valor, 0)),
    descricao     TEXT    NOT NULL,
    montante_cent INTEGER NOT NULL,
    saldo_cent    INTEGER NOT NULL,
    categoria_id  INTEGER REFERENCES extrato_categorias(id) ON DELETE RESTRICT,
    origem        TEXT    CHECK (origem IS NULL OR origem IN ('regra', 'manual')),
    regra_id      INTEGER REFERENCES extrato_regras(id) ON DELETE SET NULL,
    repeticao     INTEGER NOT NULL DEFAULT 1 CHECK (repeticao >= 1),
    UNIQUE (data_operacao, data_valor, descricao, montante_cent, saldo_cent, repeticao),
    CHECK ((categoria_id IS NULL) = (origem IS NULL))
);
"""


def _sql_plataformas(tabela: str) -> str:
    return f"""CREATE TABLE IF NOT EXISTS {tabela} (
    id                INTEGER PRIMARY KEY,
    nome              TEXT    NOT NULL UNIQUE,
    categoria         TEXT    NOT NULL REFERENCES categorias(codigo) ON DELETE RESTRICT,
    titular           TEXT    NOT NULL,
    finalidade        TEXT,
    plano_mensal_cent INTEGER NOT NULL DEFAULT 0 CHECK (plano_mensal_cent >= 0),
    calcula_ganho     INTEGER NOT NULL DEFAULT 1 CHECK (calcula_ganho IN (0, 1)),
    entra_alocacao    INTEGER NOT NULL DEFAULT 1 CHECK (entra_alocacao IN (0, 1)),
    ativa             INTEGER NOT NULL DEFAULT 1 CHECK (ativa IN (0, 1)),
    ordem             INTEGER NOT NULL DEFAULT 0
)"""


SCHEMA = f"""
-- Categorias das plataformas. `codigo` é interno e nunca muda (o painel e o fundo de liberdade usam-no);
-- `nome` é o que aparece no ecrã e pode ser renomeado. Nomes repetidos (sem contar maiúsculas) recusados.
CREATE TABLE IF NOT EXISTS categorias (
    codigo TEXT    PRIMARY KEY CHECK (length(codigo) > 0 AND codigo NOT GLOB '*[^a-z0-9_]*'),
    nome   TEXT    NOT NULL COLLATE NOCASE UNIQUE CHECK (length(trim(nome)) > 0),
    cor    TEXT    NOT NULL CHECK (cor GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    ordem  INTEGER NOT NULL DEFAULT 0
) WITHOUT ROWID;

{_sql_plataformas("plataformas")};

CREATE TABLE IF NOT EXISTS registos_mensais (
    plataforma_id INTEGER NOT NULL REFERENCES plataformas(id) ON DELETE RESTRICT,
    mes           TEXT    NOT NULL CHECK (
        mes GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]'
        AND CAST(substr(mes, 6, 2) AS INTEGER) BETWEEN 1 AND 12
    ),
    saldo_cent    INTEGER NOT NULL,
    aporte_cent   INTEGER NOT NULL DEFAULT 0,
    {_COLUNA_DATA_LEITURA},
    PRIMARY KEY (plataforma_id, mes)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS planos (
    id            INTEGER PRIMARY KEY,
    plataforma_id INTEGER NOT NULL REFERENCES plataformas(id) ON DELETE CASCADE,
    tipo          TEXT    NOT NULL,
    data_inicio   TEXT    NOT NULL
);

-- Valores de configuração editáveis na app (ex.: despesa mensal de referência, em cêntimos).
-- Sem CHECK na chave: uma chave nova não obriga a refazer a tabela; as chaves válidas vivem em configuracao.py.
CREATE TABLE IF NOT EXISTS configuracao (
    chave TEXT    PRIMARY KEY,
    valor INTEGER NOT NULL
) WITHOUT ROWID;

-- Depósitos do Desafio das 52 semanas confirmados no check-in: um por domingo e plataforma.
-- `mes` é o check-in (registo mensal) em cujo aporte o depósito entrou; regravar esse mês substitui-os.
-- Um domingo do plano sem linha aqui está "em aberto": volta a aparecer no check-in seguinte.
CREATE TABLE IF NOT EXISTS depositos_desafio (
    plataforma_id INTEGER NOT NULL,
    domingo       TEXT    NOT NULL CHECK (
        COALESCE(date(domingo) = domingo, 0) AND strftime('%w', domingo) = '0'
    ),
    valor_cent    INTEGER NOT NULL CHECK (valor_cent > 0),
    mes           TEXT    NOT NULL,
    PRIMARY KEY (plataforma_id, domingo),
    FOREIGN KEY (plataforma_id, mes) REFERENCES registos_mensais(plataforma_id, mes) ON DELETE CASCADE
) WITHOUT ROWID;

-- Índices de referência (v6): um índice de mercado, o preço de um ETF ou a inflação, comparado com a rentabilidade
-- de um perímetro do património: uma categoria (`perimetro` = código) ou o património todo (NULL).
CREATE TABLE IF NOT EXISTS indices (
    id        INTEGER PRIMARY KEY,
    nome      TEXT    NOT NULL COLLATE NOCASE UNIQUE CHECK (length(trim(nome)) > 0),
    perimetro TEXT    REFERENCES categorias(codigo) ON DELETE RESTRICT,
    ativo     INTEGER NOT NULL DEFAULT 1 CHECK (ativo IN (0, 1)),
    ordem     INTEGER NOT NULL DEFAULT 0
);

-- Valor de cada índice no check-in de cada mês, em décimas de milésima (130,145 -> 1301450): inteiro, como o
-- dinheiro, para não acumular erros de float. Só as variações importam, por isso a base do índice é indiferente.
CREATE TABLE IF NOT EXISTS valores_indice (
    indice_id INTEGER NOT NULL REFERENCES indices(id) ON DELETE CASCADE,
    mes       TEXT    NOT NULL CHECK (
        mes GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]'
        AND CAST(substr(mes, 6, 2) AS INTEGER) BETWEEN 1 AND 12
    ),
    valor     INTEGER NOT NULL CHECK (valor > 0),
    PRIMARY KEY (indice_id, mes)
) WITHOUT ROWID;

-- Subscrições de Certificados de Aforro (v7), tal como aparecem no extrato do IGCP: uma linha por subscrição.
-- `valor_unitario` em centésimas de milésima de euro (1,08734 -> 108734), como o IGCP o mostra (5 casas), lido no
-- extrato de `data_valor`. A série valida-se no código (app/aforro.py): uma série nova não obriga a refazer a tabela.
CREATE TABLE IF NOT EXISTS subscricoes_aforro (
    id              INTEGER PRIMARY KEY,
    plataforma_id   INTEGER NOT NULL REFERENCES plataformas(id) ON DELETE RESTRICT,
    serie           TEXT    NOT NULL,
    data_subscricao TEXT    NOT NULL CHECK (COALESCE(date(data_subscricao) = data_subscricao, 0)),
    unidades        INTEGER NOT NULL CHECK (unidades > 0),
    valor_unitario  INTEGER NOT NULL CHECK (valor_unitario >= 100000),
    data_valor      TEXT    NOT NULL CHECK (COALESCE(date(data_valor) = data_valor, 0) AND data_valor >= data_subscricao)
);

-- Classes de ativo (v9): a composição de cada plataforma por classe, em centésimas de ponto percentual
-- (45 % -> 4500). As classes validam-se no código (app/ips.py). Sem linhas, vale a classe por defeito da categoria.
CREATE TABLE IF NOT EXISTS classes_plataforma (
    plataforma_id INTEGER NOT NULL REFERENCES plataformas(id) ON DELETE CASCADE,
    classe        TEXT    NOT NULL,
    peso          INTEGER NOT NULL CHECK (peso > 0 AND peso <= 10000),
    PRIMARY KEY (plataforma_id, classe)
) WITHOUT ROWID;

-- IPS (v9): alvo e margem de cada classe (centésimas de ponto; margem NULL = sem banda definida)
-- e os textos (objetivos, horizonte, tolerância ao risco, regras). São dados pessoais: vivem na base.
CREATE TABLE IF NOT EXISTS ips_alvos (
    classe TEXT    PRIMARY KEY,
    alvo   INTEGER NOT NULL CHECK (alvo BETWEEN 0 AND 10000),
    margem INTEGER CHECK (margem IS NULL OR margem BETWEEN 0 AND 10000)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS ips_textos (
    chave TEXT PRIMARY KEY,
    texto TEXT NOT NULL
) WITHOUT ROWID;

-- Visão fiscal (v9): custo de aquisição de uma plataforma numa data (lido na corretora ou no extrato) e a taxa
-- de imposto que se aplicaria ao ganho (centésimas de ponto: 28 % -> 2800). Os aportes registados depois da data
-- somam-se ao custo (ver app/fiscal.py).
CREATE TABLE IF NOT EXISTS fiscal_plataforma (
    plataforma_id INTEGER PRIMARY KEY REFERENCES plataformas(id) ON DELETE CASCADE,
    custo_cent    INTEGER NOT NULL CHECK (custo_cent >= 0),
    data_custo    TEXT    NOT NULL CHECK (COALESCE(date(data_custo) = data_custo, 0)),
    taxa          INTEGER NOT NULL CHECK (taxa BETWEEN 0 AND 10000),
    {_COLUNA_DETIDO_DESDE}
);

-- Condições de cada crédito (v12), para simular a prestação. O capital em dívida vem do check-in.
-- `tan` em milésimas de ponto (3,412 % = 3412); `fim` = mês da última prestação; `indexado` = segue a Euribor.
CREATE TABLE IF NOT EXISTS creditos_condicoes (
    plataforma_id INTEGER PRIMARY KEY REFERENCES plataformas(id) ON DELETE CASCADE,
    tan           INTEGER NOT NULL CHECK (tan BETWEEN 0 AND 30000),
    fim           TEXT    NOT NULL CHECK (COALESCE(date(fim || '-01') = fim || '-01', 0)),
    indexado      INTEGER NOT NULL DEFAULT 1 CHECK (indexado IN (0, 1))
);

-- Extrato da Conta Principal (v10, docs/especificacao-extratos.md). Uma linha por ficheiro carregado, mesmo sem
-- movimentos novos: a data de geração (linha 1 do ficheiro) é o que diz que um mês está completo.
-- Sem o nome do ficheiro nem o titular (dados pessoais).
CREATE TABLE IF NOT EXISTS extrato_importacoes (
    id           INTEGER PRIMARY KEY,
    data_geracao TEXT    CHECK (data_geracao IS NULL OR COALESCE(date(data_geracao) = data_geracao, 0)),
    data_min     TEXT    NOT NULL CHECK (COALESCE(date(data_min) = data_min, 0)),
    data_max     TEXT    NOT NULL CHECK (COALESCE(date(data_max) = data_max, 0) AND data_max >= data_min),
    linhas_lidas INTEGER NOT NULL CHECK (linhas_lidas > 0),
    linhas_novas INTEGER NOT NULL CHECK (linhas_novas BETWEEN 0 AND linhas_lidas),
    importado_em TEXT    NOT NULL CHECK (COALESCE(datetime(importado_em) = importado_em, 0))
);

-- Grupos e categorias do extrato: Tipo (fixo) > Grupo > Categoria. Uma categoria com movimentos ou regras não se
-- apaga (RESTRICT): desativa-se. Uma categoria de poupança pode ligar-se a uma plataforma OU a uma rota.
CREATE TABLE IF NOT EXISTS extrato_grupos (
    id    INTEGER PRIMARY KEY,
    tipo  TEXT    NOT NULL CHECK (tipo IN ('receita', 'despesa', 'poupanca', 'interno')),
    nome  TEXT    NOT NULL COLLATE NOCASE CHECK (length(trim(nome)) > 0),
    ordem INTEGER NOT NULL DEFAULT 0,
    UNIQUE (tipo, nome)
);

-- Rota: caminho do dinheiro da Conta Principal até às plataformas, por uma conta intermédia (conferência com o
-- check-in). Criadas e ligadas no ecrã: os ids das plataformas reais não se conhecem no código.
CREATE TABLE IF NOT EXISTS extrato_rotas (
    id                  INTEGER PRIMARY KEY,
    nome                TEXT    NOT NULL COLLATE NOCASE UNIQUE CHECK (length(trim(nome)) > 0),
    conta_intermedia_id INTEGER REFERENCES plataformas(id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS extrato_rota_destinos (
    rota_id       INTEGER NOT NULL REFERENCES extrato_rotas(id) ON DELETE CASCADE,
    plataforma_id INTEGER NOT NULL REFERENCES plataformas(id) ON DELETE RESTRICT,
    PRIMARY KEY (rota_id, plataforma_id)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS extrato_categorias (
    id            INTEGER PRIMARY KEY,
    grupo_id      INTEGER NOT NULL REFERENCES extrato_grupos(id) ON DELETE RESTRICT,
    nome          TEXT    NOT NULL COLLATE NOCASE CHECK (length(trim(nome)) > 0),
    plataforma_id INTEGER REFERENCES plataformas(id) ON DELETE RESTRICT,
    rota_id       INTEGER REFERENCES extrato_rotas(id) ON DELETE RESTRICT,
    ativa         INTEGER NOT NULL DEFAULT 1 CHECK (ativa IN (0, 1)),
    ordem         INTEGER NOT NULL DEFAULT 0,
    UNIQUE (grupo_id, nome),
    CHECK (plataforma_id IS NULL OR rota_id IS NULL)
);

-- Regras de classificação: o descritivo normalizado CONTÉM `padrao`; `sinal` e `montante_cent` opcionais.
CREATE TABLE IF NOT EXISTS extrato_regras (
    id             INTEGER PRIMARY KEY,
    padrao         TEXT    NOT NULL CHECK (length(trim(padrao)) > 0),
    sinal          TEXT    CHECK (sinal IS NULL OR sinal IN ('entrada', 'saida')),
    montante_cent  INTEGER,
    categoria_id   INTEGER NOT NULL REFERENCES extrato_categorias(id) ON DELETE RESTRICT,
    criada_em      TEXT    NOT NULL CHECK (COALESCE(datetime(criada_em) = criada_em, 0)),
    vezes_aplicada INTEGER NOT NULL DEFAULT 0 CHECK (vezes_aplicada >= 0)
);

-- Movimentos: chave natural com o saldo corrido, que distingue duas compras iguais no mesmo dia. Carregar o mesmo
-- ficheiro duas vezes, ou extratos sobrepostos, não duplica nada. Sem categoria = "Por classificar".
-- `repeticao` (v11): 1 na primeira vez que a chave aparece no ficheiro, 2 na segunda... Uma saída, a sua devolução e
-- a mesma saída outra vez, no mesmo dia, deixam duas linhas iguais até no saldo.
{_sql_movimentos("extrato_movimentos")}CREATE INDEX IF NOT EXISTS extrato_movimentos_mes ON extrato_movimentos (data_operacao);
"""


def caminho_por_defeito() -> Path:
    env = os.environ.get("PWM_DB")
    if env:
        return Path(env)
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "pwm" / "pwm.db"


def connect(caminho: str | Path | None = None) -> sqlite3.Connection:
    """Abre a base de dados. Recusa caminhos dentro do OneDrive (decisão de arquitetura)."""
    destino = str(caminho) if caminho is not None else str(caminho_por_defeito())
    if destino != ":memory:":
        # Caminho absoluto e sem atalhos: um PWM_DB relativo ("pwm.db") corrido dentro da pasta do projeto,
        # ou uma ligação simbólica, caía no OneDrive sem a palavra aparecer no texto.
        destino = str(Path(destino).expanduser().resolve())
        if "onedrive" in destino.lower() and not os.environ.get("PWM_PERMITIR_ONEDRIVE"):
            raise RuntimeError(
                f"A base de dados não pode ficar no OneDrive: {destino}. "
                "Use %LOCALAPPDATA%\\pwm\\pwm.db."
            )
        Path(destino).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(destino)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = DELETE")  # modo simples: sem ficheiros -wal/-shm
    return conn


def _colunas(conn: sqlite3.Connection, tabela: str) -> set[str]:
    return {r["name"] for r in conn.execute(f"PRAGMA table_info({tabela})")}  # tabela: nome fixo, nunca input


_COLUNAS_PLATAFORMAS = ("id, nome, categoria, titular, finalidade, plano_mensal_cent, calcula_ganho, "
                        "entra_alocacao, ativa, ordem")


def _reconstruir_plataformas(conn: sqlite3.Connection) -> None:
    """4 -> 5: tira o CHECK da lista fixa e liga `categoria` à tabela `categorias`.

    O SQLite não muda restrições de uma coluna: cria-se a tabela nova, copiam-se as linhas (mesmos ids, logo os
    registos, planos e depósitos continuam ligados), apaga-se a antiga e renomeia-se a nova. Tudo numa transação;
    as chaves estrangeiras desligam-se durante a troca (procedimento indicado pelo SQLite) e verificam-se no fim.
    """
    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.execute("BEGIN")
        conn.execute(_sql_plataformas("plataformas_v5"))
        conn.execute(
            f"INSERT INTO plataformas_v5 ({_COLUNAS_PLATAFORMAS}) SELECT {_COLUNAS_PLATAFORMAS} FROM plataformas"
        )
        conn.execute("DROP TABLE plataformas")
        conn.execute("ALTER TABLE plataformas_v5 RENAME TO plataformas")
        if conn.execute("PRAGMA foreign_key_check").fetchall():
            raise RuntimeError("Migração para a versão 5 abortada: referências inválidas depois de refazer plataformas")
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def _reconstruir_movimentos(conn: sqlite3.Connection) -> None:
    """10 -> 11: acrescenta `repeticao` à chave natural de `extrato_movimentos` (o SQLite não muda um UNIQUE).

    Tudo numa transação, com os mesmos ids e categorias; nenhuma tabela aponta para esta, por isso as chaves
    estrangeiras ficam ligadas. As linhas que existiam são todas a 1.ª repetição (a chave antiga era única).
    """
    colunas = ("id, importacao_id, data_operacao, data_valor, descricao, montante_cent, saldo_cent, categoria_id, "
               "origem, regra_id")
    conn.commit()
    conn.execute("BEGIN")
    try:
        antes = conn.execute("SELECT COUNT(*) FROM extrato_movimentos").fetchone()[0]
        conn.execute(_sql_movimentos("extrato_movimentos_v11"))
        conn.execute(f"INSERT INTO extrato_movimentos_v11 ({colunas}) SELECT {colunas} FROM extrato_movimentos")
        conn.execute("DROP TABLE extrato_movimentos")
        conn.execute("ALTER TABLE extrato_movimentos_v11 RENAME TO extrato_movimentos")
        conn.execute("CREATE INDEX extrato_movimentos_mes ON extrato_movimentos (data_operacao)")
        if conn.execute("SELECT COUNT(*) FROM extrato_movimentos").fetchone()[0] != antes:
            raise RuntimeError("Migração para a versão 11 abortada: número de movimentos diferente")
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def _migrar(conn: sqlite3.Connection) -> None:
    """Atualiza uma base criada por uma versão anterior do esquema, sem perder dados."""
    if "data_leitura" not in _colunas(conn, "registos_mensais"):  # versão 1 -> 2
        conn.execute(f"ALTER TABLE registos_mensais ADD COLUMN {_COLUNA_DATA_LEITURA}")
    # 2 -> 3, 3 -> 4, 5 -> 6, 6 -> 7, 8 -> 9 e 9 -> 10: as tabelas configuracao, depositos_desafio, indices,
    # valores_indice, subscricoes_aforro, classes_plataforma, ips_alvos, ips_textos, fiscal_plataforma e as
    # extrato_* são criadas
    # pelo CREATE TABLE IF NOT EXISTS do SCHEMA; uma base antiga fica com elas vazias.
    sql = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'plataformas'").fetchone()[0]
    if _MARCA_V5 not in sql:  # 4 -> 5
        _reconstruir_plataformas(conn)
    if "repeticao" not in _colunas(conn, "extrato_movimentos"):  # 10 -> 11
        _reconstruir_movimentos(conn)
    if "detido_desde" not in _colunas(conn, "fiscal_plataforma"):  # 11 -> 12
        conn.execute(f"ALTER TABLE fiscal_plataforma ADD COLUMN {_COLUNA_DETIDO_DESDE}")


def _sem_acentos(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii").strip().lower()


def garantir_categorias_v8(conn: sqlite3.Connection) -> None:
    """Cria Créditos e Casa no fim da lista, se faltarem (não faz commit: o restauro usa-a dentro da sua transação). Se o dono já tiver uma categoria com o mesmo nome (criada na app,
    com outro código), a nova fica com o sufixo " (v8)": o nome é único e o código é o que o painel usa."""
    ordem = conn.execute("SELECT COALESCE(MAX(ordem), 0) FROM categorias").fetchone()[0]
    for codigo, nome, cor in CATEGORIAS_V8:
        if conn.execute("SELECT 1 FROM categorias WHERE codigo = ?", (codigo,)).fetchone():
            continue
        existentes = {_sem_acentos(r[0]) for r in conn.execute("SELECT nome FROM categorias")}
        if _sem_acentos(nome) in existentes:  # mesma regra de categorias._validar_nome: "creditos" = "Créditos"
            nome = f"{nome} (v8)"
        ordem += 1
        conn.execute("INSERT INTO categorias (codigo, nome, cor, ordem) VALUES (?, ?, ?, ?)", (codigo, nome, cor, ordem))


def garantir_categorias_extrato(conn: sqlite3.Connection) -> None:
    """Cria os grupos e categorias iniciais do extrato se ainda não houver nenhum grupo (base nova, migração para a
    v10, ou restauro de uma cópia anterior à v10). Não faz commit: o restauro usa-a dentro da sua transação."""
    if conn.execute("SELECT 1 FROM extrato_grupos LIMIT 1").fetchone():
        return
    for ordem_grupo, (tipo, grupo, categorias) in enumerate(EXTRATO_CATEGORIAS_BASE, start=1):
        grupo_id = conn.execute(
            "INSERT INTO extrato_grupos (tipo, nome, ordem) VALUES (?, ?, ?)", (tipo, grupo, ordem_grupo)
        ).lastrowid
        conn.executemany(
            "INSERT INTO extrato_categorias (grupo_id, nome, ordem) VALUES (?, ?, ?)",
            [(grupo_id, nome, i) for i, nome in enumerate(categorias, start=1)],
        )


def init_db(conn: sqlite3.Connection) -> None:
    """Cria as tabelas em falta e migra bases antigas. Idempotente. Recusa bases de uma versão futura."""
    versao = conn.execute("PRAGMA user_version").fetchone()[0]
    if versao > SCHEMA_VERSION:
        raise RuntimeError(
            f"A base de dados tem a versão {versao} do esquema, mais recente que a desta aplicação "
            f"({SCHEMA_VERSION}): atualize o código antes de a abrir."
        )
    conn.executescript(SCHEMA)
    if versao < 5:
        # Só ao criar a base ou ao migrar para a v5: uma categoria de origem apagada na app não volta.
        conn.executemany(
            "INSERT OR IGNORE INTO categorias (codigo, nome, cor, ordem) VALUES (?, ?, ?, ?)",
            [(c, n, cor, i) for i, (c, n, cor) in enumerate(CATEGORIAS_BASE, start=1)],
        )
        conn.commit()
    if versao < 8:
        garantir_categorias_v8(conn)
    if versao < 10:
        # Só ao criar a base ou ao migrar para a v10: grupos apagados na app depois disso não voltam.
        garantir_categorias_extrato(conn)
    _migrar(conn)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    conn.commit()
