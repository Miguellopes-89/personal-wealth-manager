"""Extrato, fase 5: rotas e conferência com o check-in (app/extrato_conferencia.py, /extrato/rotas). Dados fictícios."""
import pytest
from fastapi.testclient import TestClient

from app import classificacao as cl
from app import db, extrato
from app import extrato_conferencia as ec
from app.extrato import Extrato, Movimento
from app.main import app

# Outubro: 300,00 para a conta intermédia (rota), 50,00 direto à Corretora A, 600,00 de prestação, um levantamento de
# 20,00 da plataforma Y (que é destino da rota) de volta à Conta Principal.
MOVS = [
    ("2026-10-01", "Ordenado Empresa A", 200000, "Salário 1"),
    ("2026-10-02", "Transferencia para conta A", -30000, "Para conta intermédia A"),
    ("2026-10-05", "Corretora A deposito", -5000, "Corretora A"),
    ("2026-10-08", "Credito Habitacao Geral (5/480)", -60000, "Prestação crédito habitação"),
    ("2026-10-20", "Transferencia de Plataforma Y", 2000, "Corretora B"),
]


def _cat(conn, nome):
    return conn.execute("SELECT id FROM extrato_categorias WHERE nome = ?", (nome,)).fetchone()[0]


def _gravar(conn, movs=MOVS, saldo=100000):
    lista = []
    for data, desc, montante, _ in movs:
        saldo += montante
        lista.append(Movimento(data, data, desc, montante, saldo))
    extrato.gravar(conn, Extrato("2026-12-08", tuple(lista)))
    with conn:
        for data, desc, montante, cat in movs:
            conn.execute("UPDATE extrato_movimentos SET categoria_id = ?, origem = 'manual' "
                         "WHERE data_operacao = ? AND descricao = ?", (_cat(conn, cat), data, desc))


def _plataforma(conn, nome, categoria="investimento"):
    with conn:
        return conn.execute("INSERT INTO plataformas (nome, categoria, titular) VALUES (?, ?, 'A')",
                            (nome, categoria)).lastrowid


def _ligar(conn, categoria, plataforma_id=None, rota_id=None):
    with conn:
        conn.execute("UPDATE extrato_categorias SET plataforma_id = ?, rota_id = ? WHERE nome = ?",
                     (plataforma_id, rota_id, categoria))


def _aporte(conn, pid, mes, aporte_cent, saldo_cent=0):
    with conn:
        conn.execute("INSERT INTO registos_mensais (plataforma_id, mes, saldo_cent, aporte_cent) VALUES (?, ?, ?, ?)",
                     (pid, mes, saldo_cent, aporte_cent))


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    db.init_db(c)
    yield c
    c.close()


@pytest.fixture
def cenario(conn):
    """Plataformas fictícias: A (direta), conta intermédia, X e Y (destinos da rota), crédito, P (sem ligação)."""
    _gravar(conn)
    p = {nome: _plataforma(conn, nome) for nome in ("Corretora A fictícia", "Plataforma X", "Plataforma Y",
                                                    "Plataforma P")}
    p["conta"] = _plataforma(conn, "Conta intermédia fictícia", "transito")
    p["credito"] = _plataforma(conn, "Crédito fictício", "credito")
    rota = ec.criar_rota(conn, "Pela conta A", p["conta"], [p["Plataforma X"], p["Plataforma Y"]])
    _ligar(conn, "Para conta intermédia A", rota_id=rota)
    _ligar(conn, "Corretora A", p["Corretora A fictícia"])
    _ligar(conn, "Corretora B", p["Plataforma Y"])
    _ligar(conn, "Prestação crédito habitação", p["credito"])
    p["rota"] = rota
    return p


# --- rotas ------------------------------------------------------------------------------------------------------

def test_criar_e_editar_rota(conn, cenario):
    (r,) = ec.rotas(conn)
    assert r.nome == "Pela conta A" and r.conta_intermedia == "Conta intermédia fictícia"
    assert {n for _, n in r.destinos} == {"Plataforma X", "Plataforma Y"} and r.n_categorias == 1
    ec.editar_rota(conn, r.id, "  Pela   conta A2 ", None, [cenario["Plataforma X"]])
    r = ec.rota(conn, r.id)
    assert r.nome == "Pela conta A2" and r.conta_intermedia_id is None and r.destino_ids == {cenario["Plataforma X"]}


def test_rota_invalida(conn, cenario):
    with pytest.raises(cl.ErroValidacao) as e:
        ec.criar_rota(conn, "pela CONTA a", None, [])
    assert "nome" in e.value.erros
    with pytest.raises(cl.ErroValidacao) as e:
        ec.criar_rota(conn, "Outra", 999, [cenario["Plataforma Y"]])
    assert "conta" in e.value.erros and "já é destino da rota" in e.value.erros["destinos"]
    with pytest.raises(cl.ErroValidacao) as e:
        ec.criar_rota(conn, "", None, [999])
    assert set(e.value.erros) == {"nome", "destinos"}
    with pytest.raises(LookupError):
        ec.editar_rota(conn, 999, "X", None, [])


