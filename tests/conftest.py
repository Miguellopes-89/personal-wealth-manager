import pytest


@pytest.fixture(autouse=True)
def _backup_isolado(monkeypatch, tmp_path_factory):
    """Nenhum teste escreve na pasta backup\\ real: cada teste usa uma pasta temporária."""
    monkeypatch.setenv("PWM_BACKUP", str(tmp_path_factory.mktemp("backup")))
    # Nunca procurar uma pen real (D: a Z:): sem esta pasta, a cópia externa dá "não ligado".
    monkeypatch.setenv("PWM_COPIA_EXTERNA", str(tmp_path_factory.getbasetemp() / "sem-disco-externo"))


@pytest.fixture(autouse=True)
def _host_do_testclient(monkeypatch):
    """O TestClient usa o Host 'testserver'; na app real só se aceitam 127.0.0.1 e localhost."""
    from app import main

    monkeypatch.setattr(main, "HOSTS_PERMITIDOS", main.HOSTS_PERMITIDOS | {"testserver"})
