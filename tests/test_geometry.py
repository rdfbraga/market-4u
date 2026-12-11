from market4u.geometry import LineCounter


def make():
    # Linha horizontal em y=0.5, indo da esquerda p/ direita.
    # cross = dx*(y-p1y) - dy*(x-p1x) -> positivo quando y > 0.5 (abaixo na imagem).
    return LineCounter((0.0, 0.5), (1.0, 0.5), inside_sign=1, margin=0.02)


def test_entrada_e_saida():
    c = make()
    assert c.update(1, (0.5, 0.3), 0) is None   # primeiro ponto só registra o lado
    assert c.update(1, (0.5, 0.7), 1) == "in"   # foi para o lado "dentro" (sinal +1)
    assert c.update(1, (0.5, 0.3), 2) == "out"


def test_tremida_na_linha_nao_conta():
    c = make()
    c.update(1, (0.5, 0.3), 0)
    for i, y in enumerate([0.49, 0.51, 0.495, 0.505]):  # dentro da margem
        assert c.update(1, (0.5, y), i + 1) is None
    assert c.update(1, (0.5, 0.7), 10) == "in"


def test_cruzamento_fora_do_segmento_e_ignorado():
    c = LineCounter((0.4, 0.5), (0.6, 0.5), inside_sign=1)
    c.update(1, (0.05, 0.3), 0)
    assert c.update(1, (0.05, 0.7), 1) is None  # longe do trecho da porta


def test_tracks_independentes_e_limpeza():
    c = make()
    c.update(1, (0.5, 0.3), 0)
    c.update(2, (0.5, 0.7), 0)
    assert c.update(1, (0.5, 0.7), 1) == "in"
    assert c.update(2, (0.5, 0.3), 1) == "out"
    # track some por mais de 30 s: estado é descartado, reaparição não conta
    c.update(3, (0.5, 0.3), 0)
    assert c.update(3, (0.5, 0.7), 100) is None


def test_inside_sign_invertido():
    c = LineCounter((0.0, 0.5), (1.0, 0.5), inside_sign=-1)
    c.update(1, (0.5, 0.3), 0)
    assert c.update(1, (0.5, 0.7), 1) == "out"
