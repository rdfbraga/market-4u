import pytest

from market4u.rules import RuleEngine, RulesConfig


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def engine(clock):
    return RuleEngine(RulesConfig(exit_grace_seconds=120, occupancy_alert_after_seconds=30), clock)


def test_saida_apos_sessao_encerrada_nao_alerta(engine):
    engine.on_event({"type": "session_start", "session_id": "a"})
    engine.on_crossing("in", 1)
    engine.on_event({"type": "session_end", "session_id": "a"})
    assert engine.on_crossing("out", 1) is None


def test_saida_sem_sessao_alerta(engine):
    engine.on_crossing("in", 1)
    alert = engine.on_crossing("out", 1)
    assert alert and alert.kind == "exit_without_payment"


def test_passe_de_saida_e_consumido_uma_vez(engine):
    engine.on_event({"type": "session_end", "session_id": "a"})
    assert engine.on_crossing("out", 1) is None
    assert engine.on_crossing("out", 2).kind == "exit_without_payment"


def test_passe_expira(engine, clock):
    engine.on_event({"type": "session_end", "session_id": "a"})
    clock.t += 121
    assert engine.on_crossing("out", 1).kind == "exit_without_payment"


def test_duas_pessoas_uma_sessao_alerta_na_segunda(engine):
    engine.on_event({"type": "session_end", "session_id": "a"})
    assert engine.on_crossing("out", 1) is None
    assert engine.on_crossing("out", 2) is not None


def test_mais_pessoas_que_sessoes_alerta_depois_do_tempo(engine, clock):
    engine.on_event({"type": "session_start", "session_id": "a"})
    engine.on_crossing("in", 1)
    engine.on_crossing("in", 2)  # entrou sem sessão
    assert engine.tick() == []
    clock.t += 31
    alerts = engine.tick()
    assert [a.kind for a in alerts] == ["occupancy_mismatch"]
    assert engine.tick() == []  # não repete


def test_ocupacao_normaliza_cancela_alerta_pendente(engine, clock):
    engine.on_crossing("in", 1)
    clock.t += 20
    engine.on_event({"type": "session_start", "session_id": "a"})
    clock.t += 20
    assert engine.tick() == []


def test_pause_suprime_alertas(engine, clock):
    engine.on_event({"type": "pause", "seconds": 60})
    engine.on_crossing("in", 1)
    assert engine.on_crossing("out", 1) is None
    clock.t += 61
    engine.on_crossing("in", 2)
    assert engine.on_crossing("out", 2) is not None


def test_evento_desconhecido_levanta_erro(engine):
    with pytest.raises(ValueError):
        engine.on_event({"type": "banana"})
