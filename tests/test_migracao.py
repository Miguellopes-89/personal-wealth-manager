import csv
import sqlite3
from datetime import datetime
from pathlib import Path

import pytest

from app import backup, db, restauro

# Esquema da versão 1 (sem registos_mensais.data_leitura), como está na base real antes da migração.
ESQUEMA_V1 = """
CREATE TABLE plataformas (
    id INTEGER PRIMARY KEY, nome TEXT NOT NULL UNIQUE, categoria TEXT NOT NULL, titular TEXT NOT NULL,
    finalidade TEXT, plano_mensal_cent INTEGER NOT NULL DEFAULT 0, calcula_ganho INTEGER NOT NULL DEFAULT 1,
    entra_alocacao INTEGER NOT NULL DEFAULT 1, ativa INTEGER NOT NULL DEFAULT 1, ordem INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE registos_mensais (
    plataforma_id INTEGER NOT NULL REFERENCES plataformas(id) ON DELETE RESTRICT,
    mes TEXT NOT NULL, saldo_cent INTEGER NOT NULL, aporte_cent INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (plataforma_id, mes)
) WITHOUT ROWID;
CREATE TABLE planos (
    id INTEGER PRIMARY KEY, plataforma_id INTEGER NOT NULL REFERENCES plataformas(id) ON DELETE CASCADE,
    tipo TEXT NOT NULL, data_inicio TEXT NOT NULL
);
INSERT INTO plataformas (id, nome, categoria, titular) VALUES (1, 'Bondora Go & Grow', 'p2p', 'Miguel');
INSERT INTO registos_mensais VALUES (1, '2026-10', 500000, 0);
PRAGMA user_version = 1;
"""


def test_base_v1_migra_sem_perder_dados():
    conn = db.connect(":memory:")
    conn.executescript(ESQUEMA_V1)

    db.init_db(conn)

    linha = conn.execute("SELECT * FROM registos_mensais").fetchone()
    assert (linha["plataforma_id"], linha["mes"], linha["saldo_cent"], linha["aporte_cent"]) == (1, "2026-10", 500000, 0)
    assert linha["data_leitura"] is None  # a migração não inventa datas
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    with pytest.raises(sqlite3.IntegrityError):  # a coluna acrescentada também valida a data
        conn.execute("UPDATE registos_mensais SET data_leitura = '2026-02-30'")
    conn.execute("UPDATE registos_mensais SET data_leitura = '2026-10-13'")
    conn.close()


def test_base_v2_ganha_a_tabela_configuracao_sem_perder_dados():
    conn = db.connect(":memory:")
    conn.executescript(ESQUEMA_V1)
    conn.execute("ALTER TABLE registos_mensais ADD COLUMN data_leitura TEXT")
    conn.execute("UPDATE registos_mensais SET data_leitura = '2026-10-13'")
    conn.execute("PRAGMA user_version = 2")

    db.init_db(conn)

    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert conn.execute("SELECT COUNT(*) FROM configuracao").fetchone()[0] == 0
    assert conn.execute("SELECT saldo_cent, data_leitura FROM registos_mensais").fetchone()[:] == (500000, "2026-10-13")
    conn.close()


def test_migracao_e_idempotente():
    conn = db.connect(":memory:")
    conn.executescript(ESQUEMA_V1)
    db.init_db(conn)
    conn.execute("UPDATE registos_mensais SET data_leitura = '2026-10-13'")
    db.init_db(conn)  # segunda vez: não falha nem apaga a data
    assert conn.execute("SELECT data_leitura FROM registos_mensais").fetchone()[0] == "2026-10-13"
    conn.close()


def test_base_de_versao_futura_e_recusada():
    conn = db.connect(":memory:")
    conn.execute(f"PRAGMA user_version = {db.SCHEMA_VERSION + 1}")
    with pytest.raises(RuntimeError, match="mais recente"):
        db.init_db(conn)
    conn.close()


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    db.init_db(c)
    c.execute("INSERT INTO plataformas (nome, categoria, titular) VALUES ('Degiro', 'investimento', 'Miguel')")
    yield c
    c.close()


def _inserir(conn, data):
    conn.execute(
        "INSERT INTO registos_mensais (plataforma_id, mes, saldo_cent, aporte_cent, data_leitura) "
        "VALUES (1, '2026-10', 100, 0, ?)",
        (data,),
    )


@pytest.mark.parametrize("data", ["2026-10-13", "2028-02-29", None])
def test_data_de_leitura_valida_aceite(conn, data):
    _inserir(conn, data)


@pytest.mark.parametrize(
    "mau", ["2026-02-30", "2026-13-01", "2026-10-00", "13/10/2026", "2026-10-13 10:00", "2026-1-3", "hoje", ""]
)
def test_data_de_leitura_invalida_rejeitada(conn, mau):
    with pytest.raises(sqlite3.IntegrityError):
        _inserir(conn, mau)


def _cortar_ultimas_colunas(ficheiro, n):
    with open(ficheiro, newline="", encoding="utf-8-sig") as f:
        linhas = list(csv.reader(f, delimiter=";"))
    with open(ficheiro, "w", newline="", encoding="utf-8-sig") as f:
        csv.writer(f, delimiter=";").writerows([linha[:-n] for linha in linhas])


@pytest.fixture
def copia(conn, tmp_path):
    _inserir(conn, "2026-10-13")
    conn.commit()
    return backup.exportar_csv(conn, tmp_path / "backup", agora=datetime(2026, 10, 14, 9, 0, 0))


def test_restaura_copia_anterior_a_coluna_data_leitura(copia, tmp_path):
    _cortar_ultimas_colunas(copia / "registos_mensais.csv", 1)  # como as cópias feitas na versão 1
    destino = tmp_path / "restaurada.db"

    contagens = restauro.restaurar(copia, destino)

    assert contagens["registos_mensais"] == 1
    nova = db.connect(destino)
    try:
        linha = nova.execute("SELECT saldo_cent, data_leitura FROM registos_mensais").fetchone()
        assert (linha["saldo_cent"], linha["data_leitura"]) == (100, None)
    finally:
        nova.close()


