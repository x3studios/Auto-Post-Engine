import json
import os
import tempfile


class StateManager:
    def __init__(self, state_file="recovery.json"):
        self.state_file = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', state_file))
        self._last_state = None

    def save_state(self, queue, current_index, current_stage="idle"):
        """Save the current active job state."""
        state = {
            "queue": list(queue),
            "current_index": current_index,
            "current_stage": current_stage,
            "active": True
        }
        # Skip redundant writes
        if state == self._last_state:
            return
        try:
            directory = os.path.dirname(self.state_file) or "."
            fd, tmp_path = tempfile.mkstemp(dir=directory, suffix=".tmp")
            try:
                with os.fdopen(fd, 'w', encoding='utf-8') as f:
                    json.dump(state, f, indent=4)
                os.replace(tmp_path, self.state_file)
            except Exception:
                try:
                    os.remove(tmp_path)
                except Exception:
                    pass
                raise
            self._last_state = state
        except Exception:
            pass

    def load_state(self):
        """Load the recovery state."""
        if not os.path.exists(self.state_file):
            return None
        try:
            with open(self.state_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
            return None
        except Exception:
            return None

    def clear_state(self):
        """Clear state on clean exit."""
        self._last_state = None
        if os.path.exists(self.state_file):
            try:
                os.remove(self.state_file)
            except Exception:
                pass
