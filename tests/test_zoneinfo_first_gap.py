"""The first local transition can skip an interval even without DST."""
import io
import struct
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


# A single TZif v1 transition at epoch, from -00:16:08 to UTC.
header = b"TZif" + bytes(16) + struct.pack(">6I", 0, 0, 0, 1, 2, 8)
transition = struct.pack(">iB", 0, 1)
offsets = struct.pack(">iBBiBB", -968, 0, 0, 0, 0, 4)
zone = ZoneInfo.from_file(io.BytesIO(
    header + transition + offsets + b"LMT\0GMT\0"
))
epoch = datetime(1970, 1, 1, tzinfo=zone)
for seconds in (-969, -968, -967, -1, 0, 1):
    dt = epoch + timedelta(seconds=seconds)
    for fold in (0, 1):
        local = dt.replace(fold=fold)
        print(seconds, fold, local.tzname(), local.utcoffset())
