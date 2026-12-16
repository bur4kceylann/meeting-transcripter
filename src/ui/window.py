"""Transkript penceresi (Windows / macOS / Linux): Controller'ın ince gösterim kabuğu.

Tek pencere, tek büyük düğme: Kaydı Başlat → Durdur → metin hazır.
Tkinter ile yazıldı: Python'la birlikte gelir, her işletim sisteminde aynı çalışır.

Çalıştırma (kaynaktan):  python src/ui/window.py
Paketli uygulamada giriş noktası packaging/entry.py'dir.
"""

from __future__ import annotations

import logging
import queue
import socket
import sys
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, font as tkfont, messagebox, ttk

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from src import __version__  # noqa: E402
from src.app import settings as settings_store  # noqa: E402
from src.app.controller import Controller, ErrorKind, Phase, State  # noqa: E402
from src.app.logging_setup import setup_logging  # noqa: E402
from src.app.model_manager import ModelManager  # noqa: E402
from src.app.paths import AppPaths, resolve  # noqa: E402
from src.audio.meeting_detect import suggest_title  # noqa: E402
from src.audio.mix import MixedCapture  # noqa: E402
from src.audio.platform_detect import get_capture_class, get_mic_class  # noqa: E402
from src.ui import system  # noqa: E402
from src.ui.status_text import elapsed_text, quit_confirmation  # noqa: E402

log = logging.getLogger(__name__)

_SINGLE_INSTANCE_PORT = 48_731

# Renkler (açık tema; her iki işletim sisteminde aynı)
BG = "#F6F6F8"
CARD = "#FFFFFF"
BORDER = "#E3E3E8"
TEXT = "#1C1C1E"
MUTED = "#6E6E73"
RED = "#E5383B"
RED_DARK = "#C42D30"
GREEN = "#1F9D55"
DISABLED = "#C7C7CC"
NOTE_BG = "#FFF4E0"
NOTE_TEXT = "#7A4B00"
LINK = "#0A66D8"

_SILENCE_HINT = {
    "darwin": "Ses geliyorduysa Ayarlar > Gizlilik ve Güvenlik > Ses Kaydı'nda Transkript'e izin ver.",
    "win32": "Toplantı sesi hoparlörden/kulaklıktan geliyor muydu? Ses düzeyini kontrol et.",
}.get(sys.platform, "")


class _QueueListener:
    """Controller olaylarını (arka plan thread'lerinden) arayüz thread'ine taşır."""

    def __init__(self) -> None:
        self.events: queue.Queue = queue.Queue()

    def on_state(self, state: State) -> None:
        self.events.put(("state", state))

    def on_message(self, title: str, body: str) -> None:
        self.events.put(("message", (title, body)))

    def on_transcript_ready(self, txt_path: Path) -> None:
        self.events.put(("ready", txt_path))


class _GentleEngine:
    """Transkripti düşük öncelikte çalıştırır: bilgisayar bu sırada takılmasın."""

    def __init__(self, engine) -> None:
        self._engine = engine

    def transcribe(self, audio_path, language=None, on_progress=None):
        with system.background_priority():
            return self._engine.transcribe(audio_path, language=language, on_progress=on_progress)


def _engine_factory(model_dir: Path):
    from src.transcribe.whisper_engine import WhisperEngine

    with system.background_priority():
        return _GentleEngine(WhisperEngine(model_size=str(model_dir)))


class BigButton(tk.Canvas):
    """Yuvarlak kayıt düğmesi: boşta kırmızı daire, kayıtta kare (durdur)."""

    SIZE = 112

    def __init__(self, master, command, bg: str) -> None:
        super().__init__(master, width=self.SIZE, height=self.SIZE, bg=bg,
                         highlightthickness=0, bd=0, cursor="hand2")
        self._command = command
        self._mode = "start"
        self._enabled = True
        self._hover = False
        self.bind("<Button-1>", self._on_click)
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        self._draw()

    def _set_hover(self, value: bool) -> None:
        self._hover = value
        self._draw()

    def configure_mode(self, mode: str, enabled: bool) -> None:
        if (mode, enabled) != (self._mode, self._enabled):
            self._mode, self._enabled = mode, enabled
            self.configure(cursor="hand2" if enabled else "arrow")
            self._draw()

    def _on_click(self, _event) -> None:
        if self._enabled:
            self._command()

    def _draw(self) -> None:
        self.delete("all")
        s = self.SIZE
        fill = (RED_DARK if self._hover else RED) if self._enabled else DISABLED
        ring = "#F7C9CA" if self._enabled else "#E5E5EA"
        self.create_oval(2, 2, s - 2, s - 2, fill=ring, outline="")
        self.create_oval(12, 12, s - 12, s - 12, fill=fill, outline="")
        c = s / 2
        if self._mode == "stop":
            r = 15
            self.create_rectangle(c - r, c - r, c + r, c + r, fill="white", outline="")
        else:
            r = 15
            self.create_oval(c - r, c - r, c + r, c + r, fill="white", outline="")


