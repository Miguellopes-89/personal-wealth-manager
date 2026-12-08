"""Ecrãs do extrato, fase 3: categorias (`/extrato/categorias`), regras (`/extrato/regras`) e revisão dos movimentos
por classificar (`/extrato/revisao`). A lógica está em `app/classificacao.py`.

Como nos outros ecrãs, um POST devolve a página já atualizada (com a mensagem) ou com o erro junto do campo e o que
foi escrito; cada gravação faz a cópia de segurança.
"""
from __future__ import annotations

import re

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app import classificacao as cl
from app import db
from app.web import backup_depois_de_mudar, form_texto, templates

router = APIRouter()

_RE_MES = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def _inteiro(texto) -> int | None:
    try:
        return int(texto)
    except (TypeError, ValueError):
        return None


def _direcao(form) -> int:
    return -1 if form.get("direcao") == "subir" else 1


# --- Categorias ---------------------------------------------------------------------------------------------------

def _ecra_categorias(request: Request, conn, *, msg=None, erros=None, escrito=None, aviso_backup=None,
                     saltar_para=None, status_code=200):
    """`erros` / `escrito`: por chave da linha ("g12", "c34", "novo-despesa", "nova-g12"), o erro e o que se
    escreveu (dicionário do formulário)."""
    contexto = {
        "arvore": cl.arvore(conn),
        "grupos": [(t, rot, g) for t, rot, gs in cl.arvore(conn) for g in gs],
        "plataformas": conn.execute(
            "SELECT id, nome, ativa FROM plataformas ORDER BY ativa DESC, ordem, nome").fetchall(),
        "rotas": conn.execute("SELECT id, nome FROM extrato_rotas ORDER BY nome COLLATE NOCASE").fetchall(),
        "rotulos_tipo": cl.ROTULOS_TIPO, "motivo_protegida": cl.MOTIVO_PROTEGIDA,
        "msg": msg, "erros": erros or {}, "escrito": escrito or {}, "aviso_backup": aviso_backup,
        "saltar_para": saltar_para,
    }
    return templates.TemplateResponse(request, "extrato_categorias.html", contexto, status_code=status_code)


def _mudou(request, conn, msg, ancora):
    aviso = backup_depois_de_mudar(conn)
    return _ecra_categorias(request, conn, msg=msg, aviso_backup=aviso, saltar_para=ancora)


def _falhou(request, conn, chave, form, erro, status_code=422):
    return _ecra_categorias(request, conn, erros={chave: erro}, escrito={chave: form}, saltar_para=chave,
                            status_code=status_code)


@router.get("/extrato/categorias", response_class=HTMLResponse)
def categorias_ver(request: Request):
    conn = db.connect()
    try:
        return _ecra_categorias(request, conn)
    finally:
        conn.close()


@router.post("/extrato/grupos", response_class=HTMLResponse)
async def grupo_criar(request: Request):
    form = form_texto(await request.form())
    tipo = form.get("tipo", "")
    conn = db.connect()
    try:
        try:
            grupo_id = cl.criar_grupo(conn, tipo, form.get("nome", ""))
        except ValueError as exc:
            return _falhou(request, conn, f"novo-{tipo}", form, str(exc))
        return _mudou(request, conn, "Grupo criado: já lhe pode acrescentar categorias.", f"g{grupo_id}")
    finally:
        conn.close()


@router.post("/extrato/grupos/{grupo_id}", response_class=HTMLResponse)
async def grupo_renomear(request: Request, grupo_id: int):
    form = form_texto(await request.form())
    conn = db.connect()
    try:
        try:
            cl.renomear_grupo(conn, grupo_id, form.get("nome", ""))
        except LookupError as exc:
            return _falhou(request, conn, f"g{grupo_id}", form, str(exc), 404)
        except ValueError as exc:
            return _falhou(request, conn, f"g{grupo_id}", form, str(exc))
        return _mudou(request, conn, "Grupo renomeado.", f"g{grupo_id}")
    finally:
        conn.close()


