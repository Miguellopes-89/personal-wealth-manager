"""Extrato, fase 3: categorias editáveis, regras e revisão (app/classificacao.py). Dados fictícios."""
from datetime import datetime

import pytest

from app import classificacao as cl
from app import db, extrato
from app.extrato import Extrato, Movimento


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    db.init_db(c)
    yield c
    c.close()


def _gravar(conn, movs, saldo=100000):
    """movs: (data, descrição, montante_cent) por ordem cronológica; devolve os ids pela mesma ordem."""
    lista = []
    for data, desc, montante in movs:
        saldo += montante
        lista.append(Movimento(data, data, desc, montante, saldo))
    extrato.gravar(conn, Extrato("2026-12-08", tuple(lista)))
    return [r[0] for r in conn.execute("SELECT id FROM extrato_movimentos ORDER BY data_operacao, id")]


def _cat(conn, nome, tipo=None):
    sql = ("SELECT c.id FROM extrato_categorias c JOIN extrato_grupos g ON g.id = c.grupo_id WHERE c.nome = ?"
           + (" AND g.tipo = ?" if tipo else ""))
    return conn.execute(sql, (nome, tipo) if tipo else (nome,)).fetchone()[0]


def _grupo(conn, nome, tipo):
    return conn.execute("SELECT id FROM extrato_grupos WHERE nome = ? AND tipo = ?", (nome, tipo)).fetchone()[0]


def _mov(conn, mov_id):
    return conn.execute("SELECT categoria_id, origem, regra_id FROM extrato_movimentos WHERE id = ?",
                        (mov_id,)).fetchone()


MOVS = [
    ("2026-10-01", "Supermercado X Cidade", -5000),
    ("2026-10-04", "12345678 Gg0000000-E00000011", -4000),
    ("2026-10-11", "12345678 Gg0000000-E00000022", -4100),
    ("2026-10-28", "Ordenado de  Empresa A 001", 150000),
    ("2026-10-30", "Transferência para Titular", -2000),
    ("2026-11-02", "Supermercado X Cidade", -3000),
]


# --- Categorias ---------------------------------------------------------------------------------------------------

def test_arvore_tem_os_quatro_tipos_pela_ordem(conn):
    arvore = cl.arvore(conn)
    assert [t for t, _, _ in arvore] == ["receita", "despesa", "poupanca", "interno"]
    despesa = dict((t, g) for t, _, g in arvore)["despesa"]
    assert despesa[0].nome == "Habitação" and despesa[0].categorias[0].nome == "Prestação crédito habitação"


def test_amortizacao_e_protegida_e_fica_fora_das_escolhas(conn):
    amort = cl.categoria(conn, _cat(conn, "Amortização de capital"))
    assert amort.protegida and not amort.escolhivel
    escolhiveis = [c.nome for _, _, gs in cl.arvore(conn, so_escolhiveis=True) for g in gs for c in g.categorias]
    assert "Amortização de capital" not in escolhiveis and "Mercearia" in escolhiveis
    grupos = [g.nome for _, _, gs in cl.arvore(conn, so_escolhiveis=True) for g in gs]
    assert "Dívida" not in grupos  # grupo sem categorias escolhíveis não aparece na lista
    with pytest.raises(ValueError, match="não se altera"):
        cl.editar_categoria(conn, amort.id, nome="Outra", grupo_id=amort.grupo_id, plataforma_id=None, ativa=True)
    with pytest.raises(ValueError, match="não se apaga"):
        cl.apagar_categoria(conn, amort.id)


def test_nome_reservado_recusado_em_poupanca(conn):
    with pytest.raises(ValueError, match="reservado"):
        cl.criar_categoria(conn, _grupo(conn, "Investimento", "poupanca"), "amortizacao  de CAPITAL")
    # noutro tipo é só um nome
    cl.criar_categoria(conn, _grupo(conn, "Outros", "despesa"), "Amortização de capital")