class TranscriptWindow:
    def __init__(self, root: tk.Tk, paths: AppPaths) -> None:
        self.root = root
        self._paths = paths
        self._settings_path = paths.state / "settings.json"
        self._settings = settings_store.load(self._settings_path)
        self._listener = _QueueListener()
        self._state = State(Phase.NEEDS_MODEL)
        self._last_txt: Path | None = None
        self._title_was_suggested = False

        self._controller = Controller(
            capture_factory=self._make_capture,
            engine_factory=_engine_factory,
            model_manager=ModelManager(paths.models),
            output_dir=self._output_dir(),
            fallback_dir=paths.recovery,
            listener=self._listener,
            silence_hint=_SILENCE_HINT,
        )
        self._build()
        self._apply_state(self._state)
        root.protocol("WM_DELETE_WINDOW", self._on_close)
        root.after(150, self._tick)
        self._controller.start()

    # --- kurulum ---

    def _output_dir(self) -> Path:
        chosen = self._settings.output_dir
        return Path(chosen) if chosen else self._paths.output

    def _make_capture(self):
        system_capture = get_capture_class()()
        mic = get_mic_class() if self._settings.include_mic else None
        return MixedCapture(system_capture, mic)

    def _fonts(self) -> None:
        base = tkfont.nametofont("TkDefaultFont")
        family = base.actual("family")
        size = 13 if sys.platform == "darwin" else 10
        self.f_title = tkfont.Font(family=family, size=size + 7, weight="bold")
        self.f_status = tkfont.Font(family=family, size=size + 3, weight="bold")
        self.f_body = tkfont.Font(family=family, size=size)
        self.f_bold = tkfont.Font(family=family, size=size, weight="bold")
        self.f_small = tkfont.Font(family=family, size=size - 1)
        self.f_link = tkfont.Font(family=family, size=size - 1, underline=True)

    def _build(self) -> None:
        root = self.root
        self._fonts()
        root.title("Transkript")
        root.configure(bg=BG)
        if sys.platform == "darwin":
            # Koyu modda yerel denetimler (giriş alanı, onay kutusu) siyah çizilir ve
            # açık renkli kartla uyuşmaz; pencere her zaman açık görünümde açılır.
            try:
                root.tk.call("::tk::unsupported::MacWindowStyle", "appearance", root, "aqua")
            except tk.TclError:
                pass
        root.resizable(False, False)

        style = ttk.Style(root)
        if sys.platform not in ("darwin", "win32"):
            style.theme_use("clam")
        style.configure("Card.TButton", font=self.f_body)
        style.configure("Accent.Horizontal.TProgressbar", troughcolor=BORDER, background=RED)

        outer = tk.Frame(root, bg=BG, padx=22, pady=18)
        outer.pack(fill="both", expand=True)

        tk.Label(outer, text="Transkript", font=self.f_title, bg=BG, fg=TEXT).pack(anchor="w")
        tk.Label(outer, text="Toplantının sesini kaydeder ve metne çevirir.",
                 font=self.f_body, bg=BG, fg=MUTED).pack(anchor="w", pady=(2, 14))

        # Kart: düğme + durum
        card = tk.Frame(outer, bg=CARD, highlightbackground=BORDER, highlightthickness=1, padx=20, pady=18)
        card.pack(fill="x")
        self.button = BigButton(card, self._on_toggle, bg=CARD)
        self.button.pack()
        self.status = tk.Label(card, text="", font=self.f_status, bg=CARD, fg=TEXT)
        self.status.pack(pady=(12, 0))
        self.detail = tk.Label(card, text="", font=self.f_body, bg=CARD, fg=MUTED, wraplength=360, justify="center")
        self.detail.pack(pady=(3, 0))
        self.progress = ttk.Progressbar(card, mode="determinate", maximum=100, length=320,
                                        style="Accent.Horizontal.TProgressbar")
        self.retry = ttk.Button(card, text="Tekrar Dene", style="Card.TButton",
                                command=self._controller.retry_download)

        # Toplantı adı + mikrofon
        form = tk.Frame(outer, bg=CARD, highlightbackground=BORDER, highlightthickness=1, padx=18, pady=14)
        form.pack(fill="x", pady=(12, 0))
        tk.Label(form, text="Toplantının adı", font=self.f_bold, bg=CARD, fg=TEXT).pack(anchor="w")
        self.title_var = tk.StringVar()
        self.title_var.trace_add("write", lambda *_: self._on_title_changed())
        self.title_entry = tk.Entry(form, textvariable=self.title_var, font=self.f_body, width=40,
                                    bg=CARD, fg=TEXT, insertbackground=TEXT, relief="flat",
                                    highlightthickness=1, highlightbackground=BORDER, highlightcolor=LINK)
        self.title_entry.pack(fill="x", pady=(6, 4), ipady=5)
        tk.Label(form, text="Dosya bu adla kaydedilir. Kayıt sırasında da yazabilirsin.",
                 font=self.f_small, bg=CARD, fg=MUTED).pack(anchor="w")
        self.mic_var = tk.BooleanVar(value=self._settings.include_mic)
        self.mic_check = tk.Checkbutton(form, text="Kendi sesimi de kaydet (mikrofon)",
                                        variable=self.mic_var, command=self._on_mic_changed,
                                        font=self.f_body, bg=CARD, fg=TEXT, activebackground=CARD,
                                        activeforeground=TEXT, selectcolor=CARD, highlightthickness=0,
                                        bd=0, anchor="w")
        self.mic_check.pack(anchor="w", pady=(10, 0))

        # Uyarı / bilgi notu
        self.note = tk.Frame(outer, bg=NOTE_BG, padx=14, pady=10)
        self.note_title = tk.Label(self.note, text="", font=self.f_bold, bg=NOTE_BG, fg=NOTE_TEXT,
                                   wraplength=360, justify="left")
        self.note_title.pack(anchor="w")
        self.note_body = tk.Label(self.note, text="", font=self.f_body, bg=NOTE_BG, fg=NOTE_TEXT,
                                  wraplength=360, justify="left")
        self.note_body.pack(anchor="w")
        self.note_action = tk.Label(self.note, text="", font=self.f_link, bg=NOTE_BG, fg=LINK, cursor="hand2")
        self._note_action_fn = None
        self.note_action.bind("<Button-1>", lambda _e: self._note_action_fn and self._note_action_fn())

        # Son transkript
        self.result = tk.Frame(outer, bg=CARD, highlightbackground=BORDER, highlightthickness=1, padx=18, pady=14)
        tk.Label(self.result, text="✓  Transkript hazır", font=self.f_bold, bg=CARD, fg=GREEN).pack(anchor="w")
        self.result_name = tk.Label(self.result, text="", font=self.f_body, bg=CARD, fg=TEXT,
                                    wraplength=360, justify="left")
        self.result_name.pack(anchor="w", pady=(4, 10))
        buttons = tk.Frame(self.result, bg=CARD)
        buttons.pack(anchor="w")
        ttk.Button(buttons, text="Aç", style="Card.TButton",
                   command=lambda: self._last_txt and system.open_path(self._last_txt)).pack(side="left")
        ttk.Button(buttons, text="Klasörde göster", style="Card.TButton",
                   command=lambda: self._last_txt and system.reveal(self._last_txt)).pack(side="left", padx=6)
        self.copy_button = ttk.Button(buttons, text="Metni kopyala", style="Card.TButton", command=self._copy)
        self.copy_button.pack(side="left")

        # Alt bilgi: klasör
        self.footer = tk.Frame(outer, bg=BG)
        self.footer.pack(fill="x", pady=(14, 0))
        row = tk.Frame(self.footer, bg=BG)
        row.pack(fill="x")
        tk.Label(row, text="Kayıt klasörü:", font=self.f_small, bg=BG, fg=MUTED).pack(side="left")
        self.folder_label = tk.Label(row, text="", font=self.f_link, bg=BG, fg=LINK, cursor="hand2")
        self.folder_label.pack(side="left", padx=(4, 0))
        self.folder_label.bind("<Button-1>", lambda _e: self._open_folder())
        change = tk.Label(row, text="Değiştir", font=self.f_link, bg=BG, fg=LINK, cursor="hand2")
        change.pack(side="right")
        change.bind("<Button-1>", lambda _e: self._choose_folder())
        row2 = tk.Frame(self.footer, bg=BG)
        row2.pack(fill="x", pady=(6, 0))
        tk.Label(row2, text=f"Sürüm {__version__}", font=self.f_small, bg=BG, fg=MUTED).pack(side="left")
        logs = tk.Label(row2, text="Hata kaydı", font=self.f_link, bg=BG, fg=MUTED, cursor="hand2")
        logs.pack(side="right")
        logs.bind("<Button-1>", lambda _e: system.open_path(self._paths.logs))
        self._update_folder_label()

    # --- olaylar ---

    def _on_toggle(self) -> None:
        if self._state.phase is Phase.IDLE and not self.title_var.get().strip():
            suggestion = suggest_title()
            if suggestion:
                self.title_var.set(suggestion)
                self._title_was_suggested = True
        if self._state.phase is Phase.IDLE:
            self._hide_note()
            self.result.pack_forget()
        self._controller.toggle()

    def _on_title_changed(self) -> None:
        self._title_was_suggested = False
        self._controller.set_title(self.title_var.get())

    def _on_mic_changed(self) -> None:
        self._settings.include_mic = bool(self.mic_var.get())
        self._save_settings()

    def _save_settings(self) -> None:
        try:
            settings_store.save(self._settings_path, self._settings)
        except OSError:
            log.exception("Ayarlar kaydedilemedi")

    def _choose_folder(self) -> None:
        current = self._output_dir()
        chosen = filedialog.askdirectory(
            parent=self.root, title="Transkriptlerin kaydedileceği klasörü seç",
            initialdir=str(current if current.exists() else Path.home()), mustexist=False,
        )
        if not chosen:
            return
        self._settings.output_dir = str(Path(chosen))
        self._save_settings()
        self._controller.set_output_dir(Path(chosen))
        self._update_folder_label()

    def _update_folder_label(self) -> None:
        text = system.short_path(self._output_dir())
        if len(text) > 38:
            text = "…" + text[-37:]
        self.folder_label.configure(text=text)

    def _open_folder(self) -> None:
        directory = self._output_dir()
        try:
            directory.mkdir(parents=True, exist_ok=True)
        except OSError:
            log.exception("Klasör oluşturulamadı: %s", directory)
            directory = self._paths.recovery if self._paths.recovery.exists() else self._paths.state
        system.open_path(directory)

    def _copy(self) -> None:
        if not self._last_txt:
            return
        try:
            text = self._last_txt.read_text(encoding="utf-8-sig")
        except OSError:
            log.exception("Transkript okunamadı")
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.copy_button.configure(text="Kopyalandı ✓")
        self.root.after(2000, lambda: self.copy_button.configure(text="Metni kopyala"))

    def _on_close(self) -> None:
        confirm = quit_confirmation(self._state)
        if confirm and confirm.stop_button:
            answer = messagebox.askyesnocancel(
                confirm.title, confirm.message + "\n\nEvet: durdur ve metne çevir\nHayır: yine de kapat",
                parent=self.root, icon="warning",
            )
            if answer is None:
                return
            if answer:
                self._controller.toggle()
                return
        elif confirm and not messagebox.askokcancel(confirm.title, confirm.message, parent=self.root,
                                                    icon="warning"):
            return
        self._controller.shutdown()
        self.root.destroy()

    # --- notlar ---

    def _show_note(self, title: str, body: str) -> None:
        self.note_title.configure(text=title)
        self.note_body.configure(text=body)
        action = None
        if "izin" in title.lower() and "sistem sesi" in title.lower() and sys.platform == "darwin":
            action = ("İzin ayarlarını aç", lambda: system.open_url(system.MACOS_AUDIO_PERMISSION_URL))
        elif title == "Mikrofon açılamadı" and system.mic_permission_url():
            action = ("Mikrofon iznini aç", lambda: system.open_url(system.mic_permission_url()))
        elif title == "Kayıtta ses algılanmadı" and sys.platform == "darwin":
            action = ("İzin ayarlarını aç", lambda: system.open_url(system.MACOS_AUDIO_PERMISSION_URL))
        if action:
            self.note_action.configure(text=action[0])
            self._note_action_fn = action[1]
            self.note_action.pack(anchor="w", pady=(6, 0))
        else:
            self.note_action.pack_forget()
        self.note.pack(fill="x", pady=(12, 0), before=self.footer)

    def _hide_note(self) -> None:
        self.note.pack_forget()

    # --- durum ---

    def _tick(self) -> None:
        while True:
            try:
                kind, payload = self._listener.events.get_nowait()
            except queue.Empty:
                break
            if kind == "state":
                self._apply_state(payload)
            elif kind == "message":
                if payload[0] == "Hazır":
                    self._hide_note()
                else:
                    self._show_note(*payload)
            elif kind == "ready":
                self._on_ready(payload)
        if self._state.phase is Phase.RECORDING:
            self.status.configure(text=f"Kayıt sürüyor  {elapsed_text(self._state, time.monotonic())}")
        self.root.after(250, self._tick)

    def _on_ready(self, txt: Path) -> None:
        self._last_txt = txt
        self.result_name.configure(text=txt.name)
        self.result.pack(fill="x", pady=(12, 0), before=self.footer)
        # Sonraki toplantı için ad alanını boşalt
        self.title_var.set("")
        self.root.deiconify()
        self.root.lift()
        self.root.bell()

    def _apply_state(self, state: State) -> None:
        self._state = state
        phase = state.phase
        pct = int((state.progress or 0.0) * 100)
        show_progress = phase in (Phase.DOWNLOADING, Phase.TRANSCRIBING)
        self.retry.pack_forget()
        self.progress.pack_forget()
        if show_progress:
            self.progress.configure(value=pct)
            self.progress.pack(pady=(12, 0))

        if phase is Phase.IDLE:
            self.button.configure_mode("start", True)
            self.status.configure(text="Hazır", fg=TEXT)
            self.detail.configure(text="Toplantı başlayınca kırmızı düğmeye bas.")
        elif phase is Phase.RECORDING:
            self.button.configure_mode("stop", True)
            self.status.configure(text="Kayıt sürüyor", fg=RED)
            self.detail.configure(text="Toplantı bitince düğmeye basıp durdur.")
        elif phase is Phase.TRANSCRIBING:
            self.button.configure_mode("start", False)
            self.status.configure(text=f"Metne çevriliyor  %{pct}" if pct else "Metne çevriliyor…", fg=TEXT)
            self.detail.configure(text="Bu biraz sürebilir; pencereyi kapatma.")
        elif phase is Phase.DOWNLOADING:
            self.button.configure_mode("start", False)
            self.status.configure(text=f"İlk kurulum  %{pct}", fg=TEXT)
            self.detail.configure(text="Konuşma modeli bir kereliğine indiriliyor (1,6 GB). "
                                       "Sonrasında internet gerekmez.")
        else:
            self.button.configure_mode("start", False)
            self.status.configure(text="Model indirilemedi", fg=RED)
            self.detail.configure(text="Diskte yer açıp tekrar dene." if state.error is ErrorKind.DISK
                                  else "İnternet bağlantını kontrol edip tekrar dene.")
            self.retry.pack(pady=(12, 0))

        recording_or_busy = phase in (Phase.RECORDING, Phase.TRANSCRIBING)
        self.mic_check.configure(state="disabled" if recording_or_busy else "normal")
        self.root.title({
            Phase.RECORDING: "● Kayıt - Transkript",
            Phase.TRANSCRIBING: f"Metne çevriliyor %{pct} - Transkript",
        }.get(phase, "Transkript"))


