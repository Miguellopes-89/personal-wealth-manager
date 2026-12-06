"""Cópia das cópias de segurança para um disco externo (pen com a pasta PWM-copias)."""
from datetime import date, datetime
from pathlib import PurePosixPath, PureWindowsPath

import pytest
from fastapi.testclient import TestClient

from app import backup, copia_externa, db, main
from app.main import app


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    db.init_db(c)
    c.execute("INSERT INTO plataformas (nome, categoria, titular) VALUES ('Conta A', 'investimento', 'Ana')")
    c.execute("INSERT INTO registos_mensais (plataforma_id, mes, saldo_cent, aporte_cent) VALUES (1, '2026-10', 1000, 0)")
    c.commit()
    yield c
    c.close()


def _duas_copias(conn, pasta):
    a = backup.exportar_csv(conn, pasta, agora=datetime(2026, 11, 1, 9, 0, 0))
    conn.execute("UPDATE registos_mensais SET saldo_cent = 2000")
    conn.commit()
    b = backup.exportar_csv(conn, pasta, agora=datetime(2026, 12, 1, 9, 0, 0))
    return a, b


# --- Encontrar o disco -------------------------------------------------------

def test_encontra_a_pasta_marca_na_primeira_raiz_que_a_tem(tmp_path, monkeypatch):
    monkeypatch.delenv("PWM_COPIA_EXTERNA")
    sem, com = tmp_path / "D", tmp_path / "E"
    sem.mkdir()
    (com / copia_externa.MARCA).mkdir(parents=True)
    assert copia_externa.encontrar_destino([sem, com]) == com / copia_externa.MARCA


def test_sem_pasta_marca_nao_ha_destino(tmp_path, monkeypatch):
    monkeypatch.delenv("PWM_COPIA_EXTERNA")
    assert copia_externa.encontrar_destino([tmp_path, tmp_path / "nao-existe"]) is None


def test_variavel_de_ambiente_substitui_a_procura(tmp_path, monkeypatch):
    raiz = tmp_path / "E"
    (raiz / copia_externa.MARCA).mkdir(parents=True)
    monkeypatch.setenv("PWM_COPIA_EXTERNA", str(tmp_path / "nao-existe"))
    assert copia_externa.encontrar_destino([raiz]) is None  # a variável manda, mesmo com uma pen ligada
    monkeypatch.setenv("PWM_COPIA_EXTERNA", str(tmp_path))
    assert copia_externa.encontrar_destino([raiz]) == tmp_path


def test_nos_testes_nunca_se_procura_uma_pen_real():
    assert copia_externa.encontrar_destino() is None  # conftest: PWM_COPIA_EXTERNA aponta para o vazio


def test_so_procura_de_d_a_z_no_windows():
    assert copia_externa._candidatos(windows=False) == []
    letras = [str(p)[0] for p in copia_externa._candidatos(windows=True)]
    assert letras[0] == "D" and letras[-1] == "Z" and "C" not in letras


@pytest.mark.parametrize("a, b, esperado", [
    (r"C:\pwm\backup", r"c:\PWM-copias", True),
    (r"C:\pwm\backup", r"E:\PWM-copias", False),
])
def test_mesmo_disco(a, b, esperado):
    assert copia_externa.mesmo_disco(PureWindowsPath(a), PureWindowsPath(b)) is esperado


def test_mesmo_disco_sem_letra_de_unidade_nao_se_aplica():
    assert copia_externa.mesmo_disco(PurePosixPath("/a"), PurePosixPath("/a")) is False


def test_procura_salta_o_disco_das_copias_locais(tmp_path, monkeypatch):
    monkeypatch.delenv("PWM_COPIA_EXTERNA")
    d, e = tmp_path / "D", tmp_path / "E"
    for raiz in (d, e):
        (raiz / copia_externa.MARCA).mkdir(parents=True)
    monkeypatch.setattr(copia_externa, "mesmo_disco", lambda raiz, _local: raiz == d)
    assert copia_externa.encontrar_destino([d, e], pasta_backup=tmp_path) == e / copia_externa.MARCA


# --- Sincronizar --------------------------------------------------------------

def test_copia_todas_as_copias_e_regista_a_data(conn, tmp_path):
    local, pen = tmp_path / "backup", tmp_path / "pen"
    pen.mkdir()
    a, b = _duas_copias(conn, local)
    r = copia_externa.sincronizar(local, pen, hoje=date(2026, 12, 1))
    assert r.copiadas == (a.name, b.name)
    for pasta in (a, b):
        for f in pasta.iterdir():
            assert (pen / pasta.name / f.name).read_bytes() == f.read_bytes()
    assert copia_externa.ultima_copia(local) == date(2026, 12, 1)
    assert not list(pen.glob("*.tmp"))


def test_segunda_vez_so_copia_as_novas(conn, tmp_path):
    local, pen = tmp_path / "backup", tmp_path / "pen"
    pen.mkdir()
    a = backup.exportar_csv(conn, local, agora=datetime(2026, 11, 1, 9, 0, 0))
    assert copia_externa.sincronizar(local, pen).copiadas == (a.name,)
    assert copia_externa.sincronizar(local, pen).copiadas == ()
    conn.execute("UPDATE registos_mensais SET saldo_cent = 5")
    conn.commit()
    b = backup.exportar_csv(conn, local, agora=datetime(2026, 12, 1, 9, 0, 0))
    assert copia_externa.sincronizar(local, pen).copiadas == (b.name,)


