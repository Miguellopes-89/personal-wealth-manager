"""Ecrãs do extrato, fase 3: /extrato/categorias, /extrato/regras e /extrato/revisao. Dados fictícios."""
import re

import pytest
from fastapi.testclient import TestClient

from app import db, extrato
from app.extrato import Extrato, Movimento
from app.main import app


@pytest.fixture
def cliente(monkeypatch, tmp_path):
    monkeypatch.setenv("PWM_DB", str(tmp_path / "teste.db"))
    monkeypatch.setenv("PWM_BACKUP", str(tmp_path / "backup"))
    with TestClient(app) as c:
        yield c


def _sql(sql, args=()):
    conn = db.connect()
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def _cat(nome):
    return _sql("SELECT id FROM extrato_categorias WHERE nome = ?", (nome,))[0][0]


def _grupo(nome, tipo):
    return _sql("SELECT id FROM extrato_grupos WHERE nome = ? AND tipo = ?", (nome, tipo))[0][0]


MOVS = [
    ("2026-10-01", "Supermercado X Cidade", -5000),
    ("2026-10-04", "12345678 Gg0000000-E00000011", -4000),
    ("2026-10-11", "12345678 Gg0000000-E00000022", -4100),
    ("2026-10-30", "Transferência para Titular", -2000),
    ("2026-11-02", "Supermercado X Cidade", -3000),
]


def _gravar(movs=MOVS, saldo=100000):
    lista = []
    for data, desc, montante in movs:
        saldo += montante
        lista.append(Movimento(data, data, desc, montante, saldo))
    conn = db.connect()
    try:
        extrato.gravar(conn, Extrato("2026-12-08", tuple(lista)))
        return [r[0] for r in conn.execute("SELECT id FROM extrato_movimentos ORDER BY data_operacao, id")]
    finally:
        conn.close()


def _copias(tmp_path):
    pasta = tmp_path / "backup"
    return sorted(p.name for p in pasta.iterdir()) if pasta.exists() else []


# --- Categorias ---------------------------------------------------------------------------------------------------

def test_ecra_categorias(cliente):
    r = cliente.get("/extrato/categorias")
    assert r.status_code == 200
    for texto in ("Receitas", "Despesas", "Poupança e investimento", "Movimentos internos", "Corretora A",
                  "Amortização de capital", "Não se escolhe nem se altera", 'href="/extrato" aria-current'):
        assert texto in r.text
    assert "data-avisar-sair" in r.text


def test_renomear_categoria_e_fazer_copia(cliente, tmp_path):
    cid = _cat("Corretora A")
    r = cliente.post(f"/extrato/categorias/{cid}", data={
        "nome": "Corretora Nova", "grupo": str(_grupo("Investimento", "poupanca")), "plataforma": "", "ativa": "1"})
    assert r.status_code == 200 and "Categoria gravada." in r.text
    assert tuple(_sql("SELECT nome, ativa FROM extrato_categorias WHERE id = ?", (cid,))[0]) == ("Corretora Nova", 1)
    assert _copias(tmp_path)  # cópia de segurança feita


def test_desativar_categoria_sem_checkbox(cliente):
    cid = _cat("Luz")
    cliente.post(f"/extrato/categorias/{cid}", data={"nome": "Luz", "grupo": str(_grupo("Utilidades", "despesa"))})
    assert _sql("SELECT ativa FROM extrato_categorias WHERE id = ?", (cid,))[0][0] == 0


def test_erro_mantem_o_que_foi_escrito(cliente):
    cid = _cat("Gás")
    r = cliente.post(f"/extrato/categorias/{cid}", data={
        "nome": "LUZ", "grupo": str(_grupo("Utilidades", "despesa")), "ativa": "1"})
    assert r.status_code == 422
    assert "Já existe a categoria" in r.text and 'value="LUZ"' in r.text and "data-por-gravar" in r.text
    assert _sql("SELECT nome FROM extrato_categorias WHERE id = ?", (cid,))[0][0] == "Gás"