def test_rota_com_categorias_nao_se_apaga(conn, cenario):
    with pytest.raises(ValueError, match="ligada a 1 categoria"):
        ec.apagar_rota(conn, cenario["rota"])
    _ligar(conn, "Para conta intermédia A")
    ec.apagar_rota(conn, cenario["rota"])
    assert ec.rotas(conn) == []
    assert conn.execute("SELECT COUNT(*) FROM extrato_rota_destinos").fetchone()[0] == 0


def test_categoria_liga_a_plataforma_ou_a_rota(conn, cenario):
    cid = _cat(conn, "Para conta intermédia B")
    g = conn.execute("SELECT grupo_id FROM extrato_categorias WHERE id = ?", (cid,)).fetchone()[0]
    with pytest.raises(ValueError, match="não às duas"):
        cl.editar_categoria(conn, cid, nome="Para conta intermédia B", grupo_id=g,
                            plataforma_id=cenario["Plataforma P"], rota_id=cenario["rota"], ativa=True)
    with pytest.raises(ValueError, match="Rota inexistente"):
        cl.editar_categoria(conn, cid, nome="Para conta intermédia B", grupo_id=g, plataforma_id=None, rota_id=999,
                            ativa=True)
    cl.editar_categoria(conn, cid, nome="Para conta intermédia B", grupo_id=g, plataforma_id=None,
                        rota_id=cenario["rota"], ativa=True)
    c = cl.categoria(conn, cid)
    assert c.rota_id == cenario["rota"] and c.rota == "Pela conta A" and c.plataforma_id is None


# --- conferência ------------------------------------------------------------------------------------------------

def _linhas(cf):
    return {l.nome: l for l in cf.linhas}


def test_aportes_do_extrato(conn, cenario):
    assert ec.aportes_do_extrato(conn, "2026-10") is None  # sem extrato de setembro
    a = ec.aportes_do_extrato(conn, "2026-11")
    assert a.mes == "2026-10" and a.pendentes == 0
    assert a.a_dividir == (("Pela conta A", 28000, ("Plataforma X", "Plataforma Y")),)  # o extrato só sabe o total
    assert a.por_plataforma == {cenario["Corretora A fictícia"]: 5000, cenario["credito"]: 60000}
    # com um só destino, o total da rota é o aporte dele
    ec.editar_rota(conn, cenario["rota"], "Pela conta A", None, [cenario["Plataforma Y"]])
    a = ec.aportes_do_extrato(conn, "2026-11")
    assert a.a_dividir == () and a.por_plataforma[cenario["Plataforma Y"]] == 28000


def test_aportes_a_zero_so_com_o_mes_completo(conn, cenario, monkeypatch):
    _ligar(conn, "Para conta intermédia B", cenario["Plataforma P"])
    for completos, esperado in ([], None), (["2026-10"], 0):
        monkeypatch.setattr(ec, "meses_completos", lambda c, m=completos: m)
        a = ec.aportes_do_extrato(conn, "2026-11")
        assert a.completo == bool(completos) and a.por_plataforma.get(cenario["Plataforma P"]) == esperado


def test_sem_check_in_seguinte(conn, cenario):
    cf = ec.conferencia(conn, "2026-10")
    assert cf.mes_checkin == "2026-11" and not cf.ha_checkin
    l = _linhas(cf)
    assert l["Pela conta A"].extrato_cent == 30000 - 2000  # o levantamento de Y volta e abate no total da rota
    assert l["Pela conta A"].checkin_cent is None and l["Pela conta A"].diferenca_cent is None
    assert l["Corretora A fictícia"].extrato_cent == 5000 and l["Crédito fictício"].tipo == "credito"
    assert "Plataforma Y" not in l  # conta no total da rota


def test_conferencia_que_bate(conn, cenario):
    _aporte(conn, cenario["Plataforma X"], "2026-11", 18000)
    _aporte(conn, cenario["Plataforma Y"], "2026-11", 10000)
    _aporte(conn, cenario["Corretora A fictícia"], "2026-11", 5000)
    _aporte(conn, cenario["credito"], "2026-11", 60000, -9955000)
    cf = ec.conferencia(conn, "2026-10")
    assert cf.ha_checkin and cf.diferencas == 0
    assert [l.tipo for l in cf.linhas] == ["rota", "plataforma", "credito"]
    assert all(l.diferenca_cent == 0 for l in cf.linhas)
    assert cf.sem_ligacao == ()


def test_conferencia_com_diferencas_e_sem_registo(conn, cenario):
    _aporte(conn, cenario["Plataforma X"], "2026-11", 18000)  # Y sem registo
    _aporte(conn, cenario["Corretora A fictícia"], "2026-11", 7500)
    _aporte(conn, cenario["Plataforma P"], "2026-11", 4000)  # sem ligação ao extrato
    cf = ec.conferencia(conn, "2026-10")
    l = _linhas(cf)
    assert l["Pela conta A"].checkin_cent == 18000 and l["Pela conta A"].diferenca_cent == 10000
    assert l["Pela conta A"].sem_registo == ("Plataforma Y",)
    assert l["Corretora A fictícia"].diferenca_cent == -2500
    assert l["Crédito fictício"].checkin_cent is None and l["Crédito fictício"].sem_registo == ("Crédito fictício",)
    assert cf.diferencas == 2
    assert cf.sem_ligacao == (("Plataforma P", 4000),)


