"""Local-clock limits. A visible result remains one win until a new raid begins."""
import diagnostics as diag
import json
import os
import tempfile
import time
from pathlib import Path


class Victories:
    def __init__(self,path=None,clock=time.time,*,holiday=False):
        self.holiday=holiday
        self.limit=25 if holiday else 15
        self.group='holiday' if holiday else 'standard'
        self.path=Path(path) if path else None
        self.clock=clock
        self.data={}
        if self.path and self.path.exists():
            try:
                self.data=json.loads(self.path.read_text(encoding='utf-8'))
                if not isinstance(self.data,dict):raise ValueError()
                for row in self.data.values():
                    if (not isinstance(row,dict) or not isinstance(row.get('period'),str)
                        or type(row.get('count')) is not int or row['count']<0
                        or type(row.get('pending')) is not bool):raise ValueError()
            except (OSError,ValueError) as exc:
                raise ValueError('Cannot read the win counter. Check '+self.path.name) from exc

    def _period(self,now):
        # Include the UTC offset so both local hours at the autumn clock
        # change have independently defined boundaries.
        return time.strftime('%Y-%m-%d' if self.holiday else '%Y-%m-%dT%H%z',time.localtime(now))

    def status(self):
        now=self.clock()
        row=self.data.get(self.group,{})
        count=row.get('count',0) if row.get('period')==self._period(now) else 0
        dt=time.localtime(now)
        remaining=3600-dt.tm_min*60-dt.tm_sec-(now-int(now))
        return count,remaining,time.strftime('%H:%M',time.localtime(now+remaining))

    def label(self):
        return '%d/%d wins %s'%(self.status()[0],self.limit,'today' if self.holiday else 'this hour')

    def _save(self,entry):
        updated={**self.data,self.group:entry}
        if self.path:
            self.path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
            fd,name=tempfile.mkstemp(prefix='.wins-',dir=self.path.parent)
            try:
                with os.fdopen(fd,'w',encoding='utf-8') as out:
                    json.dump(updated,out,ensure_ascii=False)
                    out.flush()
                    os.fsync(out.fileno())
                os.replace(name,self.path)
            finally:Path(name).unlink(missing_ok=True)
        self.data=updated
        diag.event("victory.count",group=self.group,limit=self.limit,**entry)

    @property
    def pending(self):
        return self.data.get(self.group,{}).get('pending',False)

    def win(self):
        if self.pending:return False
        row=self.data.get(self.group,{})
        period=self._period(self.clock())
        count=row.get('count',0) if row.get('period')==period else 0
        self._save(dict(period=period,count=count+1,pending=True))
        return True

    def new_raid(self):
        row=self.data.get(self.group,{})
        period=self._period(self.clock())
        if row.get('period')!=period:
            self._save(dict(period=period,count=0,pending=False))
        elif row.get('pending'):
            self._save(dict(row,pending=False))