def test_categoria_protegida_e_inexistente(cliente):
    amort = _cat("Amortização de capital")
    r = cliente.post(f"/extrato/categorias/{amort}", data={"nome": "X", "grupo": "1", "ativa": "1"})
    assert r.status_code == 422 and "não se altera" in r.text
    assert cliente.post("/extrato/categorias/9999", data={"nome": "X", "grupo": "1"}).status_code == 404
    assert cliente.post(f"/extrato/categorias/{_cat('Luz')}", data={"nome": "Luz", "grupo": "abc"}).status_code == 422


def test_criar_mover_e_apagar_grupo_e_categoria(cliente):
    r = cliente.post("/extrato/grupos", data={"tipo": "despesa", "nome": "Animais"})
    assert r.status_code == 200 and "Grupo criado" in r.text
    gid = _grupo("Animais", "despesa")
    r = cliente.post("/extrato/categorias", data={"grupo": str(gid), "nome": "Veterinário"})
    assert "Categoria criada" in r.text
    cid = _cat("Veterinário")
    assert cliente.post(f"/extrato/grupos/{gid}/apagar").status_code == 422  # tem categorias
    r = cliente.post(f"/extrato/grupos/{gid}/mover", data={"direcao": "subir"})
    assert "Ordem dos grupos gravada" in r.text
    ordem = [n for (n,) in _sql("SELECT nome FROM extrato_grupos WHERE tipo = 'despesa' ORDER BY ordem, id")]
    assert ordem[-2:] == ["Animais", "Outros"]
    assert "Categoria apagada" in cliente.post(f"/extrato/categorias/{cid}/apagar").text
    assert "Grupo apagado" in cliente.post(f"/extrato/grupos/{gid}/apagar").text
    assert cliente.post("/extrato/grupos", data={"tipo": "xpto", "nome": "A"}).status_code == 422
    assert cliente.post("/extrato/categorias", data={"grupo": "abc", "nome": "A"}).status_code == 404


def test_ligar_plataforma(cliente):
    conn = db.connect()
    pid = conn.execute("INSERT INTO plataformas (nome, categoria, titular) VALUES ('PPR fictício', 'reforma', 'A')"
                       ).lastrowid
    conn.commit()
    conn.close()
    cid = _cat("PPR A")
    r = cliente.get("/extrato/categorias")
    assert "PPR fictício" in r.text
    cliente.post(f"/extrato/categorias/{cid}", data={
        "nome": "PPR A", "grupo": str(_grupo("Reforma", "poupanca")), "plataforma": str(pid), "ativa": "1"})
    assert _sql("SELECT plataforma_id FROM extrato_categorias WHERE id = ?", (cid,))[0][0] == pid


# --- Regras -------------------------------------------------------------------------------------------------------

def test_criar_editar_e_apagar_regra(cliente, tmp_path):
    ids = _gravar()
    mercearia = _cat("Mercearia")
    r = cliente.post("/extrato/regras", data={"padrao": "Supermercado X", "sinal": "saida", "montante": "",
                                              "categoria": str(mercearia)})
    assert r.status_code == 200 and "classificou 2 movimento(s)" in r.text
    assert _copias(tmp_path)
    rid = _sql("SELECT id FROM extrato_regras")[0][0]
    assert 'value="supermercado x"' in r.text  # guardado normalizado
    r = cliente.post(f"/extrato/regras/{rid}", data={"padrao": "supermercado x", "sinal": "saida", "montante": "50",
                                                     "categoria": str(_cat("Restaurantes e cafés"))})
    assert "Regra gravada" in r.text and 'value="50,00"' in r.text
    assert _sql("SELECT categoria_id FROM extrato_movimentos WHERE id = ?", (ids[0],))[0][0] == _cat("Restaurantes e cafés")
    assert _sql("SELECT categoria_id FROM extrato_movimentos WHERE id = ?", (ids[4],))[0][0] is None  # 30 €
    r = cliente.post(f"/extrato/regras/{rid}/apagar")
    assert "Regra apagada. Ficam 5 movimento(s) por classificar." in r.text
    assert cliente.post(f"/extrato/regras/{rid}/apagar").status_code == 404


