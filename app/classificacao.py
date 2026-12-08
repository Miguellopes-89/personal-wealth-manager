"""Extrato da Conta Principal, fase 3: categorias editáveis, regras e revisão dos movimentos por classificar.

Lógica sem web (os ecrãs estão em `app/rotas_classificacao.py`). Esquema v10, sem tabelas novas.

Categorias: Tipo (fixo: receita, despesa, poupanca, interno) > Grupo > Categoria. Grupos e categorias criam-se,
renomeiam-se e reordenam-se; uma categoria com movimentos ou regras não se apaga, desativa-se. "Amortização de
capital" (Poupança) é calculada pela app a partir das prestações dos créditos (fase 5): não se escolhe à mão, não se
renomeia nem se apaga.

Regras (docs/especificacao-extratos.md, secção 6):
- o descritivo normalizado (`extrato.normalizar`) CONTÉM o `padrao` (guardado já normalizado); `sinal` (entrada ou
  saída) e `montante_cent` (exato, com sinal) são condições opcionais;
- prioridade: regras com montante primeiro, depois o padrão mais longo, depois a mais recente;
- só classificam movimentos **por classificar**; uma classificação manual nunca é mudada por uma regra;
- editar ou apagar uma regra devolve os movimentos que ELA classificou a "por classificar" e volta a aplicar as
  regras (podem ser apanhados por outra).
"""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime

from app import calc
from app.extrato import normalizar

TIPOS = (
    ("receita", "Receitas"),
    ("despesa", "Despesas"),
    ("poupanca", "Poupança e investimento"),
    ("interno", "Movimentos internos"),
)
ROTULOS_TIPO = dict(TIPOS)
LIMITE_NOME = 40
LIMITE_PADRAO = 80
MINIMO_PADRAO = 3

# Criada pela app (prestações dos créditos, fase 5): não se escolhe na revisão nem se renomeia/apaga.
_AMORTIZACAO = ("poupanca", "amortizacao de capital")
MOTIVO_PROTEGIDA = "é calculada pela app a partir das prestações dos créditos"

# Descritivos que vão sempre à revisão sem propor regra (secção 6): o destino real de uma transferência não se lê
# no descritivo, e o numerário decide-se caso a caso (casa ou despesa).
_SEM_REGRA_POR_DEFEITO = ("transferencia", "trf", "levantamento", "deposito")


class ErroValidacao(ValueError):
    """Vários erros por campo (ou por linha da revisão): `erros` = {chave: mensagem}."""

    def __init__(self, erros: dict[str, str]):
        super().__init__("; ".join(erros.values()))
        self.erros = erros


# --- Categorias ---------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Categoria:
    id: int
    grupo_id: int
    tipo: str
    grupo: str
    nome: str
    plataforma_id: int | None
    plataforma: str | None
    ativa: bool
    ordem: int
    n_movimentos: int = 0
    n_regras: int = 0
    rota_id: int | None = None  # fase 5: em vez de uma plataforma, uma rota (conferência pelo total da rota)
    rota: str | None = None

    @property
    def protegida(self) -> bool:
        return (self.tipo, normalizar(self.nome)) == _AMORTIZACAO

    @property
    def em_uso(self) -> bool:
        return bool(self.n_movimentos or self.n_regras)

    @property
    def escolhivel(self) -> bool:
        """Pode ser escolhida na revisão e nas regras."""
        return self.ativa and not self.protegida


@dataclass
class Grupo:
    id: int
    tipo: str
    nome: str
    ordem: int
    categorias: list[Categoria] = field(default_factory=list)


