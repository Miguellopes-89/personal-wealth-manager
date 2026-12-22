"""Ecrã do check-in mensal (/checkin): saldos, aportes, caixas do Desafio e valores dos índices do mês.

A lógica está em `checkin.py`. Saiu de main.py a 11/12/2026.
"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app import categorias, checkin, db, extrato_conferencia, indices
from app.web import AVISOS, backup_depois_de_mudar as _backup_depois_de_mudar, templates

router = APIRouter()


def _linhas_indices(conn, mes, textos=None, erros=None) -> list[dict]:
    """Índices ativos no check-in: valor deste mês (gravado ou escrito) e o último anterior como referência."""
    textos, erros = textos or {}, erros or {}
    gravados = indices.valores_do_mes(conn, mes)
    rotulos = categorias.rotulos(conn)
    linhas = []
    for i in indices.listar(conn, so_ativos=True):
        anterior = conn.execute(
            "SELECT mes, valor FROM valores_indice WHERE indice_id = ? AND mes < ? ORDER BY mes DESC LIMIT 1",
            (i.id, mes),
        ).fetchone()
        por_defeito = indices.valor_para_texto(gravados[i.id]) if i.id in gravados else ""
        linhas.append({
            "i": i, "perimetro": rotulos.get(i.perimetro, i.perimetro) if i.perimetro else "Património todo",
            "texto": textos.get(i.id, por_defeito), "erro": erros.get(i.id), "registado": i.id in gravados,
            "anterior": (anterior["mes"], indices.valor_para_texto(anterior["valor"])) if anterior else None,
        })
    return linhas


def _contexto(conn, mes, data_leitura, valores=None, erros=None, resultado=None, erro_geral=None,
              marcados=None, textos_indices=None, erros_indices=None) -> dict:
    """Prepara o ecrã: `valores` são os textos que o utilizador escreveu (para não os perder num erro);
    `marcados`, as caixas do desafio que ele tinha marcadas (plataforma -> datas AAAA-MM-DD);
    `textos_indices` / `erros_indices`, o mesmo para os valores dos índices (v6)."""
    valores = valores or {}
    erros = erros or {}
    marcados = marcados or {}
    do_extrato = extrato_conferencia.aportes_do_extrato(conn, mes)
    linhas = []
    for l in checkin.linhas_checkin(conn, mes, data_leitura):
        por_defeito = (
            checkin.cent_para_texto(l.saldo_cent) if l.saldo_cent is not None else "",
            checkin.cent_para_texto(l.aporte_cent),
        )
        saldo, aporte = valores.get(l.plataforma_id, por_defeito)
        caixas = marcados.get(l.plataforma_id, {d.isoformat() for d in l.domingos_marcados})
        linhas.append({"l": l, "saldo": saldo, "aporte": aporte, "erro": erros.get(l.plataforma_id),
                       "marcados": caixas,
                       # no primeiro registo o saldo é o inicial: não há aporte a propor
                       "extrato": do_extrato.por_plataforma.get(l.plataforma_id)
                       if do_extrato and l.saldo_anterior_cent is not None else None})
    return {
        "mes": mes,
        "data_leitura": data_leitura.isoformat(),
        "linhas": linhas,
        "do_extrato": do_extrato,
        "resultado": resultado,
        "avisos": AVISOS,
        "erro_geral": erro_geral,
        "por_gravar": bool(erros or erros_indices),  # voltou de um erro: os valores no ecrã não estão gravados
        "linhas_indices": _linhas_indices(conn, mes, textos_indices, erros_indices),
    }


def _data_do_formulario(texto: str | None, mes: str) -> date:
    """Data da leitura escrita pelo utilizador; em branco = a de defeito do mês. Levanta ValueError se inválida."""
    texto = (texto or "").strip()
    if not texto:
        return checkin.data_por_defeito(mes)
    try:
        data = date.fromisoformat(texto)
    except ValueError:
        raise ValueError(f"Data da leitura inválida: {texto!r} (esperado AAAA-MM-DD)") from None
    checkin.validar_data_leitura(data, mes)
    return data


def _data_para_ver(conn, texto: str | None, mes: str) -> date:
    """Data a mostrar no ecrã. Sem data escolhida: a já gravada nesse mês, ou a de defeito.

    Uma data que não serve para o mês (ex.: depois de mudar de mês) volta à de defeito. Na gravação a
    validação é estrita; aqui o campo mostra sempre a data que vai ser usada.
    """
    if not (texto or "").strip():
        gravada = checkin.data_gravada(conn, mes)
        if gravada is not None:
            return gravada
    try:
        return _data_do_formulario(texto, mes)
    except ValueError:
        return checkin.data_por_defeito(mes)


@router.get("/checkin", response_class=HTMLResponse)
def checkin_ver(request: Request, mes: str | None = None, data: str | None = None):
    atual = checkin.mes_de(date.today())
    mes = (mes or atual).strip()
    erro_geral = None
    try:
        checkin.validar_mes(mes)
    except ValueError as exc:
        erro_geral, mes = str(exc), atual
    conn = db.connect()
    try:
        data_leitura = _data_para_ver(conn, data, mes)
        contexto = _contexto(conn, mes, data_leitura, erro_geral=erro_geral)
    finally:
        conn.close()
    return templates.TemplateResponse(request, "checkin.html", contexto, status_code=400 if erro_geral else 200)


@router.post("/checkin", response_class=HTMLResponse)
async def checkin_gravar(request: Request):
    form = await request.form()
    mes = str(form.get("mes", "")).strip()

    entradas: list[checkin.Entrada] = []
    valores: dict[int, tuple[str, str]] = {}
    marcados: dict[int, set[str]] = {}
    for chave, valor in form.items():
        if not chave.startswith("saldo_"):
            continue
        try:
            pid = int(chave[len("saldo_"):])
        except ValueError:
            continue
        aporte = str(form.get(f"aporte_{pid}", ""))
        # A linha traz caixas do desafio (marcador escondido): as não marcadas não chegam no formulário.
        domingos = tuple(str(d) for d in form.getlist(f"domingo_{pid}")) if form.get(f"desafio_{pid}") else None
        entradas.append(checkin.Entrada(pid, str(valor), aporte, domingos))
        valores[pid] = (str(valor), aporte)
        if domingos is not None:
            marcados[pid] = set(domingos)
    textos_indices: dict[int, str] = {}
    for chave, valor in form.items():
        if chave.startswith("indice_"):
            try:
                textos_indices[int(chave[len("indice_"):])] = str(valor)
            except ValueError:
                continue

    conn = db.connect()
    try:
        try:
            data = _data_do_formulario(str(form.get("data", "")), mes)
            resultado = checkin.gravar_checkin(conn, mes, entradas, date.today(), data_leitura=data,
                                               valores_indices=textos_indices)
        except ValueError as exc:  # mês ou data inválidos ou futuros
            mes_atual = checkin.mes_de(date.today())
            contexto = _contexto(conn, mes_atual, checkin.data_por_defeito(mes_atual), erro_geral=str(exc))
            return templates.TemplateResponse(request, "checkin.html", contexto, status_code=400)
        if not resultado.ok:
            contexto = _contexto(
                conn, mes, data, valores=valores, erros=resultado.erros, marcados=marcados,
                textos_indices=textos_indices, erros_indices=resultado.erros_indices,
                erro_geral="Nada foi gravado: corrige as linhas assinaladas.",
            )
            return templates.TemplateResponse(request, "checkin.html", contexto, status_code=422)
        contexto = _contexto(conn, mes, data, resultado=resultado)
        # os dados já estão gravados: uma cópia falhada avisa, não desfaz
        contexto["aviso_backup"] = _backup_depois_de_mudar(conn)
    finally:
        conn.close()
    return templates.TemplateResponse(request, "checkin.html", contexto)
