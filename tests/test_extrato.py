"""Fase 1 do extrato da Conta Principal: leitura e interpretação do ficheiro do banco. Dados fictícios."""
from pathlib import Path

import pytest

from app import extrato
from app.extrato import ErroExtrato, interpretar

FICHEIRO_FICTICIO = Path(__file__).parent / "dados" / "extrato_ficticio.xls"
TITULAR = "Titular Ficticio Exemplo"
CABECALHO = ["Data Operação", "Data valor", "Descrição", "Montante( EUR )", "Saldo Contabilístico( EUR )"]


def _linhas(movimentos, *, topo=None, cabecalho=None):
    """Monta as linhas de uma folha como o xlrd as devolve. `movimentos` vêm já do mais recente para o mais antigo."""
    if topo is None:
        topo = [
            ["Terça-feira, 8 de Dezembro de 2026", "", "", "", ""],
            [TITULAR, "", "", "", ""],
            ["", "", "", "", ""],
            ["Saldos e movimentos", "", "", "", ""],
            ["Listagem de Movimentos", "", "", "", ""],
            ["", "", "", "", ""],
        ]
    return topo + [list(cabecalho or CABECALHO)] + [list(m) for m in movimentos]


# Saldo antes do primeiro: 500,00. Do mais recente para o mais antigo.
MOVS = [
    ["04-11-2026", "04-11-2026", "Farmacia Y", -7.3, 1462.6],
    ["03-11-2026", "01-11-2026", "Depósito Local", 20.0, 1469.9],
    ["02-11-2026", "02-11-2026", "Ordenado de Empresa A", 1000.0, 1449.9],
    ["01-11-2026", "01-11-2026", "Supermercado X Cidade", -50.1, 449.9],
]


# --- interpretar: casos normais -------------------------------------------------------------------------------

def test_interpreta_movimentos_por_ordem_cronologica():
    e = interpretar(_linhas(MOVS))
    assert [m.descricao for m in e.movimentos] == [
        "Supermercado X Cidade", "Ordenado de Empresa A", "Depósito Local", "Farmacia Y",
    ]
    primeiro = e.movimentos[0]
    assert primeiro.data_operacao == "2026-11-01"
    assert primeiro.montante_cent == -5010
    assert primeiro.saldo_cent == 44990


def test_datas_operacao_e_valor_podem_diferir():
    deposito = interpretar(_linhas(MOVS)).movimentos[2]
    assert (deposito.data_operacao, deposito.data_valor) == ("2026-11-03", "2026-11-01")


def test_periodo_saldos_e_data_de_geracao():
    e = interpretar(_linhas(MOVS))
    assert e.data_geracao == "2026-12-08"
    assert (e.data_min, e.data_max) == ("2026-11-01", "2026-11-04")
    assert e.saldo_inicial_cent == 50000
    assert e.saldo_final_cent == 146260


def test_mes_e_o_da_data_operacao():
    mov = ["31-10-2026", "02-11-2026", "Ordenado de Empresa A", 1000.0, 1000.0]
    assert interpretar(_linhas([mov])).movimentos[0].mes == "2026-10"


@pytest.mark.parametrize(
    "valor, cent",
    [
        (0.1, 10), (0.29, 29), (1.005, 101), (-0.01, -1), (1234.56, 123456),
        (-410.55, -41055), (1e-05, 0), (100, 10000), (2.675, 268), (19.99, 1999),
    ],
)
def test_conversao_para_centimos_sem_erros_de_float(valor, cent):
    """Pelo repr: 2.675 em float é 2.67499999..., mas o banco escreveu 2,675 (seria 2,68)."""
    mov = ["01-11-2026", "01-11-2026", "X", valor, valor]
    assert interpretar(_linhas([mov])).movimentos[0].montante_cent == cent


def test_saldo_corrido_com_centimos_que_em_float_nao_somam_certo():
    # 0,1 + 0,2 em float dá 0,30000000000000004; em cêntimos bate.
    movs = [
        ["02-11-2026", "02-11-2026", "B", 0.2, 0.3],
        ["01-11-2026", "01-11-2026", "A", 0.1, 0.1],
    ]
    assert interpretar(_linhas(movs)).saldo_final_cent == 30


def test_cabecalho_encontrado_noutra_linha_e_sem_acentos():
    topo = [["Terça-feira, 8 de Dezembro de 2026", "", "", "", ""], ["", "", "", "", ""]]
    cab = ["DATA OPERACAO", "data valor", "Descricao", "Montante(EUR)", "Saldo  Contabilistico ( EUR )"]
    e = interpretar(_linhas(MOVS, topo=topo, cabecalho=cab))
    assert len(e.movimentos) == 4