def categorias(conn: sqlite3.Connection) -> list[Categoria]:
    """Todas as categorias pela ordem do ecrã (tipo, grupo, categoria), com o uso de cada uma."""
    ordem_tipo = " ".join(f"WHEN '{t}' THEN {i}" for i, (t, _) in enumerate(TIPOS))
    return [
        Categoria(r["id"], r["grupo_id"], r["tipo"], r["grupo"], r["nome"], r["plataforma_id"], r["plataforma"],
                  bool(r["ativa"]), r["ordem"], r["n_mov"], r["n_regras"], r["rota_id"], r["rota"])
        for r in conn.execute(
            f"""SELECT c.id, c.grupo_id, g.tipo, g.nome AS grupo, c.nome, c.plataforma_id, p.nome AS plataforma,
                       c.ativa, c.ordem, c.rota_id, ro.nome AS rota,
                       (SELECT COUNT(*) FROM extrato_movimentos m WHERE m.categoria_id = c.id) AS n_mov,
                       (SELECT COUNT(*) FROM extrato_regras r WHERE r.categoria_id = c.id) AS n_regras
                FROM extrato_categorias c JOIN extrato_grupos g ON g.id = c.grupo_id
                LEFT JOIN plataformas p ON p.id = c.plataforma_id
                LEFT JOIN extrato_rotas ro ON ro.id = c.rota_id
                ORDER BY CASE g.tipo {ordem_tipo} END, g.ordem, g.id, c.ordem, c.id"""
        )
    ]


def arvore(conn: sqlite3.Connection, so_escolhiveis: bool = False) -> list[tuple[str, str, list[Grupo]]]:
    """[(tipo, rótulo do tipo, [grupos com as suas categorias])], pela ordem do ecrã.

    `so_escolhiveis`: só categorias ativas e não protegidas, e sem grupos vazios (listas da revisão e das regras).
    """
    grupos: dict[int, Grupo] = {
        r["id"]: Grupo(r["id"], r["tipo"], r["nome"], r["ordem"])
        for r in conn.execute("SELECT id, tipo, nome, ordem FROM extrato_grupos ORDER BY ordem, id")
    }
    for c in categorias(conn):
        if not so_escolhiveis or c.escolhivel:
            grupos[c.grupo_id].categorias.append(c)
    resultado = []
    for tipo, rotulo in TIPOS:
        lista = [g for g in grupos.values() if g.tipo == tipo and (g.categorias or not so_escolhiveis)]
        if lista or not so_escolhiveis:
            resultado.append((tipo, rotulo, lista))
    return resultado


def categoria(conn: sqlite3.Connection, categoria_id: int) -> Categoria:
    c = next((c for c in categorias(conn) if c.id == categoria_id), None)
    if c is None:
        raise LookupError("Categoria inexistente")
    return c


def _nome(texto: str, o_que: str) -> str:
    nome = " ".join((texto or "").split())
    if not nome:
        raise ValueError(f"Indique o nome {o_que}")
    if len(nome) > LIMITE_NOME:
        raise ValueError(f"O nome tem no máximo {LIMITE_NOME} caracteres")
    return nome


def _grupo(conn: sqlite3.Connection, grupo_id: int) -> sqlite3.Row:
    g = conn.execute("SELECT id, tipo, nome, ordem FROM extrato_grupos WHERE id = ?", (grupo_id,)).fetchone()
    if g is None:
        raise LookupError("Grupo inexistente")
    return g


def _validar_nome_grupo(conn: sqlite3.Connection, tipo: str, nome: str, exceto: int | None) -> str:
    nome = _nome(nome, "do grupo")
    for r in conn.execute("SELECT id, nome FROM extrato_grupos WHERE tipo = ?", (tipo,)):
        if r["id"] != exceto and normalizar(r["nome"]) == normalizar(nome):
            raise ValueError(f"Já existe o grupo {r['nome']!r} em {ROTULOS_TIPO[tipo]}")
    return nome


def criar_grupo(conn: sqlite3.Connection, tipo: str, nome: str) -> int:
    if tipo not in ROTULOS_TIPO:
        raise ValueError("Tipo inválido")
    nome = _validar_nome_grupo(conn, tipo, nome, None)
    ordem = conn.execute("SELECT COALESCE(MAX(ordem), 0) + 1 FROM extrato_grupos").fetchone()[0]
    with conn:
        return conn.execute(
            "INSERT INTO extrato_grupos (tipo, nome, ordem) VALUES (?, ?, ?)", (tipo, nome, ordem)
        ).lastrowid


