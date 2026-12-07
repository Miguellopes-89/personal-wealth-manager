"""IPS mínimo e alocação por classe de ativo (v9). Valores fictícios."""
from datetime import date
from fractions import Fraction

import pytest

from app import db, ips


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    db.init_db(c)
    c.executescript(
        """
        INSERT INTO plataformas (id, nome, categoria, titular, ordem) VALUES
            (1, 'Conta Exemplo', 'conta_corrente', 'Ana', 1),
            (2, 'Corretora Exemplo', 'investimento', 'Rui', 2),
            (3, 'P2P Exemplo', 'p2p', 'Ana', 3),
            (4, 'Crédito Exemplo', 'credito', 'Ana', 4),
            (5, 'Casa Exemplo', 'imovel', 'Ana', 5),
            (6, 'Reforma Exemplo', 'reforma', 'Rui', 6);
        INSERT INTO registos_mensais (plataforma_id, mes, saldo_cent, aporte_cent) VALUES
            (1, '2026-10', 100000, 0), (2, '2026-10', 300000, 0), (3, '2026-10', 100000, 0),
            (4, '2026-10', -5000000, 0), (5, '2026-10', 9000000, 0), (6, '2026-10', 0, 0);
        """
    )
    c.commit()
    yield c
    c.close()


@pytest.mark.parametrize("texto,peso", [("45", 4500), ("12,5", 1250), ("0", 0), ("100", 10000), ("0,01", 1)])
def test_percentagem_em_centesimas_de_ponto(texto, peso):
    assert ips.pct_para_peso(texto) == peso


@pytest.mark.parametrize("mau", ["100,01", "-1", "abc", ""])
def test_percentagem_invalida(mau):
    with pytest.raises(ValueError):
        ips.pct_para_peso(mau)


@pytest.mark.parametrize("peso,texto", [(4500, "45"), (1250, "12,5"), (1, "0,01"), (None, "")])
def test_peso_para_texto(peso, texto):
    assert ips.peso_para_texto(peso) == texto


def test_dividir_nao_perde_centimos():
    partes = ips.dividir(1001, {"acoes": 3333, "obrigacoes": 3333, "ouro": 3334})
    assert sum(partes.values()) == 1001
    assert partes == {"acoes": 334, "obrigacoes": 333, "ouro": 334}  # o cêntimo que sobra vai ao maior resto
    assert ips.dividir(100, {"acoes": 10000}) == {"acoes": 100}


def test_classe_por_defeito_da_categoria():
    assert ips.composicao_efetiva("conta_corrente", None) == ({"liquidez": 10000}, True)
    assert ips.composicao_efetiva("emergencia", None) == ({"liquidez": 10000}, True)
    assert ips.composicao_efetiva("poupanca", None) == ({"obrigacoes": 10000}, True)
    assert ips.composicao_efetiva("investimento", None) == ({ips.POR_CLASSIFICAR: 10000}, True)
    assert ips.composicao_efetiva("investimento", {"acoes": 10000}) == ({"acoes": 10000}, False)


def test_alocacao_sem_composicao_escrita(conn):
    a = ips.alocacao(conn, ips.saldos_atuais(conn))
    valores = {l.classe: l.valor_cent for l in a.linhas}
    # créditos, casa e saldo 0 ficam de fora; investimento sem composição fica por classificar
    assert valores == {"liquidez": 100000, "p2p": 100000, ips.POR_CLASSIFICAR: 300000}
    assert a.total_cent == 500000 and a.por_classificar_cent == 300000 and not a.tem_alvos
    assert [l.classe for l in a.linhas][-1] == ips.POR_CLASSIFICAR  # por classificar no fim


def test_alocacao_com_composicao_e_alvos(conn):
    ips.definir_composicao(conn, 2, {"acoes": 8000, "ouro": 2000})
    ips.definir_alvos(conn, {"acoes": ips.Alvo(5000, 500), "liquidez": ips.Alvo(3000, None), "ouro": ips.Alvo(2000, 1000)})
    a = ips.alocacao(conn, ips.saldos_atuais(conn))
    linhas = {l.classe: l for l in a.linhas}
    assert linhas["acoes"].valor_cent == 240000 and linhas["ouro"].valor_cent == 60000
    assert linhas["acoes"].fracao == Fraction(240000, 500000)  # 48 %
    assert linhas["acoes"].estado == "dentro"  # 48 % com alvo 50 ± 5
    assert linhas["ouro"].estado == "dentro"  # 12 % com alvo 20 ± 10 (no limite: 8 p.p. abaixo)
    assert linhas["liquidez"].estado is None and linhas["liquidez"].diferenca_pp == pytest.approx(-10)
    assert linhas["p2p"].alvo is None and linhas["p2p"].estado is None
    assert a.por_classificar_cent == 0 and a.tem_alvos and a.fora_da_banda == ()


