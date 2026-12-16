"""Kullanıcı ayarları: küçük bir JSON dosyasında saklanır.

Bozuk ya da eksik dosya uygulamayı açılışta düşürmez; varsayılanlara dönülür.
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, fields
from pathlib import Path

log = logging.getLogger(__name__)


@dataclass
class Settings:
    output_dir: str = ""  # boşsa varsayılan klasör (Belgeler/Transkriptler)
    include_mic: bool = True  # kendi sesim de kayda girsin


def load(path: Path) -> Settings:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Settings()
    except (OSError, ValueError):
        log.warning("Ayar dosyası okunamadı, varsayılanlar kullanılıyor: %s", path, exc_info=True)
        return Settings()
    known = {f.name: f.type for f in fields(Settings)}
    defaults = Settings()
    values = {}
    for name in known:
        value = data.get(name, getattr(defaults, name)) if isinstance(data, dict) else getattr(defaults, name)
        if type(value) is not type(getattr(defaults, name)):
            value = getattr(defaults, name)
        values[name] = value
    return Settings(**values)


def save(path: Path, settings: Settings) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(settings), ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