def renomear_grupo(conn: sqlite3.Connection, grupo_id: int, nome: str) -> None:
    g = _grupo(conn, grupo_id)
    nome = _validar_nome_grupo(conn, g["tipo"], nome, grupo_id)
    with conn:
        conn.execute("UPDATE extrato_grupos SET nome = ? WHERE id = ?", (nome, grupo_id))


def apagar_grupo(conn: sqlite3.Connection, grupo_id: int) -> None:
    g = _grupo(conn, grupo_id)
    n = conn.execute("SELECT COUNT(*) FROM extrato_categorias WHERE grupo_id = ?", (grupo_id,)).fetchone()[0]
    if n:
        raise ValueError(f"O grupo {g['nome']!r} tem {n} categoria(s): mude-as de grupo ou apague-as primeiro")
    with conn:
        conn.execute("DELETE FROM extrato_grupos WHERE id = ?", (grupo_id,))


def _trocar(conn: sqlite3.Connection, tabela: str, ids: list[int], alvo: int, direcao: int) -> None:
    """Sobe (-1) ou desce (+1) `alvo` na lista `ids` (já pela ordem do ecrã), renumerando 1..n."""
    if direcao not in (-1, 1):
        raise ValueError("Direção inválida")
    i = ids.index(alvo)
    j = i + direcao
    if not 0 <= j < len(ids):
        return  # já é o primeiro ou o último
    ids[i], ids[j] = ids[j], ids[i]
    with conn:
        conn.executemany(f"UPDATE {tabela} SET ordem = ? WHERE id = ?",  # tabela: nome fixo, nunca input
                         [(n, i_) for n, i_ in enumerate(ids, start=1)])


def mover_grupo(conn: sqlite3.Connection, grupo_id: int, direcao: int) -> None:
    """Sobe ou desce o grupo dentro do seu tipo."""
    g = _grupo(conn, grupo_id)
    ids = [r[0] for r in conn.execute("SELECT id FROM extrato_grupos WHERE tipo = ? ORDER BY ordem, id", (g["tipo"],))]
    _trocar(conn, "extrato_grupos", ids, grupo_id, direcao)


def _validar_nome_categoria(conn: sqlite3.Connection, grupo: sqlite3.Row, nome: str, exceto: int | None) -> str:
    nome = _nome(nome, "da categoria")
    if (grupo["tipo"], normalizar(nome)) == _AMORTIZACAO:
        raise ValueError(f"{nome!r} é reservado: a app calcula a amortização de capital a partir dos créditos")
    for r in conn.execute("SELECT id, nome FROM extrato_categorias WHERE grupo_id = ?", (grupo["id"],)):
        if r["id"] != exceto and normalizar(r["nome"]) == normalizar(nome):
            raise ValueError(f"Já existe a categoria {r['nome']!r} no grupo {grupo['nome']!r}")
    return nome


def _plataforma(conn: sqlite3.Connection, plataforma_id: int | None) -> int | None:
    if plataforma_id is None:
        return None
    if not conn.execute("SELECT 1 FROM plataformas WHERE id = ?", (plataforma_id,)).fetchone():
        raise ValueError("Plataforma inexistente")
    return plataforma_id


def _rota(conn: sqlite3.Connection, rota_id: int | None) -> int | None:
    if rota_id is None:
        return None
    if not conn.execute("SELECT 1 FROM extrato_rotas WHERE id = ?", (rota_id,)).fetchone():
        raise ValueError("Rota inexistente")
    return rota_id


def criar_categoria(conn: sqlite3.Connection, grupo_id: int, nome: str) -> int:
    g = _grupo(conn, grupo_id)
    nome = _validar_nome_categoria(conn, g, nome, None)
    ordem = conn.execute(
        "SELECT COALESCE(MAX(ordem), 0) + 1 FROM extrato_categorias WHERE grupo_id = ?", (grupo_id,)
    ).fetchone()[0]
    with conn:
        return conn.execute(
            "INSERT INTO extrato_categorias (grupo_id, nome, ordem) VALUES (?, ?, ?)", (grupo_id, nome, ordem)
        ).lastrowid


