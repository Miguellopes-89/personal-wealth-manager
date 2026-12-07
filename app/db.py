"""Base de dados SQLite do PWM.

A base de dados vive FORA do OneDrive (por defeito em %LOCALAPPDATA%\\pwm\\pwm.db):
sincronizar um .db aberto pode gerar conflitos ou corrupção.
"""
from __future__ import annotations

import os
import sqlite3
import unicodedata
from pathlib import Path

SCHEMA_VERSION = 9
# 2: registos_mensais.data_leitura; 3: tabela configuracao; 4: tabela depositos_desafio;
# 5: tabela categorias (editáveis na app) e plataformas.categoria passa a apontar para ela;
# 6: tabelas indices e valores_indice (comparação com índices de referência)
# 7: tabela subscricoes_aforro (simulação do valor dos Certificados de Aforro no vencimento)
# 8: categorias `credito` (Créditos) e `imovel` (Casa): património líquido = ativos - dívidas (sem tabelas novas)
# 9: IPS e classes de ativo (classes_plataforma, ips_alvos, ips_textos) e visão fiscal (fiscal_plataforma)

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

# Desde a v5 a coluna categoria aponta para a tabela categorias; sem isto, a tabela plataformas é antiga
# (até à v4 era uma lista fixa num CHECK; nas primeiras bases nem isso) e é refeita na migração.
_MARCA_V5 = "REFERENCES categorias(codigo)"

# Dia (AAAA-MM-DD) em que o saldo foi lido: o ganho e o aporte semanal da Bondora dependem do dia, não só do mês.
# NULL = registo anterior à versão 2 do esquema. `date(x) = x` rejeita datas impossíveis ('2026-02-30') e
# outros formatos ('13/10/2026', '2026-10-13 10:00'); o COALESCE trata o NULL que date() devolve para lixo.
_COLUNA_DATA_LEITURA = (
    "data_leitura TEXT CHECK (data_leitura IS NULL OR COALESCE(date(data_leitura) = data_leitura, 0))"
)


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
    taxa          INTEGER NOT NULL CHECK (taxa BETWEEN 0 AND 10000)
);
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


def _migrar(conn: sqlite3.Connection) -> None:
    """Atualiza uma base criada por uma versão anterior do esquema, sem perder dados."""
    if "data_leitura" not in _colunas(conn, "registos_mensais"):  # versão 1 -> 2
        conn.execute(f"ALTER TABLE registos_mensais ADD COLUMN {_COLUNA_DATA_LEITURA}")
    # 2 -> 3, 3 -> 4, 5 -> 6, 6 -> 7 e 8 -> 9: as tabelas configuracao, depositos_desafio, indices, valores_indice,
    # subscricoes_aforro, classes_plataforma, ips_alvos, ips_textos e fiscal_plataforma são criadas
    # pelo CREATE TABLE IF NOT EXISTS do SCHEMA; uma base antiga fica com elas vazias.
    sql = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'plataformas'").fetchone()[0]
    if _MARCA_V5 not in sql:  # 4 -> 5
        _reconstruir_plataformas(conn)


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
    _migrar(conn)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    conn.commit()
