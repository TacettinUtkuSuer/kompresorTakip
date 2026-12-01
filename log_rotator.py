"""
log_rotator.py
Otomatik disk temizlik politikası.

  * setup_logging()     -> RotatingFileHandler ile boyut sınırlı sistem logu
  * CsvRecorder         -> canlı örnekleri saatlik CSV dosyalarına yazar
  * RetentionService    -> arka plan görevi: yaşı aşan dosyaları siler, toplam
                           boyut sınırı aşılırsa en eskiden başlayarak siler.
                           Açık (aktif) dosyalara dokunmaz.
"""
from __future__ import annotations

import csv
import logging
import os
import threading
import time
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

log = logging.getLogger("retention")


def setup_logging(log_dir: str | os.PathLike, max_mb: float = 10, backups: int = 5,
                  level: int = logging.INFO) -> Path:
    log_dir = Path(log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    path = log_dir / "system.log"
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s [%(name)s] %(message)s")
    root = logging.getLogger()
    root.setLevel(level)
    for h in list(root.handlers):
        if getattr(h, "_kompresor", False):
            root.removeHandler(h)
    fh = RotatingFileHandler(path, maxBytes=int(max_mb * 1024 * 1024), backupCount=int(backups),
                             encoding="utf-8")
    fh.setFormatter(fmt)
    fh._kompresor = True
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    sh._kompresor = True
    root.addHandler(fh)
    root.addHandler(sh)
    return path


class CsvRecorder:
    """Saatlik dosyalara bölünmüş CSV kaydı. Thread-safe."""

    def __init__(self, records_dir: str | os.PathLike):
        self.dir = Path(records_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._fh = None
        self._writer = None
        self._path: Path | None = None
        self._fields: list[str] | None = None
        self._last_write = 0.0
        self.enabled = True
        self.interval_s = 1.0

    @property
    def active_path(self) -> Path | None:
        return self._path

    def configure(self, enabled: bool, interval_s: float):
        self.enabled = bool(enabled)
        self.interval_s = max(0.05, float(interval_s))
        if not self.enabled:
            self.close()

    def write(self, row: dict, now: float | None = None):
        if not self.enabled:
            return
        now = now or time.time()
        if now - self._last_write < self.interval_s:
            return
        self._last_write = now
        stamp = datetime.fromtimestamp(now)
        path = self.dir / f"kayit_{stamp:%Y%m%d_%H}.csv"
        fields = ["timestamp"] + sorted(row.keys())
        with self._lock:
            if path != self._path or fields != self._fields:
                self._open(path, fields)
            self._writer.writerow({"timestamp": stamp.isoformat(timespec="milliseconds"), **row})
            self._fh.flush()

    def _open(self, path: Path, fields: list[str]):
        self.close()
        if path.exists() and fields != self._fields and path.stat().st_size > 0:
            # alan seti değişti -> aynı saat içinde yeni parça dosya
            i = 1
            while (path.with_name(f"{path.stem}_{i}.csv")).exists():
                i += 1
            path = path.with_name(f"{path.stem}_{i}.csv")
        new = not path.exists() or path.stat().st_size == 0
        self._fh = open(path, "a", newline="", encoding="utf-8")
        self._writer = csv.DictWriter(self._fh, fieldnames=fields, extrasaction="ignore")
        if new:
            self._writer.writeheader()
        self._path, self._fields = path, fields

    def close(self):
        with_lock = self._lock.acquire(timeout=2)
        try:
            if self._fh:
                self._fh.close()
            self._fh = self._writer = None
            self._path = None
        finally:
            if with_lock:
                self._lock.release()


class RetentionService:
    """
    Yönetilen dizinlerde saklama politikası uygular.
        max_total_mb  : dizinlerin toplam boyut üst sınırı
        max_age_days  : bu süreden eski dosyalar silinir
    protected: callable -> silinmemesi gereken (açık) dosya yolları kümesi
    """

    def __init__(self, dirs: list[str | os.PathLike], protected=None):
        self.dirs = [Path(d) for d in dirs]
        self.protected = protected or (lambda: set())
        self.max_total_mb = 500.0
        self.max_age_days = 7.0
        self.check_interval_s = 300.0
        self.last_run: dict = {}

    def configure(self, max_total_mb=None, max_age_days=None, check_interval_s=None, **_):
        if max_total_mb is not None:
            self.max_total_mb = max(1.0, float(max_total_mb))
        if max_age_days is not None:
            self.max_age_days = max(0.01, float(max_age_days))
        if check_interval_s is not None:
            self.check_interval_s = max(5.0, float(check_interval_s))

    def _files(self):
        out = []
        for d in self.dirs:
            if not d.exists():
                continue
            for p in d.rglob("*"):
                if p.is_file():
                    try:
                        st = p.stat()
                        out.append((st.st_mtime, st.st_size, p))
                    except FileNotFoundError:
                        pass
        return out

    def usage(self) -> dict:
        files = self._files()
        return {"files": len(files), "total_mb": round(sum(s for _, s, _ in files) / 1048576, 3),
                "max_total_mb": self.max_total_mb, "max_age_days": self.max_age_days}

    def run_once(self, now: float | None = None) -> dict:
        now = now or time.time()
        protected = {Path(p).resolve() for p in self.protected() if p}
        files = sorted(self._files())  # en eski önce
        deleted_age, deleted_size, freed = 0, 0, 0
        cutoff = now - self.max_age_days * 86400

        remaining = []
        for mtime, size, p in files:
            if p.resolve() in protected:
                remaining.append((mtime, size, p))
                continue
            if mtime < cutoff:
                if self._unlink(p):
                    deleted_age += 1
                    freed += size
                    continue
            remaining.append((mtime, size, p))

        limit = self.max_total_mb * 1048576
        total = sum(s for _, s, _ in remaining)
        for mtime, size, p in remaining:
            if total <= limit:
                break
            if p.resolve() in protected:
                continue
            if self._unlink(p):
                total -= size
                freed += size
                deleted_size += 1

        self.last_run = {"t": now, "deleted_by_age": deleted_age, "deleted_by_size": deleted_size,
                         "freed_mb": round(freed / 1048576, 3), "total_mb": round(total / 1048576, 3)}
        if deleted_age or deleted_size:
            log.info("Disk temizliği: %s", self.last_run)
        return self.last_run

    @staticmethod
    def _unlink(p: Path) -> bool:
        try:
            p.unlink()
            return True
        except OSError as exc:
            log.warning("Silinemedi %s: %s", p, exc)
            return False