def editar_categoria(conn: sqlite3.Connection, categoria_id: int, *, nome: str, grupo_id: int,
                     plataforma_id: int | None, ativa: bool, rota_id: int | None = None) -> None:
    """Nome, grupo (de qualquer tipo), plataforma OU rota ligada e ativa/inativa. Uma categoria inativa deixa de aparecer na
    revisão e nas regras novas; os movimentos e regras que já tem ficam como estão."""
    atual = categoria(conn, categoria_id)
    if atual.protegida:
        raise ValueError(f"{atual.nome!r} não se altera: {MOTIVO_PROTEGIDA}")
    g = _grupo(conn, grupo_id)
    nome = _validar_nome_categoria(conn, g, nome, categoria_id)
    plataforma_id = _plataforma(conn, plataforma_id)
    rota_id = _rota(conn, rota_id)
    if plataforma_id is not None and rota_id is not None:
        raise ValueError("Ligue a categoria a uma plataforma ou a uma rota, não às duas")
    with conn:
        if grupo_id != atual.grupo_id:  # vai para o fim do grupo novo
            ordem = conn.execute(
                "SELECT COALESCE(MAX(ordem), 0) + 1 FROM extrato_categorias WHERE grupo_id = ?", (grupo_id,)
            ).fetchone()[0]
        else:
            ordem = atual.ordem
        conn.execute(
            "UPDATE extrato_categorias SET nome = ?, grupo_id = ?, plataforma_id = ?, rota_id = ?, ativa = ?, "
            "ordem = ? WHERE id = ?",
            (nome, grupo_id, plataforma_id, rota_id, int(bool(ativa)), ordem, categoria_id),
        )


def apagar_categoria(conn: sqlite3.Connection, categoria_id: int) -> None:
    c = categoria(conn, categoria_id)
    if c.protegida:
        raise ValueError(f"{c.nome!r} não se apaga: {MOTIVO_PROTEGIDA}")
    if c.em_uso:
        raise ValueError(
            f"{c.nome!r} tem {c.n_movimentos} movimento(s) e {c.n_regras} regra(s): desative-a em vez de a apagar"
        )
    with conn:
        conn.execute("DELETE FROM extrato_categorias WHERE id = ?", (categoria_id,))


def mover_categoria(conn: sqlite3.Connection, categoria_id: int, direcao: int) -> None:
    """Sobe ou desce a categoria dentro do seu grupo."""
    c = categoria(conn, categoria_id)
    ids = [r[0] for r in conn.execute(
        "SELECT id FROM extrato_categorias WHERE grupo_id = ? ORDER BY ordem, id", (c.grupo_id,))]
    _trocar(conn, "extrato_categorias", ids, categoria_id, direcao)


# --- Regras -------------------------------------------------------------------------------------------------------

# Prioridade: com montante primeiro, depois o padrão mais longo, depois a mais recente.
_ORDEM_REGRAS = "ORDER BY (r.montante_cent IS NULL), length(r.padrao) DESC, r.criada_em DESC, r.id DESC"


@dataclass(frozen=True)
class Regra:
    id: int
    padrao: str
    sinal: str | None  # 'entrada', 'saida' ou None (qualquer)
    montante_cent: int | None  # com sinal: negativo = saída
    categoria_id: int
    categoria: str
    grupo: str
    tipo: str
    criada_em: str
    vezes_aplicada: int
    n_movimentos: int = 0

    def serve(self, descricao_normalizada: str, montante_cent: int) -> bool:
        if self.padrao not in descricao_normalizada:
            return False
        if self.sinal == "entrada" and montante_cent <= 0:
            return False
        if self.sinal == "saida" and montante_cent >= 0:
            return False
        return self.montante_cent is None or self.montante_cent == montante_cent


