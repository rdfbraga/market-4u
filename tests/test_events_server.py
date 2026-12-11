import json
import urllib.error
import urllib.request

import pytest

from market4u.events_server import make_server, serve_in_thread
from market4u.rules import RuleEngine


def call(port, path, body=None, token=None):
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        data=json.dumps(body).encode() if body is not None else None,
        method="POST" if body is not None else "GET",
    )
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


@pytest.fixture
def server():
    engine = RuleEngine()
    srv = make_server(engine, "127.0.0.1", 0, "segredo")
    serve_in_thread(srv)
    yield engine, srv.server_address[1]
    srv.shutdown()


def test_evento_valido_atualiza_estado(server):
    engine, port = server
    code, _ = call(port, "/events", {"type": "session_start", "session_id": "x"}, "segredo")
    assert code == 200
    code, state = call(port, "/state", token="segredo")
    assert code == 200 and state["active_sessions"] == 1


def test_sem_token_e_negado(server):
    _, port = server
    assert call(port, "/events", {"type": "pause"})[0] == 401
    assert call(port, "/state")[0] == 401


def test_evento_invalido_retorna_400(server):
    _, port = server
    assert call(port, "/events", {"type": "banana"}, "segredo")[0] == 400
    assert call(port, "/events", {"type": "session_start"}, "segredo")[0] == 400  # sem session_id


def test_health_nao_exige_token(server):
    _, port = server
    assert call(port, "/health")[0] == 200


def test_expor_fora_de_localhost_exige_token():
    with pytest.raises(ValueError):
        make_server(RuleEngine(), "0.0.0.0", 0, None)