def test_renomear_categoria_generica_para_o_nome_real(conn):
    cid = _cat(conn, "Corretora A")
    c = cl.categoria(conn, cid)
    cl.editar_categoria(conn, cid, nome="  Corretora   Real ", grupo_id=c.grupo_id, plataforma_id=None, ativa=True)
    assert cl.categoria(conn, cid).nome == "Corretora Real"


def test_nome_repetido_no_grupo_sem_contar_acentos_nem_maiusculas(conn):
    g = _grupo(conn, "Utilidades", "despesa")
    with pytest.raises(ValueError, match="Já existe"):
        cl.criar_categoria(conn, g, "GAS")
    with pytest.raises(ValueError, match="Indique"):
        cl.criar_categoria(conn, g, "   ")
    with pytest.raises(ValueError, match="máximo"):
        cl.criar_categoria(conn, g, "x" * 41)
    # o mesmo nome noutro grupo é aceite
    cl.criar_categoria(conn, _grupo(conn, "Outros", "despesa"), "Gás")


def test_ligar_plataforma_e_mudar_de_grupo(conn):
    pid = conn.execute(
        "INSERT INTO plataformas (nome, categoria, titular) VALUES ('Crédito fictício', 'credito', 'Conjunto')"
    ).lastrowid
    conn.commit()
    cid = _cat(conn, "Prestação crédito habitação")
    outros = _grupo(conn, "Outros", "despesa")
    cl.editar_categoria(conn, cid, nome="Prestação casa", grupo_id=outros, plataforma_id=pid, ativa=True)
    c = cl.categoria(conn, cid)
    assert (c.grupo_id, c.plataforma_id, c.plataforma) == (outros, pid, "Crédito fictício")
    assert c.ordem == 2  # foi para o fim do grupo novo
    with pytest.raises(ValueError, match="Plataforma inexistente"):
        cl.editar_categoria(conn, cid, nome="Prestação casa", grupo_id=outros, plataforma_id=999, ativa=True)


def test_categoria_em_uso_nao_se_apaga_mas_desativa(conn):
    ids = _gravar(conn, MOVS)
    cid = _cat(conn, "Mercearia")
    cl.classificar(conn, {ids[0]: cid}, {})
    with pytest.raises(ValueError, match="desative-a"):
        cl.apagar_categoria(conn, cid)
    c = cl.categoria(conn, cid)
    cl.editar_categoria(conn, cid, nome=c.nome, grupo_id=c.grupo_id, plataforma_id=None, ativa=False)
    c = cl.categoria(conn, cid)
    assert not c.ativa and not c.escolhivel and c.n_movimentos == 1
    assert _mov(conn, ids[0])["categoria_id"] == cid  # o movimento fica como estava
    # categoria sem uso apaga-se
    livre = _cat(conn, "Takeaway/entregas")
    cl.apagar_categoria(conn, livre)
    with pytest.raises(LookupError):
        cl.categoria(conn, livre)


def test_grupos_criar_renomear_mover_e_apagar(conn):
    gid = cl.criar_grupo(conn, "despesa", "Animais")
    with pytest.raises(ValueError, match="Já existe"):
        cl.criar_grupo(conn, "despesa", "animais")
    cl.criar_grupo(conn, "receita", "Animais")  # outro tipo: aceite
    with pytest.raises(ValueError, match="Tipo"):
        cl.criar_grupo(conn, "outro", "X")
    cl.renomear_grupo(conn, gid, "Animais de estimação")
    despesas = lambda: [g.nome for t, _, gs in cl.arvore(conn) if t == "despesa" for g in gs]  # noqa: E731
    assert despesas()[-1] == "Animais de estimação"
    cl.mover_grupo(conn, gid, -1)
    assert despesas()[-2:] == ["Animais de estimação", "Outros"]
    cl.mover_grupo(conn, _grupo(conn, "Habitação", "despesa"), -1)  # já é o primeiro: nada muda
    assert despesas()[0] == "Habitação"
    cl.criar_categoria(conn, gid, "Veterinário")
    with pytest.raises(ValueError, match="tem 1 categoria"):
        cl.apagar_grupo(conn, gid)
    cl.apagar_categoria(conn, _cat(conn, "Veterinário"))
    cl.apagar_grupo(conn, gid)
    assert "Animais de estimação" not in despesas()


