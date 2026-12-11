"""Contagem de cruzamento de linha (entrada/saída) por track de pessoa.

Todas as coordenadas são normalizadas (0..1) para independer da resolução.
"""
from __future__ import annotations

import math
from typing import Dict, Optional, Tuple

Point = Tuple[float, float]


class LineCounter:
    """Detecta quando um track cruza uma linha e em qual direção.

    A linha vai de p1 a p2. O lado "de dentro" da loja é indicado por
    ``inside_sign`` (+1 ou -1): o sinal do produto vetorial (p2-p1) x (pt-p1).
    Se entrada/saída saírem invertidas, troque ``inside_sign``.

    ``margin`` cria uma histerese (distância normalizada): o ponto só "muda de
    lado" depois de passar a margem, o que evita contagens falsas quando a
    caixa da pessoa fica tremendo em cima da linha.
    """

    def __init__(
        self,
        p1: Point,
        p2: Point,
        inside_sign: int = 1,
        margin: float = 0.02,
        stale_seconds: float = 30.0,
    ) -> None:
        if inside_sign not in (1, -1):
            raise ValueError("inside_sign deve ser 1 ou -1")
        self.p1, self.p2 = p1, p2
        self.inside_sign = inside_sign
        self.margin = margin
        self.stale_seconds = stale_seconds
        self._dx = p2[0] - p1[0]
        self._dy = p2[1] - p1[1]
        self._len = math.hypot(self._dx, self._dy)
        if self._len == 0:
            raise ValueError("p1 e p2 não podem ser iguais")
        self._last_side: Dict[int, int] = {}
        self._last_seen: Dict[int, float] = {}

    def _signed_distance(self, pt: Point) -> float:
        cross = self._dx * (pt[1] - self.p1[1]) - self._dy * (pt[0] - self.p1[0])
        return cross / self._len

    def _along(self, pt: Point) -> float:
        """Posição projetada ao longo do segmento (0 = p1, 1 = p2)."""
        return ((pt[0] - self.p1[0]) * self._dx + (pt[1] - self.p1[1]) * self._dy) / (
            self._len**2
        )

    def update(self, track_id: int, pt: Point, now: float) -> Optional[str]:
        """Retorna "in", "out" ou None."""
        self._prune(now)
        self._last_seen[track_id] = now
        dist = self._signed_distance(pt)
        if abs(dist) < self.margin:
            return None
        side = 1 if dist > 0 else -1
        previous = self._last_side.get(track_id)
        self._last_side[track_id] = side
        if previous is None or previous == side:
            return None
        # Só vale se o cruzamento ocorreu dentro do segmento (com folga).
        if not -0.1 <= self._along(pt) <= 1.1:
            return None
        return "in" if side == self.inside_sign else "out"

    def _prune(self, now: float) -> None:
        stale = [t for t, s in self._last_seen.items() if now - s > self.stale_seconds]
        for t in stale:
            self._last_seen.pop(t, None)
            self._last_side.pop(t, None)