def test_conferencia_nunca_altera_o_check_in(conn, cenario):
    _aporte(conn, cenario["Corretora A fictícia"], "2026-11", 7500)
    antes = conn.execute("SELECT * FROM registos_mensais").fetchall()
    ec.conferencia(conn, "2026-10")
    assert conn.execute("SELECT * FROM registos_mensais").fetchall() == antes


def test_plataforma_ligada_sem_movimento_mas_com_aporte_aparece(conn, cenario):
    _aporte(conn, cenario["Corretora A fictícia"], "2026-12", 5000)
    cf = ec.conferencia(conn, "2026-11")  # novembro sem movimentos de Corretora A
    l = _linhas(cf)
    assert l["Corretora A fictícia"].extrato_cent == 0 and l["Corretora A fictícia"].diferenca_cent == -5000


# --- ecrãs ------------------------------------------------------------------------------------------------------

@pytest.fixture
def cliente(monkeypatch, tmp_path):
    monkeypatch.setenv("PWM_DB", str(tmp_path / "teste.db"))
    monkeypatch.setenv("PWM_BACKUP", str(tmp_path / "backup"))
    with TestClient(app) as c:
        yield c


def _base(funcao):
    conn = db.connect()
    try:
        return funcao(conn)
    finally:
        conn.close()


def test_ecra_rotas_criar_editar_apagar(cliente, tmp_path):
    x, y = _base(lambda c: (_plataforma(c, "Plataforma X"), _plataforma(c, "Plataforma Y")))
    _base(lambda c: _plataforma(c, "Crédito fictício", "credito"))
    r = cliente.get("/extrato/rotas")
    assert r.status_code == 200 and "Nova rota" in r.text and "Plataforma X" in r.text
    assert "Crédito fictício" not in r.text  # créditos não são destino de rotas

    r = cliente.post("/extrato/rotas", data={"nome": "Pela conta A", "conta": "", "destino": [str(x), str(y)]})
    assert r.status_code == 200 and "Rota criada" in r.text
    assert (tmp_path / "backup").exists()
    rota_id = _base(lambda c: c.execute("SELECT id FROM extrato_rotas").fetchone()[0])

    r = cliente.post(f"/extrato/rotas/{rota_id}", data={"nome": "Pela conta A", "destino": [str(x)]})
    assert r.status_code == 200 and "Rota gravada" in r.text
    assert _base(lambda c: ec.rota(c, rota_id).destino_ids) == {x}

    r = cliente.post("/extrato/rotas", data={"nome": "Outra", "destino": [str(x)]})
    assert r.status_code == 422 and "já é destino da rota" in r.text and 'value="Outra"' in r.text
    r = cliente.post("/extrato/rotas", data={"nome": "Outra", "destino": ["abc"]})
    assert r.status_code == 422
    assert cliente.post("/extrato/rotas/999", data={"nome": "X"}).status_code == 404

    r = cliente.post(f"/extrato/rotas/{rota_id}/apagar")
    assert r.status_code == 200 and "Rota apagada" in r.text
    assert cliente.post(f"/extrato/rotas/{rota_id}/apagar").status_code == 404


def test_ecra_categorias_liga_a_rota(cliente):
    rota_id = _base(lambda c: ec.criar_rota(c, "Pela conta A", None, []))
    cid, g = _base(lambda c: c.execute(
        "SELECT id, grupo_id FROM extrato_categorias WHERE nome = 'Para conta intermédia A'").fetchone())
    r = cliente.get("/extrato/categorias")
    assert f'value="r{rota_id}"' in r.text and "Rota Pela conta A" in r.text
    r = cliente.post(f"/extrato/categorias/{cid}", data={
        "nome": "Para conta intermédia A", "grupo": str(g), "plataforma": f"r{rota_id}", "ativa": "1"})
    assert r.status_code == 200
    assert f'value="r{rota_id}" selected' in r.text
    assert _base(lambda c: cl.categoria(c, cid).rota_id) == rota_id
    r = cliente.post(f"/extrato/categorias/{cid}", data={
        "nome": "Para conta intermédia A", "grupo": str(g), "plataforma": "rxx", "ativa": "1"})
    assert r.status_code == 422 and "Rota inexistente" in r.text


def test_ecra_extrato_mostra_a_conferencia(cliente):
    def preparar(conn):
        _gravar(conn)
        pid = _plataforma(conn, "Corretora A fictícia")
        _ligar(conn, "Corretora A", pid)
        _aporte(conn, pid, "2026-11", 7500)
    _base(preparar)
    r = cliente.get("/extrato?mes=2026-10")
    assert "Conferência com o check-in" in r.text and "Corretora A fictícia" in r.text
    assert "−25,00 €" in r.text or "-25,00 €" in r.text
    assert "Causas normais" in r.text and "Ainda não há check-in" not in r.text
