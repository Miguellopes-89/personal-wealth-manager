"""Peças comuns dos ecrãs: templates com os filtros de formatação e a cópia de segurança depois de gravar.

Ficam fora de main.py para os ecrãs novos (rotas_*.py) as usarem sem importar main.py (importação circular).
"""
from __future__ import annotations

from pathlib import Path

from fastapi.templating import Jinja2Templates

from app import aforro, backup, calc, ips

templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
templates.env.filters["eur"] = calc.formatar_euros
templates.env.filters["mes"] = calc.formatar_mes


def _pct(valor: float, unidade: str = " %") -> str:
    """1.234 -> '+1,23 %' (com sinal, vírgula decimal; o menos é o sinal tipográfico)."""
    texto = f"{abs(valor):.2f}".replace(".", ",")
    sinal = "+" if valor > 0 else ("−" if valor < 0 and texto != "0,00" else "")
    return f"{sinal}{texto}{unidade}"


templates.env.filters["pct"] = _pct
templates.env.filters["pp"] = lambda v: _pct(v, " p.p.")
templates.env.filters["data"] = lambda d: d.strftime("%d/%m/%Y")
templates.env.filters["dia"] = lambda iso: f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}"  # '2026-10-31' -> '31/10/2026'
templates.env.filters["inteiro"] = lambda n: f"{n:,}".replace(",", ".")
templates.env.filters["vu"] = aforro.vu_para_texto
templates.env.filters["taxa"] = aforro.taxa_para_texto
templates.env.filters["peso"] = ips.peso_para_texto


def backup_depois_de_mudar(conn) -> str | None:
    """Cópia de segurança depois de uma alteração; se falhar, devolve o aviso (a alteração fica)."""
    try:
        backup.exportar_csv(conn, backup.pasta_backup_por_defeito())
    except Exception as exc:
        return f"Gravado, mas a cópia de segurança falhou ({type(exc).__name__}: {exc}). Carrega em Guardar e sair para tentar outra vez."
    return None


def form_texto(form) -> dict[str, str]:
    return {k: str(v) for k, v in form.items()}
