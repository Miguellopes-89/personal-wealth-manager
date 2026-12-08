"""Extrato mensal da Conta Principal: leitura do ficheiro do banco (fase 1 de docs/especificacao-extratos.md).

O ficheiro é um `.xls` antigo (BIFF), com uma folha "Saldos e movimentos":
- linha 1: data de geração por extenso ("Terça-feira, 8 de Dezembro de 2026");
- linha 2: nome do titular. **Nunca se lê**: `interpretar` só olha para a linha 1 e para as linhas a partir do
  cabeçalho, por isso o nome não chega ao `Extrato`, à base, ao ecrã nem a mensagens de erro;
- cabeçalho `Data Operação | Data valor | Descrição | Montante( EUR ) | Saldo Contabilístico( EUR )`, encontrado
  pela primeira célula (sem acentos nem maiúsculas) e não por uma linha fixa;
- movimentos do mais recente para o mais antigo, datas em texto DD-MM-AAAA, montante e saldo em número.

Duas funções, de propósito separadas:
- `ler_xls(conteudo)` é fina: abre os bytes com `xlrd` e devolve as linhas como listas de valores;
- `interpretar(linhas)` faz tudo o resto e testa-se com listas escritas à mão.

Dinheiro em cêntimos inteiros. O montante chega do Excel em float; converte-se pela representação decimal mais
curta (`repr`), que é exatamente o número que o banco escreveu, e nunca se somam floats.

O saldo contabilístico é corrido: por ordem cronológica, `saldo_anterior + montante = saldo`. Se falhar dentro do
ficheiro, a leitura está errada e o ficheiro inteiro é recusado.
"""
from __future__ import annotations

import io
import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

NOME_FOLHA = "Saldos e movimentos"

# Cabeçalho esperado, já normalizado e sem espaços (ver _chave_cabecalho).
COLUNAS_ESPERADAS = (
    "dataoperacao",
    "datavalor",
    "descricao",
    "montante(eur)",
    "saldocontabilistico(eur)",
)

MESES_PT = {
    "janeiro": 1, "fevereiro": 2, "marco": 3, "abril": 4, "maio": 5, "junho": 6,
    "julho": 7, "agosto": 8, "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12,
}

_RE_DATA = re.compile(r"^(\d{2})-(\d{2})-(\d{4})$")
_RE_DATA_EXTENSO = re.compile(r"(\d{1,2}) de ([a-z]+) de (\d{4})")


class ErroExtrato(ValueError):
    """O ficheiro não é um extrato que a app saiba ler. A mensagem é para o dono e nunca inclui o titular."""


@dataclass(frozen=True)
class Movimento:
    data_operacao: str  # AAAA-MM-DD
    data_valor: str  # AAAA-MM-DD
    descricao: str
    montante_cent: int  # negativo = saída
    saldo_cent: int  # saldo contabilístico depois do movimento

    @property
    def mes(self) -> str:
        """Mês do movimento: o mês civil da Data Operação (decisão do dono), em AAAA-MM."""
        return self.data_operacao[:7]


@dataclass(frozen=True)
class Extrato:
    data_geracao: str | None  # AAAA-MM-DD; None se a linha 1 não tiver uma data por extenso reconhecível
    movimentos: tuple[Movimento, ...]  # por ordem cronológica (o mais antigo primeiro)

    @property
    def data_min(self) -> str:
        return min(m.data_operacao for m in self.movimentos)

    @property
    def data_max(self) -> str:
        return max(m.data_operacao for m in self.movimentos)

    @property
    def saldo_inicial_cent(self) -> int:
        """Saldo antes do movimento mais antigo do ficheiro (serve para ligar a extratos anteriores)."""
        primeiro = self.movimentos[0]
        return primeiro.saldo_cent - primeiro.montante_cent

    @property
    def saldo_final_cent(self) -> int:
        return self.movimentos[-1].saldo_cent


def normalizar(texto: str) -> str:
    """Minúsculas, sem acentos e com os espaços repetidos colapsados (para comparar descritivos e cabeçalhos)."""
    sem_acentos = "".join(
        c for c in unicodedata.normalize("NFKD", str(texto)) if not unicodedata.combining(c)
    )
    return " ".join(sem_acentos.lower().split())


def _chave_cabecalho(valor) -> str:
    return normalizar(valor).replace(" ", "")


def ler_xls(conteudo: bytes) -> list[list]:
    """Abre um `.xls` em memória e devolve as linhas da folha "Saldos e movimentos" (valores tal como o xlrd dá).

    Não grava nada em disco. Os avisos do xlrd vão para um buffer descartado, para não irem parar a logs.
    """
    import xlrd  # importado aqui: o resto do módulo (e os testes de `interpretar`) não precisa dele

    if not conteudo:
        raise ErroExtrato("O ficheiro está vazio.")
    try:
        livro = xlrd.open_workbook(file_contents=conteudo, logfile=io.StringIO(), on_demand=True)
    except Exception:  # xlrd.XLRDError, xlsx, HTML disfarçado, ficheiro truncado...
        raise ErroExtrato(
            "Não foi possível ler o ficheiro como Excel .xls. Use o extrato descarregado do homebanking "
            "em formato Excel (.xls)."
        ) from None
    try:
        nomes = {normalizar(n): n for n in livro.sheet_names()}
        nome = nomes.get(normalizar(NOME_FOLHA))
        if nome is None:
            raise ErroExtrato(f'O ficheiro não tem a folha "{NOME_FOLHA}".')
        folha = livro.sheet_by_name(nome)
        return [folha.row_values(i) for i in range(folha.nrows)]
    finally:
        livro.release_resources()