def test_coluna_obrigatoria_em_falta_continua_a_falhar(copia, tmp_path):
    _cortar_ultimas_colunas(copia / "registos_mensais.csv", 2)  # falta aporte_cent, que não é opcional
    destino = tmp_path / "restaurada.db"

    with pytest.raises(ValueError, match="colunas"):
        restauro.restaurar(copia, destino)
    assert not destino.exists()


def test_base_v3_ganha_a_tabela_depositos_desafio_sem_perder_dados():
    conn = db.connect(":memory:")
    conn.executescript(ESQUEMA_V1)
    conn.execute("ALTER TABLE registos_mensais ADD COLUMN data_leitura TEXT")
    conn.execute("UPDATE registos_mensais SET data_leitura = '2026-10-13'")
    conn.execute("CREATE TABLE configuracao (chave TEXT PRIMARY KEY, valor INTEGER NOT NULL) WITHOUT ROWID")
    conn.execute("INSERT INTO configuracao VALUES ('despesa_mensal_cent', 123400)")
    conn.execute("PRAGMA user_version = 3")

    db.init_db(conn)

    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert conn.execute("SELECT COUNT(*) FROM depositos_desafio").fetchone()[0] == 0
    assert conn.execute("SELECT valor FROM configuracao").fetchone()[0] == 123400
    assert conn.execute("SELECT saldo_cent, data_leitura FROM registos_mensais").fetchone()[:] == (500000, "2026-10-13")
    conn.close()


@pytest.mark.parametrize("domingo", ["2026-10-18", "2027-01-03"])
def test_deposito_aceita_domingos(conn, domingo):
    _inserir(conn, "2026-10-13")
    conn.execute("INSERT INTO depositos_desafio VALUES (1, ?, 4200, '2026-10')", (domingo,))


@pytest.mark.parametrize("mau", ["2026-10-17", "2026-02-29", "18/10/2026", "2026-10-18 00:00", ""])
def test_deposito_recusa_datas_que_nao_sao_domingos(conn, mau):
    _inserir(conn, "2026-10-13")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO depositos_desafio VALUES (1, ?, 4200, '2026-10')", (mau,))


def test_deposito_exige_registo_do_mes_e_valor_positivo(conn):
    with pytest.raises(sqlite3.IntegrityError):  # sem registo de 2026-10
        conn.execute("INSERT INTO depositos_desafio VALUES (1, '2026-10-18', 4200, '2026-10')")
    _inserir(conn, "2026-10-13")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO depositos_desafio VALUES (1, '2026-10-18', 0, '2026-10')")


def test_restaura_copia_sem_depositos_desafio(copia, tmp_path):
    (copia / "depositos_desafio.csv").unlink()  # como as cópias feitas na versão 3
    destino = tmp_path / "restaurada.db"

    contagens = restauro.restaurar(copia, destino)

    assert contagens["depositos_desafio"] == 0
    assert contagens["registos_mensais"] == 1


def test_restaura_depositos_desafio(conn, tmp_path):
    _inserir(conn, "2026-10-13")
    conn.execute("INSERT INTO depositos_desafio VALUES (1, '2026-10-18', 4200, '2026-10')")
    conn.commit()
    pasta = backup.exportar_csv(conn, tmp_path / "backup", agora=datetime(2026, 10, 21, 9, 0, 0))
    destino = tmp_path / "restaurada.db"

    restauro.restaurar(pasta, destino)

    nova = db.connect(destino)
    try:
        assert nova.execute("SELECT * FROM depositos_desafio").fetchall()[0][:] == (1, "2026-10-18", 4200, "2026-10")
    finally:
        nova.close()


# --- Versão 4 -> 5: categorias numa tabela própria -------------------------------------------------------------

ESQUEMA_V4 = (Path(__file__).parent / "esquema_v4.sql").read_text(encoding="utf-8")
TABELAS_V4 = ("plataformas", "registos_mensais", "planos", "configuracao", "depositos_desafio")


def _base_v4(caminho):
    conn = db.connect(caminho)
    conn.executescript(ESQUEMA_V4)
    conn.executescript(
        """
        INSERT INTO plataformas (id, nome, categoria, titular, plano_mensal_cent, ordem) VALUES
            (3, 'P2P Exemplo', 'p2p', 'Ana', 0, 1), (7, 'Fundo Exemplo', 'emergencia', 'Rui', 2500, 2);
        INSERT INTO registos_mensais VALUES (3, '2026-09', 100000, 0, '2026-09-13'), (3, '2026-10', 104500, 4000, '2026-10-11'),
                                            (7, '2026-10', 300000, 2500, NULL);
        INSERT INTO planos (id, plataforma_id, tipo, data_inicio) VALUES (5, 3, 'desafio_52', '2026-01-01');
        INSERT INTO configuracao VALUES ('despesa_mensal_cent', 150000);
        INSERT INTO depositos_desafio VALUES (3, '2026-09-20', 3800, '2026-10'), (3, '2026-09-27', 3900, '2026-10');
        PRAGMA user_version = 4;
        """
    )
    conn.commit()
    return conn


def _conteudo(conn, tabelas=TABELAS_V4):
    return {t: [tuple(r) for r in conn.execute(f"SELECT * FROM {t} ORDER BY 1, 2")] for t in tabelas}


def _sem_v12(conteudo):
    """O conteúdo sem a última coluna de fiscal_plataforma (detido_desde), que a v12 acrescenta vazia."""
    assert all(linha[-1] is None for linha in conteudo["fiscal_plataforma"])
    return {**conteudo, "fiscal_plataforma": [linha[:-1] for linha in conteudo["fiscal_plataforma"]]}


def _sem_v8(conteudo):
    """O conteúdo sem as categorias Créditos e Casa, que a migração para a v8 acrescenta."""
    v8 = {c for c, _, _ in db.CATEGORIAS_V8}
    return {t: [r for r in linhas if not (t == "categorias" and r[0] in v8)] for t, linhas in conteudo.items()}


def _sql_plataformas(conn):
    return conn.execute("SELECT sql FROM sqlite_master WHERE name = 'plataformas'").fetchone()[0]