def test_regra_invalida_mostra_erros_por_campo(cliente):
    r = cliente.post("/extrato/regras", data={"padrao": "ab", "sinal": "", "montante": "xyz", "categoria": ""})
    assert r.status_code == 422
    # um montante ilegível recusa logo, com o que foi escrito de volta no campo
    assert "Valor inválido" in r.text and 'value="xyz"' in r.text
    r = cliente.post("/extrato/regras", data={"padrao": "ab", "sinal": "", "montante": "", "categoria": ""})
    assert "pelo menos 3 caracteres" in r.text and "Escolha a categoria" in r.text
    assert _sql("SELECT COUNT(*) FROM extrato_regras")[0][0] == 0


# --- Revisão ------------------------------------------------------------------------------------------------------

def test_revisao_vazia(cliente):
    r = cliente.get("/extrato/revisao")
    assert r.status_code == 200 and "Carregue um extrato" in r.text


def test_revisao_mostra_pendentes_do_mes_mais_antigo(cliente):
    _gravar()
    r = cliente.get("/extrato/revisao")
    assert "Revisão de 10-2026" in r.text
    assert "12345678 Gg0000000-E00000011" in r.text and "Supermercado X Cidade" in r.text
    assert "4 por classificar" in r.text and "1 por classificar" in r.text
    assert 'value="gg0000000-e"' in r.text  # proposta de regra
    # transferência: regra não marcada por defeito; supermercado: marcada
    linhas = re.findall(r'name="regra_(\d+)" value="1"( checked)?', r.text)
    assert [bool(c) for _, c in linhas] == [True, True, True, False]
    assert "Amortização de capital" not in r.text.split('name="cat_')[1]  # fora das escolhas
    r = cliente.get("/extrato/revisao?mes=2026-11")
    assert "Revisão de 11-2026" in r.text and "Gg0000000" not in r.text
    assert cliente.get("/extrato/revisao?mes=lixo").status_code == 200


def test_gravar_revisao_com_regra(cliente, tmp_path):
    ids = _gravar()
    p2p = _cat("Plataforma P2P")
    dados = {"mes": "2026-10"}
    for i in ids[:4]:
        dados[f"orig_{i}"] = ""
        dados[f"cat_{i}"] = ""
    dados[f"cat_{ids[1]}"] = str(p2p)
    dados[f"regra_{ids[1]}"] = "1"
    dados[f"padrao_{ids[1]}"] = "texto que nao esta no descritivo"
    # linha deixada por classificar com a caixa "Criar regra" marcada (vem assim por defeito): ignorada
    dados[f"regra_{ids[0]}"] = "1"
    dados[f"padrao_{ids[0]}"] = "supermercado x"
    r = cliente.post("/extrato/revisao", data=dados)
    assert r.status_code == 422 and "tem de aparecer no descritivo" in r.text
    assert "Nada foi gravado" in r.text and "data-por-gravar" in r.text
    assert 'value="texto que nao esta no descritivo"' in r.text  # o que foi escrito volta à página
    assert _sql("SELECT COUNT(*) FROM extrato_regras")[0][0] == 0
    assert _sql("SELECT COUNT(*) FROM extrato_movimentos WHERE categoria_id IS NOT NULL")[0][0] == 0
    dados[f"padrao_{ids[1]}"] = "gg0000000-e"
    r = cliente.post("/extrato/revisao", data=dados)
    assert r.status_code == 200
    assert "Gravado: 1 movimento(s) classificado(s); 1 regra(s) nova(s), que classificaram mais 1." in r.text
    assert _copias(tmp_path)
    origens = dict(_sql("SELECT id, origem FROM extrato_movimentos"))
    assert origens[ids[1]] == "manual" and origens[ids[2]] == "regra" and origens[ids[0]] is None
    assert "Gg0000000" not in r.text  # já não estão por classificar


