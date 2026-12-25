import subprocess

from plugin import Sense as Base
from i18n import tr


class Sense(Base):
    title = "خراب شدن سرویس‌های سیستم"
    every = 300
    seen = None  # the failed units of the last look

    def look(self, now):
        failed = set()
        for scope in ([], ["--user"]):
            try:
                out = subprocess.run(["systemctl", *scope, "--failed", "--no-legend", "--plain"],
                                     capture_output=True, text=True, timeout=10).stdout
            except (OSError, subprocess.SubprocessError):
                continue
            failed |= {line.split()[0] for line in out.splitlines() if line.strip()}
        before, self.seen = self.seen, failed
        if before is None:
            return []  # what was already broken before Mouse Agent started isn't news
        return [{"kind": "service_failed", "importance": 2, "text": f"The system service {unit} just failed.",
                 "say": tr("سرویس {unit} از کار افتاد.", unit=unit)} for unit in sorted(failed - before)]