def _already_running() -> socket.socket | None:
    """İkinci kez açılırsa None döner; açıksa tutulması gereken soketi döndürür."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if sys.platform == "win32":
            sock.setsockopt(socket.SOL_SOCKET, getattr(socket, "SO_EXCLUSIVEADDRUSE", 0), 1)
        sock.bind(("127.0.0.1", _SINGLE_INSTANCE_PORT))
        sock.listen(1)
    except OSError:
        sock.close()
        return None
    return sock


def _enable_hidpi() -> None:
    """Windows'ta yüksek çözünürlüklü ekranda bulanık görünmesin."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


def main() -> None:
    paths = resolve()
    setup_logging(paths.logs)  # önce log: sonraki her hata kayda geçsin
    log.info("Transkript %s başlıyor (paketli: %s, %s)", __version__, getattr(sys, "frozen", False), sys.platform)
    paths.ensure()
    _enable_hidpi()
    lock = _already_running()
    root = tk.Tk()
    if lock is None:
        root.withdraw()
        messagebox.showinfo("Transkript zaten açık", "Transkript penceresi zaten açık.")
        root.destroy()
        return
    try:
        root.iconphoto(True, tk.PhotoImage(file=str(_icon_path())))
    except (tk.TclError, FileNotFoundError):
        pass
    TranscriptWindow(root, paths)
    root.mainloop()
    lock.close()


def _icon_path() -> Path:
    base = Path(getattr(sys, "_MEIPASS", _PROJECT_ROOT))
    return base / "packaging" / "icon.png"


if __name__ == "__main__":
    main()