@router.post("/extrato/grupos/{grupo_id}/mover", response_class=HTMLResponse)
async def grupo_mover(request: Request, grupo_id: int):
    form = form_texto(await request.form())
    conn = db.connect()
    try:
        try:
            cl.mover_grupo(conn, grupo_id, _direcao(form))
        except LookupError as exc:
            return _falhou(request, conn, f"g{grupo_id}", {}, str(exc), 404)
        return _mudou(request, conn, "Ordem dos grupos gravada.", f"g{grupo_id}")
    finally:
        conn.close()


@router.post("/extrato/grupos/{grupo_id}/apagar", response_class=HTMLResponse)
def grupo_apagar(request: Request, grupo_id: int):
    conn = db.connect()
    try:
        try:
            cl.apagar_grupo(conn, grupo_id)
        except LookupError as exc:
            return _falhou(request, conn, f"g{grupo_id}", {}, str(exc), 404)
        except ValueError as exc:
            return _falhou(request, conn, f"g{grupo_id}", {}, str(exc))
        return _mudou(request, conn, "Grupo apagado.", None)
    finally:
        conn.close()


@router.post("/extrato/categorias", response_class=HTMLResponse)
async def categoria_criar(request: Request):
    form = form_texto(await request.form())
    grupo_id = _inteiro(form.get("grupo"))
    chave = f"nova-g{grupo_id}"
    conn = db.connect()
    try:
        try:
            if grupo_id is None:
                raise LookupError("Grupo inexistente")
            categoria_id = cl.criar_categoria(conn, grupo_id, form.get("nome", ""))
        except LookupError as exc:
            return _falhou(request, conn, chave, form, str(exc), 404)
        except ValueError as exc:
            return _falhou(request, conn, chave, form, str(exc))
        return _mudou(request, conn, "Categoria criada: já a pode escolher na revisão.", f"c{categoria_id}")
    finally:
        conn.close()


@router.post("/extrato/categorias/{categoria_id}", response_class=HTMLResponse)
async def categoria_editar(request: Request, categoria_id: int):
    form = form_texto(await request.form())
    chave = f"c{categoria_id}"
    conn = db.connect()
    try:
        try:
            grupo_id = _inteiro(form.get("grupo"))
            if grupo_id is None:
                raise ValueError("Escolha o grupo")
            # "Ligação": "" = nenhuma, "<id>" = plataforma, "r<id>" = rota (fase 5).
            ligacao = form.get("plataforma") or ""
            plataforma_id = rota_id = None
            if ligacao.startswith("r"):
                rota_id = _inteiro(ligacao[1:])
                if rota_id is None:
                    raise ValueError("Rota inexistente")
            elif ligacao:
                plataforma_id = _inteiro(ligacao)
                if plataforma_id is None:
                    raise ValueError("Plataforma inexistente")
            cl.editar_categoria(conn, categoria_id, nome=form.get("nome", ""), grupo_id=grupo_id,
                                plataforma_id=plataforma_id, rota_id=rota_id, ativa=form.get("ativa") == "1")
        except LookupError as exc:
            return _falhou(request, conn, chave, form, str(exc), 404)
        except ValueError as exc:
            return _falhou(request, conn, chave, form, str(exc))
        return _mudou(request, conn, "Categoria gravada.", chave)
    finally:
        conn.close()


@router.post("/extrato/categorias/{categoria_id}/mover", response_class=HTMLResponse)
async def categoria_mover(request: Request, categoria_id: int):
    form = form_texto(await request.form())
    conn = db.connect()
    try:
        try:
            cl.mover_categoria(conn, categoria_id, _direcao(form))
        except LookupError as exc:
            return _falhou(request, conn, f"c{categoria_id}", {}, str(exc), 404)
        return _mudou(request, conn, "Ordem das categorias gravada.", f"c{categoria_id}")
    finally:
        conn.close()


@router.post("/extrato/categorias/{categoria_id}/apagar", response_class=HTMLResponse)
def categoria_apagar(request: Request, categoria_id: int):
    conn = db.connect()
    try:
        try:
            cl.apagar_categoria(conn, categoria_id)
        except LookupError as exc:
            return _falhou(request, conn, f"c{categoria_id}", {}, str(exc), 404)
        except ValueError as exc:
            return _falhou(request, conn, f"c{categoria_id}", {}, str(exc))
        return _mudou(request, conn, "Categoria apagada.", None)
    finally:
        conn.close()


# --- Regras -------------------------------------------------------------------------------------------------------

