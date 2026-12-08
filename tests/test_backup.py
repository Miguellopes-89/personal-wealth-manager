import csv
import os
import stat
import sys
from datetime import datetime, timedelta

import pytest

from app import backup, db
from app.backup import TABELAS, exportar_csv


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    db.init_db(c)
    c.execute("INSERT INTO plataformas (nome, categoria, titular) VALUES ('Degiro', 'investimento', 'Miguel')")
    c.execute(
        "INSERT INTO registos_mensais (plataforma_id, mes, saldo_cent, aporte_cent, data_leitura) "
        "VALUES (1, '2026-10', 123456, 5000, '2026-10-13')"
    )
    c.commit()
    yield c
    c.close()


AGORA = datetime(2026, 11, 1, 9, 30, 0)


def _alterar(conn, valor):
    """Muda o conteúdo para a cópia seguinte não ser igual à anterior."""
    conn.execute("UPDATE registos_mensais SET saldo_cent = ?", (valor,))
    conn.commit()


def test_cria_um_csv_por_tabela(conn, tmp_path):
    destino = exportar_csv(conn, tmp_path, agora=AGORA)
    assert destino.name == "2026-11-01_093000"
    assert {p.name for p in destino.iterdir()} == {f"{t}.csv" for t in TABELAS}


def test_csv_tem_cabecalho_dados_e_separador_ponto_e_virgula(conn, tmp_path):
    destino = exportar_csv(conn, tmp_path, agora=AGORA)
    with open(destino / "registos_mensais.csv", encoding="utf-8-sig", newline="") as f:
        linhas = list(csv.reader(f, delimiter=";"))
    assert linhas[0] == ["plataforma_id", "mes", "saldo_cent", "aporte_cent", "data_leitura"]
    assert linhas[1] == ["1", "2026-10", "123456", "5000", "2026-10-13"]


def test_tabela_vazia_exporta_so_cabecalho(conn, tmp_path):
    destino = exportar_csv(conn, tmp_path, agora=AGORA)
    with open(destino / "planos.csv", encoding="utf-8-sig", newline="") as f:
        assert len(list(csv.reader(f, delimiter=";"))) == 1


def test_nao_sobrescreve_copia_existente(conn, tmp_path):
    exportar_csv(conn, tmp_path, agora=AGORA)
    _alterar(conn, 1)  # conteúdo diferente, mesmo segundo
    with pytest.raises(FileExistsError):
        exportar_csv(conn, tmp_path, agora=AGORA)


def test_nao_deixa_pasta_temporaria(conn, tmp_path):
    exportar_csv(conn, tmp_path, agora=AGORA)
    assert not [p for p in tmp_path.iterdir() if p.name.endswith(".tmp")]


def test_mantem_apenas_as_mais_recentes(conn, tmp_path):
    for i in range(5):
        _alterar(conn, i)
        exportar_csv(conn, tmp_path, agora=AGORA + timedelta(minutes=i), manter=3)
    nomes = sorted(p.name for p in tmp_path.iterdir())
    assert nomes == ["2026-11-01_093200", "2026-11-01_093300", "2026-11-01_093400"]


def test_limpeza_nao_toca_noutras_pastas_nem_ficheiros(conn, tmp_path):
    (tmp_path / "notas").mkdir()
    (tmp_path / "leia-me.txt").write_text("não apagar")
    for i in range(3):
        _alterar(conn, i)
        exportar_csv(conn, tmp_path, agora=AGORA + timedelta(minutes=i), manter=1)
    assert (tmp_path / "notas").is_dir()
    assert (tmp_path / "leia-me.txt").exists()


def test_manter_invalido(conn, tmp_path):
    with pytest.raises(ValueError):
        exportar_csv(conn, tmp_path, agora=AGORA, manter=0)


def test_conteudo_igual_nao_cria_copia_nova(conn, tmp_path):
    primeira = exportar_csv(conn, tmp_path, agora=AGORA)
    segunda = exportar_csv(conn, tmp_path, agora=AGORA + timedelta(minutes=5))
    assert segunda == primeira
    assert len(list(tmp_path.iterdir())) == 1


def test_conteudo_alterado_cria_copia_nova(conn, tmp_path):
    primeira = exportar_csv(conn, tmp_path, agora=AGORA)
    _alterar(conn, 1)
    segunda = exportar_csv(conn, tmp_path, agora=AGORA + timedelta(minutes=5))
    assert segunda != primeira
    assert len(list(tmp_path.iterdir())) == 2


def test_protege_a_ultima_copia_de_cada_mes(conn, tmp_path):
    datas = [datetime(2026, 9, 15, 12), datetime(2026, 9, 30, 12), datetime(2026, 10, 5, 12),
             datetime(2026, 10, 6, 12), datetime(2026, 10, 7, 12)]
    for i, d in enumerate(datas):
        _alterar(conn, i)
        exportar_csv(conn, tmp_path, agora=d, manter=2)
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "2026-09-30_120000", "2026-10-06_120000", "2026-10-07_120000",
    ]


def test_tabelas_cobrem_todo_o_esquema(conn):
    """Uma tabela nova no esquema tem de entrar em TABELAS, senão fica fora das cópias."""
    nomes = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert set(TABELAS) == nomes