def test_base_v4_migra_para_v5_sem_perder_dados(tmp_path):
    conn = _base_v4(tmp_path / "v4.db")
    antes = _conteudo(conn)

    db.init_db(conn)

    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert _conteudo(conn) == antes  # mesmos ids, saldos, datas, plano, configuração e depósitos
    assert "REFERENCES categorias(codigo)" in _sql_plataformas(conn)
    assert "CHECK (categoria IN" not in _sql_plataformas(conn)
    assert [tuple(r) for r in conn.execute("SELECT codigo, nome, cor FROM categorias ORDER BY ordem")] == list(db.CATEGORIAS_BASE + db.CATEGORIAS_V8)
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1  # volta a ficar ligada


def test_depois_da_migracao_as_ligacoes_continuam_a_funcionar(tmp_path):
    conn = _base_v4(tmp_path / "v4.db")
    db.init_db(conn)
    with pytest.raises(sqlite3.IntegrityError):  # categoria que não existe na tabela
        conn.execute("INSERT INTO plataformas (nome, categoria, titular) VALUES ('X', 'nao_existe', 'Ana')")
    with pytest.raises(sqlite3.IntegrityError):  # categoria em uso não se apaga
        conn.execute("DELETE FROM categorias WHERE codigo = 'p2p'")
    with pytest.raises(sqlite3.IntegrityError):  # plataforma com registos continua protegida
        conn.execute("DELETE FROM plataformas WHERE id = 3")
    conn.rollback()
    conn.execute("INSERT INTO categorias VALUES ('nova', 'Nova', '#123456', 11)")
    conn.execute("INSERT INTO plataformas (nome, categoria, titular) VALUES ('Y', 'nova', 'Rui')")
    conn.commit()


def test_migracao_v5_e_idempotente_e_nao_repoe_categorias_apagadas(tmp_path):
    conn = _base_v4(tmp_path / "v4.db")
    db.init_db(conn)
    conn.execute("DELETE FROM categorias WHERE codigo = 'cripto'")  # sem plataformas: pode apagar-se
    conn.execute("UPDATE categorias SET nome = 'Liberdade' WHERE codigo = 'emergencia'")
    conn.commit()
    depois = _conteudo(conn, TABELAS_V4 + ("categorias",))

    db.init_db(conn)
    db.init_db(conn)

    assert _conteudo(conn, TABELAS_V4 + ("categorias",)) == depois


def test_migracao_com_categoria_desconhecida_aborta_sem_estragar_nada(tmp_path):
    # Uma base v1 não tinha o CHECK: uma categoria fora da lista faria a migração deixar uma ligação inválida.
    caminho = tmp_path / "v1.db"
    conn = db.connect(caminho)
    conn.executescript(ESQUEMA_V1.replace("'p2p'", "'outra'"))
    with pytest.raises(RuntimeError, match="versão 5"):
        db.init_db(conn)
    conn.close()

    conn = db.connect(caminho)
    assert conn.execute("SELECT categoria FROM plataformas").fetchall()[0][0] == "outra"
    assert conn.execute("SELECT COUNT(*) FROM registos_mensais").fetchone()[0] == 1
    assert "REFERENCES categorias" not in _sql_plataformas(conn)  # a troca foi desfeita
    assert conn.execute("PRAGMA user_version").fetchone()[0] < 5


def test_restaura_copia_v4_sem_categorias_csv(tmp_path):
    conn = _base_v4(tmp_path / "v4.db")
    db.init_db(conn)
    copia = backup.exportar_csv(conn, tmp_path / "backup", agora=datetime(2026, 10, 21, 12, 0, 0))
    (copia / "categorias.csv").unlink()  # como uma cópia feita antes da v5

    destino = tmp_path / "restaurada.db"
    contagens = restauro.restaurar(copia, destino)

    assert contagens["categorias"] == 0 and contagens["plataformas"] == 2
    nova = db.connect(destino)
    assert nova.execute("SELECT COUNT(*) FROM categorias").fetchone()[0] == len(db.CATEGORIAS_BASE + db.CATEGORIAS_V8)


def test_restaura_categorias_criadas_e_renomeadas(tmp_path):
    conn = _base_v4(tmp_path / "v4.db")
    db.init_db(conn)
    conn.execute("INSERT INTO categorias VALUES ('rendimento_extra', 'Rendimento extra', '#123456', 11)")
    conn.execute("UPDATE plataformas SET categoria = 'rendimento_extra' WHERE id = 7")
    conn.execute("UPDATE categorias SET nome = 'P2P (empréstimos)' WHERE codigo = 'p2p'")
    conn.execute("DELETE FROM categorias WHERE codigo = 'cripto'")
    conn.commit()
    copia = backup.exportar_csv(conn, tmp_path / "backup", agora=datetime(2026, 10, 21, 12, 0, 0))

    destino = tmp_path / "restaurada.db"
    restauro.restaurar(copia, destino)

    nova = db.connect(destino)
    tabelas = TABELAS_V4 + ("categorias",)
    assert _conteudo(nova, tabelas) == _conteudo(conn, tabelas)


# --- Versão 5 -> 6: índices de referência --------------------------------------------------------------------

ESQUEMA_V5 = (Path(__file__).parent / "esquema_v5.sql").read_text(encoding="utf-8")
TABELAS_V5 = TABELAS_V4 + ("categorias",)


def _base_v5(caminho):
    conn = db.connect(caminho)
    conn.executescript(ESQUEMA_V5)
    conn.executescript(
        """
        INSERT INTO categorias VALUES ('extra', 'Extra', '#1f9e89', 11);
        INSERT INTO plataformas (id, nome, categoria, titular, plano_mensal_cent, ordem) VALUES
            (3, 'P2P Exemplo', 'p2p', 'Ana', 0, 10), (7, 'Corretora Exemplo', 'investimento', 'Rui', 5000, 20);
        INSERT INTO registos_mensais VALUES (3, '2026-09', 100000, 0, '2026-09-13'), (7, '2026-10', 300000, 5000, '2026-10-01');
        INSERT INTO planos (id, plataforma_id, tipo, data_inicio) VALUES (5, 3, 'desafio_52', '2026-01-01');
        INSERT INTO configuracao VALUES ('despesa_mensal_cent', 150000);
        """
    )
    conn.commit()
    return conn


