"""Ecrã /extrato (v10, fase 2): carregar, pré-visualizar e gravar. Usa o .xls fictício de tests/dados."""
import html
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import backup, db, extrato
from app.main import app

FICHEIRO = Path(__file__).parent / "dados" / "extrato_ficticio.xls"
TITULAR = "Titular Ficticio Exemplo"  # linha 2 do ficheiro fictício


@pytest.fixture
def cliente(monkeypatch, tmp_path):
    monkeypatch.setenv("PWM_DB", str(tmp_path / "teste.db"))
    monkeypatch.setenv("PWM_BACKUP", str(tmp_path / "backup"))
    with TestClient(app) as c:
        yield c


def _contar(tabela="extrato_movimentos"):
    conn = db.connect()
    try:
        return conn.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0]
    finally:
        conn.close()


def _carregar(cliente, conteudo=None, nome="extrato.xls"):
    conteudo = FICHEIRO.read_bytes() if conteudo is None else conteudo
    return cliente.post("/extrato/carregar", files={"ficheiro": (nome, conteudo, "application/vnd.ms-excel")})


def _dados(pagina: str) -> str:
    achado = re.search(r'name="dados" value="([^"]*)"', pagina)
    assert achado, "a pré-visualização não tem o campo escondido"
    return html.unescape(achado.group(1))


def test_ecra_vazio(cliente):
    r = cliente.get("/extrato")
    assert r.status_code == 200
    assert "Ainda não foi carregado nenhum extrato" in r.text
    assert 'enctype="multipart/form-data"' in r.text and 'href="/extrato" aria-current' in r.text


def test_carregar_mostra_a_pre_visualizacao_sem_gravar(cliente):
    r = _carregar(cliente)
    assert r.status_code == 200
    assert "Pré-visualização" in r.text
    assert "01/11/2026 a 30/11/2026" in r.text and "Gerado a 08/12/2026" in r.text
    assert "Gravar 7 movimento(s)" in r.text
    assert "1.000,00 €" in r.text  # saldo antes do primeiro movimento
    assert _contar() == 0 and _contar("extrato_importacoes") == 0


def test_o_titular_nunca_chega_a_pagina_nem_a_base_nem_as_copias(cliente, tmp_path):
    r = _carregar(cliente)
    assert TITULAR not in r.text and TITULAR not in _dados(r.text)
    r = cliente.post("/extrato/gravar", data={"dados": _dados(r.text)})
    assert TITULAR not in r.text
    conn = db.connect()
    try:
        for tabela in ("extrato_movimentos", "extrato_importacoes"):
            assert all(TITULAR not in str(v) for linha in conn.execute(f"SELECT * FROM {tabela}") for v in linha)
    finally:
        conn.close()
    copias = backup.listar_copias(tmp_path / "backup")
    assert copias, "gravar o extrato faz cópia de segurança"
    for csv in copias[-1].iterdir():
        assert TITULAR not in csv.read_text(encoding="utf-8-sig")


def test_gravar_e_carregar_outra_vez_nao_duplica(cliente, tmp_path):
    r = cliente.post("/extrato/gravar", data={"dados": _dados(_carregar(cliente).text)})
    assert r.status_code == 200 and "Extrato gravado: 7 movimento(s) novo(s)." in r.text
    assert _contar() == 7
    assert "extrato_movimentos.csv" in {p.name for p in backup.listar_copias(tmp_path / "backup")[-1].iterdir()}

    r = _carregar(cliente)
    assert "Gravar 7" not in r.text and ">Gravar</button>" in r.text.replace("\n", "").replace(" ", "")[:0] + ">Gravar</button>"
    r = cliente.post("/extrato/gravar", data={"dados": _dados(r.text)})
    assert "0 movimento(s) novo(s), 7 já estava(m) gravado(s)." in r.text
    assert _contar() == 7 and _contar("extrato_importacoes") == 2
    assert r.text.count("01/11/2026 a 30/11/2026") == 2  # as duas importações na lista


@pytest.mark.parametrize("nome,conteudo,mensagem", [
    ("extrato.xlsx", b"PK\x03\x04", "Excel .xls"),
    ("extrato.pdf", b"%PDF", "Excel .xls"),
    ("extrato.xls", b"isto nao e um excel", "Não foi possível ler o ficheiro"),
    ("extrato.xls", b"", "vazio"),
    ("extrato.xls", b"\0" * (extrato.TAMANHO_MAXIMO + 1), "mais de 2 MB"),
], ids=["xlsx", "pdf", "lixo", "vazio", "grande"])
def test_ficheiro_errado_e_recusado_com_mensagem(cliente, nome, conteudo, mensagem):
    r = _carregar(cliente, conteudo, nome)
    assert r.status_code == 422 and mensagem in r.text
    assert "Pré-visualização" not in r.text and _contar("extrato_importacoes") == 0


def test_carregar_sem_ficheiro(cliente):
    r = cliente.post("/extrato/carregar", data={"x": "1"}, files={"ficheiro": ("", b"", "application/octet-stream")})
    assert r.status_code == 422 and "Escolha o ficheiro" in r.text


@pytest.mark.parametrize("dados", ["", "lixo", '{"data_geracao": null, "movimentos": []}'])
def test_gravar_dados_estragados_nao_grava_nada(cliente, dados):
    r = cliente.post("/extrato/gravar", data={"dados": dados})
    assert r.status_code == 422 and "Carregue o ficheiro outra vez" in r.text
    assert _contar() == 0 and _contar("extrato_importacoes") == 0


def test_gravar_com_saldo_mexido_e_recusado(cliente):
    dados = _dados(_carregar(cliente).text)
    assert ",12000," in dados
    dados = dados.replace(",12000,", ",12001,", 1)  # montante do 2.º movimento (o depósito)
    r = cliente.post("/extrato/gravar", data={"dados": dados})
    assert r.status_code == 422 and "saldo corrido" in r.text and _contar() == 0
