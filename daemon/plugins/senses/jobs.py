from plugin import Sense as Base
from i18n import tr


class Sense(Base):
    title = "تمام شدن کارهای پس‌زمینهٔ خودش"

    def __init__(self, life):
        super().__init__(life)
        self.told = set()

    def look(self, now):
        jobs = getattr(self.life.agent, "jobs", None)
        if jobs is None or self.life.agent.busy():
            return []
        events = []
        with jobs.lock:
            for job_id, job in jobs.jobs.items():
                code = job["proc"].poll()
                if code is None or job_id in self.told:
                    continue
                self.told.add(job_id)
                result = "finished" if code == 0 else f"failed with exit code {code}"
                events.append({"kind": "job", "importance": 2,
                               "text": f"Your background job {job_id} {result}: {job['command'][:120]}",
                               "say": tr("کار پس‌زمینه‌ای که شروع کرده بودم تموم شد." if code == 0 else "کار پس‌زمینه‌ای که شروع کرده بودم خطا داد.")})
        return events