def test_base_v5_migra_para_v6_sem_perder_dados(tmp_path):
    conn = _base_v5(tmp_path / "v5.db")
    antes = _conteudo(conn, TABELAS_V5)

    db.init_db(conn)

    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert _sem_v8(_conteudo(conn, TABELAS_V5)) == antes  # inclui a categoria criada na app e os nomes editados
    assert conn.execute("SELECT COUNT(*) FROM indices").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM valores_indice").fetchone()[0] == 0
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_tabelas_v6_validam_os_dados(tmp_path):
    conn = _base_v5(tmp_path / "v5.db")
    db.init_db(conn)
    conn.execute("INSERT INTO indices (id, nome, perimetro) VALUES (1, 'Ações mundo', 'investimento'), (2, 'Inflação', NULL)")
    conn.execute("INSERT INTO valores_indice VALUES (1, '2026-10', 1301450)")
    for sql in (
        "INSERT INTO indices (nome, perimetro) VALUES ('ações MUNDO', NULL)",  # nome repetido
        "INSERT INTO indices (nome, perimetro) VALUES ('X', 'nao_existe')",  # categoria inexistente
        "INSERT INTO valores_indice VALUES (1, '2026-13', 10)",  # mês impossível
        "INSERT INTO valores_indice VALUES (2, '2026-10', 0)",  # valor tem de ser positivo
        "INSERT INTO valores_indice VALUES (9, '2026-10', 10)",  # índice inexistente
        "DELETE FROM categorias WHERE codigo = 'investimento'",  # categoria usada como perímetro
    ):
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(sql)
    conn.execute("DELETE FROM indices WHERE id = 1")  # apagar o índice leva os valores
    assert conn.execute("SELECT COUNT(*) FROM valores_indice").fetchone()[0] == 0


def test_migracao_v6_e_idempotente(tmp_path):
    conn = _base_v5(tmp_path / "v5.db")
    db.init_db(conn)
    conn.execute("INSERT INTO indices (id, nome) VALUES (1, 'Inflação')")
    conn.execute("INSERT INTO valores_indice VALUES (1, '2026-10', 1184200)")
    conn.commit()
    depois = _conteudo(conn, TABELAS_V5 + ("indices", "valores_indice"))

    db.init_db(conn)

    assert _conteudo(conn, TABELAS_V5 + ("indices", "valores_indice")) == depois


def test_copia_v6_restaura_indices(tmp_path):
    conn = _base_v5(tmp_path / "v5.db")
    db.init_db(conn)
    conn.execute("INSERT INTO indices (id, nome, perimetro, ativo, ordem) VALUES (1, 'Ações mundo', 'investimento', 0, 3)")
    conn.execute("INSERT INTO valores_indice VALUES (1, '2026-10', 1301450)")
    conn.commit()
    copia = backup.exportar_csv(conn, tmp_path / "backup", agora=datetime(2026, 10, 22, 12, 0, 0))

    destino = tmp_path / "restaurada.db"
    contagens = restauro.restaurar(copia, destino)

    assert contagens["indices"] == 1 and contagens["valores_indice"] == 1
    nova = db.connect(destino)
    assert tuple(nova.execute("SELECT * FROM indices").fetchone()) == (1, "Ações mundo", "investimento", 0, 3)
    assert tuple(nova.execute("SELECT * FROM valores_indice").fetchone()) == (1, "2026-10", 1301450)


def test_restaura_copia_v5_sem_csv_dos_indices(tmp_path):
    conn = _base_v5(tmp_path / "v5.db")
    db.init_db(conn)
    copia = backup.exportar_csv(conn, tmp_path / "backup", agora=datetime(2026, 10, 22, 12, 0, 0))
    (copia / "indices.csv").unlink()  # como uma cópia feita antes da v6
    (copia / "valores_indice.csv").unlink()

    contagens = restauro.restaurar(copia, tmp_path / "restaurada.db")

    assert contagens["indices"] == 0 and contagens["valores_indice"] == 0 and contagens["plataformas"] == 2


# --- Versão 6 -> 7: subscrições de Certificados de Aforro -----------------------------------------------------

ESQUEMA_V6 = (Path(__file__).parent / "esquema_v6.sql").read_text(encoding="utf-8")
TABELAS_V6 = TABELAS_V5 + ("indices", "valores_indice")


def _base_v6(caminho):
    conn = db.connect(caminho)
    conn.executescript(ESQUEMA_V6)
    conn.executescript(
        """
        INSERT INTO plataformas (id, nome, categoria, titular, ordem) VALUES (4, 'Poupança Exemplo', 'poupanca', 'Ana', 10);
        INSERT INTO registos_mensais VALUES (4, '2026-10', 105000, 0, '2026-10-01');
        INSERT INTO configuracao VALUES ('despesa_mensal_cent', 150000);
        INSERT INTO indices (id, nome, perimetro) VALUES (1, 'Inflação', NULL);
        INSERT INTO valores_indice VALUES (1, '2026-10', 1184200);
        """
    )
    conn.commit()
    return conn


def test_base_v6_migra_para_v7_sem_perder_dados(tmp_path):
    conn = _base_v6(tmp_path / "v6.db")
    antes = _conteudo(conn, TABELAS_V6)

    db.init_db(conn)

    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert _sem_v8(_conteudo(conn, TABELAS_V6)) == antes
    assert conn.execute("SELECT COUNT(*) FROM subscricoes_aforro").fetchone()[0] == 0
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    db.init_db(conn)  # idempotente
    assert _sem_v8(_conteudo(conn, TABELAS_V6)) == antes


def test_tabela_v7_valida_os_dados(tmp_path):
    conn = _base_v6(tmp_path / "v6.db")
    db.init_db(conn)
    conn.execute("INSERT INTO subscricoes_aforro VALUES (1, 4, 'E', '2023-01-10', 1000, 105000, '2026-10-01')")
    for sql in (
        "INSERT INTO subscricoes_aforro VALUES (2, 9, 'E', '2023-01-10', 1000, 105000, '2026-10-01')",  # plataforma
        "INSERT INTO subscricoes_aforro VALUES (2, 4, 'E', '2023-02-30', 1000, 105000, '2026-10-01')",  # data
        "INSERT INTO subscricoes_aforro VALUES (2, 4, 'E', '2023-01-10', 0, 105000, '2026-10-01')",  # unidades
        "INSERT INTO subscricoes_aforro VALUES (2, 4, 'E', '2023-01-10', 1000, 99999, '2026-10-01')",  # < 1 €
        "INSERT INTO subscricoes_aforro VALUES (2, 4, 'E', '2023-01-10', 1000, 105000, '2022-12-01')",  # antes
        "DELETE FROM plataformas WHERE id = 4",  # plataforma com subscrições
    ):
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(sql)


