"""IPS mínimo e alocação por classe de ativo (esquema v9). Lógica sem web.

IPS (Investment Policy Statement): o que o casal decidiu por escrito, para consultar quando o mercado assusta ou
entusiasma. Aqui é mínimo: quatro textos livres (objetivos, horizonte, tolerância ao risco, regras de decisão), a data
da última revisão e, por classe de ativo, um alvo em % do património financeiro com uma margem opcional.
A app não sugere alvos: são uma decisão do dono.

Classes de ativo: a mesma plataforma pode ter várias (uma corretora com ETF de ações e de ouro). A composição de
cada plataforma escreve-se em % (tabela `classes_plataforma`); sem composição escrita vale a classe por defeito da
categoria (contas e fundo de liberdade = liquidez, P2P = crédito P2P...). Investimento, reforma e categorias criadas
na app não têm defeito: ficam "por classificar" até se escrever a composição.

O perímetro é o património financeiro (como o "Património todo" dos índices): sem créditos nem casa. Contam as
plataformas ativas com saldo positivo, tenham ou não a caixa "entra na alocação" (essa caixa continua a servir só o
donut por categoria do painel). Pesos e percentagens são inteiros em centésimas de ponto (45 % -> 4500).
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from fractions import Fraction

from app import calc, categorias

TOTAL = 10000  # 100 % em centésimas de ponto

# (código, nome no ecrã, cor). O código é o que se guarda; a ordem é a do ecrã.
CLASSES = (
    ("acoes", "Ações", "#2e8b57"),
    ("obrigacoes", "Obrigações e dívida pública", "#2f5fb3"),
    ("ouro", "Ouro", "#d4a017"),
    ("liquidez", "Liquidez", "#8a94a0"),
    ("p2p", "Crédito P2P", "#7a5bd6"),
    ("cripto", "Cripto", "#c0508a"),
    ("outros", "Outros", "#a98467"),
)
CODIGOS = tuple(c for c, _, _ in CLASSES)
ROTULOS = {c: r for c, r, _ in CLASSES}
POR_CLASSIFICAR = "por_classificar"
ROTULO_POR_CLASSIFICAR = "Por classificar"
COR_POR_CLASSIFICAR = "var(--por-classificar)"  # variável do pwm.css: muda com o tema

# Classe por defeito das categorias de origem (código da categoria -> classe). Os Certificados de Aforro estão em
# "Poupança": dívida pública, por isso obrigações. Sem entrada aqui: "por classificar".
CLASSE_POR_CATEGORIA = {
    "conta_corrente": "liquidez",
    "transito": "liquidez",
    categorias.CATEGORIA_FUNDO: "liquidez",
    "viagens": "liquidez",
    "numerario": "liquidez",
    "p2p": "p2p",
    "cripto": "cripto",
    "poupanca": "obrigacoes",
}

# Textos do IPS: (chave, título, ajuda). A data da última revisão grava-se sozinha (chave REVISTO_EM).
TEXTOS = (
    ("objetivos", "Objetivos", "Para que serve este dinheiro (ex.: independência financeira, fundo da filha, reforma)."),
    ("horizonte", "Horizonte", "Quando se vai precisar dele, por objetivo."),
    ("risco", "Tolerância ao risco", "Que queda temporária do património financeiro se aguenta sem vender."),
    ("regras", "Regras de decisão", "Quando rebalancear, onde vai o dinheiro novo, o que fazer numa queda forte."),
)
REVISTO_EM = "revisto_em"
LIMITE_TEXTO = 4000


# --- Percentagens ------------------------------------------------------------------------------------------------

def pct_para_peso(texto: str) -> int:
    """'45' -> 4500, '12,5' -> 1250 (centésimas de ponto). ValueError fora de 0 a 100 %."""
    peso = calc.euros_para_cent(texto, arredondar=True)  # vírgula decimal, como no resto da app; arredonda a 2 casas
    if not 0 <= peso <= TOTAL:
        raise ValueError("Tem de estar entre 0 e 100")
    return peso


def peso_para_texto(peso: int | None) -> str:
    """4500 -> '45'; 1250 -> '12,5'; None -> ''."""
    if peso is None:
        return ""
    inteiro, resto = divmod(peso, 100)
    return f"{inteiro}" if resto == 0 else f"{inteiro},{resto:02d}".rstrip("0")


# --- Composição de cada plataforma -------------------------------------------------------------------------------

def composicao_escrita(conn: sqlite3.Connection) -> dict[int, dict[str, int]]:
    """Composição escrita na app, por plataforma (só as que a têm)."""
    resultado: dict[int, dict[str, int]] = {}
    for r in conn.execute("SELECT plataforma_id, classe, peso FROM classes_plataforma"):
        resultado.setdefault(r["plataforma_id"], {})[r["classe"]] = r["peso"]
    return resultado


def composicao_efetiva(categoria: str, escrita: dict[str, int] | None) -> tuple[dict[str, int], bool]:
    """(composição que conta, se é a de defeito da categoria). Sem nada: 100 % por classificar."""
    if escrita:
        return dict(escrita), False
    classe = CLASSE_POR_CATEGORIA.get(categoria, POR_CLASSIFICAR)
    return {classe: TOTAL}, True


def validar_composicao(form: dict[str, str]) -> tuple[dict[str, int], dict[str, str]]:
    """Textos do formulário (um por classe) -> (pesos, erros). Tudo em branco = voltar ao defeito ({}).

    A soma tem de dar exatamente 100 %: uma composição a 99 % deixava dinheiro fora da alocação sem aviso.
    """
    pesos: dict[str, int] = {}
    erros: dict[str, str] = {}
    for codigo in CODIGOS:
        texto = (form.get(codigo) or "").strip()
        if not texto:
            continue
        try:
            peso = pct_para_peso(texto)
        except ValueError as exc:
            erros[codigo] = str(exc) if "entre" in str(exc) else "Percentagem inválida"
            continue
        if peso:
            pesos[codigo] = peso
    if not erros and pesos and sum(pesos.values()) != TOTAL:
        erros["_soma"] = f"As percentagens somam {peso_para_texto(sum(pesos.values()))} %: têm de somar 100 %"
    return pesos, erros


def definir_composicao(conn: sqlite3.Connection, plataforma_id: int, pesos: dict[str, int]) -> None:
    """Substitui a composição da plataforma ({} = apagar e voltar ao defeito da categoria)."""
    if pesos and (sum(pesos.values()) != TOTAL or set(pesos) - set(CODIGOS) or min(pesos.values()) <= 0):
        raise ValueError("Composição inválida")
    with conn:
        conn.execute("DELETE FROM classes_plataforma WHERE plataforma_id = ?", (plataforma_id,))
        conn.executemany(
            "INSERT INTO classes_plataforma (plataforma_id, classe, peso) VALUES (?, ?, ?)",
            [(plataforma_id, c, p) for c, p in pesos.items()],
        )


def dividir(valor_cent: int, pesos: dict[str, int]) -> dict[str, int]:
    """Divide um saldo pelas classes sem perder cêntimos (as partes somam sempre o saldo).

    Cada classe recebe a parte inteira; os cêntimos que sobram vão para os maiores restos (método de Hamilton),
    pela ordem das classes em caso de empate.
    """
    total = sum(pesos.values())
    partes = {c: valor_cent * p // total for c, p in pesos.items()}
    sobra = valor_cent - sum(partes.values())
    ordem = sorted(pesos, key=lambda c: (-(valor_cent * pesos[c] % total), _posicao(c)))
    for c in ordem[:sobra]:
        partes[c] += 1
    return partes


def _posicao(classe: str) -> int:
    return CODIGOS.index(classe) if classe in CODIGOS else len(CODIGOS)


# --- Alvos do IPS ------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Alvo:
    alvo: int  # centésimas de ponto
    margem: int | None  # idem; None = sem banda


def alvos(conn: sqlite3.Connection) -> dict[str, Alvo]:
    return {r["classe"]: Alvo(r["alvo"], r["margem"]) for r in conn.execute("SELECT classe, alvo, margem FROM ips_alvos")}


def validar_alvos(form: dict[str, str]) -> tuple[dict[str, Alvo], dict[str, str]]:
    """Campos `alvo_<classe>` e `margem_<classe>` -> (alvos, erros). Tudo em branco = sem alvos.

    Com algum alvo escrito, os alvos somam 100 %. Uma margem sem alvo é recusada; um alvo sem margem é aceite
    (o painel mostra a diferença sem dizer se está dentro ou fora).
    """
    resultado: dict[str, Alvo] = {}
    erros: dict[str, str] = {}
    for codigo in CODIGOS:
        alvo_txt = (form.get(f"alvo_{codigo}") or "").strip()
        margem_txt = (form.get(f"margem_{codigo}") or "").strip()
        alvo = margem = None
        if alvo_txt:
            try:
                alvo = pct_para_peso(alvo_txt)
            except ValueError:
                erros[f"alvo_{codigo}"] = "Percentagem inválida (0 a 100)"
        if margem_txt:
            try:
                margem = pct_para_peso(margem_txt)
            except ValueError:
                erros[f"margem_{codigo}"] = "Margem inválida (0 a 100)"
            if not alvo_txt:
                erros[f"margem_{codigo}"] = "Escreve também o alvo"
        if alvo is not None and f"margem_{codigo}" not in erros:
            resultado[codigo] = Alvo(alvo, margem)
    if not erros and resultado and sum(a.alvo for a in resultado.values()) != TOTAL:
        soma = sum(a.alvo for a in resultado.values())
        erros["_soma"] = f"Os alvos somam {peso_para_texto(soma)} %: têm de somar 100 %"
    return resultado, erros


def definir_alvos(conn: sqlite3.Connection, novos: dict[str, Alvo]) -> None:
    if novos and sum(a.alvo for a in novos.values()) != TOTAL:
        raise ValueError("Os alvos têm de somar 100 %")
    with conn:
        conn.execute("DELETE FROM ips_alvos")
        conn.executemany(
            "INSERT INTO ips_alvos (classe, alvo, margem) VALUES (?, ?, ?)",
            [(c, a.alvo, a.margem) for c, a in novos.items() if c in CODIGOS],
        )


# --- Textos do IPS -----------------------------------------------------------------------------------------------

def textos(conn: sqlite3.Connection) -> dict[str, str]:
    return {r["chave"]: r["texto"] for r in conn.execute("SELECT chave, texto FROM ips_textos")}


def revisto_em(conn: sqlite3.Connection) -> date | None:
    texto = textos(conn).get(REVISTO_EM)
    return date.fromisoformat(texto) if texto else None


def validar_textos(form: dict[str, str]) -> tuple[dict[str, str], dict[str, str]]:
    valores: dict[str, str] = {}
    erros: dict[str, str] = {}
    for chave, _, _ in TEXTOS:
        texto = (form.get(chave) or "").strip().replace("\r\n", "\n")
        if len(texto) > LIMITE_TEXTO:
            erros[chave] = f"No máximo {LIMITE_TEXTO} caracteres"
        valores[chave] = texto
    return valores, erros


def definir_textos(conn: sqlite3.Connection, valores: dict[str, str], hoje: date) -> None:
    """Grava os textos (em branco = apaga) e a data da revisão."""
    with conn:
        for chave, _, _ in TEXTOS:
            texto = valores.get(chave, "")
            if texto:
                conn.execute(
                    "INSERT INTO ips_textos (chave, texto) VALUES (?, ?) "
                    "ON CONFLICT (chave) DO UPDATE SET texto = excluded.texto", (chave, texto))
            else:
                conn.execute("DELETE FROM ips_textos WHERE chave = ?", (chave,))
        conn.execute(
            "INSERT INTO ips_textos (chave, texto) VALUES (?, ?) ON CONFLICT (chave) DO UPDATE SET texto = excluded.texto",
            (REVISTO_EM, hoje.isoformat()))


# --- Alocação por classe -----------------------------------------------------------------------------------------

@dataclass(frozen=True)
class LinhaClasse:
    classe: str
    rotulo: str
    cor: str
    valor_cent: int
    fracao: Fraction  # parte do património financeiro (0 a 1)
    alvo: Alvo | None = None

    @property
    def percentagem(self) -> float:
        """Só para mostrar."""
        return float(self.fracao * 100)

    @property
    def diferenca_pp(self) -> float | None:
        """Real - alvo, em pontos percentuais (positivo = acima do alvo)."""
        if self.alvo is None:
            return None
        return float(self.fracao * 100 - Fraction(self.alvo.alvo, 100))

    @property
    def estado(self) -> str | None:
        """'dentro', 'acima' ou 'abaixo' da banda alvo ± margem; None sem alvo ou sem margem."""
        if self.alvo is None or self.alvo.margem is None:
            return None
        diferenca = self.fracao * TOTAL - self.alvo.alvo  # em centésimas de ponto, exato
        if abs(diferenca) <= self.alvo.margem:
            return "dentro"
        return "acima" if diferenca > 0 else "abaixo"


@dataclass(frozen=True)
class Alocacao:
    linhas: tuple[LinhaClasse, ...]
    total_cent: int
    por_classificar_cent: int
    tem_alvos: bool

    @property
    def fora_da_banda(self) -> tuple[LinhaClasse, ...]:
        return tuple(l for l in self.linhas if l.estado in ("acima", "abaixo"))


def alocacao(conn: sqlite3.Connection, saldos: list[tuple[int, str, int]]) -> Alocacao:
    """Alocação por classe a partir de (plataforma_id, categoria, saldo) das plataformas a contar.

    Ficam de fora créditos, casa e saldos não positivos. As classes com alvo aparecem mesmo a zero.
    """
    escrita = composicao_escrita(conn)
    por_classe: dict[str, int] = {}
    for pid, categoria, saldo in saldos:
        if categoria in categorias.FORA_DO_FINANCEIRO or saldo is None or saldo <= 0:
            continue
        pesos, _ = composicao_efetiva(categoria, escrita.get(pid))
        for classe, parte in dividir(saldo, pesos).items():
            por_classe[classe] = por_classe.get(classe, 0) + parte
    total = sum(por_classe.values())
    definidos = alvos(conn)
    linhas = []
    for codigo, rotulo, cor in CLASSES + ((POR_CLASSIFICAR, ROTULO_POR_CLASSIFICAR, COR_POR_CLASSIFICAR),):
        valor = por_classe.get(codigo, 0)
        if not valor and codigo not in definidos:
            continue
        linhas.append(LinhaClasse(codigo, rotulo, cor, valor, Fraction(valor, total) if total else Fraction(0),
                                  definidos.get(codigo)))
    return Alocacao(tuple(linhas), total, por_classe.get(POR_CLASSIFICAR, 0), bool(definidos))


def saldos_atuais(conn: sqlite3.Connection) -> list[tuple[int, str, int]]:
    """(id, categoria, último saldo) das plataformas ativas: o que o ecrã /ips usa (o painel usa os seus saldos)."""
    return [
        (r["id"], r["categoria"], r["saldo_cent"])
        for r in conn.execute(
            """SELECT p.id, p.categoria,
                      (SELECT saldo_cent FROM registos_mensais r WHERE r.plataforma_id = p.id
                       ORDER BY mes DESC LIMIT 1) AS saldo_cent
               FROM plataformas p WHERE p.ativa = 1 ORDER BY p.ordem, p.id"""
        )
        if r["saldo_cent"] is not None
    ]
