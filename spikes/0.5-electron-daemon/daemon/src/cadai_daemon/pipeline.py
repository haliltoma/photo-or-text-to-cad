"""Fake factory line: 11 stations (PRD section 6), one of which can fail on purpose."""

import asyncio
import uuid
from dataclasses import dataclass, field

STATION_NAMES = [
    "Kabul",
    "Analiz",
    "Yol seçimi",
    "Üretim",
    "Sayısal doğrulama",
    "Görsel doğrulama",
    "Mesh hazırlığı",
    "Basılabilirlik",
    "Dilimleme",
    "Geri besleme",
    "Teslim",
]
MODEL_STATION = 4  # 1-based: the model exists once "Üretim" has passed

PENDING, RUNNING, PASSED, FAILED = "pending", "running", "passed", "failed"


@dataclass
class Station:
    index: int  # 1-based
    name: str
    status: str = PENDING
    reason: str | None = None
    suggestion: str | None = None

    def public(self) -> dict:
        return {
            "index": self.index,
            "name": self.name,
            "status": self.status,
            "reason": self.reason,
            "suggestion": self.suggestion,
        }


@dataclass
class Run:
    id: str
    fail_at: int | None
    delay: float
    stations: list[Station] = field(default_factory=list)
    status: str = "created"  # created | running | failed | completed
    attempt: int = 0
    events: list[dict] = field(default_factory=list)
    cond: asyncio.Condition = field(default_factory=asyncio.Condition)
    task: asyncio.Task | None = None
    fail_consumed: bool = False

    @classmethod
    def create(cls, fail_at: int | None, delay: float) -> "Run":
        stations = [Station(i + 1, n) for i, n in enumerate(STATION_NAMES)]
        return cls(uuid.uuid4().hex[:12], fail_at, delay, stations)

    def model_ready(self) -> bool:
        return self.stations[MODEL_STATION - 1].status == PASSED

    def snapshot(self) -> dict:
        return {
            "id": self.id,
            "status": self.status,
            "attempt": self.attempt,
            "model_ready": self.model_ready(),
            "stations": [s.public() for s in self.stations],
        }

    async def _emit(self, type_: str, station: Station | None = None) -> None:
        async with self.cond:
            event = {
                "seq": len(self.events),
                "type": type_,
                "run_status": self.status,
                "attempt": self.attempt,
            }
            if station is not None:
                event["station"] = station.public()
            self.events.append(event)
            self.cond.notify_all()

    def start(self, from_index: int = 0) -> None:
        self.task = asyncio.create_task(self._execute(from_index))

    def can_retry(self) -> bool:
        return self.status == "failed"

    def retry(self) -> None:
        """Resume from the failed station; earlier stations keep their results."""
        failed = next(s for s in self.stations if s.status == FAILED)
        self.fail_consumed = True  # the deliberate defect is "fixed" once
        self.status = "running"
        self.start(failed.index - 1)

    async def _execute(self, from_index: int) -> None:
        self.attempt += 1
        self.status = "running"
        await self._emit("run")
        for station in self.stations[from_index:]:
            station.status, station.reason, station.suggestion = RUNNING, None, None
            await self._emit("station", station)
            await asyncio.sleep(self.delay)
            if self.fail_at == station.index and not self.fail_consumed:
                station.status = FAILED
                station.reason = f"Kalite kapısı başarısız: '{station.name}' denetimi geçmedi (kasıtlı hata)."
                station.suggestion = "Girdiyi düzeltip 'Yeniden dene' ile bu istasyondan devam et."
                self.status = "failed"
                await self._emit("station", station)
                await self._emit("run")
                return
            station.status = PASSED
            await self._emit("station", station)
        self.status = "completed"
        await self._emit("run")