def test_copia_v7_restaura_subscricoes_e_copia_v6_tambem(tmp_path):
    conn = _base_v6(tmp_path / "v6.db")
    db.init_db(conn)
    conn.execute("INSERT INTO subscricoes_aforro VALUES (1, 4, 'E', '2023-01-10', 1000, 105000, '2026-10-01')")
    conn.commit()
    copia = backup.exportar_csv(conn, tmp_path / "backup", agora=datetime(2026, 11, 1, 12, 0, 0))

    contagens = restauro.restaurar(copia, tmp_path / "restaurada.db")
    assert contagens["subscricoes_aforro"] == 1
    nova = db.connect(tmp_path / "restaurada.db")
    assert tuple(nova.execute("SELECT * FROM subscricoes_aforro").fetchone()) == (
        1, 4, "E", "2023-01-10", 1000, 105000, "2026-10-01")
    nova.close()

    (copia / "subscricoes_aforro.csv").unlink()  # como uma cópia feita antes da v7
    contagens = restauro.restaurar(copia, tmp_path / "restaurada_v6.db")
    assert contagens["subscricoes_aforro"] == 0 and contagens["indices"] == 1


# --- Versão 8 -> 9: IPS, classes de ativo e visão fiscal ----------------------------------------------------------

ESQUEMA_V8 = (Path(__file__).parent / "esquema_v8.sql").read_text(encoding="utf-8")
TABELAS_V8 = TABELAS_V6 + ("subscricoes_aforro",)
TABELAS_V9 = ("classes_plataforma", "ips_alvos", "ips_textos", "fiscal_plataforma")


def _base_v8(caminho):
    conn = db.connect(caminho)
    conn.executescript(ESQUEMA_V8)
    conn.executescript(
        """
        INSERT INTO plataformas (id, nome, categoria, titular, ordem) VALUES
            (4, 'Corretora Exemplo', 'investimento', 'Ana', 10), (5, 'Crédito Exemplo', 'credito', 'Rui', 20);
        INSERT INTO registos_mensais VALUES (4, '2026-11', 105000, 5000, '2026-11-01'), (5, '2026-11', -90000, 0, '2026-11-01');
        INSERT INTO indices (id, nome, perimetro) VALUES (1, 'Inflação', NULL);
        INSERT INTO valores_indice VALUES (1, '2026-11', 1184200);
        """
    )
    conn.commit()
    return conn


def test_base_v8_migra_para_v9_sem_perder_dados(tmp_path):
    conn = _base_v8(tmp_path / "v8.db")
    antes = _conteudo(conn, TABELAS_V8)

    db.init_db(conn)

    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert _conteudo(conn, TABELAS_V8) == antes  # nem as categorias mudam
    for tabela in TABELAS_V9:
        assert conn.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0] == 0
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    db.init_db(conn)  # idempotente
    assert _conteudo(conn, TABELAS_V8) == antes


def test_tabelas_v9_validam_os_dados(tmp_path):
    conn = _base_v8(tmp_path / "v8.db")
    db.init_db(conn)
    conn.execute("INSERT INTO classes_plataforma VALUES (4, 'acoes', 10000)")
    conn.execute("INSERT INTO ips_alvos VALUES ('acoes', 10000, NULL)")
    conn.execute("INSERT INTO fiscal_plataforma VALUES (4, 100000, '2026-11-01', 2800, NULL)")
    for sql in (
        "INSERT INTO classes_plataforma VALUES (9, 'acoes', 10000)",  # plataforma inexistente
        "INSERT INTO classes_plataforma VALUES (4, 'ouro', 0)",  # peso 0
        "INSERT INTO classes_plataforma VALUES (4, 'ouro', 10001)",
        "INSERT INTO ips_alvos VALUES ('ouro', -1, NULL)",
        "INSERT INTO ips_alvos VALUES ('ouro', 100, 10001)",
        "INSERT INTO fiscal_plataforma VALUES (5, 1, '2026-11-31', 2800, NULL)",  # data impossível
    ):
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(sql)


def test_copia_v9_restaura_e_copia_v8_tambem(tmp_path):
    conn = _base_v8(tmp_path / "v8.db")
    db.init_db(conn)
    conn.executescript(
        """
        INSERT INTO classes_plataforma VALUES (4, 'acoes', 8000), (4, 'ouro', 2000);
        INSERT INTO ips_alvos VALUES ('acoes', 6000, 500), ('liquidez', 4000, NULL);
        INSERT INTO ips_textos VALUES ('objetivos', 'Exemplo; com "aspas"
        e duas linhas'), ('revisto_em', '2026-12-07');
        INSERT INTO fiscal_plataforma VALUES (4, 100000, '2026-11-01', 2800, '2024-05-06');
        """
    )
    conn.commit()
    copia = backup.exportar_csv(conn, tmp_path / "backup", agora=datetime(2026, 12, 7, 12, 0, 0))

    restauro.restaurar(copia, tmp_path / "restaurada.db")
    nova = db.connect(tmp_path / "restaurada.db")
    assert _conteudo(nova, TABELAS_V9) == _conteudo(conn, TABELAS_V9)
    nova.close()

    for tabela in TABELAS_V9:  # como uma cópia feita antes da v9
        (copia / f"{tabela}.csv").unlink()
    contagens = restauro.restaurar(copia, tmp_path / "restaurada_v8.db")
    assert all(contagens[t] == 0 for t in TABELAS_V9) and contagens["registos_mensais"] == 2


# --- v9 -> v10: extrato da Conta Principal ----------------------------------------------------------------------

ESQUEMA_V9 = (Path(__file__).parent / "esquema_v9.sql").read_text(encoding="utf-8")
TABELAS_ATE_V9 = TABELAS_V8 + TABELAS_V9
TABELAS_V10 = ("extrato_grupos", "extrato_rotas", "extrato_rota_destinos", "extrato_categorias", "extrato_regras",
               "extrato_importacoes", "extrato_movimentos")
