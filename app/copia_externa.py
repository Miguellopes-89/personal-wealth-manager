"""Segunda cópia das cópias de segurança num disco externo (pen ou disco USB).

As cópias normais (`app.backup`) ficam no mesmo disco que a base: uma avaria ou um roubo levava as duas.
Aqui copiam-se as pastas de `backup\\` que ainda não estão no disco externo. Só se acrescenta, nunca se
apaga nada no disco externo: lá fica o histórico todo (cada cópia tem poucos KB).

Como se liga: criar uma vez a pasta `PWM-copias` na raiz da pen (ex.: `E:\\PWM-copias`). A app procura-a
nas letras D: a Z: (a letra da pen pode mudar). `PWM_COPIA_EXTERNA` aponta para outra pasta e desliga a
procura (os testes usam isto para nunca tocarem numa pen real).

Executar: python -m app.copia_externa
"""
from __future__ import annotations

import os
import shutil
import string
from dataclasses import dataclass
from datetime import date
from pathlib import Path, PurePath

from app import backup

MARCA = "PWM-copias"  # nome da pasta na raiz do disco externo
REGISTO = "copia-externa.txt"  # na pasta backup\ local: data da última cópia externa bem feita
DIAS_AVISO = 35  # o check-in é mensal: mais de um mês sem cópia externa merece aviso


@dataclass(frozen=True)
class Resultado:
    destino: Path
    copiadas: tuple[str, ...]  # nomes das pastas acabadas de copiar (vazio = já estava tudo)


def _candidatos(windows: bool | None = None) -> list[Path]:
    """Raízes dos discos D: a Z: no Windows (A:-C: ficam de fora: C: é o disco da própria base)."""
    if not (os.name == "nt" if windows is None else windows):
        return []
    return [Path(f"{letra}:\\") for letra in string.ascii_uppercase[3:]]


def encontrar_destino(raizes: list[Path] | None = None, pasta_backup: Path | None = None) -> Path | None:
    """Pasta de destino no disco externo, ou None se não estiver ligado.

    Na procura automática salta-se o disco onde estão as cópias locais (`pasta_backup`): uma pasta
    PWM-copias nesse disco não protegia de nada. `PWM_COPIA_EXTERNA` é uma escolha explícita e não é filtrada.
    """
    env = os.environ.get("PWM_COPIA_EXTERNA")
    if env is not None:
        pasta = Path(env)
        return pasta if pasta.is_dir() else None
    local = pasta_backup.resolve() if pasta_backup is not None else None
    for raiz in _candidatos() if raizes is None else raizes:
        if local is not None and mesmo_disco(raiz, local):
            continue
        try:
            pasta = raiz / MARCA
            if pasta.is_dir():
                return pasta
        except OSError:  # leitor de cartões vazio, unidade de rede caída: ignora
            continue
    return None


def mesmo_disco(a: PurePath, b: PurePath) -> bool:
    """True se as duas pastas estão na mesma letra de unidade (só faz sentido no Windows)."""
    return bool(a.drive) and a.drive.lower() == b.drive.lower()


def _iguais(origem: Path, destino: Path) -> bool:
    nomes = sorted(p.name for p in origem.iterdir())
    if nomes != sorted(p.name for p in destino.iterdir()):
        return False
    return all((origem / n).read_bytes() == (destino / n).read_bytes() for n in nomes)


def sincronizar(pasta_backup: Path, destino: Path, hoje: date | None = None) -> Resultado:
    """Copia para `destino` as cópias de `pasta_backup` que lá faltam e confirma-as byte a byte.

    Cada pasta é escrita primeiro como `.tmp` e só depois renomeada: uma pen arrancada a meio não deixa
    uma cópia incompleta com nome de cópia boa. No fim regista a data em `pasta_backup/copia-externa.txt`.
    """
    copiadas = []
    for pasta in backup.listar_copias(pasta_backup):
        final = destino / pasta.name
        if final.exists():
            continue
        temporaria = destino / f"{pasta.name}.tmp"
        shutil.rmtree(temporaria, ignore_errors=True)  # restos de uma tentativa interrompida
        shutil.copytree(pasta, temporaria)
        if not _iguais(pasta, temporaria):
            shutil.rmtree(temporaria, ignore_errors=True)
            raise OSError(f"A cópia de {pasta.name} no disco externo não ficou igual à original.")
        temporaria.rename(final)
        copiadas.append(pasta.name)
    (pasta_backup / REGISTO).write_text((hoje or date.today()).isoformat(), encoding="utf-8")
    return Resultado(destino, tuple(copiadas))


def ultima_copia(pasta_backup: Path) -> date | None:
    """Data da última cópia externa bem feita (None se nunca houve ou o registo está estragado)."""
    try:
        return date.fromisoformat((pasta_backup / REGISTO).read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


def aviso(pasta_backup: Path, hoje: date | None = None) -> str | None:
    """Texto do aviso do painel, ou None se a última cópia externa é recente."""
    ultima = ultima_copia(pasta_backup)
    hoje = hoje or date.today()
    ligar = f"Liga a pen com a pasta {MARCA} e carrega em Guardar e sair."
    if ultima is None:
        return f"Ainda não há cópia no disco externo. {ligar}"
    dias = (hoje - ultima).days
    if dias > DIAS_AVISO:
        return f"A última cópia no disco externo foi há {dias} dias ({ultima.strftime('%d/%m/%Y')}). {ligar}"
    return None


def copiar_se_ligado(pasta_backup: Path | None = None) -> str:
    """Faz a cópia externa se a pen estiver ligada. Nunca levanta exceção: devolve uma frase para mostrar."""
    pasta_backup = pasta_backup or backup.pasta_backup_por_defeito()
    destino = encontrar_destino(pasta_backup=pasta_backup)
    if destino is None:
        return f"Disco externo não ligado (pasta {MARCA}): cópia externa não feita."
    try:
        r = sincronizar(pasta_backup, destino)
    except Exception as exc:  # a cópia externa nunca pode impedir a app de arrancar ou de fechar
        return f"Cópia externa falhou ({type(exc).__name__}: {exc})."
    if r.copiadas:
        return f"Cópia externa em {r.destino}: {len(r.copiadas)} cópia(s) nova(s)."
    return f"Cópia externa em {r.destino}: já estava em dia."


def main() -> int:
    print(copiar_se_ligado())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