def test_mover_categoria_dentro_do_grupo(conn):
    g = _grupo(conn, "Utilidades", "despesa")
    nomes = lambda: [c.nome for c in cl.categorias(conn) if c.grupo_id == g]  # noqa: E731
    cl.mover_categoria(conn, _cat(conn, "Água"), -1)
    assert nomes() == ["Luz", "Água", "Gás", "Net+TV+telemóveis"]
    cl.mover_categoria(conn, _cat(conn, "Net+TV+telemóveis"), 1)  # já é a última
    assert nomes()[-1] == "Net+TV+telemóveis"


# --- Regras -------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("descricao, esperado", [
    ("12345678 Gg0000000-E00000000", "gg0000000-e"),
    ("Credito Habitacao Geral (65/480)", "credito habitacao geral"),
    ("Ordenado de  Empresa A 001", "ordenado de empresa a"),
    ("Compra *1234 Loja Z Cidade", "compra *1234 loja z cidade"),
    ("Farmácia Y", "farmacia y"),
    ("Sgf", "sgf"),
    ("12345678", "12345678"),  # nada sobra: fica o descritivo inteiro
    ("Ab123 C4567 C8910", "ab123 c4567 c"),
])
def test_propor_padrao(descricao, esperado):
    padrao = cl.propor_padrao(descricao)
    assert padrao == esperado
    assert padrao in extrato.normalizar(descricao)  # a regra apanha sempre o movimento de onde nasceu


@pytest.mark.parametrize("descricao, propor", [
    ("Transferência para Titular", False), ("Transferencia", False), ("Trf. MB WAY para X", False),
    ("Levantamento Cidade", False), ("Depósito Cidade", False), ("Supermercado X", True),
])
def test_transferencias_e_numerario_sem_regra_por_defeito(descricao, propor):
    assert cl.propor_regra_por_defeito(descricao) is propor


def test_regra_nova_classifica_pendentes_e_nao_toca_nos_manuais(conn):
    ids = _gravar(conn, MOVS)
    restaurantes = _cat(conn, "Restaurantes e cafés")
    cl.classificar(conn, {ids[5]: restaurantes}, {})  # manual (de propósito "errado")
    rid, n = cl.criar_regra(conn, "SUPERMERCADO x", None, None, _cat(conn, "Mercearia"))
    assert n == 1
    assert dict(_mov(conn, ids[0])) == {"categoria_id": _cat(conn, "Mercearia"), "origem": "regra", "regra_id": rid}
    assert dict(_mov(conn, ids[5])) == {"categoria_id": restaurantes, "origem": "manual", "regra_id": None}
    r = cl.regras(conn)[0]
    assert (r.padrao, r.vezes_aplicada, r.n_movimentos) == ("supermercado x", 1, 1)


def test_sinal_e_montante(conn):
    ids = _gravar(conn, [
        ("2026-10-01", "Transferencia", -10000),
        ("2026-10-02", "Transferencia", -2000),
        ("2026-10-03", "Transferencia", 5000),
    ])
    cl.criar_regra(conn, "transferencia", "saida", -10000, _cat(conn, "Para conta intermédia A"))
    assert [_mov(conn, i)["categoria_id"] is not None for i in ids] == [True, False, False]
    cl.criar_regra(conn, "transferencia", "entrada", None, _cat(conn, "Transferências recebidas"))
    assert [_mov(conn, i)["categoria_id"] is not None for i in ids] == [True, False, True]