N_GRUPOS = len(db.EXTRATO_CATEGORIAS_BASE)
N_CATEGORIAS = sum(len(c) for _, _, c in db.EXTRATO_CATEGORIAS_BASE)


def _base_v9(caminho):
    conn = db.connect(caminho)
    conn.executescript(ESQUEMA_V9)
    conn.executescript(
        """
        INSERT INTO plataformas (id, nome, categoria, titular, ordem) VALUES
            (4, 'Corretora Exemplo', 'investimento', 'Ana', 10), (5, 'Conta Exemplo', 'conta_corrente', 'Rui', 20);
        INSERT INTO registos_mensais VALUES (4, '2026-11', 105000, 5000, '2026-11-01'), (5, '2026-11', 90000, 0, '2026-11-01');
        INSERT INTO classes_plataforma VALUES (4, 'acoes', 10000);
        INSERT INTO fiscal_plataforma VALUES (4, 100000, '2026-11-01', 2800);
        """
    )
    conn.commit()
    return conn


def test_base_v9_migra_para_v10_sem_perder_dados(tmp_path):
    conn = _base_v9(tmp_path / "v9.db")
    antes = _conteudo(conn, TABELAS_ATE_V9)

    db.init_db(conn)

    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert _sem_v12(_conteudo(conn, TABELAS_ATE_V9)) == antes
    assert conn.execute("SELECT COUNT(*) FROM extrato_grupos").fetchone()[0] == N_GRUPOS
    assert conn.execute("SELECT COUNT(*) FROM extrato_categorias").fetchone()[0] == N_CATEGORIAS
    for tabela in ("extrato_rotas", "extrato_rota_destinos", "extrato_regras", "extrato_importacoes",
                   "extrato_movimentos"):
        assert conn.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0] == 0
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    tipos = {r[0] for r in conn.execute("SELECT DISTINCT tipo FROM extrato_grupos")}
    assert tipos == set(db.TIPOS_EXTRATO)


def test_migracao_v10_e_idempotente_e_nao_repoe_grupos_apagados(tmp_path):
    conn = _base_v9(tmp_path / "v9.db")
    db.init_db(conn)
    grupo = conn.execute("SELECT id FROM extrato_grupos WHERE tipo = 'despesa' AND nome = 'Outros'").fetchone()[0]
    conn.execute("DELETE FROM extrato_categorias WHERE grupo_id = ?", (grupo,))
    conn.execute("DELETE FROM extrato_grupos WHERE id = ?", (grupo,))
    conn.commit()
    db.init_db(conn)
    assert conn.execute("SELECT COUNT(*) FROM extrato_grupos").fetchone()[0] == N_GRUPOS - 1
    assert conn.execute("SELECT COUNT(*) FROM extrato_categorias").fetchone()[0] == N_CATEGORIAS - 1


def test_categorias_iniciais_do_extrato_nao_tem_nomes_pessoais():
    # Regra do projeto: nada de nomes de bancos ou plataformas reais nas categorias que vão para o Git.
    texto = " ".join(g + " " + " ".join(c) for _, g, c in db.EXTRATO_CATEGORIAS_BASE).lower()
    for proibido in ("revolut", "activobank", "degiro", "xtb", "bondora", "trade republic", "stoik"):
        assert proibido not in texto


def _uma_categoria(conn, nome):
    return conn.execute("SELECT id FROM extrato_categorias WHERE nome = ?", (nome,)).fetchone()[0]


def test_tabelas_v10_validam_os_dados(tmp_path):
    conn = _base_v9(tmp_path / "v9.db")
    db.init_db(conn)
    conn.execute("INSERT INTO extrato_rotas (id, nome, conta_intermedia_id) VALUES (1, 'Rota Exemplo', 5)")
    conn.execute("INSERT INTO extrato_rota_destinos VALUES (1, 4)")
    conn.execute("INSERT INTO extrato_importacoes VALUES (1, '2026-12-08', '2026-10-01', '2026-10-31', 2, 2, "
                 "'2026-12-08 10:00:00')")
    farmacia = _uma_categoria(conn, "Farmácia")
    conn.execute("INSERT INTO extrato_movimentos (importacao_id, data_operacao, data_valor, descricao, montante_cent, "
                 "saldo_cent) VALUES (1, '2026-10-01', '2026-10-01', 'Farmacia Y', -730, 49270)")
    for sql in (
        "INSERT INTO extrato_grupos (tipo, nome) VALUES ('outro', 'X')",  # tipo fora da lista
        "INSERT INTO extrato_grupos (tipo, nome) VALUES ('despesa', 'saúde')",  # repetido (sem maiúsculas)
        "INSERT INTO extrato_grupos (tipo, nome) VALUES ('despesa', '  ')",
        "INSERT INTO extrato_categorias (grupo_id, nome, plataforma_id, rota_id) VALUES (1, 'Dupla', 4, 1)",
        "INSERT INTO extrato_categorias (grupo_id, nome) VALUES (999, 'Sem grupo')",
        "INSERT INTO extrato_rota_destinos VALUES (1, 999)",
        "INSERT INTO extrato_importacoes VALUES (2, NULL, '2026-10-31', '2026-10-01', 1, 1, '2026-12-08 10:00:00')",
        "INSERT INTO extrato_importacoes VALUES (2, NULL, '2026-10-01', '2026-10-31', 1, 2, '2026-12-08 10:00:00')",
        "INSERT INTO extrato_importacoes VALUES (2, '2026-02-30', '2026-10-01', '2026-10-31', 1, 1, '2026-12-08 10:00:00')",
        "INSERT INTO extrato_importacoes VALUES (2, NULL, '2026-10-01', '2026-10-31', 1, 1, '08/12/2026')",
        # o mesmo movimento outra vez (chave natural)
        "INSERT INTO extrato_movimentos (importacao_id, data_operacao, data_valor, descricao, montante_cent, "
        "saldo_cent) VALUES (1, '2026-10-01', '2026-10-01', 'Farmacia Y', -730, 49270)",
        "INSERT INTO extrato_movimentos (importacao_id, data_operacao, data_valor, descricao, montante_cent, "
        "saldo_cent) VALUES (1, '2026-10-32', '2026-10-01', 'X', -1, 1)",
        # categoria sem origem, e origem desconhecida
        f"INSERT INTO extrato_movimentos (importacao_id, data_operacao, data_valor, descricao, montante_cent, "
        f"saldo_cent, categoria_id) VALUES (1, '2026-10-02', '2026-10-02', 'X', -1, 1, {farmacia})",
        f"INSERT INTO extrato_movimentos (importacao_id, data_operacao, data_valor, descricao, montante_cent, "
        f"saldo_cent, categoria_id, origem) VALUES (1, '2026-10-02', '2026-10-02', 'X', -1, 1, {farmacia}, 'ia')",
        f"INSERT INTO extrato_regras (padrao, sinal, categoria_id, criada_em) VALUES ('farmacia', 'talvez', {farmacia}, "
        "'2026-12-08 10:00:00')",
    ):
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(sql)
    # Uma categoria com movimentos não se apaga (desativa-se).
    conn.execute("UPDATE extrato_movimentos SET categoria_id = ?, origem = 'manual'", (farmacia,))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("DELETE FROM extrato_categorias WHERE id = ?", (farmacia,))
    # Uma plataforma usada numa rota não se apaga.
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("DELETE FROM plataformas WHERE id = 5")


