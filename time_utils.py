from datetime import datetime, timedelta

def parse_iso_to_epoch(ts: str) -> int:
    return int(datetime.fromisoformat(ts).timestamp())

def epoch_to_iso(epoch: int) -> str:
    return datetime.fromtimestamp(epoch).strftime("%Y-%m-%d %H:%M")

def assign_slot(epoch: int, slot_minutes: int) -> str:
    dt = datetime.fromtimestamp(epoch).replace(second=0, microsecond=0)
    start_min = (dt.minute // slot_minutes) * slot_minutes
    start = dt.replace(minute=start_min)
    end = start + timedelta(minutes=slot_minutes)
    return f"{start.strftime('%H:%M')}-{end.strftime('%H:%M')}"