def regras(conn: sqlite3.Connection) -> list[Regra]:
    """Todas as regras pela ordem em que são tentadas."""
    return [
        Regra(r["id"], r["padrao"], r["sinal"], r["montante_cent"], r["categoria_id"], r["categoria"], r["grupo"],
              r["tipo"], r["criada_em"], r["vezes_aplicada"], r["n_mov"])
        for r in conn.execute(
            f"""SELECT r.*, c.nome AS categoria, g.nome AS grupo, g.tipo,
                       (SELECT COUNT(*) FROM extrato_movimentos m WHERE m.regra_id = r.id) AS n_mov
                FROM extrato_regras r JOIN extrato_categorias c ON c.id = r.categoria_id
                JOIN extrato_grupos g ON g.id = c.grupo_id {_ORDEM_REGRAS}"""
        )
    ]


def sinal_de(montante_cent: int) -> str:
    return "entrada" if montante_cent > 0 else "saida"


def propor_padrao(descricao: str) -> str:
    """Padrão sugerido para uma regra: o descritivo normalizado sem as partes que mudam de mês para mês.

    Tira as palavras só de algarismos e pontuação no início e no fim ("12345678", "(65/480)") e os algarismos no fim
    da última palavra ("gg0000000-e00000000" -> "gg0000000-e"). O resultado continua a ser um pedaço contínuo do
    descritivo normalizado, por isso a regra apanha sempre o movimento de onde nasceu.
    """
    palavras = normalizar(descricao).split()
    variavel = re.compile(r"^[\W\d_]+$")
    while palavras and variavel.match(palavras[0]):
        palavras.pop(0)
    while palavras and variavel.match(palavras[-1]):
        palavras.pop()
    if palavras:
        ultima = palavras[-1].rstrip("0123456789")
        if ultima:
            palavras[-1] = ultima
        else:
            palavras.pop()
    padrao = " ".join(palavras)
    return padrao if len(padrao) >= MINIMO_PADRAO else normalizar(descricao)


def propor_regra_por_defeito(descricao: str) -> bool:
    """False para transferências e numerário: vão sempre à revisão (o destino não se lê no descritivo)."""
    return not normalizar(descricao).startswith(_SEM_REGRA_POR_DEFEITO)


def _validar_regra(conn: sqlite3.Connection, padrao: str, sinal: str | None, montante_cent: int | None,
                   categoria_id: int | None, exceto: int | None) -> dict[str, str]:
    """Erros por campo (vazio = regra válida). `padrao` já deve vir normalizado."""
    erros: dict[str, str] = {}
    if len(padrao) < MINIMO_PADRAO:
        erros["padrao"] = f"O texto da regra tem de ter pelo menos {MINIMO_PADRAO} caracteres"
    elif len(padrao) > LIMITE_PADRAO:
        erros["padrao"] = f"O texto da regra tem no máximo {LIMITE_PADRAO} caracteres"
    if sinal not in (None, "entrada", "saida"):
        erros["sinal"] = "Escolha entrada, saída ou qualquer"
    if montante_cent is not None:
        if montante_cent == 0:
            erros["montante"] = "O montante não pode ser zero"
        elif sinal is None:
            erros["sinal"] = "Com montante, escolha se é entrada ou saída"
    if categoria_id is None:
        erros["categoria"] = "Escolha a categoria"
    else:
        try:
            c = categoria(conn, categoria_id)
        except LookupError:
            erros["categoria"] = "Categoria inexistente"
        else:
            if not c.escolhivel:
                erros["categoria"] = f"{c.nome!r} não se pode escolher ({'protegida' if c.protegida else 'inativa'})"
    if not erros:
        igual = conn.execute(
            "SELECT r.id, c.nome FROM extrato_regras r JOIN extrato_categorias c ON c.id = r.categoria_id "
            "WHERE r.padrao = ? AND r.sinal IS ? AND r.montante_cent IS ? AND r.id IS NOT ?",
            (padrao, sinal, montante_cent, exceto),
        ).fetchone()
        if igual:
            erros["padrao"] = f"Já existe uma regra igual (classifica em {igual['nome']!r})"
    return erros