def test_copia_v10_restaura_e_copia_v9_tambem(tmp_path):
    conn = _base_v9(tmp_path / "v9.db")
    db.init_db(conn)
    conn.execute("UPDATE extrato_categorias SET nome = 'Ordenado Exemplo' WHERE nome = 'Salário 1'")
    conn.execute("INSERT INTO extrato_grupos (tipo, nome, ordem) VALUES ('despesa', 'Animais', 99)")
    conn.execute("INSERT INTO extrato_rotas (id, nome, conta_intermedia_id) VALUES (1, 'Rota; com \"aspas\"', 5)")
    conn.execute("INSERT INTO extrato_rota_destinos VALUES (1, 4)")
    corretora = _uma_categoria(conn, "Corretora A")
    conn.execute("UPDATE extrato_categorias SET rota_id = 1 WHERE id = ?", (corretora,))
    conn.execute("INSERT INTO extrato_regras (id, padrao, sinal, montante_cent, categoria_id, criada_em, vezes_aplicada) "
                 "VALUES (1, 'gg0000000-e', 'saida', NULL, ?, '2026-12-08 10:00:00', 1)", (corretora,))
    conn.execute("INSERT INTO extrato_importacoes VALUES (1, NULL, '2026-10-01', '2026-10-02', 2, 2, "
                 "'2026-12-08 10:00:00')")
    conn.execute("INSERT INTO extrato_movimentos VALUES (1, 1, '2026-10-01', '2026-09-30', '12345678 Gg0000000-E1', "
                 "-2500, 47500, ?, 'regra', 1, 1)", (corretora,))
    conn.execute("INSERT INTO extrato_movimentos VALUES (2, 1, '2026-10-02', '2026-10-02', 'Compra; \"x\"', "
                 "-1, 47499, NULL, NULL, NULL, 1)")
    conn.commit()
    copia = backup.exportar_csv(conn, tmp_path / "backup", agora=datetime(2026, 12, 8, 12, 0, 0))

    restauro.restaurar(copia, tmp_path / "restaurada.db")
    nova = db.connect(tmp_path / "restaurada.db")
    assert _conteudo(nova, TABELAS_V10) == _conteudo(conn, TABELAS_V10)  # com os nomes editados, sem os iniciais
    nova.close()

    for tabela in TABELAS_V10:  # como uma cópia feita antes da v10
        (copia / f"{tabela}.csv").unlink()
    contagens = restauro.restaurar(copia, tmp_path / "restaurada_v9.db")
    assert contagens["extrato_movimentos"] == 0 and contagens["registos_mensais"] == 2
    antiga = db.connect(tmp_path / "restaurada_v9.db")
    assert antiga.execute("SELECT COUNT(*) FROM extrato_grupos").fetchone()[0] == N_GRUPOS  # os iniciais
    assert antiga.execute("SELECT COUNT(*) FROM extrato_categorias").fetchone()[0] == N_CATEGORIAS
    antiga.close()


# --- v10 -> v11: repetição na chave dos movimentos ----------------------------------------------------------------

ESQUEMA_V10 = (Path(__file__).parent / "esquema_v10.sql").read_text(encoding="utf-8")
COLUNAS_V10 = ("id, importacao_id, data_operacao, data_valor, descricao, montante_cent, saldo_cent, categoria_id, "
               "origem, regra_id")


def _base_v10(caminho):
    conn = db.connect(caminho)
    conn.executescript(ESQUEMA_V10)
    farmacia = _uma_categoria(conn, "Farmácia")
    conn.executescript(
        f"""
        INSERT INTO plataformas (id, nome, categoria, titular, ordem) VALUES (4, 'Corretora Exemplo', 'investimento', 'Ana', 10);
        INSERT INTO registos_mensais VALUES (4, '2026-11', 105000, 5000, '2026-11-01');
        INSERT INTO extrato_regras (id, padrao, sinal, categoria_id, criada_em) VALUES
            (3, 'farmacia', 'saida', {farmacia}, '2026-12-08 10:00:00');
        INSERT INTO extrato_importacoes VALUES (1, '2026-12-08', '2026-10-01', '2026-10-02', 3, 3, '2026-12-08 10:00:00');
        INSERT INTO extrato_movimentos VALUES
            (7, 1, '2026-10-01', '2026-10-01', 'Farmacia Y', -730, 49270, {farmacia}, 'regra', 3),
            (8, 1, '2026-10-02', '2026-10-01', '', -100, 49170, NULL, NULL, NULL),
            (9, 1, '2026-10-02', '2026-10-02', 'Farmacia Z', -200, 48970, {farmacia}, 'manual', NULL);
        """
    )
    conn.commit()
    return conn


def _movimentos_v10(conn):
    return [tuple(r) for r in conn.execute(f"SELECT {COLUNAS_V10} FROM extrato_movimentos ORDER BY id")]