def test_classe_com_alvo_aparece_a_zero_e_fora_da_banda(conn):
    ips.definir_alvos(conn, {"obrigacoes": ips.Alvo(2000, 500), "liquidez": ips.Alvo(8000, 500)})
    a = ips.alocacao(conn, ips.saldos_atuais(conn))
    linhas = {l.classe: l for l in a.linhas}
    assert linhas["obrigacoes"].valor_cent == 0 and linhas["obrigacoes"].estado == "abaixo"
    assert linhas["liquidez"].estado == "abaixo"  # 20 % com alvo 80 ± 5
    assert {l.classe for l in a.fora_da_banda} == {"obrigacoes", "liquidez"}


def test_banda_e_inclusiva_e_exata():
    linha = ips.LinhaClasse("acoes", "Ações", "#000000", 55, Fraction(55, 100), ips.Alvo(5000, 500))
    assert linha.estado == "dentro"  # exatamente no limite
    linha = ips.LinhaClasse("acoes", "Ações", "#000000", 5501, Fraction(5501, 10000), ips.Alvo(5000, 500))
    assert linha.estado == "acima"


def test_validar_composicao():
    assert ips.validar_composicao({"acoes": "80", "ouro": "20"}) == ({"acoes": 8000, "ouro": 2000}, {})
    assert ips.validar_composicao({}) == ({}, {})  # tudo em branco: volta ao defeito
    assert ips.validar_composicao({"acoes": "100", "ouro": "0"}) == ({"acoes": 10000}, {})  # 0 não se guarda
    _, erros = ips.validar_composicao({"acoes": "80", "ouro": "19"})
    assert "99 %" in erros["_soma"]
    _, erros = ips.validar_composicao({"acoes": "abc"})
    assert "acoes" in erros
    _, erros = ips.validar_composicao({"acoes": "120"})
    assert "acoes" in erros


def test_definir_composicao_substitui_e_volta_ao_defeito(conn):
    ips.definir_composicao(conn, 2, {"acoes": 10000})
    ips.definir_composicao(conn, 2, {"acoes": 6000, "obrigacoes": 4000})
    assert ips.composicao_escrita(conn) == {2: {"acoes": 6000, "obrigacoes": 4000}}
    ips.definir_composicao(conn, 2, {})
    assert ips.composicao_escrita(conn) == {}
    with pytest.raises(ValueError):
        ips.definir_composicao(conn, 2, {"acoes": 9000})
    with pytest.raises(ValueError):
        ips.definir_composicao(conn, 2, {"imobiliario": 10000})


def test_validar_alvos():
    alvos, erros = ips.validar_alvos({"alvo_acoes": "60", "margem_acoes": "5", "alvo_liquidez": "40"})
    assert erros == {} and alvos == {"acoes": ips.Alvo(6000, 500), "liquidez": ips.Alvo(4000, None)}
    assert ips.validar_alvos({}) == ({}, {})
    _, erros = ips.validar_alvos({"alvo_acoes": "60"})
    assert "60 %" in erros["_soma"]
    _, erros = ips.validar_alvos({"alvo_acoes": "100", "margem_ouro": "5"})
    assert erros["margem_ouro"] == "Escreve também o alvo"
    _, erros = ips.validar_alvos({"alvo_acoes": "x"})
    assert "alvo_acoes" in erros


def test_definir_alvos_recusa_soma_errada(conn):
    with pytest.raises(ValueError):
        ips.definir_alvos(conn, {"acoes": ips.Alvo(9000, None)})
    ips.definir_alvos(conn, {"acoes": ips.Alvo(10000, None)})
    ips.definir_alvos(conn, {})
    assert ips.alvos(conn) == {}


def test_textos_e_data_de_revisao(conn):
    valores, erros = ips.validar_textos({"objetivos": "  Exemplo de objetivo\r\nsegunda linha ", "risco": ""})
    assert erros == {} and valores["objetivos"] == "Exemplo de objetivo\nsegunda linha"
    ips.definir_textos(conn, valores, date(2026, 12, 7))
    assert ips.textos(conn) == {"objetivos": "Exemplo de objetivo\nsegunda linha", "revisto_em": "2026-12-07"}
    assert ips.revisto_em(conn) == date(2026, 12, 7)
    ips.definir_textos(conn, {"objetivos": ""}, date(2026, 12, 8))  # em branco apaga
    assert ips.textos(conn) == {"revisto_em": "2026-12-08"}
    _, erros = ips.validar_textos({"regras": "x" * (ips.LIMITE_TEXTO + 1)})
    assert "regras" in erros


def test_composicao_apaga_se_com_a_plataforma(conn):
    conn.execute("INSERT INTO plataformas (id, nome, categoria, titular) VALUES (9, 'Nova Exemplo', 'investimento', 'Ana')")
    ips.definir_composicao(conn, 9, {"acoes": 10000})
    with conn:
        conn.execute("DELETE FROM plataformas WHERE id = 9")
    assert ips.composicao_escrita(conn) == {}