def ler_regra(form: dict[str, str]) -> tuple[str, str | None, int | None, int | None, dict[str, str]]:
    """Lê padrão, sinal, montante (em euros, positivo; o sinal dá a direção) e categoria de um formulário."""
    erros: dict[str, str] = {}
    padrao = normalizar(form.get("padrao", ""))
    sinal = form.get("sinal") or None
    montante_cent = None
    texto = (form.get("montante") or "").strip()
    if texto:
        try:
            montante_cent = abs(calc.euros_para_cent(texto))
        except ValueError as exc:
            erros["montante"] = str(exc)
        else:
            if sinal == "saida":
                montante_cent = -montante_cent
    categoria_id = _inteiro(form.get("categoria"))
    return padrao, sinal, montante_cent, categoria_id, erros


def _inteiro(texto) -> int | None:
    try:
        return int(texto)
    except (TypeError, ValueError):
        return None


def _criar_regra(conn: sqlite3.Connection, padrao: str, sinal: str | None, montante_cent: int | None,
                 categoria_id: int, agora: datetime | None) -> int:
    criada = (agora or datetime.now()).replace(microsecond=0).isoformat(sep=" ")
    return conn.execute(
        "INSERT INTO extrato_regras (padrao, sinal, montante_cent, categoria_id, criada_em) VALUES (?, ?, ?, ?, ?)",
        (padrao, sinal, montante_cent, categoria_id, criada),
    ).lastrowid


def criar_regra(conn: sqlite3.Connection, padrao: str, sinal: str | None, montante_cent: int | None,
                categoria_id: int | None, agora: datetime | None = None) -> tuple[int, int]:
    """Cria a regra e aplica-a aos movimentos por classificar. Devolve (id, movimentos classificados).
    `ErroValidacao` com os erros por campo."""
    padrao = normalizar(padrao)
    erros = _validar_regra(conn, padrao, sinal, montante_cent, categoria_id, None)
    if erros:
        raise ErroValidacao(erros)
    with conn:
        regra_id = _criar_regra(conn, padrao, sinal, montante_cent, categoria_id, agora)
        n = _aplicar(conn)
    return regra_id, n


def _soltar(conn: sqlite3.Connection, regra_id: int) -> None:
    """Os movimentos que a regra classificou voltam a "por classificar" (os manuais não são dela)."""
    conn.execute(
        "UPDATE extrato_movimentos SET categoria_id = NULL, origem = NULL, regra_id = NULL "
        "WHERE regra_id = ? AND origem = 'regra'",
        (regra_id,),
    )


def editar_regra(conn: sqlite3.Connection, regra_id: int, padrao: str, sinal: str | None, montante_cent: int | None,
                 categoria_id: int | None) -> int:
    """Muda a regra; os movimentos que ela tinha classificado são reclassificados pelas regras atuais.
    Devolve quantos movimentos ficaram classificados por regra nessa reaplicação."""
    if not conn.execute("SELECT 1 FROM extrato_regras WHERE id = ?", (regra_id,)).fetchone():
        raise LookupError("Regra inexistente")
    padrao = normalizar(padrao)
    erros = _validar_regra(conn, padrao, sinal, montante_cent, categoria_id, regra_id)
    if erros:
        raise ErroValidacao(erros)
    with conn:
        _soltar(conn, regra_id)
        conn.execute(
            "UPDATE extrato_regras SET padrao = ?, sinal = ?, montante_cent = ?, categoria_id = ? WHERE id = ?",
            (padrao, sinal, montante_cent, categoria_id, regra_id),
        )
        return _aplicar(conn)


def apagar_regra(conn: sqlite3.Connection, regra_id: int) -> int:
    """Apaga a regra. Os movimentos dela voltam a "por classificar" e as outras regras tentam outra vez.
    Devolve quantos ficaram por classificar."""
    if not conn.execute("SELECT 1 FROM extrato_regras WHERE id = ?", (regra_id,)).fetchone():
        raise LookupError("Regra inexistente")
    with conn:
        _soltar(conn, regra_id)
        conn.execute("DELETE FROM extrato_regras WHERE id = ?", (regra_id,))
        _aplicar(conn)
    return conn.execute("SELECT COUNT(*) FROM extrato_movimentos WHERE categoria_id IS NULL").fetchone()[0]