def test_nunca_apaga_nada_no_disco_externo(conn, tmp_path):
    local, pen = tmp_path / "backup", tmp_path / "pen"
    antiga = pen / "2025-01-01_090000"
    antiga.mkdir(parents=True)
    (antiga / "plataformas.csv").write_text("x")
    (pen / "outra coisa.txt").write_text("y")
    backup.exportar_csv(conn, local, agora=datetime(2026, 11, 1, 9, 0, 0))
    copia_externa.sincronizar(local, pen)
    assert (antiga / "plataformas.csv").read_text() == "x"
    assert (pen / "outra coisa.txt").read_text() == "y"


def test_restos_de_uma_copia_interrompida_sao_refeitos(conn, tmp_path):
    local, pen = tmp_path / "backup", tmp_path / "pen"
    a = backup.exportar_csv(conn, local, agora=datetime(2026, 11, 1, 9, 0, 0))
    meia = pen / f"{a.name}.tmp"
    meia.mkdir(parents=True)
    (meia / "lixo.csv").write_text("meio")
    copia_externa.sincronizar(local, pen)
    assert not meia.exists()
    assert {f.name for f in (pen / a.name).iterdir()} == {f.name for f in a.iterdir()}


def test_ignora_pastas_que_nao_sao_copias_e_o_proprio_registo(conn, tmp_path):
    local, pen = tmp_path / "backup", tmp_path / "pen"
    pen.mkdir()
    backup.exportar_csv(conn, local, agora=datetime(2026, 11, 1, 9, 0, 0))
    (local / "notas").mkdir()
    copia_externa.sincronizar(local, pen)
    copia_externa.sincronizar(local, pen)  # o copia-externa.txt na pasta local não estraga nada
    assert sorted(p.name for p in pen.iterdir()) == ["2026-11-01_090000"]


def test_copia_diferente_da_original_e_recusada(conn, tmp_path, monkeypatch):
    local, pen = tmp_path / "backup", tmp_path / "pen"
    pen.mkdir()
    backup.exportar_csv(conn, local, agora=datetime(2026, 11, 1, 9, 0, 0))
    monkeypatch.setattr(copia_externa, "_iguais", lambda *_: False)
    with pytest.raises(OSError, match="não ficou igual"):
        copia_externa.sincronizar(local, pen)
    assert list(pen.iterdir()) == []  # nem a cópia má nem o .tmp ficam
    assert copia_externa.ultima_copia(local) is None


# --- Aviso e frase para o utilizador -------------------------------------------

def test_aviso_sem_nenhuma_copia(tmp_path):
    assert "Ainda não há cópia no disco externo" in copia_externa.aviso(tmp_path, hoje=date(2026, 12, 6))


@pytest.mark.parametrize("dias, avisa", [(0, False), (35, False), (36, True)])
def test_aviso_so_depois_de_35_dias(tmp_path, dias, avisa):
    (tmp_path / copia_externa.REGISTO).write_text("2026-11-01")
    hoje = date.fromordinal(date(2026, 11, 1).toordinal() + dias)
    texto = copia_externa.aviso(tmp_path, hoje=hoje)
    assert (texto is not None) is avisa
    if avisa:
        assert "há 36 dias (01/11/2026)" in texto


def test_registo_estragado_conta_como_nunca(tmp_path):
    (tmp_path / copia_externa.REGISTO).write_text("ontem")
    assert copia_externa.ultima_copia(tmp_path) is None


def test_copiar_se_ligado_sem_pen_so_informa(tmp_path):
    assert "não ligado" in copia_externa.copiar_se_ligado(tmp_path)


def test_copiar_se_ligado_nunca_levanta_excecao(tmp_path, monkeypatch):
    monkeypatch.setenv("PWM_COPIA_EXTERNA", str(tmp_path))

    def falha(*_a, **_k):
        raise OSError("pen arrancada")

    monkeypatch.setattr(copia_externa, "sincronizar", falha)
    assert "falhou" in copia_externa.copiar_se_ligado(tmp_path / "backup")
    assert "pen arrancada" in copia_externa.copiar_se_ligado(tmp_path / "backup")


# --- Integração com a app -------------------------------------------------------

@pytest.fixture
def cliente(monkeypatch, tmp_path):
    monkeypatch.setenv("PWM_DB", str(tmp_path / "teste.db"))
    monkeypatch.setenv("PWM_BACKUP", str(tmp_path / "backup"))
    monkeypatch.setattr(main, "desligar", lambda: None)
    with TestClient(app) as c:
        yield c


def test_sair_copia_para_a_pen_ligada(cliente, tmp_path, monkeypatch):
    pen = tmp_path / "pen"
    pen.mkdir()
    monkeypatch.setenv("PWM_COPIA_EXTERNA", str(pen))
    r = cliente.post("/sair")
    assert r.status_code == 200
    assert "1 cópia(s) nova(s)" in r.text
    assert len(list(pen.iterdir())) == 1


def test_sair_sem_pen_fecha_na_mesma_e_informa(cliente):
    r = cliente.post("/sair")
    assert r.status_code == 200
    assert "Guardado" in r.text and "não ligado" in r.text


def _com_um_registo(tmp_path):
    c = db.connect(tmp_path / "teste.db")
    c.execute("INSERT INTO plataformas (nome, categoria, titular) VALUES ('Conta A', 'investimento', 'Ana')")
    c.execute("INSERT INTO registos_mensais (plataforma_id, mes, saldo_cent, aporte_cent) VALUES (1, '2026-10', 1000, 0)")
    c.commit()
    c.close()


def test_painel_avisa_sem_copia_externa(cliente, tmp_path):
    _com_um_registo(tmp_path)
    assert "Ainda não há cópia no disco externo" in cliente.get("/").text


def test_painel_nao_avisa_com_copia_recente(cliente, tmp_path):
    _com_um_registo(tmp_path)
    (tmp_path / "backup").mkdir(exist_ok=True)
    (tmp_path / "backup" / copia_externa.REGISTO).write_text(date.today().isoformat())
    assert "disco externo" not in cliente.get("/").text