def test_base_v10_migra_para_v11_sem_perder_dados(tmp_path):
    conn = _base_v10(tmp_path / "v10.db")
    outras = [t for t in backup.TABELAS if t != "extrato_movimentos"]
    outras.remove("creditos_condicoes")  # v12
    antes, movimentos = _conteudo(conn, outras), _movimentos_v10(conn)

    for _ in range(2):  # a segunda vez não muda nada
        db.init_db(conn)
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
        assert _conteudo(conn, outras) == antes and _movimentos_v10(conn) == movimentos
        assert {r[0] for r in conn.execute("SELECT repeticao FROM extrato_movimentos")} == {1}
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    # o mesmo esquema de uma base nova, com o índice
    nova = db.connect(":memory:")
    db.init_db(nova)
    consulta = "SELECT name, sql FROM sqlite_master WHERE tbl_name = 'extrato_movimentos' AND sql IS NOT NULL ORDER BY name"
    normal = lambda c: [(r[0], r[1].replace('"', "").replace("IF NOT EXISTS ", "")) for r in c.execute(consulta)]
    assert normal(conn) == normal(nova) and len(normal(conn)) == 2


def test_copia_de_uma_base_v10_por_migrar_restaura_se(tmp_path):
    conn = _base_v10(tmp_path / "v10.db")
    copia = backup.exportar_csv(conn, tmp_path / "backup", agora=datetime(2026, 12, 22, 12, 0, 0))  # antes da migração
    restauro.restaurar(copia, tmp_path / "restaurada.db")
    nova = db.connect(tmp_path / "restaurada.db")
    assert _movimentos_v10(nova) == _movimentos_v10(conn)
    assert {r[0] for r in nova.execute("SELECT repeticao FROM extrato_movimentos")} == {1}
    nova.close()


def test_copia_antes_da_migracao_leva_as_tabelas_que_existem(tmp_path):
    conn = _base_v9(tmp_path / "v9.db")  # sem as tabelas do extrato: antes falhava com "no such table"
    copia = backup.exportar_csv(conn, tmp_path / "backup", agora=datetime(2026, 12, 22, 12, 0, 0))
    assert {p.stem for p in copia.iterdir()} == set(backup.TABELAS) - set(TABELAS_V10) - {"creditos_condicoes"}
    contagens = restauro.restaurar(copia, tmp_path / "restaurada.db")
    assert contagens["registos_mensais"] == 2


def test_tabela_em_falta_na_versao_atual_continua_a_ser_erro(tmp_path):
    conn = db.connect(tmp_path / "atual.db")
    db.init_db(conn)
    conn.execute("DROP TABLE extrato_movimentos")
    with pytest.raises(sqlite3.OperationalError):
        backup.exportar_csv(conn, tmp_path / "backup")


# --- v11 -> v12: tempo de detenção e condições dos créditos -------------------------------------------------------

ESQUEMA_V11 = (Path(__file__).parent / "esquema_v11.sql").read_text(encoding="utf-8")


def _base_v11(caminho):
    conn = db.connect(caminho)
    conn.executescript(ESQUEMA_V11)
    conn.executescript(
        """
        INSERT INTO plataformas (id, nome, categoria, titular, ordem) VALUES
            (4, 'Corretora Exemplo', 'investimento', 'Ana', 10), (5, 'Crédito Exemplo', 'credito', 'Rui', 20);
        INSERT INTO registos_mensais VALUES (4, '2026-11', 105000, 5000, '2026-11-01'), (5, '2026-11', -90000, 0, NULL);
        INSERT INTO fiscal_plataforma VALUES (4, 100000, '2026-11-01', 2800);
        """
    )
    conn.commit()
    return conn


def _esquema(conn):
    normal = lambda s: " ".join(s.replace('"', "").replace("IF NOT EXISTS ", "").split())
    return {t: [tuple(r)[1:] for r in conn.execute(f"PRAGMA table_info({t})")] for t in backup.TABELAS} | {
        r[0]: normal(r[1]) for r in conn.execute("SELECT name, sql FROM sqlite_master WHERE type = 'index' AND sql IS NOT NULL")}


def test_base_v11_migra_para_v12_sem_perder_dados(tmp_path):
    conn = _base_v11(tmp_path / "v11.db")
    antigas = [t for t in backup.TABELAS if t != "creditos_condicoes"]
    antes = _conteudo(conn, antigas)
    for _ in range(2):  # a segunda vez não muda nada
        db.init_db(conn)
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION == 12
        assert _sem_v12(_conteudo(conn, antigas)) == antes
        assert conn.execute("SELECT COUNT(*) FROM creditos_condicoes").fetchone()[0] == 0
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    nova = db.connect(":memory:")
    db.init_db(nova)
    assert _esquema(conn) == _esquema(nova)
    for sql in ("UPDATE fiscal_plataforma SET detido_desde = '2024-02-30'",
                "INSERT INTO creditos_condicoes VALUES (5, 30001, '2050-01', 1)",
                "INSERT INTO creditos_condicoes VALUES (5, 3000, '2050-13', 1)",
                "INSERT INTO creditos_condicoes VALUES (5, 3000, '2050-01', 2)",
                "INSERT INTO creditos_condicoes VALUES (99, 3000, '2050-01', 1)"):
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(sql)


def test_copias_v11_e_v12_restauram(tmp_path):
    conn = _base_v11(tmp_path / "v11.db")
    copia = backup.exportar_csv(conn, tmp_path / "backup", agora=datetime(2026, 12, 22, 12, 0, 0))  # antes da migração
    assert restauro.restaurar(copia, tmp_path / "de_v11.db")["creditos_condicoes"] == 0
    nova = db.connect(tmp_path / "de_v11.db")
    assert [tuple(r) for r in nova.execute("SELECT * FROM fiscal_plataforma")] == [(4, 100000, "2026-11-01", 2800, None)]
    nova.close()

    db.init_db(conn)
    conn.executescript("UPDATE fiscal_plataforma SET detido_desde = '2024-05-06'; "
                       "INSERT INTO creditos_condicoes VALUES (5, 3412, '2050-01', 0);")
    copia = backup.exportar_csv(conn, tmp_path / "backup", agora=datetime(2026, 12, 22, 13, 0, 0))
    restauro.restaurar(copia, tmp_path / "de_v12.db")
    nova = db.connect(tmp_path / "de_v12.db")
    assert _conteudo(nova, backup.TABELAS) == _conteudo(conn, backup.TABELAS)
    nova.close()
