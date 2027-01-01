"""Progress display: a bar when the amount is known, otherwise a blinker. Plain ASCII, one line."""
import shutil
import sys
import threading
import time


def span(s):
    s = int(s)
    return "%d s" % s if s < 90 else "%d min %02d s" % (s // 60, s % 60)


class Progress:
    """with Progress("Backup mtd19", total) as p: p.set(done)

    The blinker turns only while alive() is being called, so it never hides a dead connection.
    """
    SILENT = 15

    def __init__(self, label, total=0, unit="MB", note="", live=False):
        self.label, self.total, self.unit, self.note, self.live = label, total, unit, note, live
        self.done, self.start, self.seen = 0, time.time(), time.time()
        self.tty = sys.stdout.isatty()
        self.stop, self.width, self.first = threading.Event(), 0, None
        self.thread = threading.Thread(target=self._loop, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, kind, *_):
        self.stop.set()
        self.thread.join()
        text = "%s  %s  (%s)" % (self.label, "stopped" if kind else "done", span(time.time() - self.start))
        self._write(text)
        sys.stdout.write("\n" if self.tty else "")
        sys.stdout.flush()
        return False

    def alive(self, note=None):
        self.seen = time.time()
        if note is not None:
            self.note = note

    def set(self, done, total=None):
        if total:
            self.total = total
        if self.first is None and done:
            self.first = (time.time(), done)
        self.done = done
        self.alive()

    def text(self, tick=0):
        now = time.time()
        quiet = 0 if self.live else now - self.seen
        if quiet > self.SILENT:
            return "%s  no answer from the router for %s" % (self.label, span(quiet))
        if not self.total:
            return "%s  %s  still working, %s  %s" % (self.label, "|/-\\"[tick % 4], span(now - self.start), self.note)
        part = min(1.0, self.done / self.total)
        bar = "#" * int(part * 20)
        out = "%s  [%-20s] %3d%%" % (self.label, bar.ljust(20, "-"), part * 100)
        if self.unit == "MB":
            out += "  %d/%d MB" % (self.done >> 20, self.total >> 20)
        if self.first and now - self.first[0] > 3 and self.done > self.first[1]:
            rate = (self.done - self.first[1]) / (now - self.first[0])
            if self.unit == "MB":
                out += "  %.1f MB/s" % (rate / 1048576)
            out += "  about %s left" % span((self.total - self.done) / rate)
        return "%s %s %s" % (out, "|/-\\"[tick % 4], self.note)

    def _write(self, text):
        if self.tty:
            text = text[:max(20, shutil.get_terminal_size().columns - 1)]
            sys.stdout.write("\r" + text.ljust(self.width))
            self.width = len(text)
        else:
            sys.stdout.write(text + "\n")
        sys.stdout.flush()

    def _loop(self):
        tick = 0
        every = 0.25 if self.tty else 10
        while not self.stop.wait(every):
            tick += 1
            self._write(self.text(tick))