def test_revisao_sem_mudancas(cliente):
    ids = _gravar()
    r = cliente.post("/extrato/revisao", data={"mes": "2026-10", f"orig_{ids[0]}": "", f"cat_{ids[0]}": ""})
    assert "Nada mudou" in r.text


def test_revisao_todos_corrige_e_desfaz(cliente):
    ids = _gravar()
    mercearia, outras = _cat("Mercearia"), _cat("Outras despesas")
    cliente.post("/extrato/regras", data={"padrao": "supermercado", "sinal": "", "categoria": str(mercearia)})
    r = cliente.get("/extrato/revisao?mes=2026-10&todos=1")
    assert '(regra "supermercado")' in r.text and "Voltar a por classificar" in r.text
    r = cliente.post("/extrato/revisao", data={
        "mes": "2026-10", "todos": "1", f"orig_{ids[0]}": str(mercearia), f"cat_{ids[0]}": str(outras)})
    assert "Gravado: 1 movimento(s) classificado(s)." in r.text and "(manual)" in r.text
    r = cliente.post("/extrato/revisao", data={
        "mes": "2026-10", "todos": "1", f"orig_{ids[0]}": str(outras), f"cat_{ids[0]}": ""})
    assert "1 de volta a por classificar" in r.text
    assert _sql("SELECT categoria_id FROM extrato_movimentos WHERE id = ?", (ids[0],))[0][0] is None


def test_revisao_mantem_categoria_inativa(cliente):
    ids = _gravar()
    luz = _cat("Luz")
    cliente.post("/extrato/revisao", data={"mes": "2026-10", f"orig_{ids[0]}": "", f"cat_{ids[0]}": str(luz)})
    cliente.post(f"/extrato/categorias/{luz}", data={"nome": "Luz", "grupo": str(_grupo("Utilidades", "despesa"))})
    r = cliente.get("/extrato/revisao?mes=2026-10&todos=1")
    assert re.search(rf'<option value="{luz}" selected>Luz \(inativa\)</option>', r.text)


def test_revisao_categoria_invalida(cliente):
    ids = _gravar()
    r = cliente.post("/extrato/revisao", data={"mes": "2026-10", f"orig_{ids[0]}": "", f"cat_{ids[0]}": "abc"})
    assert r.status_code == 422 and "Categoria inválida" in r.text


# --- Ligação ao ecrã /extrato ---------------------------------------------------------------------------------------

def test_extrato_mostra_a_classificacao_e_aplica_regras_ao_gravar(cliente):
    from pathlib import Path
    import html

    _gravar([("2026-10-01", "Supermercado X", -1000)])
    cliente.post("/extrato/regras", data={"padrao": "supermercado", "categoria": str(_cat("Mercearia"))})
    r = cliente.get("/extrato")
    assert "Classificação" in r.text and "10-2026" in r.text and 'href="/extrato/revisao"' in r.text
    # o .xls fictício (novembro) tem um movimento de supermercado: a regra apanha-o ao gravar
    ficheiro = Path(__file__).parent / "dados" / "extrato_ficticio.xls"
    previa = cliente.post("/extrato/carregar", files={"ficheiro": ("e.xls", ficheiro.read_bytes(), "x")})
    dados = html.unescape(re.search(r'name="dados" value="([^"]*)"', previa.text).group(1))
    r = cliente.post("/extrato/gravar", data={"dados": dados})
    assert r.status_code == 200
    assert "As regras classificaram 1." in r.text  # "Supermercado X Cidade" de novembro
    assert _sql("SELECT COUNT(*) FROM extrato_movimentos WHERE origem = 'regra'")[0][0] == 2
    assert "Rever os por classificar" in r.text