def test_prioridade_montante_depois_padrao_mais_longo_depois_mais_recente(conn):
    ids = _gravar(conn, [("2026-10-01", "Sgf Ppr Fundo", -5000), ("2026-10-02", "Sgf Ppr Fundo", -6000)])
    a = _cat(conn, "PPR A")
    b = _cat(conn, "PPR B")
    curta = _cat(conn, "Outras despesas")
    with conn:  # regras criadas sem aplicar, para testar só a ordem
        for padrao, sinal, montante, cat, quando in [
            ("sgf", None, None, curta, "2026-12-01 10:00:00"),
            ("sgf ppr", None, None, a, "2026-12-01 09:00:00"),
            ("sgf", "saida", -6000, b, "2026-11-01 09:00:00"),
        ]:
            cl._criar_regra(conn, padrao, sinal, montante, cat, datetime.fromisoformat(quando))
    assert [r.padrao for r in cl.regras(conn)] == ["sgf", "sgf ppr", "sgf"]
    assert cl.aplicar_regras(conn) == 2
    assert _mov(conn, ids[0])["categoria_id"] == a  # padrão mais longo ganha à regra mais recente
    assert _mov(conn, ids[1])["categoria_id"] == b  # com montante ganha a todas


def test_mais_recente_desempata(conn):
    ids = _gravar(conn, [("2026-10-01", "Loja Z", -100)])
    with conn:
        cl._criar_regra(conn, "loja", None, None, _cat(conn, "Vestuário"), datetime(2026, 12, 1))
        cl._criar_regra(conn, "loja", "saida", None, _cat(conn, "Compras online"), datetime(2026, 12, 2))
    cl.aplicar_regras(conn)
    assert _mov(conn, ids[0])["categoria_id"] == _cat(conn, "Compras online")


def test_validacao_das_regras(conn):
    mercearia = _cat(conn, "Mercearia")
    with pytest.raises(cl.ErroValidacao) as exc:
        cl.criar_regra(conn, "ab", None, None, None)
    assert set(exc.value.erros) == {"padrao", "categoria"}
    with pytest.raises(cl.ErroValidacao) as exc:
        cl.criar_regra(conn, "loja", None, -500, mercearia)
    assert "sinal" in exc.value.erros
    with pytest.raises(cl.ErroValidacao) as exc:
        cl.criar_regra(conn, "loja", "saida", None, _cat(conn, "Amortização de capital"))
    assert "protegida" in exc.value.erros["categoria"]
    cl.criar_regra(conn, "loja", "saida", None, mercearia)
    with pytest.raises(cl.ErroValidacao, match="regra igual"):
        cl.criar_regra(conn, "LOJA", "saida", None, _cat(conn, "Vestuário"))
    cl.criar_regra(conn, "loja", None, None, _cat(conn, "Vestuário"))  # sem sinal já é outra regra


def test_ler_regra_do_formulario():
    padrao, sinal, montante, cat, erros = cl.ler_regra(
        {"padrao": " Supermercado  X ", "sinal": "saida", "montante": "50,00", "categoria": "7"})
    assert (padrao, sinal, montante, cat, erros) == ("supermercado x", "saida", -5000, 7, {})
    *_, erros = cl.ler_regra({"padrao": "x", "montante": "abc"})
    assert "montante" in erros
    assert cl.ler_regra({"padrao": "abc", "sinal": "entrada", "montante": "-3"})[2] == 300


def test_editar_regra_reclassifica_os_movimentos_dela(conn):
    ids = _gravar(conn, MOVS)
    mercearia, restaurantes = _cat(conn, "Mercearia"), _cat(conn, "Restaurantes e cafés")
    rid, n = cl.criar_regra(conn, "supermercado", None, None, mercearia)
    assert n == 2
    cl.editar_regra(conn, rid, "supermercado", None, None, restaurantes)
    assert {_mov(conn, i)["categoria_id"] for i in (ids[0], ids[5])} == {restaurantes}
    # padrão que já não serve: os movimentos voltam a por classificar
    cl.editar_regra(conn, rid, "hipermercado", None, None, restaurantes)
    assert _mov(conn, ids[0])["categoria_id"] is None
    with pytest.raises(LookupError):
        cl.editar_regra(conn, 999, "abc", None, None, restaurantes)