def _ecra_regras(request: Request, conn, *, msg=None, erros=None, escrito=None, aviso_backup=None, saltar_para=None,
                 status_code=200):
    """`erros`: por chave ("nova" ou "r<id>"), {campo: mensagem}; `escrito`: o formulário dessa linha."""
    contexto = {
        "regras": cl.regras(conn), "opcoes": cl.arvore(conn, so_escolhiveis=True),
        "pendentes": conn.execute("SELECT COUNT(*) FROM extrato_movimentos WHERE categoria_id IS NULL").fetchone()[0],
        "msg": msg, "erros": erros or {}, "escrito": escrito or {}, "aviso_backup": aviso_backup,
        "saltar_para": saltar_para,
    }
    return templates.TemplateResponse(request, "extrato_regras.html", contexto, status_code=status_code)


@router.get("/extrato/regras", response_class=HTMLResponse)
def regras_ver(request: Request):
    conn = db.connect()
    try:
        return _ecra_regras(request, conn)
    finally:
        conn.close()


@router.post("/extrato/regras", response_class=HTMLResponse)
async def regra_criar(request: Request):
    form = form_texto(await request.form())
    conn = db.connect()
    try:
        padrao, sinal, montante, categoria_id, erros = cl.ler_regra(form)
        try:
            if erros:
                raise cl.ErroValidacao(erros)
            regra_id, n = cl.criar_regra(conn, padrao, sinal, montante, categoria_id)
        except cl.ErroValidacao as exc:
            return _ecra_regras(request, conn, erros={"nova": exc.erros}, escrito={"nova": form},
                                saltar_para="nova", status_code=422)
        aviso = backup_depois_de_mudar(conn)
        return _ecra_regras(request, conn, msg=f"Regra criada: classificou {n} movimento(s) por classificar.",
                            aviso_backup=aviso, saltar_para=f"r{regra_id}")
    finally:
        conn.close()


@router.post("/extrato/regras/{regra_id}", response_class=HTMLResponse)
async def regra_editar(request: Request, regra_id: int):
    form = form_texto(await request.form())
    chave = f"r{regra_id}"
    conn = db.connect()
    try:
        padrao, sinal, montante, categoria_id, erros = cl.ler_regra(form)
        try:
            if erros:
                raise cl.ErroValidacao(erros)
            cl.editar_regra(conn, regra_id, padrao, sinal, montante, categoria_id)
        except LookupError as exc:
            return _ecra_regras(request, conn, erros={chave: {"padrao": str(exc)}}, status_code=404)
        except cl.ErroValidacao as exc:
            return _ecra_regras(request, conn, erros={chave: exc.erros}, escrito={chave: form}, saltar_para=chave,
                                status_code=422)
        aviso = backup_depois_de_mudar(conn)
        return _ecra_regras(request, conn, msg="Regra gravada; os movimentos dela foram reclassificados.",
                            aviso_backup=aviso, saltar_para=chave)
    finally:
        conn.close()


@router.post("/extrato/regras/{regra_id}/apagar", response_class=HTMLResponse)
def regra_apagar(request: Request, regra_id: int):
    conn = db.connect()
    try:
        try:
            pendentes = cl.apagar_regra(conn, regra_id)
        except LookupError as exc:
            return _ecra_regras(request, conn, erros={f"r{regra_id}": {"padrao": str(exc)}}, status_code=404)
        aviso = backup_depois_de_mudar(conn)
        return _ecra_regras(request, conn, msg=f"Regra apagada. Ficam {pendentes} movimento(s) por classificar.",
                            aviso_backup=aviso)
    finally:
        conn.close()


# --- Revisão ------------------------------------------------------------------------------------------------------

def _linhas(conn, mes: str, todos: bool) -> list[dict]:
    escolhiveis = {c.id for c in cl.categorias(conn) if c.escolhivel}
    linhas = []
    for m in cl.movimentos(conn, mes, so_pendentes=not todos):
        linhas.append({
            "na_lista": m["categoria_id"] in escolhiveis,
            "id": m["id"], "data": m["data_operacao"], "descricao": m["descricao"], "montante_cent": m["montante_cent"],
            "categoria_id": m["categoria_id"], "categoria": m["categoria"], "grupo": m["grupo"], "tipo": m["tipo"],
            "origem": m["origem"], "padrao_regra": m["padrao"],
            "proposta": cl.propor_padrao(m["descricao"]),
            "regra_por_defeito": cl.propor_regra_por_defeito(m["descricao"]),
        })
    return linhas


