"""Peças comuns dos ecrãs: templates com os filtros de formatação e a cópia de segurança depois de gravar.

Ficam fora de main.py para os ecrãs novos (rotas_*.py) as usarem sem importar main.py (importação circular).
"""
from __future__ import annotations

from pathlib import Path

from fastapi.templating import Jinja2Templates

from app import aforro, backup, calc, extrato_resumo, ips, plausibilidade

# Avisos do ganho do mês, mostrados no painel e no check-in.
AVISOS = {
    calc.AVISO_GANHO_NEGATIVO: "Ganho negativo: confirma o saldo e o aporte (erro de registo ou perda real).",
    calc.AVISO_JUROS_NEGATIVOS: "Juros negativos: a dívida desceu mais do que a prestação. Confirma a dívida e a "
                                "prestação (uma amortização antecipada também entra no aporte).",
    plausibilidade.RENDIMENTO_ALTO: "Rendimento fora do habitual: confirma o saldo e se falta um depósito no aporte.",
    plausibilidade.JUROS_ALTOS: "Juros fora do habitual: confirma a dívida e a prestação (o aporte).",
    plausibilidade.SALTO_CASA: "O valor da casa mudou mais de 10 % num mês: confirma o valor.",
    plausibilidade.SALTO_SALDO: "O saldo mudou cinco vezes ou mais: confirma se não há um dígito a mais ou a menos.",
    calc.AVISO_MES_EM_FALTA: "Há meses sem registo antes deste: o ganho cobre vários meses.",
}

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
templates.env.filters["percentagem"] = extrato_resumo.percentagem_texto
# O endereço do CSS muda quando o ficheiro muda: sem isto o browser pode continuar a usar a cópia antiga depois de
# um `git pull` (o StaticFiles não manda Cache-Control e o browser guarda o ficheiro por heurística).
templates.env.globals["versao_css"] = int((Path(__file__).parent / "static" / "css" / "pwm.css").stat().st_mtime)


class AvisoCopia(str):
    """Texto do aviso da cópia de segurança. `grave` = a cópia falhou (banner vermelho); senão a cópia foi feita e
    só a limpeza das antigas falhou (banner amarelo). Os ecrãs usam `aviso_backup.grave` para escolher a cor."""

    grave: bool

    def __new__(cls, texto: str, grave: bool):
        obj = super().__new__(cls, texto)
        obj.grave = grave
        return obj


def backup_depois_de_mudar(conn) -> AvisoCopia | None:
    """Cópia de segurança depois de uma alteração; se falhar, devolve o aviso (a alteração fica)."""
    try:
        backup.exportar_csv(conn, backup.pasta_backup_por_defeito())
    except backup.LimpezaIncompleta as aviso:  # a cópia foi feita: só a limpeza das antigas falhou
        return AvisoCopia(
            f"Gravado, e a cópia de segurança foi feita ({aviso.copia.name}), mas não foi possível apagar "
            f"{len(aviso.pastas)} cópia(s) antiga(s) ({', '.join(aviso.pastas)}): {aviso.erro}. "
            "Os dados estão seguros; a limpeza tenta outra vez na próxima cópia.",
            grave=False,
        )
    except Exception as exc:
        return AvisoCopia(
            f"Gravado, mas a cópia de segurança falhou ({type(exc).__name__}: {exc}). "
            "Carrega em Guardar e sair para tentar outra vez.",
            grave=True,
        )
    return None


def form_texto(form) -> dict[str, str]:
    return {k: str(v) for k, v in form.items()}