def test_apaga_temporarias_orfas(conn, tmp_path):
    orfa = tmp_path / "2026-10-01_090000.tmp"
    orfa.mkdir()
    (orfa / "plataformas.csv").write_text("meia cópia")
    alheia = tmp_path / "notas.tmp"
    alheia.mkdir()
    exportar_csv(conn, tmp_path, agora=AGORA)
    assert not orfa.exists()
    assert alheia.exists()  # só as que têm o padrão de nome das cópias


def test_renomear_tenta_outra_vez_se_a_pasta_estiver_presa(conn, tmp_path, monkeypatch):
    from pathlib import Path

    from app import backup

    original = Path.rename
    falhas = {"n": 2}

    def presa(self, destino):
        if falhas["n"]:
            falhas["n"] -= 1
            raise PermissionError("pasta em uso")
        return original(self, destino)

    monkeypatch.setattr(Path, "rename", presa)
    monkeypatch.setattr(backup.time, "sleep", lambda _: None)
    destino = exportar_csv(conn, tmp_path, agora=AGORA)
    assert destino.is_dir() and falhas["n"] == 0


def test_renomear_desiste_e_nao_deixa_temporaria(conn, tmp_path, monkeypatch):
    from pathlib import Path

    from app import backup

    def sempre_presa(self, destino):
        raise PermissionError("pasta em uso")

    monkeypatch.setattr(Path, "rename", sempre_presa)
    monkeypatch.setattr(backup.time, "sleep", lambda _: None)
    with pytest.raises(PermissionError):
        exportar_csv(conn, tmp_path, agora=AGORA)
    assert list(tmp_path.iterdir()) == []


# --- Limpeza de cópias antigas "só de leitura" (08/12/2026) ----------------------------------------------------
# No computador do dono, as cópias vindas do computador antigo tinham o atributo "só de leitura": o rmtree apagava
# os CSV mas não a pasta (WinError 5), e cada gravação mostrava "a cópia de segurança falhou" sem ter falhado.

def _copias_antigas(conn, pasta, n):
    for i in range(n):
        _alterar(conn, 1000 + i)
        exportar_csv(conn, pasta, agora=AGORA + timedelta(minutes=i), manter=99)


@pytest.mark.skipif(sys.platform != "win32", reason="o atributo só de leitura do Windows não existe noutros sistemas")
def test_limpeza_apaga_copias_so_de_leitura(conn, tmp_path):
    _copias_antigas(conn, tmp_path, 3)
    antiga = tmp_path / "2026-11-01_093000"
    for f in antiga.iterdir():
        os.chmod(f, stat.S_IREAD)
    os.chmod(antiga, stat.S_IREAD)  # como a pasta do computador antigo
    _alterar(conn, 1)
    destino = exportar_csv(conn, tmp_path, agora=AGORA + timedelta(minutes=10), manter=3)
    assert not antiga.exists()
    assert len(backup.listar_copias(tmp_path)) == 3 and destino.is_dir()


def test_pasta_que_nao_se_apaga_nao_trava_as_outras_e_a_copia_fica_feita(conn, tmp_path, monkeypatch):
    _copias_antigas(conn, tmp_path, 4)  # 09:30, 09:31, 09:32, 09:33
    apagar = backup._apagar_pasta

    def presa(pasta):
        if pasta.name == "2026-11-01_093000":
            raise PermissionError(5, "Acesso negado", str(pasta))
        apagar(pasta)

    monkeypatch.setattr(backup, "_apagar_pasta", presa)
    _alterar(conn, 1)
    with pytest.raises(backup.LimpezaIncompleta) as info:
        exportar_csv(conn, tmp_path, agora=AGORA + timedelta(minutes=10), manter=2)
    aviso = info.value
    assert aviso.pastas == ["2026-11-01_093000"] and "PermissionError" in aviso.erro
    assert aviso.copia.name == "2026-11-01_094000"
    assert {p.name for p in aviso.copia.iterdir()} == {f"{t}.csv" for t in TABELAS}  # cópia nova completa
    # A seguinte (09:31) foi apagada na mesma; fica a presa, as 2 mais recentes e mais nenhuma.
    assert [p.name for p in backup.listar_copias(tmp_path)] == [
        "2026-11-01_093000", "2026-11-01_093300", "2026-11-01_094000"]


def test_aviso_da_limpeza_nao_e_grave_e_o_da_copia_e(conn, monkeypatch, tmp_path):
    from app import web

    def limpeza(*_a, **_k):
        raise backup.LimpezaIncompleta(tmp_path / "2026-12-08_124732", ["2026-10-21_200808"], "PermissionError: x")

    monkeypatch.setattr(backup, "exportar_csv", limpeza)
    aviso = web.backup_depois_de_mudar(conn)
    assert not aviso.grave and "a cópia de segurança foi feita (2026-12-08_124732)" in aviso
    assert "2026-10-21_200808" in aviso and "falhou" not in aviso

    def falha(*_a, **_k):
        raise OSError("disco cheio")

    monkeypatch.setattr(backup, "exportar_csv", falha)
    aviso = web.backup_depois_de_mudar(conn)
    assert aviso.grave and "a cópia de segurança falhou (OSError: disco cheio)" in aviso
