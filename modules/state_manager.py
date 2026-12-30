import json
import os
import tempfile

from modules.paths import data_dir


class StateManager:
    def __init__(self, state_file="recovery.json"):
        base = data_dir()
        self.state_file = os.path.abspath(os.path.join(base, state_file))
        self._last_state = None

    def save_state(self, queue, current_index, current_stage="idle"):
        state = {
            "queue": list(queue),
            "current_index": current_index,
            "current_stage": current_stage,
            "active": True,
        }
        if state == self._last_state:
            return
        try:
            directory = os.path.dirname(self.state_file) or "."
            os.makedirs(directory, exist_ok=True)
            fd, tmp_path = tempfile.mkstemp(dir=directory, suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(state, f, indent=4)
                os.replace(tmp_path, self.state_file)
            except Exception:
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
                raise
            self._last_state = state
        except Exception:
            pass

    def load_state(self):
        if not os.path.exists(self.state_file):
            return None
        try:
            with open(self.state_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def clear_state(self):
        self._last_state = None
        if os.path.exists(self.state_file):
            try:
                os.remove(self.state_file)
            except OSError:
                pass
