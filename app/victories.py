"""Local-clock limits. A visible result remains one win until a new raid begins."""
from datetime import date, timedelta
import diagnostics as diag
import json
import os
import tempfile
import time
from pathlib import Path


DEFAULT_RESET = 9 * 60


def valid_reset(value):
    return type(value) is int and 0 <= value < 1440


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
                holiday_row=self.data.get('holiday',{})
                if not valid_reset(holiday_row.get('reset',DEFAULT_RESET)):raise ValueError()
                # Legacy rows used the calendar date. Map a pre-09:00 save to
                # the previous raid day when the file timestamp corroborates it.
                if holiday_row and 'reset' not in holiday_row:
                    saved=self.path.stat().st_mtime
                    if time.strftime('%Y-%m-%d',time.localtime(saved))==holiday_row['period']:
                        holiday_row['period']=self._day(saved,DEFAULT_RESET)[0]
                    holiday_row['reset']=DEFAULT_RESET
            except (OSError,ValueError) as exc:
                raise ValueError('Cannot read the win counter. Check '+self.path.name) from exc

    @property
    def reset(self):
        return self.data.get('holiday',{}).get('reset',DEFAULT_RESET)

    @staticmethod
    def _day(now,reset):
        # Build each boundary in local calendar time. A raid day can be
        # shorter or longer than 24 hours when daylight saving changes.
        def boundary(day):
            return time.mktime((day.year,day.month,day.day,reset//60,reset%60,0,0,0,-1))
        today=date.fromtimestamp(now)
        start=boundary(today)
        if now<start:return (today-timedelta(days=1)).isoformat(),start
        return today.isoformat(),boundary(today+timedelta(days=1))

    def _period(self,now):
        if self.holiday:return self._day(now,self.reset)[0]
        # Distinguish both local hours at the autumn clock change.
        return time.strftime('%Y-%m-%dT%H%z',time.localtime(now))

    def _count(self,period):
        row=self.data.get(self.group,{})
        return row.get('count',0) if row.get('period')==period else 0

    def status(self):
        now=self.clock()
        if self.holiday:
            period,end=self._day(now,self.reset)
            return self._count(period),end-now,'%02d:%02d'%divmod(self.reset,60)
        dt=time.localtime(now)
        remaining=3600-dt.tm_min*60-dt.tm_sec-(now-int(now))
        return self._count(self._period(now)),remaining,time.strftime('%H:%M',time.localtime(now+remaining))

    def snapshot(self):
        if not self.holiday:raise ValueError('Holiday only')
        now=self.clock()
        period,end=self._day(now,self.reset)
        return dict(period=period,remaining=max(0,self.limit-self._count(period)),
                    reset=self.reset,refresh=int((end-now)*1000)+100)

    def set_remaining(self,remaining,reset,expected):
        if (not self.holiday or type(remaining) is not int or not 0<=remaining<=self.limit
                or not valid_reset(reset)):raise ValueError('Invalid Holiday counter')
        now=self.clock()
        if expected!=self._period(now):raise ValueError('Holiday day changed')
        period=self._day(now,reset)[0]
        # A visible result already counted before the correction stays counted.
        self._save(dict(period=period,count=self.limit-remaining,pending=self.pending,reset=reset))

    def label(self):
        return '%d/%d wins %s'%(self.status()[0],self.limit,'today' if self.holiday else 'this hour')

    def _save(self,entry):
        if self.holiday:entry.setdefault('reset',self.reset)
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
        period=self._period(self.clock())
        self._save(dict(period=period,count=self._count(period)+1,pending=True))
        return True

    def new_raid(self):
        row=self.data.get(self.group,{})
        period=self._period(self.clock())
        if row.get('period')!=period:
            self._save(dict(period=period,count=0,pending=False))
        elif row.get('pending'):
            self._save(dict(row,pending=False))


def holiday_command(host,msg,path):
    """Both desktop hosts serialize edits with playback and recording starts."""
    save=msg.get('action')=='save'
    try:
        if save and host.busy():
            host.send(kind='holidayCounter',error='busy')
            return
        counter=Victories(path=path,holiday=True)
        if save:
            current=counter.snapshot()
            revision=[current[k] for k in ('period','remaining','reset')]
            if msg.get('previous')!=revision:
                host.send(kind='holidayCounter',error='stale',value=current)
                return
            counter.set_remaining(msg.get('remaining'),msg.get('reset'),current['period'])
        host.send(kind='holidayCounter',value=counter.snapshot(),saved=save)
    except (OSError,ValueError):
        diag.fault('holiday.counter')
        host.send(kind='holidayCounter',error='counter')


class DailyChest:
    """One local attempt per raid type and 09:00 game day."""
    THEMES=('curse','marine','holiday')

    def __init__(self,path,theme,clock=time.time):
        if theme not in self.THEMES:raise ValueError('Unsupported free chest')
        self.folder=Path(path).parent/'daily-chests'
        self.theme=theme
        self.clock=clock

    def _marker(self,period):
        return self.folder/(self.theme+'-'+period)

    def snapshot(self):
        now=self.clock()
        day,end=Victories._day(now,DEFAULT_RESET)
        try:
            value=self._marker(day).read_bytes()
            # Even a partial write counts as an attempt after a crash.
            status='skipped' if value==b'skipped' else 'attempted'
        except FileNotFoundError:
            status='available'
        return dict(period=day,status=status,refresh=int((end-now)*1000)+100)

    def _record(self,period,value):
        self.folder.mkdir(parents=True,exist_ok=True,mode=0o700)
        if self.snapshot()['period']!=period:return False
        # The exclusive create also protects against a second open app.
        try:
            with self._marker(period).open('xb') as f:
                f.write(value)
                f.flush()
                os.fsync(f.fileno())
        except FileExistsError:
            return False
        return self.snapshot()['period']==period

    def reserve(self,period):
        return self._record(period,b'attempted')

    def toggle(self,period,status):
        current=self.snapshot()
        if current['period']!=period or current['status']!=status:return False
        if status=='available':return self._record(period,b'skipped')
        if status!='skipped':return False
        self._marker(period).unlink()
        return True


def daily_chest_command(host,msg,path):
    theme=msg.get('theme')
    try:
        chest=DailyChest(path,theme)
        error=None
        if msg.get('action')=='toggle':
            if host.busy() or not chest.toggle(msg.get('period'),msg.get('status')):
                error='stale'
        host.send(kind='dailyChest',theme=theme,value=chest.snapshot(),error=error)
    except (OSError,ValueError):
        diag.fault('daily.chest')
        host.send(kind='dailyChest',theme=theme,error='storage')
