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

**Saldo da Conta Principal** (secção 9): o registo M+1 da plataforma escolhida como Conta Principal (configuração
`extrato_conta_id`) tem o saldo lido na data da leitura; compara-se com o saldo corrido do extrato no **fim do dia
anterior** à leitura. Só se compara quando um extrato carregado foi gerado nesse dia ou depois (senão podem faltar
movimentos). Uma diferença é aviso, nunca bloqueia: é a melhor verificação de que o extrato está completo.
Quando não bate, segue-se o saldo corrido pelos movimentos dos dias a seguir (até `DIAS_LANCAMENTO_TARDIO` depois da
leitura): se o saldo do check-in aparecer nessa cadeia, a diferença são movimentos que o banco já descontava no saldo
lido mas só lançou depois (compras do fim de semana ou do dia 1, lançadas no dia útil seguinte). Mostra-se como
explicada, com a contagem, o total e as datas desses movimentos.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field, replace
from datetime import timedelta

from app import calc, checkin, configuracao
from app.classificacao import LIMITE_NOME, ErroValidacao
from app.extrato import normalizar
from app.extrato_resumo import mes_anterior, mes_seguinte, meses_completos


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
class SaldoConta:
    """Saldo da Conta Principal: check-in de M+1 vs saldo corrido do extrato no fim do dia anterior à leitura."""

    plataforma: str | None  # None = ainda não se escolheu a plataforma da Conta Principal
    data_leitura: str | None = None  # AAAA-MM-DD, do registo M+1
    dia: str | None = None  # AAAA-MM-DD: o dia anterior à leitura (o saldo do extrato é o do fim desse dia)
    checkin_cent: int | None = None
    extrato_cent: int | None = None
    motivo: str | None = None  # porque não se compara (falta o registo, a data, ou o extrato não chega lá)
    # movimentos lançados depois do dia anterior à leitura que explicam a diferença (já estavam no saldo lido)
    tardios: int = 0
    tardios_cent: int = 0  # soma desses movimentos (negativo = saídas)
    tardios_ate: str | None = None  # AAAA-MM-DD do último deles

    @property
    def explicada(self) -> bool:
        """A diferença é exatamente a de movimentos lançados depois da leitura."""
        return self.tardios > 0

    @property
    def tardios_ate_texto(self) -> str:
        return _ddmmaaaa(self.tardios_ate) if self.tardios_ate else ""

    @property
    def leitura_texto(self) -> str:
        return _ddmmaaaa(self.data_leitura) if self.data_leitura else ""

    @property
    def dia_texto(self) -> str:
        return _ddmmaaaa(self.dia) if self.dia else ""

    @property
    def diferenca_cent(self) -> int | None:
        """Extrato − check-in (positivo = o extrato tem mais do que o check-in leu)."""
        if self.checkin_cent is None or self.extrato_cent is None:
            return None
        return self.extrato_cent - self.checkin_cent


def saldo_no_fim_do_dia(conn: sqlite3.Connection, dia: str) -> int | None:
    """Saldo corrido do extrato no fim do dia (AAAA-MM-DD), pelo último dia com movimentos até lá; None sem nenhum.

    Dentro de um dia, o último movimento é o que deixa um saldo de que nenhum outro desse dia parte (a ordem do
    ficheiro não fica gravada); se isso não decidir (movimentos de 0 €), fica o último gravado.
    """
    ultimo = conn.execute(
        "SELECT MAX(data_operacao) FROM extrato_movimentos WHERE data_operacao <= ?", (dia,)).fetchone()[0]
    if ultimo is None:
        return None
    linhas = conn.execute(
        "SELECT saldo_cent, montante_cent FROM extrato_movimentos WHERE data_operacao = ? ORDER BY id",
        (ultimo,)).fetchall()
    partidas = {r["saldo_cent"] - r["montante_cent"] for r in linhas}
    finais = [r["saldo_cent"] for r in linhas if r["saldo_cent"] not in partidas]
    return finais[0] if len(finais) == 1 else linhas[-1]["saldo_cent"]


