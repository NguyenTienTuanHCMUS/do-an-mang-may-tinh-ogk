"""Đồng hồ hiệu dụng chống chỉnh giờ + các phép tính lịch tuần/hạn mức (logic thuần)."""
import datetime as dt
import time

TAMPER_THRESHOLD_SEC = 120  # ngưỡng cảnh báo lệch giữa đồng hồ hệ thống và đồng hồ hiệu dụng


class EffectiveClock:
    """Thời gian hiệu dụng = mốc tin cậy + thời gian trôi theo đồng hồ đơn điệu (monotonic).

    - Đồng hồ đơn điệu không bị ảnh hưởng khi người dùng chỉnh giờ hệ thống.
    - Mỗi nhịp tim, mốc được đối chiếu lại với thời gian máy chủ (nguồn tin cậy).
    - Khi khởi động lại mà giờ hệ thống NHỎ hơn mốc đã lưu (bị lùi giờ), agent giữ mốc cũ:
      quota không tăng thêm và một cảnh báo được ghi nhận.
    """

    def __init__(self, wall=time.time, mono=time.monotonic, last_effective: float = 0.0):
        self._wall, self._mono = wall, mono
        start = wall()
        self.tamper_detail: str | None = None
        if last_effective and start < last_effective - TAMPER_THRESHOLD_SEC:
            self.tamper_detail = f"khởi động với đồng hồ lùi {int(last_effective - start)} giây"
            start = last_effective
        self._base_eff, self._base_mono = start, mono()
        self._last_drift = 0.0
        self.synced = False

    def now(self) -> float:
        return self._base_eff + (self._mono() - self._base_mono)

    def sync_server(self, server_time: float) -> None:
        self._base_eff, self._base_mono = float(server_time), self._mono()
        self.synced = True

    def check_wall(self) -> str | None:
        """Trả về mô tả nếu đồng hồ hệ thống vừa bị lệch thêm quá ngưỡng so với đồng hồ hiệu dụng."""
        if self.tamper_detail:
            detail, self.tamper_detail = self.tamper_detail, None
            return detail
        drift = self._wall() - self.now()
        if abs(drift - self._last_drift) > TAMPER_THRESHOLD_SEC:
            self._last_drift = drift
            if abs(drift) > TAMPER_THRESHOLD_SEC:
                return f"đồng hồ hệ thống lệch {int(drift):+d} giây so với thời gian tin cậy"
        return None


def _local(eff: float, tz_min: int) -> dt.datetime:
    return dt.datetime.fromtimestamp(eff, dt.timezone(dt.timedelta(minutes=tz_min)))


def local_day(eff: float, tz_min: int) -> str:
    return _local(eff, tz_min).date().isoformat()


def weekday(eff: float, tz_min: int) -> int:
    """0 = Thứ 2 ... 6 = Chủ nhật."""
    return _local(eff, tz_min).weekday()


def slot_of(eff: float, tz_min: int) -> tuple[int, int, int]:
    """(thứ, ô 30 phút 0..47, số giây còn lại của ô)."""
    t = _local(eff, tz_min)
    sec_of_day = t.hour * 3600 + t.minute * 60 + t.second
    return t.weekday(), sec_of_day // 1800, 1800 - sec_of_day % 1800


def schedule_allowed(schedule: list[str], eff: float, tz_min: int) -> bool:
    day, slot, _ = slot_of(eff, tz_min)
    return schedule[day][slot] == "1"


def secs_until_schedule_block(schedule: list[str], eff: float, tz_min: int) -> float:
    """Số giây cho tới ô bị khóa kế tiếp (0 nếu đang bị khóa, vô cùng nếu lịch luôn cho phép)."""
    day, slot, left = slot_of(eff, tz_min)
    if schedule[day][slot] != "1":
        return 0.0
    total = float(left)
    for _ in range(7 * 48):
        slot += 1
        if slot == 48:
            day, slot = (day + 1) % 7, 0
        if schedule[day][slot] != "1":
            return total
        total += 1800
    return float("inf")


def quota_seconds(policy: dict, eff: float) -> int:
    tz = policy.get("tz_offset_min", 420)
    key = "weekend_min" if weekday(eff, tz) >= 5 else "weekday_min"
    return int(policy["quota"][key]) * 60
