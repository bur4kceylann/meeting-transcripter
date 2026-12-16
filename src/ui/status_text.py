"""Controller durumunu kısa arayüz metinlerine çevirir (saf fonksiyonlar)."""

from __future__ import annotations

from dataclasses import dataclass

from src.app.controller import Phase, State


def elapsed_text(state: State, now: float) -> str:
    """Kayıt süresi: 03:12 ya da 1:02:05"""
    started = state.started_at if state.started_at is not None else now
    seconds = max(0, int(now - started))
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


@dataclass(frozen=True)
class QuitConfirmation:
    title: str
    message: str
    stop_button: str | None  # verilirse: "kapatmadan önce kaydı durdurup metne çevir" seçeneği


def quit_confirmation(state: State) -> QuitConfirmation | None:
    """Kapatırken onay gerekiyorsa pencerenin metinleri; gerekmiyorsa None."""
    if state.phase is Phase.RECORDING:
        return QuitConfirmation(
            title="Kayıt sürüyor",
            message="Kapatırsan kayıt metne çevrilmez, yalnızca ses dosyası saklanır. "
                    "Önce kaydı durdurup metne çevirmek ister misin?",
            stop_button="Durdur ve Metne Çevir",
        )
    if state.phase is Phase.TRANSCRIBING:
        return QuitConfirmation(
            title="Transkript sürüyor",
            message="Kapatırsan transkript yarıda kalır; ses kaydı klasörde durur. Yine de kapatılsın mı?",
            stop_button=None,
        )
    return None
