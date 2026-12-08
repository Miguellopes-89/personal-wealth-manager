"""Extrato da Conta Principal, fase 5: rotas e conferência com o check-in (docs/especificacao-extratos.md, secção 8).

Lógica sem web (o ecrã das rotas está em `app/rotas_conferencia.py`; a conferência aparece em /extrato). Esquema
v10, sem tabelas novas: `extrato_rotas`, `extrato_rota_destinos` e as ligações das categorias (`plataforma_id` ou
`rota_id`) já existiam.

**Rota:** caminho do dinheiro da Conta Principal até às plataformas por uma conta intermédia (ex.: a conta para onde
se transfere e de onde o dinheiro segue para duas corretoras). Confere-se pelo total: o que saiu para a rota vs a
soma dos aportes das plataformas de destino. Uma plataforma só pode ser destino de uma rota.

**Conferência do mês M** com os aportes do registo **M+1** (a "fotografia" do dia 1 mostra o mês anterior):
- categoria ligada a uma plataforma: o que saiu (positivo; entradas, como levantamentos da plataforma, abatem) vs
  o aporte dessa plataforma. Créditos: a prestação vs o aporte (a prestação gravada no check-in);
- categoria ligada a uma rota, mais as categorias ligadas diretamente a plataformas dessa rota: o total vs a soma
  dos aportes dos destinos;
- aportes do check-in de plataformas sem nenhuma ligação ao extrato aparecem à parte (não há com que comparar).
**Nunca altera o check-in**: só mostra as diferenças.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from app import calc
from app.classificacao import LIMITE_NOME, ErroValidacao
from app.extrato import normalizar
from app.extrato_resumo import mes_seguinte


# --- Rotas --------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Rota:
    id: int
    nome: str
    conta_intermedia_id: int | None
    conta_intermedia: str | None
    destinos: tuple[tuple[int, str], ...]  # (plataforma_id, nome)
    n_categorias: int  # categorias ligadas: com alguma, a rota não se apaga

    @property
    def destino_ids(self) -> set[int]:
        return {pid for pid, _ in self.destinos}


def rotas(conn: sqlite3.Connection) -> list[Rota]:
    destinos: dict[int, list[tuple[int, str]]] = {}
    for r in conn.execute(
        """SELECT d.rota_id, p.id, p.nome FROM extrato_rota_destinos d JOIN plataformas p ON p.id = d.plataforma_id
           ORDER BY p.ordem, p.nome"""
    ):
        destinos.setdefault(r["rota_id"], []).append((r["id"], r["nome"]))
    return [
        Rota(r["id"], r["nome"], r["conta_intermedia_id"], r["conta"], tuple(destinos.get(r["id"], ())), r["n_cat"])
        for r in conn.execute(
            """SELECT r.id, r.nome, r.conta_intermedia_id, p.nome AS conta,
                      (SELECT COUNT(*) FROM extrato_categorias c WHERE c.rota_id = r.id) AS n_cat
               FROM extrato_rotas r LEFT JOIN plataformas p ON p.id = r.conta_intermedia_id
               ORDER BY r.nome COLLATE NOCASE"""
        )
    ]


def rota(conn: sqlite3.Connection, rota_id: int) -> Rota:
    r = next((r for r in rotas(conn) if r.id == rota_id), None)
    if r is None:
        raise LookupError("Rota inexistente")
    return r


def _validar(conn: sqlite3.Connection, nome: str, conta_intermedia_id: int | None, destinos: list[int],
             exceto: int | None) -> tuple[str, int | None, list[int]]:
    erros: dict[str, str] = {}
    nome = " ".join((nome or "").split())
    if not nome:
        erros["nome"] = "Escreva o nome da rota"
    elif len(nome) > LIMITE_NOME:
        erros["nome"] = f"O nome tem no máximo {LIMITE_NOME} caracteres"
    else:
        for r in conn.execute("SELECT id, nome FROM extrato_rotas"):
            if r["id"] != exceto and normalizar(r["nome"]) == normalizar(nome):
                erros["nome"] = f"Já existe a rota {r['nome']!r}"
    existentes = {r["id"]: r["nome"] for r in conn.execute("SELECT id, nome FROM plataformas")}
    if conta_intermedia_id is not None and conta_intermedia_id not in existentes:
        erros["conta"] = "Plataforma inexistente"
    destinos = sorted(set(destinos))
    if any(d not in existentes for d in destinos):
        erros["destinos"] = "Plataforma inexistente"
    else:
        for outra in rotas(conn):
            repetidos = [existentes[d] for d in destinos if outra.id != exceto and d in outra.destino_ids]
            if repetidos:
                erros["destinos"] = (f"{', '.join(repetidos)} já é destino da rota {outra.nome!r}: uma plataforma só "
                                     "pode estar numa rota")
                break
    if erros:
        raise ErroValidacao(erros)
    return nome, conta_intermedia_id, destinos


def criar_rota(conn: sqlite3.Connection, nome: str, conta_intermedia_id: int | None, destinos: list[int]) -> int:
    nome, conta, destinos = _validar(conn, nome, conta_intermedia_id, destinos, None)
    with conn:
        rota_id = conn.execute("INSERT INTO extrato_rotas (nome, conta_intermedia_id) VALUES (?, ?)",
                               (nome, conta)).lastrowid
        conn.executemany("INSERT INTO extrato_rota_destinos VALUES (?, ?)", [(rota_id, d) for d in destinos])
    return rota_id


def editar_rota(conn: sqlite3.Connection, rota_id: int, nome: str, conta_intermedia_id: int | None,
                destinos: list[int]) -> None:
    rota(conn, rota_id)
    nome, conta, destinos = _validar(conn, nome, conta_intermedia_id, destinos, rota_id)
    with conn:
        conn.execute("UPDATE extrato_rotas SET nome = ?, conta_intermedia_id = ? WHERE id = ?", (nome, conta, rota_id))
        conn.execute("DELETE FROM extrato_rota_destinos WHERE rota_id = ?", (rota_id,))
        conn.executemany("INSERT INTO extrato_rota_destinos VALUES (?, ?)", [(rota_id, d) for d in destinos])


def apagar_rota(conn: sqlite3.Connection, rota_id: int) -> None:
    r = rota(conn, rota_id)
    if r.n_categorias:
        raise ValueError(f"{r.nome!r} está ligada a {r.n_categorias} categoria(s): ligue-as a outra coisa antes de "
                         "apagar a rota")
    with conn:
        conn.execute("DELETE FROM extrato_rotas WHERE id = ?", (rota_id,))


# --- Conferência --------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class LinhaConferencia:
    tipo: str  # 'rota', 'plataforma' ou 'credito'
    nome: str
    extrato_cent: int  # o que saiu da Conta Principal no mês (positivo; entradas abatem)
    checkin_cent: int | None  # aportes do registo M+1; None = nenhuma plataforma com registo nesse mês
    destinos: tuple[str, ...] = ()  # rota: as plataformas de destino
    sem_registo: tuple[str, ...] = ()  # plataformas sem registo no check-in de M+1 (o aporte não entra)

    @property
    def diferenca_cent(self) -> int | None:
        """Extrato − check-in (positivo = saiu mais do que o check-in diz que entrou)."""
        return None if self.checkin_cent is None else self.extrato_cent - self.checkin_cent


@dataclass(frozen=True)
class Conferencia:
    mes: str
    mes_checkin: str  # M+1
    ha_checkin: bool  # há algum registo no check-in de M+1
    linhas: tuple[LinhaConferencia, ...]
    sem_ligacao: tuple[tuple[str, int], ...]  # (plataforma, aporte) no check-in sem ligação ao extrato

    @property
    def diferencas(self) -> int:
        return sum(1 for l in self.linhas if l.diferenca_cent)


def conferencia(conn: sqlite3.Connection, mes: str) -> Conferencia:
    """Conferência do mês M (AAAA-MM) do extrato com os aportes do check-in de M+1."""
    calc.mes_para_indice(mes)
    seguinte = mes_seguinte(mes)
    plataformas = {
        r["id"]: r for r in conn.execute("SELECT id, nome, categoria, ordem FROM plataformas")
    }
    aportes = {r["plataforma_id"]: r["aporte_cent"] for r in conn.execute(
        "SELECT plataforma_id, aporte_cent FROM registos_mensais WHERE mes = ?", (seguinte,))}

    lista_rotas = rotas(conn)
    rota_de = {pid: r.id for r in lista_rotas for pid in r.destino_ids}
    ligadas = {r[0] for r in conn.execute(
        "SELECT DISTINCT plataforma_id FROM extrato_categorias WHERE plataforma_id IS NOT NULL")}

    por_rota: dict[int, int] = {}
    por_plataforma: dict[int, int] = {}
    for r in conn.execute(
        """SELECT c.plataforma_id, c.rota_id, SUM(m.montante_cent) AS soma
           FROM extrato_movimentos m JOIN extrato_categorias c ON c.id = m.categoria_id
           WHERE m.data_operacao LIKE ? || '-%' AND (c.plataforma_id IS NOT NULL OR c.rota_id IS NOT NULL)
           GROUP BY c.plataforma_id, c.rota_id""",
        (mes,),
    ):
        saiu = -r["soma"]
        if r["rota_id"] is not None:
            por_rota[r["rota_id"]] = por_rota.get(r["rota_id"], 0) + saiu
        elif r["plataforma_id"] in rota_de:  # direto a uma plataforma de uma rota: conta no total da rota
            rid = rota_de[r["plataforma_id"]]
            por_rota[rid] = por_rota.get(rid, 0) + saiu
        else:
            por_plataforma[r["plataforma_id"]] = por_plataforma.get(r["plataforma_id"], 0) + saiu

    linhas: list[LinhaConferencia] = []
    for r in lista_rotas:
        com_registo = [pid for pid in r.destino_ids if pid in aportes]
        extrato = por_rota.get(r.id, 0)
        checkin = sum(aportes[pid] for pid in com_registo) if com_registo else None
        if extrato or checkin:
            linhas.append(LinhaConferencia(
                "rota", r.nome, extrato, checkin, tuple(n for _, n in r.destinos),
                tuple(n for pid, n in r.destinos if pid not in aportes)))

    def ordem(pid: int):
        p = plataformas[pid]
        return (p["categoria"] == "credito", p["ordem"], p["nome"].lower())

    for pid in sorted(ligadas - set(rota_de), key=ordem):
        extrato = por_plataforma.get(pid, 0)
        checkin = aportes.get(pid)
        if extrato or checkin:
            p = plataformas[pid]
            linhas.append(LinhaConferencia(
                "credito" if p["categoria"] == "credito" else "plataforma", p["nome"], extrato, checkin,
                sem_registo=() if pid in aportes else (p["nome"],)))

    sem_ligacao = tuple(
        (plataformas[pid]["nome"], aporte)
        for pid, aporte in sorted(aportes.items(), key=lambda x: (plataformas[x[0]]["ordem"],
                                                                  plataformas[x[0]]["nome"].lower()))
        if aporte and pid not in ligadas and pid not in rota_de
    )
    return Conferencia(mes, seguinte, bool(aportes), tuple(linhas), sem_ligacao)