def saldo_conta(conn: sqlite3.Connection, mes: str) -> SaldoConta:
    """Saldo da Conta Principal para o mês M do extrato (registo M+1)."""
    seguinte = mes_seguinte(mes)
    pid = configuracao.obter_conta_extrato(conn)
    if pid is None:
        return SaldoConta(None)
    nome = conn.execute("SELECT nome FROM plataformas WHERE id = ?", (pid,)).fetchone()["nome"]
    registo = conn.execute(
        "SELECT saldo_cent, data_leitura FROM registos_mensais WHERE plataforma_id = ? AND mes = ?",
        (pid, seguinte)).fetchone()
    if registo is None:
        return SaldoConta(nome, motivo=f"ainda sem o check-in de {calc.formatar_mes(seguinte)}")
    leitura = checkin.ler_data(registo["data_leitura"])
    if leitura is None:
        return SaldoConta(nome, checkin_cent=registo["saldo_cent"],
                          motivo=f"o check-in de {calc.formatar_mes(seguinte)} não tem a data da leitura")
    dia = (leitura - timedelta(days=1)).isoformat()
    base = SaldoConta(nome, leitura.isoformat(), dia, registo["saldo_cent"])
    geracao = conn.execute("SELECT MAX(data_geracao) FROM extrato_importacoes").fetchone()[0]
    if geracao is None or geracao < leitura.isoformat():
        return replace(base, motivo=(
            f"o extrato carregado não chega ao fim de {_ddmmaaaa(dia)}: carregue um extrato gerado a "
            f"{_ddmmaaaa(leitura.isoformat())} ou depois"))
    extrato = saldo_no_fim_do_dia(conn, dia)
    if extrato is None:
        return replace(base, motivo=f"o extrato não tem movimentos até {_ddmmaaaa(dia)}")
    resultado = replace(base, extrato_cent=extrato)
    if extrato != registo["saldo_cent"]:
        ate = (leitura + timedelta(days=DIAS_LANCAMENTO_TARDIO)).isoformat()
        tardios = _lancados_depois(conn, dia, ate, extrato, registo["saldo_cent"])
        if tardios:
            resultado = replace(resultado, tardios=len(tardios),
                                tardios_cent=sum(r["montante_cent"] for r in tardios),
                                tardios_ate=tardios[-1]["data_operacao"])
    return resultado


DIAS_LANCAMENTO_TARDIO = 4  # cobre um fim de semana prolongado (ex.: leitura num sábado, lançamento na terça)
MAX_TARDIOS = 30


def _lancados_depois(conn: sqlite3.Connection, dia: str, ate: str, inicio_cent: int, alvo_cent: int) -> list:
    """Movimentos depois de `dia` (até `ate`, inclusive) que levam o saldo de `inicio_cent` a `alvo_cent`.

    Segue a cadeia do saldo corrido (cada movimento parte do saldo deixado pelo anterior), pela ordem das datas;
    devolve a sequência mais curta que chega ao alvo, ou [] se a cadeia não chegar lá ou se partir.
    """
    linhas = conn.execute(
        "SELECT data_operacao, montante_cent, saldo_cent FROM extrato_movimentos "
        "WHERE data_operacao > ? AND data_operacao <= ? ORDER BY data_operacao, id", (dia, ate)).fetchall()
    restantes = list(linhas)
    saldo, cadeia = inicio_cent, []
    while restantes and len(cadeia) < MAX_TARDIOS:
        primeiro_dia = restantes[0]["data_operacao"]
        seguinte = next((r for r in restantes if r["data_operacao"] == primeiro_dia
                         and r["saldo_cent"] - r["montante_cent"] == saldo), None)
        if seguinte is None:
            return []
        restantes.remove(seguinte)
        cadeia.append(seguinte)
        saldo = seguinte["saldo_cent"]
        if saldo == alvo_cent:
            return cadeia
    return []


def _ddmmaaaa(iso: str) -> str:
    return f"{iso[8:10]}-{iso[5:7]}-{iso[:4]}"


@dataclass(frozen=True)
class Conferencia:
    mes: str
    mes_checkin: str  # M+1
    ha_checkin: bool  # há algum registo no check-in de M+1
    linhas: tuple[LinhaConferencia, ...]
    sem_ligacao: tuple[tuple[str, int], ...]  # (plataforma, aporte) no check-in sem ligação ao extrato
    saldo: SaldoConta = field(default_factory=lambda: SaldoConta(None))

    @property
    def diferencas(self) -> int:
        return sum(1 for l in self.linhas if l.diferenca_cent)