def _aplicar(conn: sqlite3.Connection, exceto: set[int] = frozenset()) -> int:
    """Classifica os movimentos por classificar com a primeira regra que serve. Sem commit. Devolve quantos.

    Só usa regras de categorias ativas e não protegidas. `exceto`: movimentos que o dono acabou de pôr à mão em
    "por classificar" (não se reclassificam no mesmo instante)."""
    if not _ha_regras(conn):
        return 0
    escolhiveis = {c.id for c in categorias(conn) if c.escolhivel}
    lista = [r for r in regras(conn) if r.categoria_id in escolhiveis]
    if not lista:
        return 0
    contagem: dict[int, int] = {}
    pendentes = conn.execute(
        "SELECT id, descricao, montante_cent FROM extrato_movimentos WHERE categoria_id IS NULL"
    ).fetchall()
    for m in pendentes:
        if m["id"] in exceto:
            continue
        desc = normalizar(m["descricao"])
        regra = next((r for r in lista if r.serve(desc, m["montante_cent"])), None)
        if regra is None:
            continue
        conn.execute(
            "UPDATE extrato_movimentos SET categoria_id = ?, origem = 'regra', regra_id = ? WHERE id = ?",
            (regra.categoria_id, regra.id, m["id"]),
        )
        contagem[regra.id] = contagem.get(regra.id, 0) + 1
    conn.executemany("UPDATE extrato_regras SET vezes_aplicada = vezes_aplicada + ? WHERE id = ?",
                     [(n, r) for r, n in contagem.items()])
    return sum(contagem.values())


