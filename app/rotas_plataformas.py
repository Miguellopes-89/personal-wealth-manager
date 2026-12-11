"""Ecrã das plataformas (/plataformas) e das categorias (/categorias, no mesmo ecrã).

A lógica está em `plataformas.py` e `categorias.py`. Saiu de main.py a 11/12/2026.
"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app import categorias, checkin, db, plataformas
from app.web import backup_depois_de_mudar as _backup_depois_de_mudar, form_texto as _form_texto, templates

router = APIRouter()


def _ecra_plataformas(request: Request, conn, *, editar=None, form=None, erros=None, msg=None, erro_geral=None,
                      aviso_backup=None, status_code=200, erros_categorias=None, nomes_categorias=None,
                      msg_categorias=None, saltar_para=None):
    """Lista de plataformas + formulário (novo ou edição de `editar`) + categorias. `form`: textos já escritos.

    `erros_categorias` / `nomes_categorias`: por código (ou "nova"), o erro e o nome escrito numa categoria.
    `saltar_para`: id da secção para onde a página desce ao abrir (o endereço de um POST não leva âncora).
    """
    if form is None:
        if editar is not None:
            form = {
                "nome": editar["nome"], "categoria": editar["categoria"], "titular": editar["titular"],
                "finalidade": editar["finalidade"] or "", "plano_mensal": checkin.cent_para_texto(editar["plano_mensal_cent"]),
                "calcula_ganho": "1" if editar["calcula_ganho"] else "", "entra_alocacao": "1" if editar["entra_alocacao"] else "",
                "posicao": plataformas.posicao_atual(conn, editar["id"]), "desafio": "1" if editar["desafio_inicio"] else "",
                "desafio_inicio": editar["desafio_inicio"] or "",
            }
        else:
            form = {"calcula_ganho": "1", "entra_alocacao": "1", "posicao": plataformas.POSICAO_FIM,
                    "plano_mensal": "0,00", "desafio_inicio": f"{date.today().year}-01-01"}
    lista_categorias = categorias.listar(conn)
    if saltar_para is None and erros:
        saltar_para = "formulario"
    contexto = {
        "lista": plataformas.listar(conn), "editar": editar, "form": form, "erros": erros or {},
        "msg": msg, "erro_geral": erro_geral, "aviso_backup": aviso_backup,
        "categorias": lista_categorias, "opcoes_posicao": plataformas.opcoes_posicao(conn), "rotulos": {c.codigo: c.nome for c in lista_categorias},
        "erros_categorias": erros_categorias or {}, "nomes_categorias": nomes_categorias or {},
        "msg_categorias": msg_categorias, "saltar_para": saltar_para,
        "ultimo": plataformas.ultimo_saldo(conn, editar["id"]) if editar is not None else None,
    }
    return templates.TemplateResponse(request, "plataformas.html", contexto, status_code=status_code)


def _campo_do_erro(exc: ValueError) -> str:
    """Campo do formulário onde mostrar um erro de gravação: posição escolhida ou nome repetido."""
    return "posicao" if isinstance(exc, plataformas.PosicaoInvalida) else "nome"


@router.get("/plataformas", response_class=HTMLResponse)
def plataformas_ver(request: Request):
    conn = db.connect()
    try:
        return _ecra_plataformas(request, conn)
    finally:
        conn.close()


@router.post("/plataformas", response_class=HTMLResponse)
async def plataformas_criar(request: Request):
    form = _form_texto(await request.form())
    conn = db.connect()
    try:
        v = plataformas.validar(form, categorias.codigos(conn))
        if not v.ok:
            return _ecra_plataformas(request, conn, form=form, erros=v.erros,
                                     erro_geral="Nada foi gravado: corrige os campos assinalados.", status_code=422)
        try:
            plataformas.criar(conn, v.dados)
        except ValueError as exc:
            return _ecra_plataformas(request, conn, form=form, erros={_campo_do_erro(exc): str(exc)},
                                     erro_geral="Nada foi gravado.", status_code=422)
        aviso = _backup_depois_de_mudar(conn)
        return _ecra_plataformas(request, conn, msg=f"Plataforma {v.dados.nome!r} criada.", aviso_backup=aviso)
    finally:
        conn.close()


def _obter_ou_404(request: Request, conn, plataforma_id: int):
    p = plataformas.obter(conn, plataforma_id)
    if p is None:
        return None, _ecra_plataformas(request, conn, erro_geral="Plataforma inexistente.", status_code=404)
    return p, None


@router.get("/plataformas/{plataforma_id}", response_class=HTMLResponse)
def plataforma_ver(request: Request, plataforma_id: int):
    conn = db.connect()
    try:
        p, erro = _obter_ou_404(request, conn, plataforma_id)
        return erro or _ecra_plataformas(request, conn, editar=p)
    finally:
        conn.close()


@router.post("/plataformas/{plataforma_id}", response_class=HTMLResponse)
async def plataforma_atualizar(request: Request, plataforma_id: int):
    form = _form_texto(await request.form())
    conn = db.connect()
    try:
        p, erro = _obter_ou_404(request, conn, plataforma_id)
        if erro:
            return erro
        v = plataformas.validar(form, categorias.codigos(conn))
        if not v.ok:
            return _ecra_plataformas(request, conn, editar=p, form=form, erros=v.erros,
                                     erro_geral="Nada foi gravado: corrige os campos assinalados.", status_code=422)
        try:
            plataformas.atualizar(conn, plataforma_id, v.dados)
        except ValueError as exc:
            return _ecra_plataformas(request, conn, editar=p, form=form, erros={_campo_do_erro(exc): str(exc)},
                                     erro_geral="Nada foi gravado.", status_code=422)
        aviso = _backup_depois_de_mudar(conn)
        return _ecra_plataformas(request, conn, msg=f"Plataforma {v.dados.nome!r} atualizada.", aviso_backup=aviso)
    finally:
        conn.close()


@router.post("/plataformas/{plataforma_id}/{acao}", response_class=HTMLResponse)
def plataforma_acao(request: Request, plataforma_id: int, acao: str):
    conn = db.connect()
    try:
        p, erro = _obter_ou_404(request, conn, plataforma_id)
        if erro:
            return erro
        try:
            if acao == "desativar":
                plataformas.desativar(conn, plataforma_id)
                msg = f"{p['nome']} desativada: sai do check-in e dos cartões; o histórico fica no painel."
            elif acao == "reativar":
                plataformas.reativar(conn, plataforma_id)
                msg = f"{p['nome']} reativada: volta a aparecer no check-in."
            elif acao == "apagar":
                plataformas.apagar(conn, plataforma_id)
                msg = f"{p['nome']} apagada."
            else:
                return _ecra_plataformas(request, conn, erro_geral="Ação desconhecida.", status_code=404)
        except (ValueError, LookupError) as exc:
            return _ecra_plataformas(request, conn, editar=p, erro_geral=str(exc), status_code=422)
        aviso = _backup_depois_de_mudar(conn)
        return _ecra_plataformas(request, conn, msg=msg, aviso_backup=aviso)
    finally:
        conn.close()


# --- Categorias (esquema v5): criam-se, renomeiam-se e apagam-se no ecrã das plataformas --------------------

def _depois_de_categoria(request: Request, conn, msg: str):
    aviso = _backup_depois_de_mudar(conn)
    return _ecra_plataformas(request, conn, msg_categorias=msg, aviso_backup=aviso, saltar_para="categorias")


def _erro_categoria(request: Request, conn, chave: str, nome: str, erro: str, status_code: int = 422):
    return _ecra_plataformas(request, conn, erros_categorias={chave: erro}, nomes_categorias={chave: nome},
                             saltar_para="categorias", status_code=status_code)


@router.post("/categorias", response_class=HTMLResponse)
async def categoria_criar(request: Request):
    nome = str((await request.form()).get("nome") or "")
    conn = db.connect()
    try:
        try:
            categorias.criar(conn, nome)
        except ValueError as exc:
            return _erro_categoria(request, conn, "nova", nome, str(exc))
        return _depois_de_categoria(request, conn, f"Categoria {' '.join(nome.split())!r} criada: já a podes escolher nas plataformas.")
    finally:
        conn.close()


@router.post("/categorias/{codigo}", response_class=HTMLResponse)
async def categoria_renomear(request: Request, codigo: str):
    nome = str((await request.form()).get("nome") or "")
    conn = db.connect()
    try:
        try:
            categorias.renomear(conn, codigo, nome)
        except LookupError as exc:
            return _ecra_plataformas(request, conn, erro_geral=f"{exc}.", status_code=404)
        except ValueError as exc:
            return _erro_categoria(request, conn, codigo, nome, str(exc))
        return _depois_de_categoria(request, conn, f"Categoria renomeada para {' '.join(nome.split())!r}.")
    finally:
        conn.close()


@router.post("/categorias/{codigo}/apagar", response_class=HTMLResponse)
def categoria_apagar(request: Request, codigo: str):
    conn = db.connect()
    try:
        nome = categorias.rotulos(conn).get(codigo, codigo)
        try:
            categorias.apagar(conn, codigo)
        except LookupError as exc:
            return _ecra_plataformas(request, conn, erro_geral=f"{exc}.", status_code=404)
        except ValueError as exc:
            return _erro_categoria(request, conn, codigo, nome, str(exc))
        return _depois_de_categoria(request, conn, f"Categoria {nome!r} apagada.")
    finally:
        conn.close()
