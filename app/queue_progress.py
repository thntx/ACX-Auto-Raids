"""Small local checkpoints for interrupted mission queues, independent of win counts."""
import json
import os
from pathlib import Path
import tempfile

import diagnostics as diag
from victories import Victories


class QueueProgress:
    def __init__(self, player):
        self.player = player
        self.tasks = player.tasks
        self.index = self.team = 0
        self.theme = None
        self.finished = False
        path = player.victories_path
        self.path = None
        if not path:
            return
        standalone = getattr(player, 'single_task', False) is True
        key = self.tasks[0] if standalone else 'queue'
        self.path = Path(path).with_name('progress-' + key + '.json')
        self.period = Victories(path=path, holiday=True).snapshot()['period']
        if not player.resume_queue:
            return
        try:
            row = json.loads(self.path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return
        if (not isinstance(row, dict) or row.get('period') != self.period
                or row.get('tasks') != list(self.tasks)):
            return
        index = row.get('index')
        if type(index) is not int or not 0 <= index <= len(self.tasks):
            return
        if standalone and index==len(self.tasks) and row.get('finished') is True:
            # An explicit play button can always run the task again.
            return
        self.index = index
        self.finished = index == len(self.tasks) and row.get('finished') is True
        team = row.get('team')
        if type(team) is int and 0 <= team <= 3:
            self.team = team
        theme = row.get('theme')
        if isinstance(theme, str) and theme in player.daily_routes:
            self.theme = theme

    def save(self, index, *, theme=None, team=0, finished=False):
        self.index, self.theme, self.team = index, theme, team
        self.finished = finished
        row = dict(index=index, theme=theme, team=team, finished=finished)
        diag.event('cycle.progress', **row)
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(dir=self.path.parent, prefix='.progress-')
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as out:
                json.dump(dict(period=self.period, tasks=self.tasks, **row), out)
            os.replace(name, self.path)
        finally:
            Path(name).unlink(missing_ok=True)

    def locate(self, kinds):
        """Prefer the current occurrence in queues containing repeated tasks."""
        for start, end in ((self.index, len(self.tasks)), (0, self.index)):
            for i in range(start, end):
                if self.tasks[i] in kinds:
                    return i
        return None