def test_linhas_vazias_e_colunas_vazias_a_mais_sao_ignoradas():
    movs = [m + ["", ""] for m in MOVS[:2]] + [["", "", "", "", ""]] + MOVS[2:] + [[""] * 5, []]
    linhas = _linhas(movs)
    linhas[6] = linhas[6] + ["", ""]  # cabeçalho com células vazias à direita
    assert len(interpretar(linhas).movimentos) == 4


def test_descritivo_numerico_volta_a_texto_e_espacos_mantidos():
    movs = [
        ["02-11-2026", "02-11-2026", "Ordenado de  Empresa A  0001", 10.0, 9.0],
        ["01-11-2026", "01-11-2026", 12345678.0, -1.0, -1.0],
    ]
    e = interpretar(_linhas(movs))
    assert e.movimentos[0].descricao == "12345678"
    assert e.movimentos[1].descricao == "Ordenado de  Empresa A  0001"


def test_montantes_inteiros_do_excel_sao_aceites():
    mov = ["01-11-2026", "01-11-2026", "X", 5, 5]
    assert interpretar(_linhas([mov])).movimentos[0].montante_cent == 500


# --- data de geração -----------------------------------------------------------------------------------------

@pytest.mark.parametrize(
    "texto, esperado",
    [
        ("Terça-feira, 8 de Dezembro de 2026", "2026-12-08"),
        ("Domingo, 01 de março de 2026", "2026-03-01"),
        ("sábado, 31 de Outubro de 2026", "2026-10-31"),
        ("Saldos e movimentos", None),
        ("Quinta-feira, 31 de Fevereiro de 2026", None),
        ("Quinta-feira, 3 de Brumário de 2026", None),
    ],
)
def test_data_de_geracao(texto, esperado):
    topo = [[texto, "", "", "", ""], [TITULAR, "", "", "", ""]]
    assert interpretar(_linhas(MOVS, topo=topo)).data_geracao == esperado


def test_data_de_geracao_nunca_vem_da_linha_do_titular():
    # Mesmo que a linha 2 tivesse uma data por extenso, só a linha 1 conta.
    topo = [["", "", "", "", ""], ["Titular, 5 de Maio de 2020", "", "", "", ""]]
    assert interpretar(_linhas(MOVS, topo=topo)).data_geracao is None


# --- interpretar: recusas -------------------------------------------------------------------------------------

def test_sem_cabecalho_recusa():
    with pytest.raises(ErroExtrato, match="cabeçalho"):
        interpretar([["Terça-feira, 8 de Dezembro de 2026"], ["Outra coisa", "x"]])


@pytest.mark.parametrize(
    "cab",
    [
        ["Data Operação", "Data valor", "Descrição", "Montante( EUR )"],
        ["Data Operação", "Data valor", "Montante( EUR )", "Descrição", "Saldo Contabilístico( EUR )"],
        ["Data Operação", "Data valor", "Descrição", "Montante( USD )", "Saldo Contabilístico( EUR )"],
        CABECALHO + ["Categoria"],
    ],
)
def test_colunas_diferentes_recusa(cab):
    with pytest.raises(ErroExtrato, match="colunas"):
        interpretar(_linhas(MOVS, cabecalho=cab))


@pytest.mark.parametrize("data", ["2026-11-01", "1-11-2026", "31-11-2026", "", 46327.0, None])
def test_data_invalida_recusa(data):
    movs = [list(m) for m in MOVS]
    movs[1][0] = data
    with pytest.raises(ErroExtrato, match="Linha 9: Data Operação inválida"):
        interpretar(_linhas(movs))


def test_data_valor_invalida_recusa():
    movs = [list(m) for m in MOVS]
    movs[0][1] = "32-11-2026"
    with pytest.raises(ErroExtrato, match="Linha 8: Data valor inválida"):
        interpretar(_linhas(movs))


@pytest.mark.parametrize("valor", ["-7,30", "", True, float("nan"), float("inf"), None])
def test_montante_nao_numerico_recusa(valor):
    movs = [list(m) for m in MOVS]
    movs[0][3] = valor
    with pytest.raises(ErroExtrato, match="Linha 8: Montante não é um número"):
        interpretar(_linhas(movs))


def test_saldo_nao_numerico_recusa():
    movs = [list(m) for m in MOVS]
    movs[3][4] = "449,90"
    with pytest.raises(ErroExtrato, match="Linha 11: Saldo não é um número"):
        interpretar(_linhas(movs))


