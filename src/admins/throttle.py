import math
import threading
import time
from collections import OrderedDict, deque
from typing import Callable, NamedTuple, Union

FREE_TRIES = 5
FIRST_WAIT = 30
LONGEST_WAIT = 900
FORGET_AFTER = 3600

USERNAME_TRIES = 50
USERNAME_WINDOW = 900
REPORT_EVERY = 900


class Attempt(NamedTuple):
    wait: int  # seconds to wait; 0 = check the password
    report: bool  # write it to the activity log


class _Pair:
    __slots__ = ("count", "blocked_until", "last")

    def __init__(self):
        self.count = 0
        self.blocked_until = 0.0
        self.last = 0.0


class _Name:
    __slots__ = ("tries", "reported")

    def __init__(self):
        self.tries = deque(maxlen=USERNAME_TRIES)
        self.reported = None


def _name_key(who: Union[str, int]) -> Union[str, int]:
    return who.lower()[:128] if isinstance(who, str) else who


class Throttle:
    """Slows down guessing passwords. In memory: the app runs as one process.

    A try is counted before the password is checked and taken back when it was
    right, so that tries sent at the same moment cannot slip past the limit.
    who is a typed username, or the id of an admin who is signed in: these two
    are counted apart.
    """

    def __init__(
        self, clock: Callable[[], float] = time.monotonic, max_entries: int = 10_000
    ):
        self._clock = clock
        self._max = max_entries
        self._lock = threading.Lock()
        self._pairs = OrderedDict()
        self._names = OrderedDict()

    def _entry(self, entries: OrderedDict, key, new):
        if key in entries:
            entries.move_to_end(key)
        else:
            entries[key] = new()
            if len(entries) > self._max:
                entries.popitem(last=False)
        return entries[key]

    def begin(
        self, who: Union[str, int], address: str, *, limit_username: bool = True
    ) -> Attempt:
        name_key = _name_key(who)
        with self._lock:
            now = self._clock()
            pair = self._entry(self._pairs, (name_key, address), _Pair)
            name = self._entry(self._names, name_key, _Name)
            if pair.count and now - pair.last > FORGET_AFTER:
                pair.count = 0
            while name.tries and now - name.tries[0] >= USERNAME_WINDOW:
                name.tries.popleft()

            wait = pair.blocked_until - now
            if limit_username and len(name.tries) >= USERNAME_TRIES:
                wait = max(wait, name.tries[0] + USERNAME_WINDOW - now)
            if wait > 0:
                report = name.reported is None or now - name.reported >= REPORT_EVERY
                if report:
                    name.reported = now
                return Attempt(math.ceil(wait), report)

            pair.count += 1
            pair.last = now
            if limit_username:
                name.tries.append(now)
            if pair.count >= FREE_TRIES:
                doubled = FIRST_WAIT * 2 ** min(pair.count - FREE_TRIES, 10)
                pair.blocked_until = now + min(doubled, LONGEST_WAIT)
            return Attempt(0, False)

    def succeed(
        self, who: Union[str, int], address: str, *, limit_username: bool = True
    ) -> None:
        name_key = _name_key(who)
        with self._lock:
            self._pairs.pop((name_key, address), None)
            name = self._names.get(name_key)
            if limit_username and name and name.tries:
                name.tries.pop()

    def size(self) -> int:
        return len(self._pairs) + len(self._names)


throttle = Throttle()