def test_apagar_regra_devolve_os_movimentos_dela_e_tenta_as_outras(conn):
    ids = _gravar(conn, MOVS)
    mercearia, outras = _cat(conn, "Mercearia"), _cat(conn, "Outras despesas")
    manual = _cat(conn, "Restaurantes e cafés")
    cl.classificar(conn, {ids[5]: manual}, {})
    rid, _ = cl.criar_regra(conn, "supermercado x", None, None, mercearia)
    with conn:
        cl._criar_regra(conn, "super", None, None, outras, None)  # mais curta: perde enquanto a outra existir
    pendentes = cl.apagar_regra(conn, rid)
    assert _mov(conn, ids[0])["categoria_id"] == outras  # apanhado pela outra regra
    assert _mov(conn, ids[5])["origem"] == "manual"  # manual nunca muda
    assert pendentes == 4
    with pytest.raises(LookupError):
        cl.apagar_regra(conn, rid)


def test_regras_de_categoria_inativa_nao_se_aplicam(conn):
    ids = _gravar(conn, MOVS)
    cid = _cat(conn, "Mercearia")
    with conn:
        cl._criar_regra(conn, "supermercado", None, None, cid, None)
    c = cl.categoria(conn, cid)
    cl.editar_categoria(conn, cid, nome=c.nome, grupo_id=c.grupo_id, plataforma_id=None, ativa=False)
    assert cl.aplicar_regras(conn) == 0
    assert _mov(conn, ids[0])["categoria_id"] is None


# --- Revisão ------------------------------------------------------------------------------------------------------

def test_meses_e_mes_a_rever(conn):
    assert cl.meses(conn) == [] and cl.mes_a_rever(conn) is None
    ids = _gravar(conn, MOVS)
    assert cl.meses(conn) == [cl.Mes("2026-11", 1, 1), cl.Mes("2026-10", 5, 5)]
    assert cl.mes_a_rever(conn) == "2026-10"  # o mais antigo com pendentes
    cl.classificar(conn, {i: _cat(conn, "Outras despesas") for i in ids[:5]}, {})
    assert cl.mes_a_rever(conn) == "2026-11"
    cl.classificar(conn, {ids[5]: _cat(conn, "Mercearia")}, {})
    assert cl.mes_a_rever(conn) == "2026-11"  # sem pendentes: o mais recente
    assert len(cl.movimentos(conn, "2026-10")) == 0 and len(cl.movimentos(conn, "2026-10", False)) == 5


def test_revisao_com_regra_classifica_os_parecidos(conn):
    ids = _gravar(conn, MOVS)
    p2p = _cat(conn, "Plataforma P2P")
    r = cl.classificar(conn, {ids[1]: p2p}, {ids[1]: cl.PedidoRegra(cl.propor_padrao(MOVS[1][1]), False)})
    assert r == cl.ResultadoRevisao(manuais=1, regras_criadas=1, por_regra=1, desfeitos=0)
    assert dict(_mov(conn, ids[1]))["origem"] == "manual"
    m = _mov(conn, ids[2])
    assert (m["categoria_id"], m["origem"]) == (p2p, "regra")
    regra = cl.regras(conn)[0]
    assert (regra.padrao, regra.sinal, regra.montante_cent) == ("gg0000000-e", "saida", None)


def test_revisao_regra_so_com_o_montante(conn):
    ids = _gravar(conn, MOVS)
    cid = _cat(conn, "Plataforma P2P")
    cl.classificar(conn, {ids[1]: cid}, {ids[1]: cl.PedidoRegra("gg0000000-e", True)})
    assert _mov(conn, ids[2])["categoria_id"] is None  # outro montante
    assert cl.regras(conn)[0].montante_cent == -4000


def test_revisao_tudo_ou_nada(conn):
    ids = _gravar(conn, MOVS)
    with pytest.raises(cl.ErroValidacao) as exc:
        cl.classificar(conn, {ids[0]: _cat(conn, "Mercearia"), ids[3]: 99999,
                              ids[2]: _cat(conn, "Amortização de capital")},
                       {ids[1]: cl.PedidoRegra("gg", False), ids[4]: cl.PedidoRegra("outra coisa", False)})
    # ids[1]: pedido de regra sem categoria escolhida é ignorado (a caixa vem marcada por defeito)
    assert set(exc.value.erros) == {str(ids[3]), str(ids[2])}
    assert conn.execute("SELECT COUNT(*) FROM extrato_movimentos WHERE categoria_id IS NOT NULL").fetchone()[0] == 0
    assert cl.regras(conn) == []