def _ha_regras(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT 1 FROM extrato_regras LIMIT 1").fetchone() is not None


def aplicar_regras(conn: sqlite3.Connection) -> int:
    """Aplica as regras a todos os movimentos por classificar (depois de gravar um extrato). Devolve quantos."""
    with conn:
        return _aplicar(conn)


# --- Revisão ------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Mes:
    mes: str  # AAAA-MM
    movimentos: int
    pendentes: int


def meses(conn: sqlite3.Connection) -> list[Mes]:
    """Meses com movimentos, do mais recente para o mais antigo, com quantos estão por classificar."""
    return [
        Mes(r["mes"], r["n"], r["pend"])
        for r in conn.execute(
            "SELECT substr(data_operacao, 1, 7) AS mes, COUNT(*) AS n, "
            "SUM(categoria_id IS NULL) AS pend FROM extrato_movimentos GROUP BY mes ORDER BY mes DESC"
        )
    ]


def mes_a_rever(conn: sqlite3.Connection) -> str | None:
    """O mês mais antigo com pendentes; sem pendentes, o mais recente."""
    lista = meses(conn)
    com_pendentes = [m.mes for m in lista if m.pendentes]
    if com_pendentes:
        return min(com_pendentes)
    return lista[0].mes if lista else None


def movimentos(conn: sqlite3.Connection, mes: str, so_pendentes: bool = True) -> list[sqlite3.Row]:
    """Movimentos do mês (AAAA-MM) por ordem cronológica, com a categoria (se tiver) e a regra que a deu."""
    filtro = "AND m.categoria_id IS NULL" if so_pendentes else ""
    return conn.execute(
        f"""SELECT m.id, m.data_operacao, m.descricao, m.montante_cent, m.categoria_id, m.origem, m.regra_id,
                   c.nome AS categoria, g.nome AS grupo, g.tipo, r.padrao
            FROM extrato_movimentos m
            LEFT JOIN extrato_categorias c ON c.id = m.categoria_id
            LEFT JOIN extrato_grupos g ON g.id = c.grupo_id
            LEFT JOIN extrato_regras r ON r.id = m.regra_id
            WHERE m.data_operacao LIKE ? || '-%' {filtro}
            ORDER BY m.data_operacao, m.id""",
        (mes,),
    ).fetchall()


@dataclass(frozen=True)
class PedidoRegra:
    padrao: str
    so_montante: bool


@dataclass(frozen=True)
class ResultadoRevisao:
    manuais: int  # movimentos classificados (ou mudados) à mão
    regras_criadas: int
    por_regra: int  # movimentos classificados pelas regras novas (fora os escolhidos à mão)
    desfeitos: int  # movimentos postos de volta em "por classificar"


def classificar(conn: sqlite3.Connection, escolhas: dict[int, int | None], pedidos: dict[int, PedidoRegra],
                agora: datetime | None = None) -> ResultadoRevisao:
    """Grava a revisão, tudo ou nada.

    `escolhas`: movimento -> categoria (None = voltar a "por classificar"); só os que mudaram.
    `pedidos`: movimento -> regra a criar com a categoria escolhida para ele (sinal = o do movimento; montante
    exato se `so_montante`); um pedido sem categoria escolhida é ignorado. Primeiro gravam-se as escolhas manuais, depois criam-se as regras, que classificam os
    outros pendentes. `ErroValidacao` com os erros por movimento (chave = id em texto).
    """
    erros: dict[str, str] = {}
    movs = {}
    for mov_id in set(escolhas) | set(pedidos):
        m = conn.execute("SELECT id, descricao, montante_cent FROM extrato_movimentos WHERE id = ?",
                         (mov_id,)).fetchone()
        if m is None:
            erros[str(mov_id)] = "Movimento inexistente"
        movs[mov_id] = m
    for mov_id, cat_id in escolhas.items():
        if cat_id is None or str(mov_id) in erros:
            continue
        try:
            c = categoria(conn, cat_id)
        except LookupError:
            erros[str(mov_id)] = "Categoria inexistente"
            continue
        if not c.escolhivel:
            erros[str(mov_id)] = f"{c.nome!r} não se pode escolher"
    novas: list[tuple[int, str, str, int | None, int]] = []
    vistas: set[tuple] = set()
    for mov_id, pedido in pedidos.items():
        if str(mov_id) in erros:
            continue
        cat_id = escolhas.get(mov_id)
        if cat_id is None:
            # Linha deixada por classificar (a caixa "Criar regra" vem marcada por defeito): não há regra a criar.
            continue
        m = movs[mov_id]
        padrao = normalizar(pedido.padrao)
        sinal = sinal_de(m["montante_cent"])
        montante = m["montante_cent"] if pedido.so_montante else None
        chave = (padrao, sinal, montante)
        if chave in vistas:  # duas linhas iguais na mesma revisão: basta uma regra
            continue
        erro = _validar_regra(conn, padrao, sinal, montante, cat_id, None)
        if erro:
            erros[str(mov_id)] = next(iter(erro.values()))
            continue
        if padrao not in normalizar(m["descricao"]):
            erros[str(mov_id)] = "O texto da regra tem de aparecer no descritivo deste movimento"
            continue
        vistas.add(chave)
        novas.append((mov_id, padrao, sinal, montante, cat_id))
    if erros:
        raise ErroValidacao(erros)

    manuais = desfeitos = 0
    with conn:
        for mov_id, cat_id in escolhas.items():
            if cat_id is None:
                desfeitos += conn.execute(
                    "UPDATE extrato_movimentos SET categoria_id = NULL, origem = NULL, regra_id = NULL "
                    "WHERE id = ? AND categoria_id IS NOT NULL", (mov_id,)
                ).rowcount
            else:
                manuais += conn.execute(
                    "UPDATE extrato_movimentos SET categoria_id = ?, origem = 'manual', regra_id = NULL WHERE id = ?",
                    (cat_id, mov_id),
                ).rowcount
        for _, padrao, sinal, montante, cat_id in novas:
            _criar_regra(conn, padrao, sinal, montante, cat_id, agora)
        por_regra = _aplicar(conn, exceto={m for m, c in escolhas.items() if c is None}) if novas else 0
    return ResultadoRevisao(manuais, len(novas), por_regra, desfeitos)
