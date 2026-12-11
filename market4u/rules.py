"""Regras que cruzam o que a câmera vê com o que o sistema de pagamento diz.

Premissa: o cliente só entra com uma sessão aberta (QR/app/cartão) e o sistema
de pagamento avisa quando a sessão termina (``session_end``). Quem sai sem uma
sessão encerrada recentemente gera alerta.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional


@dataclass
class Alert:
    kind: str
    message: str
    ts: float
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass
class _ExitPass:
    session_id: str
    expires: float
    remaining: int


@dataclass
class RulesConfig:
    exit_grace_seconds: float = 120.0
    people_per_session: int = 1
    occupancy_tolerance: int = 0
    occupancy_alert_after_seconds: float = 45.0


class RuleEngine:
    """Estado e regras. Thread-safe (eventos HTTP chegam em outra thread)."""

    def __init__(
        self,
        cfg: Optional[RulesConfig] = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.cfg = cfg or RulesConfig()
        self._clock = clock
        self._lock = threading.Lock()
        self._active_sessions: Dict[str, float] = {}
        self._exit_passes: List[_ExitPass] = []
        self._inside = 0
        self._mismatch_since: Optional[float] = None
        self._mismatch_alerted = False
        self._paused_until = 0.0

    # ---- eventos do sistema de pagamento -------------------------------------
    def on_event(self, event: Dict[str, Any]) -> None:
        kind = event.get("type")
        now = self._clock()
        with self._lock:
            if kind == "session_start":
                self._active_sessions[str(event["session_id"])] = now
            elif kind == "session_end":
                sid = str(event["session_id"])
                self._active_sessions.pop(sid, None)
                self._exit_passes.append(
                    _ExitPass(
                        sid,
                        now + self.cfg.exit_grace_seconds,
                        self.cfg.people_per_session,
                    )
                )
            elif kind == "pause":
                # Ex.: dono/repositor entrando. Suspende alertas por N segundos.
                self._paused_until = now + float(event.get("seconds", 600))
            elif kind == "resume":
                self._paused_until = 0.0
            else:
                raise ValueError(f"tipo de evento desconhecido: {kind!r}")

    # ---- eventos da câmera -----------------------------------------------------
    def on_crossing(self, direction: str, track_id: int) -> Optional[Alert]:
        now = self._clock()
        with self._lock:
            if direction == "in":
                self._inside += 1
                return None
            self._inside = max(0, self._inside - 1)
            self._exit_passes = [p for p in self._exit_passes if p.expires > now]
            for p in self._exit_passes:
                if p.remaining > 0:
                    p.remaining -= 1
                    return None
            if now < self._paused_until:
                return None
            return Alert(
                "exit_without_payment",
                "Pessoa saiu sem sessão paga/encerrada recentemente.",
                now,
                {"track_id": track_id, "inside": self._inside},
            )

    def tick(self) -> List[Alert]:
        """Chamar periodicamente. Verifica pessoas dentro x sessões ativas."""
        now = self._clock()
        with self._lock:
            allowed = (
                len(self._active_sessions) * self.cfg.people_per_session
                + self.cfg.occupancy_tolerance
            )
            if self._inside <= allowed or now < self._paused_until:
                self._mismatch_since = None
                self._mismatch_alerted = False
                return []
            if self._mismatch_since is None:
                self._mismatch_since = now
            if (
                not self._mismatch_alerted
                and now - self._mismatch_since >= self.cfg.occupancy_alert_after_seconds
            ):
                self._mismatch_alerted = True
                return [
                    Alert(
                        "occupancy_mismatch",
                        f"{self._inside} pessoa(s) na loja, mas só "
                        f"{len(self._active_sessions)} sessão(ões) ativa(s).",
                        now,
                        {
                            "inside": self._inside,
                            "active_sessions": len(self._active_sessions),
                        },
                    )
                ]
            return []

    def state(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "inside": self._inside,
                "active_sessions": len(self._active_sessions),
                "pending_exit_passes": len(self._exit_passes),
                "paused": self._clock() < self._paused_until,
            }