def _saidas(conn: sqlite3.Connection, mes: str, rota_de: dict[int, int]) -> tuple[dict[int, int], dict[int, int]]:
    """O que saiu da Conta Principal no mês, por rota e por plataforma fora das rotas (positivo; entradas abatem)."""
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
    return por_rota, por_plataforma


@dataclass(frozen=True)
class AportesDoExtrato:
    """Aportes do check-in de M+1 lidos no extrato de M. São uma proposta: só fica gravado o que o dono confirmar."""

    mes: str  # M
    completo: bool
    pendentes: int  # movimentos por classificar: podem faltar aportes
    por_plataforma: dict[int, int]
    a_dividir: tuple[tuple[str, int, tuple[str, ...]], ...]  # rotas com vários destinos: (nome, total, destinos)


def aportes_do_extrato(conn: sqlite3.Connection, mes_checkin: str) -> AportesDoExtrato | None:
    """None sem movimentos no mês anterior ao do check-in ou sem nada ligado a plataformas.

    Uma rota com um só destino dá o aporte desse destino; com vários, o extrato só sabe o total. Uma plataforma
    ligada sem movimentos dá 0, mas só com o mês completo (antes disso o movimento ainda pode aparecer).
    """
    mes = mes_anterior(mes_checkin)
    pendentes, total = conn.execute(
        "SELECT COALESCE(SUM(categoria_id IS NULL), 0), COUNT(*) FROM extrato_movimentos "
        "WHERE data_operacao LIKE ? || '-%'", (mes,)).fetchone()
    if not total:
        return None
    completo = mes in meses_completos(conn)
    lista_rotas = rotas(conn)
    rota_de = {pid: r.id for r in lista_rotas for pid in r.destino_ids}
    por_rota, por_plataforma = _saidas(conn, mes, rota_de)
    if completo:
        for r in conn.execute("SELECT DISTINCT plataforma_id FROM extrato_categorias "
                              "WHERE plataforma_id IS NOT NULL AND ativa = 1"):
            if r["plataforma_id"] not in rota_de:
                por_plataforma.setdefault(r["plataforma_id"], 0)
    com_ligacao = {r["rota_id"] for r in conn.execute(
        "SELECT DISTINCT rota_id FROM extrato_categorias WHERE rota_id IS NOT NULL")}
    a_dividir = []
    for r in lista_rotas:
        valor = por_rota.get(r.id, 0)
        if len(r.destinos) == 1 and (valor or (completo and r.id in com_ligacao)):
            por_plataforma[r.destinos[0][0]] = valor
        elif len(r.destinos) > 1 and valor:
            a_dividir.append((r.nome, valor, tuple(n for _, n in r.destinos)))
    por_plataforma.pop(configuracao.obter_conta_extrato(conn), None)
    if not por_plataforma and not a_dividir:
        return None
    return AportesDoExtrato(mes, completo, pendentes, por_plataforma, tuple(a_dividir))


def conferencia(conn: sqlite3.Connection, mes: str) -> Conferencia:
    """Conferência do mês M (AAAA-MM) do extrato com os aportes do check-in de M+1."""
    calc.mes_para_indice(mes)
    seguinte = mes_seguinte(mes)
    plataformas = {
        r["id"]: r for r in conn.execute("SELECT id, nome, categoria, ordem FROM plataformas")
    }
    aportes = {r["plataforma_id"]: r["aporte_cent"] for r in conn.execute(
        "SELECT plataforma_id, aporte_cent FROM registos_mensais WHERE mes = ?", (seguinte,))}

    conta = configuracao.obter_conta_extrato(conn)  # a Conta Principal não é destino: o seu aporte não se confere
    lista_rotas = rotas(conn)
    rota_de = {pid: r.id for r in lista_rotas for pid in r.destino_ids}
    ligadas = {r[0] for r in conn.execute(
        "SELECT DISTINCT plataforma_id FROM extrato_categorias WHERE plataforma_id IS NOT NULL")}

    por_rota, por_plataforma = _saidas(conn, mes, rota_de)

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
        if aporte and pid not in ligadas and pid not in rota_de and pid != conta
    )
    return Conferencia(mes, seguinte, bool(aportes), tuple(linhas), sem_ligacao, saldo_conta(conn, mes))