def _data_geracao(linhas: list[list]) -> str | None:
    """Data por extenso da linha 1 ("Terça-feira, 8 de Dezembro de 2026") -> '2026-12-08'."""
    if not linhas:
        return None
    for celula in linhas[0]:
        if not isinstance(celula, str):
            continue
        achado = _RE_DATA_EXTENSO.search(normalizar(celula))
        if not achado:
            continue
        dia, nome_mes, ano = achado.groups()
        mes = MESES_PT.get(nome_mes)
        if mes is None:
            return None
        try:
            return date(int(ano), mes, int(dia)).isoformat()
        except ValueError:
            return None
    return None


def _linha_cabecalho(linhas: list[list]) -> int:
    for i, linha in enumerate(linhas):
        if linha and isinstance(linha[0], str) and _chave_cabecalho(linha[0]).startswith("dataoperacao"):
            return i
    raise ErroExtrato('Não foi encontrado o cabeçalho da tabela (a linha que começa por "Data Operação").')


def _vazia(celula) -> bool:
    return celula is None or (isinstance(celula, str) and not celula.strip())


def _data(celula, n_linha: int, coluna: str) -> str:
    texto = celula.strip() if isinstance(celula, str) else None
    achado = _RE_DATA.match(texto) if texto else None
    if achado:
        dia, mes, ano = (int(x) for x in achado.groups())
        try:
            return date(ano, mes, dia).isoformat()
        except ValueError:
            pass
    raise ErroExtrato(f"Linha {n_linha}: {coluna} inválida (esperado DD-MM-AAAA).")


def _cent(celula, n_linha: int, coluna: str) -> int:
    # bool é subclasse de int: uma célula VERDADEIRO/FALSO não é um montante.
    if isinstance(celula, bool) or not isinstance(celula, (int, float)) or celula != celula:
        raise ErroExtrato(f"Linha {n_linha}: {coluna} não é um número.")
    if celula in (float("inf"), float("-inf")):
        raise ErroExtrato(f"Linha {n_linha}: {coluna} não é um número.")
    valor = Decimal(repr(celula)) if isinstance(celula, float) else Decimal(celula)
    return int((valor * 100).quantize(Decimal(1), ROUND_HALF_UP))


def _descricao(celula) -> str:
    # Uma referência só com algarismos pode chegar como número; 12345678.0 volta a ser "12345678".
    if isinstance(celula, float) and celula.is_integer():
        return str(int(celula))
    return str(celula).strip()


def interpretar(linhas: list[list]) -> Extrato:
    """Transforma as linhas da folha num `Extrato` validado, ou recusa com `ErroExtrato`.

    Recusa: cabeçalho em falta ou com colunas diferentes, datas inválidas, montantes ou saldos não numéricos,
    nenhum movimento, e saldo corrido inconsistente. Linhas totalmente vazias são ignoradas.
    """
    i_cab = _linha_cabecalho(linhas)
    cabecalho = tuple(_chave_cabecalho(c) for c in linhas[i_cab] if not _vazia(c))
    if cabecalho != COLUNAS_ESPERADAS:
        raise ErroExtrato(
            "As colunas do extrato não são as esperadas (Data Operação, Data valor, Descrição, "
            "Montante( EUR ), Saldo Contabilístico( EUR ))."
        )

    no_ficheiro: list[Movimento] = []
    for i in range(i_cab + 1, len(linhas)):
        linha = list(linhas[i])
        if all(_vazia(c) for c in linha):
            continue
        n_linha = i + 1  # número da linha como aparece no Excel
        linha += [""] * (5 - len(linha))
        if any(not _vazia(c) for c in linha[5:]):
            raise ErroExtrato(f"Linha {n_linha}: tem mais colunas do que as cinco esperadas.")
        no_ficheiro.append(
            Movimento(
                data_operacao=_data(linha[0], n_linha, "Data Operação"),
                data_valor=_data(linha[1], n_linha, "Data valor"),
                descricao=_descricao(linha[2]),
                montante_cent=_cent(linha[3], n_linha, "Montante"),
                saldo_cent=_cent(linha[4], n_linha, "Saldo"),
            )
        )

    if not no_ficheiro:
        raise ErroExtrato("O extrato não tem movimentos.")

    # O banco lista do mais recente para o mais antigo: invertendo, fica cronológico.
    movimentos = tuple(reversed(no_ficheiro))
    for anterior, atual in zip(movimentos, movimentos[1:]):
        if anterior.saldo_cent + atual.montante_cent != atual.saldo_cent:
            raise ErroExtrato(
                f"O saldo corrido não bate no movimento de {_dd_mm_aaaa(atual.data_operacao)} "
                f'("{atual.descricao}"): o ficheiro pode ter sido lido mal. Nada foi gravado.'
            )

    return Extrato(data_geracao=_data_geracao(linhas[:1]), movimentos=movimentos)


def _dd_mm_aaaa(iso: str) -> str:
    ano, mes, dia = iso.split("-")
    return f"{dia}-{mes}-{ano}"
