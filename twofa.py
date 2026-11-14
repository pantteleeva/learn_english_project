import hashlib
import hmac
import secrets
import time

CODE_TTL = 600
MAX_ATTEMPTS = 3
RESEND_COOLDOWN = 30


class Challenge:
    def __init__(self, purpose, email, payload):
        self.purpose = purpose
        self.email = email
        self.payload = payload
        self.sent_to = None
        self.demo_code = None
        self._issue()

    def _issue(self):
        self.code = f"{secrets.randbelow(10**6):06d}"
        self._salt = secrets.token_bytes(8)
        self._hash = self._h(self.code)
        self.expires = time.monotonic() + CODE_TTL
        self.attempts = 0
        self.issued = time.monotonic()
        self.code_plain_for_delivery = self.code
        self.code = None

    def _h(self, code):
        return hashlib.sha256(self._salt + code.encode()).digest()

    def take_code_for_delivery(self):
        c, self.code_plain_for_delivery = self.code_plain_for_delivery, None
        return c

    def reissue(self):
        wait = RESEND_COOLDOWN - (time.monotonic() - self.issued)
        if wait > 0:
            raise ValueError(f"Новый код можно запросить через {int(wait) + 1} с.")
        self._issue()

    def verify(self, entered):
        if self.attempts >= MAX_ATTEMPTS:
            return "locked"
        if time.monotonic() > self.expires:
            return "expired"
        if not (entered.isdigit() and len(entered) == 6) or not hmac.compare_digest(self._h(entered), self._hash):
            self.attempts += 1
            return "locked" if self.attempts >= MAX_ATTEMPTS else "bad"
        return "ok"

    @property
    def attempts_left(self):
        return MAX_ATTEMPTS - self.attempts
