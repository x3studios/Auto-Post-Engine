"""Keep only the most recent engine failure, without messages, arguments or locals."""
import json
import time
from pathlib import Path
from modules.paths import data_dir


def report(error):
    try:
        trace = error.__traceback__
        frames = []
        while trace:
            code = trace.tb_frame.f_code
            frames.append([Path(code.co_filename).name, code.co_name, trace.tb_lineno])
            trace = trace.tb_next
        path = Path(data_dir(),'.studio','engine-crash.json')
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(dict(timestamp=int(time.time()), error=type(error).__name__, frames=frames[-24:])))
    except Exception:
        pass