def test_saldo_corrido_inconsistente_recusa():
    movs = [list(m) for m in MOVS]
    movs[1][4] = 1469.8  # devia ser 1469,90
    with pytest.raises(ErroExtrato, match="saldo corrido não bate"):
        interpretar(_linhas(movs))


def test_ordem_trocada_recusa_pelo_saldo_corrido():
    """Se o ficheiro viesse do mais antigo para o mais recente, o saldo corrido denuncia-o."""
    with pytest.raises(ErroExtrato, match="saldo corrido"):
        interpretar(_linhas(list(reversed(MOVS))))


def test_linha_em_falta_recusa_pelo_saldo_corrido():
    with pytest.raises(ErroExtrato, match="saldo corrido"):
        interpretar(_linhas([MOVS[0], MOVS[1], MOVS[3]]))


def test_coluna_a_mais_preenchida_recusa():
    movs = [list(m) for m in MOVS]
    movs[0] = movs[0] + ["nota"]
    with pytest.raises(ErroExtrato, match="mais colunas"):
        interpretar(_linhas(movs))


def test_sem_movimentos_recusa():
    with pytest.raises(ErroExtrato, match="não tem movimentos"):
        interpretar(_linhas([["", "", "", "", ""]]))


def test_mensagens_de_erro_nunca_mostram_o_titular():
    casos = [
        _linhas([["xx", "01-11-2026", "A", 1.0, 1.0]]),
        _linhas([["01-11-2026", "01-11-2026", "A", "x", 1.0]]),
        _linhas(MOVS, cabecalho=CABECALHO[:4]),
        _linhas(list(reversed(MOVS))),
        _linhas([]),
    ]
    for linhas in casos:
        with pytest.raises(ErroExtrato) as erro:
            interpretar(linhas)
        assert TITULAR not in str(erro.value)


# --- normalizar ----------------------------------------------------------------------------------------------

@pytest.mark.parametrize(
    "texto, esperado",
    [
        ("Transferência  para   Alguém", "transferencia para alguem"),
        ("  Comissão de manutenção ", "comissao de manutencao"),
        ("Compra *1234 LOJA Z", "compra *1234 loja z"),
        ("Crédito\tHabitação", "credito habitacao"),
    ],
)
def test_normalizar(texto, esperado):
    assert extrato.normalizar(texto) == esperado


# --- ler_xls com o ficheiro fictício ---------------------------------------------------------------------------

def test_ler_xls_ficheiro_ficticio():
    e = interpretar(extrato.ler_xls(FICHEIRO_FICTICIO.read_bytes()))
    assert e.data_geracao == "2026-12-08"
    assert len(e.movimentos) == 7
    assert (e.data_min, e.data_max) == ("2026-11-01", "2026-11-30")
    assert e.saldo_inicial_cent == 100000
    assert e.saldo_final_cent == 212627
    assert sum(m.montante_cent for m in e.movimentos) == e.saldo_final_cent - e.saldo_inicial_cent
    deposito = next(m for m in e.movimentos if m.descricao.startswith("Depósito"))
    assert (deposito.data_operacao, deposito.data_valor, deposito.montante_cent) == ("2026-11-02", "2026-10-31", 12000)
    assert e.movimentos[-1].montante_cent == -1


def test_ler_xls_o_titular_nao_chega_ao_extrato():
    linhas = extrato.ler_xls(FICHEIRO_FICTICIO.read_bytes())
    assert linhas[1][0] == TITULAR  # está no ficheiro...
    assert TITULAR not in repr(interpretar(linhas))  # ...mas não no resultado


@pytest.mark.parametrize(
    "conteudo",
    [
        b"",
        b"isto nao e um excel",
        b"<html><table><tr><td>Data Opera\xc3\xa7\xc3\xa3o</td></tr></table></html>",
        b"PK\x03\x04" + b"\x00" * 100,  # parece um .xlsx (zip)
    ],
)
def test_ler_xls_recusa_o_que_nao_e_xls(conteudo):
    with pytest.raises(ErroExtrato):
        extrato.ler_xls(conteudo)


def test_ler_xls_ficheiro_truncado_recusa():
    with pytest.raises(ErroExtrato):
        extrato.ler_xls(FICHEIRO_FICTICIO.read_bytes()[:2000])


def test_ler_xls_folha_com_outro_nome_recusa():
    with pytest.raises(ErroExtrato, match="folha"):
        extrato.ler_xls((FICHEIRO_FICTICIO.parent / "extrato_outra_folha.xls").read_bytes())
