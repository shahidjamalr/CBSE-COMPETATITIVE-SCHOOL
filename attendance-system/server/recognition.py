"""One local gate, one active challenge. Restarting discards any unfinished scan.

The local camera client supplies landmarks or model scores. These checks enforce
timing and identity continuity. They cannot authenticate a compromised camera.
"""
import heapq
import json
import math
import secrets
import threading
import time

VECTOR_SIZE = 128
MATCH_THRESHOLD = 0.363  # OpenCV SFace example, must be evaluated on the intended camera.
MIN_GAP = 0.08
DUPLICATE_THRESHOLD = 0.60  # Flag near-duplicate enrollments for manual review.


def normalize(values):
    norm = math.hypot(*values)
    if not math.isfinite(norm) or norm < 1e-9:
        raise ValueError("invalid embedding length")
    return [x / norm for x in values]


def validate_vector(value):
    if not isinstance(value, list) or len(value) != VECTOR_SIZE:
        raise ValueError("embedding must be an array of 128 numbers")
    if any(type(x) not in (int, float) or not -1.02 <= x <= 1.02 for x in value):
        raise ValueError("embedding values must be finite and normalized")
    if not 0.98 <= math.hypot(*value) <= 1.02:
        raise ValueError("embedding must be L2-normalized")
    return normalize(value)


def rank(probe, roster):
    """For unit vectors, cosine similarity is their dot product."""
    def scores():
        for row in roster:
            try:
                vector = validate_vector(json.loads(row["embedding"]))
            except (ValueError, TypeError, RecursionError):
                # A damaged roster makes the runner-up margin unreliable.
                raise ValueError("Stored face data needs review") from None
            score = math.fsum(x * y for x, y in zip(probe, vector))
            yield max(-1.0, min(1.0, score)), row["roll"], row["name"]
    best = heapq.nlargest(2, scores())
    if not best:
        return dict(match=None, reason="empty_roster")
    score, roll, name = best[0]
    gap = score - best[1][0] if len(best) == 2 else None
    result = dict(score=score, gap=gap)
    if score < MATCH_THRESHOLD or (gap is not None and gap < MIN_GAP):
        return dict(result, match=None, reason="no_confident_match")
    return dict(result, match=dict(roll=roll, name=name))


class _LocalChallenge:
    """Authorize one check-in only for the roll that completed this attempt."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.RLock()
        self.clear()

    def consume(self, roll, ticket):
        with self.lock:
            valid = bool(self.ticket and self.roll == roll and self.clock() < self.deadline
                         and isinstance(ticket, str) and ticket.isascii()
                         and secrets.compare_digest(ticket, self.ticket))
            self.clear()
            return valid


class GateChallenge(_LocalChallenge):
    """Require a continuous series of fresh observations from the same gate."""

    def __init__(self, clock=time.monotonic, choose=secrets.choice):
        super().__init__(clock)
        self.choose = choose

    def clear(self):
        with self.lock:
            self.roll = None
            self.ticket = None
            self.phase = "CENTER"
            self.count = 0
            self.last = self.deadline = 0.0

    def observe(self, roll, yaw, reset=False):
        with self.lock:
            now = self.clock()
            if not roll or type(yaw) not in (int, float) or not -1.5 <= yaw <= 1.5:
                self.clear()
                return {"phase": "CENTER"}
            # A missing face, different roll, expired challenge or long gap
            # clears the entire sequence, including any unused ticket.
            if (reset or roll != self.roll or now - self.last > 0.8
                    or now >= self.deadline or self.phase == "PASSED"):
                self.clear()
                self.roll = roll
                self.deadline = now + 8
            elif now - self.last < .055:
                return {"phase": self.phase}
            self.last = now
            if self.phase == "CENTER":
                correct = abs(yaw) <= .15
            elif self.phase == "RETURN":
                correct = abs(yaw - self.baseline) <= .09
            else:
                direction = 1 if self.phase == "RIGHT" else -1
                correct = direction * (yaw - self.baseline) >= .20
            self.count = self.count + 1 if correct else 0
            if self.count == 3:
                self.count = 0
                if self.phase == "CENTER":
                    self.baseline = yaw
                    self.phase = self.choose(("LEFT", "RIGHT"))
                    self.deadline = now + 8
                elif self.phase == "RETURN":
                    self.phase = "PASSED"
                    self.deadline = now + 3
                    self.ticket = secrets.token_urlsafe(32)
                    return {"phase": self.phase, "ticket": self.ticket}
                else:
                    self.phase = "RETURN"
            return {"phase": self.phase}


class PassiveChallenge(_LocalChallenge):
    """Combine matching and passive presentation-attack detection (PAD).

    All times come from this server. These are pilot thresholds that need
    evaluation for the specific model, camera, lighting and population.
    """
    LIVE_MIN, REJECT_MAX = .90, .20
    MIN_INTERVAL, MAX_GAP = .055, .8
    MIN_SAMPLES, HOLD_SECONDS, TIMEOUT = 10, 2.0, 5.0

    def clear(self):
        with self.lock:
            self.roll = self.deadline = None
            self._interrupt("RETRY")

    def _interrupt(self, phase):
        self.phase = phase
        self.ticket = self.last = self.start = None
        self.count = 0
        return {"phase": phase}

    def observe(self, roll, pad_score, reset=False):
        with self.lock:
            if type(pad_score) not in (int, float) or not 0 <= pad_score <= 1:
                self.clear()
                raise ValueError("pad_score must be a finite number from 0 to 1")
            now = self.clock()
            if reset or self.deadline is None:
                self.clear()
                self.deadline = now + self.TIMEOUT
            if now >= self.deadline:
                return self._interrupt("TIMEOUT")
            if self.phase in ("REJECTED", "PASSED") or pad_score <= self.REJECT_MAX:
                return self._interrupt("REJECTED")
            # Uncertainty loses all progress but never extends the deadline.
            if not roll:
                return self._interrupt("RETRY")
            if self.roll and self.roll != roll:
                return self._interrupt("REJECTED")
            self.roll = roll
            if pad_score < self.LIVE_MIN:
                return self._interrupt("RETRY")
            if self.last is not None and now - self.last < self.MIN_INTERVAL:
                return {"phase": self.phase}
            if self.last is None or now - self.last > self.MAX_GAP:
                self.start = now
                self.count = 0
            self.last = now
            self.count += 1
            self.phase = "SCANNING"
            if self.count < self.MIN_SAMPLES or now - self.start < self.HOLD_SECONDS:
                return {"phase": self.phase}
            self.phase = "PASSED"
            self.deadline = min(self.deadline, now + self.MAX_GAP)
            self.ticket = secrets.token_urlsafe(32)
            return {"phase": self.phase, "ticket": self.ticket}