def test_revisao_parcial_com_regras_marcadas_nas_linhas_por_classificar(conn):
    ids = _gravar(conn, MOVS)
    r = cl.classificar(conn, {ids[0]: _cat(conn, "Mercearia")},
                       {i: cl.PedidoRegra(cl.propor_padrao(d), False) for i, (_, d, _) in zip(ids, MOVS)})
    assert r.regras_criadas == 1 and [x.padrao for x in cl.regras(conn)] == ["supermercado x cidade"]
    assert r.por_regra == 1  # o supermercado de novembro


def test_revisao_padrao_tem_de_estar_no_descritivo(conn):
    ids = _gravar(conn, MOVS)
    with pytest.raises(cl.ErroValidacao, match="aparecer no descritivo"):
        cl.classificar(conn, {ids[0]: _cat(conn, "Mercearia")}, {ids[0]: cl.PedidoRegra("hipermercado", False)})


def test_revisao_duas_linhas_com_a_mesma_regra_criam_uma(conn):
    ids = _gravar(conn, MOVS)
    cid = _cat(conn, "Mercearia")
    r = cl.classificar(conn, {ids[0]: cid, ids[5]: cid},
                       {ids[0]: cl.PedidoRegra("supermercado x", False), ids[5]: cl.PedidoRegra("Supermercado X", False)})
    assert r.regras_criadas == 1 and len(cl.regras(conn)) == 1


def test_revisao_corrigir_e_desfazer(conn):
    ids = _gravar(conn, MOVS)
    mercearia, outras = _cat(conn, "Mercearia"), _cat(conn, "Outras despesas")
    cl.criar_regra(conn, "supermercado x", None, None, mercearia)
    # corrigir à mão um movimento da regra: passa a manual
    cl.classificar(conn, {ids[0]: outras}, {})
    assert dict(_mov(conn, ids[0])) == {"categoria_id": outras, "origem": "manual", "regra_id": None}
    # voltar a por classificar: a regra não o apanha logo a seguir, mesmo que se crie outra regra na mesma revisão
    r = cl.classificar(conn, {ids[0]: None, ids[3]: _cat(conn, "Salário 1")},
                       {ids[3]: cl.PedidoRegra("ordenado de empresa a", False)})
    assert r.desfeitos == 1 and _mov(conn, ids[0])["categoria_id"] is None
    # mas no próximo extrato carregado as regras tentam outra vez
    assert cl.aplicar_regras(conn) == 1


def test_soma_das_categorias_igual_a_soma_dos_movimentos(conn):
    """Nenhum cêntimo perdido: classificados por tipo + pendentes = total do mês."""
    ids = _gravar(conn, MOVS)
    cl.criar_regra(conn, "supermercado", None, None, _cat(conn, "Mercearia"))
    cl.classificar(conn, {ids[3]: _cat(conn, "Salário 1")}, {})
    total = conn.execute("SELECT SUM(montante_cent) FROM extrato_movimentos").fetchone()[0]
    por_tipo = conn.execute(
        "SELECT COALESCE(g.tipo, 'pendente'), SUM(m.montante_cent) FROM extrato_movimentos m "
        "LEFT JOIN extrato_categorias c ON c.id = m.categoria_id LEFT JOIN extrato_grupos g ON g.id = c.grupo_id "
        "GROUP BY 1").fetchall()
    assert sum(v for _, v in por_tipo) == total
    assert dict(por_tipo)["despesa"] == -8000


def test_foreign_keys_e_integridade_depois_de_tudo(conn):
    ids = _gravar(conn, MOVS)
    rid, _ = cl.criar_regra(conn, "supermercado", None, None, _cat(conn, "Mercearia"))
    cl.classificar(conn, {ids[1]: _cat(conn, "PPR A")}, {ids[1]: cl.PedidoRegra("gg0000000-e", False)})
    cl.apagar_regra(conn, rid)
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