def _ecra_revisao(request: Request, conn, mes: str | None, todos: bool, *, msg=None, erros=None, escrito=None,
                  aviso_backup=None, status_code=200):
    lista_meses = cl.meses(conn)
    if mes is None or not _RE_MES.match(mes):
        mes = cl.mes_a_rever(conn)
    contexto = {
        "mes": mes, "todos": todos, "meses": lista_meses,
        "linhas": _linhas(conn, mes, todos) if mes else [],
        "pendentes_mes": next((m.pendentes for m in lista_meses if m.mes == mes), 0),
        "pendentes_total": sum(m.pendentes for m in lista_meses),
        "opcoes": cl.arvore(conn, so_escolhiveis=True), "rotulos_tipo": cl.ROTULOS_TIPO,
        "msg": msg, "erros": erros or {}, "escrito": escrito, "aviso_backup": aviso_backup,
    }
    return templates.TemplateResponse(request, "extrato_revisao.html", contexto, status_code=status_code)


@router.get("/extrato/revisao", response_class=HTMLResponse)
def revisao_ver(request: Request, mes: str | None = None, todos: int = 0):
    conn = db.connect()
    try:
        return _ecra_revisao(request, conn, mes, bool(todos))
    finally:
        conn.close()


def _ler_revisao(form: dict[str, str]) -> tuple[dict[int, int | None], dict[int, cl.PedidoRegra], dict[str, str]]:
    """Do formulário: as escolhas que mudaram (cat_<id> diferente de orig_<id>) e os pedidos de regra."""
    escolhas: dict[int, int | None] = {}
    pedidos: dict[int, cl.PedidoRegra] = {}
    erros: dict[str, str] = {}
    for chave, valor in form.items():
        if not chave.startswith("cat_"):
            continue
        mov_id = _inteiro(chave[4:])
        if mov_id is None:
            continue
        if valor == form.get(f"orig_{mov_id}", ""):
            continue
        if valor and _inteiro(valor) is None:
            erros[str(mov_id)] = "Categoria inválida"
            continue
        escolhas[mov_id] = _inteiro(valor) if valor else None
    for chave in form:
        if chave.startswith("regra_"):
            mov_id = _inteiro(chave[6:])
            if mov_id is not None:
                pedidos[mov_id] = cl.PedidoRegra(form.get(f"padrao_{mov_id}", ""), form.get(f"montante_{mov_id}") == "1")
    return escolhas, pedidos, erros


@router.post("/extrato/revisao", response_class=HTMLResponse)
async def revisao_gravar(request: Request):
    # Um mês tem dezenas de movimentos, com até 5 campos cada: o limite por defeito (1000) chega, mas fica explícito.
    form = form_texto(await request.form(max_fields=5000))
    mes = form.get("mes")
    todos = form.get("todos") == "1"
    conn = db.connect()
    try:
        escolhas, pedidos, erros = _ler_revisao(form)
        try:
            if erros:
                raise cl.ErroValidacao(erros)
            r = cl.classificar(conn, escolhas, pedidos)
        except cl.ErroValidacao as exc:
            return _ecra_revisao(request, conn, mes, todos, erros=exc.erros, escrito=form, status_code=422)
        if not (r.manuais or r.regras_criadas or r.desfeitos):
            return _ecra_revisao(request, conn, mes, todos, msg="Nada mudou: escolha a categoria dos movimentos.")
        aviso = backup_depois_de_mudar(conn)
        partes = [f"{r.manuais} movimento(s) classificado(s)"]
        if r.regras_criadas:
            nova = f"{r.regras_criadas} regra(s) nova(s)"
            partes.append(f"{nova}, que classificaram mais {r.por_regra}" if r.por_regra else nova)
        if r.desfeitos:
            partes.append(f"{r.desfeitos} de volta a por classificar")
        return _ecra_revisao(request, conn, mes, todos, msg="Gravado: " + "; ".join(partes) + ".", aviso_backup=aviso)
    finally:
        conn.close()
