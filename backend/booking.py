"""Appointment requests inside the chat: day, time, name, phone, confirmation.

Every step is decided by code, not by the language model, so the bot cannot offer a closed day or a taken slot.
The request is saved as "pending": a person of the business accepts or refuses it (see staff.py).

Run `python booking.py` to see the saved requests.
"""

from __future__ import annotations

import json
import re
import sqlite3
import threading
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from businesses import Business, Field, Stage
from businesses.clinic import CLINIC
from small_talk import small_talk_reply

# --- Rules shared by every business. The hours are in the businesses folder. ---
RAMADAN = (date(2027, 2, 8), date(2027, 3, 9))  # Expected dates: check them every year
HOLIDAYS = {(1, 1), (3, 20), (4, 9), (5, 1), (7, 25), (8, 13), (10, 15), (12, 17)}  # (month, day), fixed holidays only
DAYS_AHEAD = 60
DRAFT_MINUTES = 30  # An unfinished request is forgotten after this time
REFUSED_MINUTES = 24 * 60  # After a refusal, the customer has more time to choose another one
TUNIS = timezone(timedelta(hours=1))

# --- Understanding the customer ---
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def normalize(text: str) -> str:
    """Lower case, no accents, no Arabic marks, western digits: 'À 10h' -> 'a 10h', 'أريد' -> 'اريد'."""
    text = unicodedata.normalize("NFKD", text.lower().replace("’", "'").replace("ـ", "")).translate(_DIGITS)
    return "".join(c for c in text if not unicodedata.combining(c))


def _has(pattern: str, text: str) -> bool:
    return re.search(pattern, text) is not None


_WANT = {
    "fr": r"\b(?:veux|voudrais|souhaite|aimerais|besoin|prendre|reserver|fixer|avoir|obtenir|demander)\b",
    "en": r"\b(?:want|like|need|book|make|schedule|get|(?:can|could|may) i have)\b",
    "ar": r"اريد|اود|ارغب|احتاج|احجز|حجز|اخذ|تحديد|كيف",
}
_APPOINTMENT = r"rendez[- ]?vous|\brdv\b|\bappointments?\b|موعد"

_HAS_ONE = r"\bj'ai\b|\bmon\b|\bi have\b|\bi've\b|\bmy\b|لدي|عندي|موعدي"
_CANCEL = r"\b(?:annuler?|annule|stop|laisse tomber|cancel|never ?mind)\b|الغاء|الغ الموعد|توقف|لا اريد"
_YES = r"^\W*(?:oui|ok|okay|d'accord|c'est bon|je confirme|confirme[rz]?|parfait|yes|yep|sure|correct|confirm|نعم|اجل|موافق|اوكد|تاكيد|حسنا|صحيح)\b"
_NO = r"^\W*(?:non|no|nope|لا)\b"
_ONLY_NO = r"^\W*(?:non|no|nope|لا)(?:\s+(?:merci|thanks|thank you|شكرا))?\W*$"
_NAME_INTRO = re.compile(
    r"^\s*(?:(?:je m['’]appelle|(?:il|elle) s['’]appelle|(?:mon|son) nom est|moi c['’]est|c['’]est|my name is|(?:his|her) name is|i am|i['’]m|it['’]s)\s+|(?:اسمي|اسمه|اسمها|أنا|انا)\s+)",
    re.IGNORECASE,
)
_QUESTION = (
    r"\?|؟|\b(?:combien|quel(?:le)?s?|comment|pourquoi|est-ce|avez-vous|acceptez-vous|how|what|which|why|do you|is there|are you)\b"
    r"|(?:^|\s)(?:كم|ما|ماذا|هل|كيف|اين|لماذا)\s"
)


def wants_booking(text: str, business: Business = CLINIC) -> bool:
    n = normalize(text)
    if _has(business.not_new, n):
        return False
    if business.problem and _has(business.problem, n):
        return True  # "My car makes a noise"
    if _has(_SOONEST, n) and _has(_APPOINTMENT, n):
        return True
    if _has(_APPOINTMENT, n) and not _has(_QUESTION, n) and not _has(_HAS_ONE, n) and (parse_day(n, date(2000, 1, 1))[0] or parse_time(n)):
        return True  # "rdv demain 8h30"
    alone = _has(rf"^\W*(?:un |une |an? )?(?:{_APPOINTMENT})\W*(?:svp|s'il vous plait|please|من فضلك)?\W*$", n)
    return alone or any(
        (_has(_WANT[lang], n) and _has(_APPOINTMENT, n)) or _has(business.visit[lang], n) for lang in _WANT
    ) or _has(r"\breserver\b|احجز", n)


_WEEKDAYS = [
    r"lundi|monday|(?:ال)?اثنين", r"mardi|tuesday|(?:ال)?ثلاثاء?", r"mercredi|wednesday|(?:ال)?اربعاء?", r"jeudi|thursday|(?:ال)?خميس",
    r"vendredi|friday|(?:ال)?جمعة", r"samedi|saturday|(?:ال)?سبت", r"dimanche|sunday|(?:ال)?احد",
]
_MONTHS = [
    r"janvier|january|jan|جانفي|يناير", r"fevrier|february|feb|فيفري|فبراير", r"mars|march|مارس", r"avril|april|افريل|ابريل", r"mai|may|ماي|مايو",
    r"juin|june|جوان|يونيو", r"juillet|july|جويلية|يوليو", r"aout|august|اوت|اغسطس", r"septembre|september|سبتمبر", r"octobre|october|اكتوبر",
    r"novembre|november|نوفمبر", r"decembre|december|dec|ديسمبر",
]
_ANY_MONTH = "|".join(_MONTHS)


def _future(day: int, month: int, year: int | None, today: date) -> date | None:
    try:
        if year:
            return date(year + 2000 if year < 100 else year, month, day)
        found = date(today.year, month, day)
        return found if found >= today else date(today.year + 1, month, day)
    except ValueError:  # 31/02
        return None


def parse_day(text: str, today: date) -> tuple[date | None, str]:
    """The day in the message, and the message without it (so that '26' is not read as a time)."""
    n = normalize(text)
    for pattern, days in ((r"apres[- ]demain|day after tomorrow|بعد غد", 2), (r"\bdemain\b|\btomorrow\b|(?<!\w)غدا?(?!\w)", 1), (r"aujourd'?hui|\btoday\b|(?<!\w)اليوم(?!\w)", 0)):
        if _has(pattern, n):
            return today + timedelta(days=days), re.sub(pattern, " ", n)

    match = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{4}|\d{2}))?\b", n)
    if match and 1 <= int(match[2]) <= 12:
        return _future(int(match[1]), int(match[2]), int(match[3]) if match[3] else None, today), n.replace(match[0], " ")
    match = re.search(rf"\b(\d{{1,2}})(?:er|st|nd|rd|th)?\s+(?:de\s+|of\s+)?({_ANY_MONTH})(?!\w)", n)
    day, month = (match[1], match[2]) if match else (None, None)
    if not match:
        match = re.search(rf"(?<!\w)({_ANY_MONTH})\s+(\d{{1,2}})(?!\s*(?:h|:)|\d)", n)
        day, month = (match[2], match[1]) if match else (None, None)
    if match:
        number = next(i for i, names in enumerate(_MONTHS, 1) if re.fullmatch(names, month))
        return _future(int(day), number, None, today), n.replace(match[0], " ")

    for weekday, names in enumerate(_WEEKDAYS):
        match = re.search(rf"(?<!\w)(?:{names})(?!\w)(?:\s+(?:prochaine?|القادم))?", n)
        if match:
            return today + timedelta(days=(weekday - today.weekday()) % 7), n.replace(match[0], " ")

    match = re.search(r"\b(?:le|the)\s+(\d{1,2})(?:er|st|nd|rd|th)?\b(?!\s*(?:h|:|heure))", n)
    if match:
        for month_offset in (0, 1):
            month_index = today.month - 1 + month_offset
            found = _future(int(match[1]), month_index % 12 + 1, today.year + month_index // 12, today)
            if found and found >= today:
                return found, n.replace(match[0], " ")
    return None, n


_ARABIC_HOURS = {"الثامنة": 8, "التاسعة": 9, "العاشرة": 10, "الحادية عشرة": 11, "الثانية عشرة": 12, "الواحدة": 13, "الثانية": 14, "الثالثة": 15, "الرابعة": 16, "الخامسة": 17, "السادسة": 18, "السابعة": 19}
_HALF = r"\bet demie?\b|\bhalf past\b|(?<!\w)و\s*(?:ال)?نصف"
_QUARTER = r"\bet quart\b|\bquarter past\b|(?<!\w)و\s*(?:ال)?ربع"
_QUARTER_TO = r"\bmoins le quart\b|\bquarter to\b|(?<!\w)الا\s*(?:ال)?ربع"
_SOONEST = r"plus (?:tot|vite|rapidement) possible|des que possible|au plus (?:tot|vite)|as soon as possible|\basap\b|\bsoonest\b|\bearliest\b|اقرب (?:وقت|موعد|فرصة)|باسرع وقت"


def parse_time(text: str, bare_number: bool = False) -> time | None:
    """'10h30', '8h et demie', 'half past 9', 'الثامنة و النصف'..."""
    n = normalize(text)
    extra = 30 if _has(_HALF, n) else 15 if _has(_QUARTER, n) else -15 if _has(_QUARTER_TO, n) else 0
    found = _parse_hour(re.sub(f"{_HALF}|{_QUARTER}|{_QUARTER_TO}", " at " if _has("past|quarter to", n) else " ", n), bare_number)
    if found and extra and not found.minute:
        return (datetime.combine(date(2000, 1, 1), found) + timedelta(minutes=extra)).time()
    return found


def _parse_hour(n: str, bare_number: bool) -> time | None:
    afternoon = _has(r"apres[- ]midi|\bsoir\b|afternoon|evening|\d\s*p\.?m\b|مساء|بعد الظهر|عصرا", n)
    morning = _has(r"\bmatin\b|morning|\d\s*a\.?m\b|صباحا?", n)
    patterns = [
        r"\b(\d{1,2})\s*(?:h(?:eures?)?|:)\s*(\d{2})?\b", r"\b(\d{1,2})()\s*[ap]\.?m\b", r"الساعة\s+(\d{1,2})()", r"\b(?:a|at|vers|around)\s+(\d{1,2})()\b",
    ]
    if bare_number:
        patterns.append(r"^\D*(\d{1,2})()\D*$")
    for pattern in patterns:
        match = re.search(pattern, n)
        if match:
            hour, minute = int(match[1]), int(match[2] or 0)
            if hour < 12 and (afternoon or (hour < 8 and not morning)):  # "3" means 15:00 in a clinic
                hour += 12
            return time(hour, minute) if hour < 24 and minute < 60 else None
    for word in sorted(_ARABIC_HOURS, key=len, reverse=True):
        if word in n:
            hour = _ARABIC_HOURS[word]
            return time(hour + 12 if afternoon and hour < 12 else hour)
    if _has(r"(?<!apres[- ])\b(?:midi|noon)\b", n):
        return time(12, 0)
    return None


def parse_phone(text: str) -> str | None:
    match = re.search(r"\+?\d[\d\s.\-()]{6,18}\d", normalize(text))
    if not match:
        return None
    digits = re.sub(r"\D", "", match[0])
    return ("+" if match[0].startswith("+") else "") + digits if 8 <= len(digits) <= 15 else None


# --- Talking to the customer ---
_DAY_NAMES = {
    "fr": ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"],
    "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
    "ar": ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"],
}
_TEXTS = {
    "fr": {
        "ask_day": "Avec plaisir ! Quel jour vous convient ? (par exemple : samedi, demain ou 28/12)",
        "again_day": "Je n'ai pas compris le jour. Vous pouvez écrire par exemple : samedi, demain ou 28/12.",
        "ask_time": "{day}, nous recevons entre {first} et {last}. À quelle heure ?",
        "again_time": "Quelle heure vous convient {day} ? Entre {first} et {last}, par exemple {free}.",
        "closed": "La clinique est fermée {day}. Quel autre jour vous convient ?",
        "past": "Cette date est passée ou trop loin : je peux réserver dans les {ahead} prochains jours. Quel jour vous convient ?",
        "no_slot": "Il n'y a plus de place {day}. Quel autre jour vous convient ?",
        "taken": "{time} n'est pas disponible {day}. Je peux vous proposer : {free}.",
        "soonest": "Le premier jour disponible est {day} : {free}. Quelle heure vous convient ? Vous pouvez aussi choisir un autre jour.",
        "late_change": "Si vous changez d'avis, appelez la clinique dès que possible.",
        "change": "Si vous changez d'avis, appelez au moins 24 heures avant.",
        "slot_chosen": "Très bien, {day} à {time}.",
        "ask_name": "Très bien, {day} à {time}. Quel est le nom du patient ? (Démonstration : un nom fictif suffit.)",
        "again_name": "Quel est le nom du patient ?",
        "ask_phone": "Merci. Quel est votre numéro de téléphone ? (Démonstration : un numéro fictif suffit.)",
        "again_phone": "Ce numéro semble incomplet. Quel est votre numéro de téléphone ?",
        "confirm": "Je récapitule : {day} à {time}, pour {name}{details}, téléphone {phone}. Vous confirmez ? (oui / non)",
        "again_confirm": "Répondez « oui » pour confirmer {day} à {time}, ou « non » pour abandonner.",
        "saved": "✅ Demande n° {id} enregistrée : {day} à {time}, pour {name}. La clinique doit encore la confirmer. {change}",
        "accepted": "✅ Bonne nouvelle : la clinique confirme votre rendez-vous n° {id}, {day} à {time}, pour {name}. {change}",
        "refused": "Désolé, la clinique ne peut pas vous recevoir {day} à {time} (demande n° {id}). Le même jour, je peux vous proposer : {free}. Quelle heure vous convient ? Vous pouvez aussi choisir un autre jour.",
        "refused_day": "Désolé, la clinique ne peut pas vous recevoir {day} à {time} (demande n° {id}). Quel autre jour vous convient ?",
        "cancelled": "D'accord, la demande est abandonnée. Écrivez « rendez-vous » quand vous voulez recommencer.",
    },
    "en": {
        "ask_day": "With pleasure! Which day suits you? (for example: Saturday, tomorrow or 28/12)",
        "again_day": "I did not understand the day. You can write for example: Saturday, tomorrow or 28/12.",
        "ask_time": "On {day}, we see patients between {first} and {last}. What time suits you?",
        "again_time": "What time suits you on {day}? Between {first} and {last}, for example {free}.",
        "closed": "The clinic is closed on {day}. Which other day suits you?",
        "past": "That date is in the past or too far away: I can book within the next {ahead} days. Which day suits you?",
        "no_slot": "There is no free time left on {day}. Which other day suits you?",
        "taken": "{time} is not available on {day}. I can offer: {free}.",
        "soonest": "The first available day is {day}: {free}. What time suits you? You can also choose another day.",
        "late_change": "If you change your mind, call the clinic as soon as possible.",
        "change": "If you change your mind, call at least 24 hours before.",
        "slot_chosen": "Good, {day} at {time}.",
        "ask_name": "Good, {day} at {time}. What is the patient's name? (Demo: an invented name is fine.)",
        "again_name": "What is the patient's name?",
        "ask_phone": "Thank you. What is your phone number? (Demo: an invented number is fine.)",
        "again_phone": "This number looks incomplete. What is your phone number?",
        "confirm": "To sum up: {day} at {time}, for {name}{details}, phone {phone}. Do you confirm? (yes / no)",
        "again_confirm": "Reply \"yes\" to confirm {day} at {time}, or \"no\" to stop.",
        "saved": "✅ Request no. {id} saved: {day} at {time}, for {name}. The clinic still has to confirm it. {change}",
        "accepted": "✅ Good news: the clinic confirms your appointment no. {id}, {day} at {time}, for {name}. {change}",
        "refused": "Sorry, the clinic cannot see you on {day} at {time} (request no. {id}). On the same day, I can offer: {free}. What time suits you? You can also choose another day.",
        "refused_day": "Sorry, the clinic cannot see you on {day} at {time} (request no. {id}). Which other day suits you?",
        "cancelled": "All right, the request is cancelled. Write \"appointment\" whenever you want to start again.",
    },
    "ar": {
        "ask_day": "بكل سرور! ما اليوم الذي يناسبك؟ (مثلا: السبت، غدا، أو 28/12)",
        "again_day": "لم أفهم اليوم. يمكنك أن تكتب مثلا: السبت، غدا، أو 28/12.",
        "ask_time": "يوم {day} نستقبل المرضى بين {first} و{last}. ما الساعة التي تناسبك؟",
        "again_time": "ما الساعة التي تناسبك يوم {day}؟ بين {first} و{last}، مثلا {free}.",
        "closed": "العيادة مغلقة يوم {day}. ما اليوم الآخر الذي يناسبك؟",
        "past": "هذا التاريخ مضى أو بعيد جدا: يمكنني الحجز خلال {ahead} يوما القادمة. ما اليوم الذي يناسبك؟",
        "no_slot": "لم يبق وقت متاح يوم {day}. ما اليوم الآخر الذي يناسبك؟",
        "taken": "الساعة {time} غير متاحة يوم {day}. يمكنني أن أقترح: {free}.",
        "soonest": "أقرب يوم متاح هو {day}: {free}. ما الساعة التي تناسبك؟ يمكنك أيضا اختيار يوم آخر.",
        "late_change": "إن غيرت رأيك، اتصل بالعيادة في أقرب وقت.",
        "change": "إن غيرت رأيك، اتصل قبل 24 ساعة على الأقل.",
        "slot_chosen": "حسنا، يوم {day} على الساعة {time}.",
        "ask_name": "حسنا، يوم {day} على الساعة {time}. ما اسم المريض؟ (نسخة تجريبية: يكفي اسم خيالي.)",
        "again_name": "ما اسم المريض؟",
        "ask_phone": "شكرا. ما رقم هاتفك؟ (نسخة تجريبية: يكفي رقم خيالي.)",
        "again_phone": "يبدو أن الرقم ناقص. ما رقم هاتفك؟",
        "confirm": "للتأكيد: يوم {day} على الساعة {time}، باسم {name}{details}، الهاتف {phone}. هل تؤكد؟ (نعم / لا)",
        "again_confirm": "أجب بـ«نعم» لتأكيد يوم {day} على الساعة {time}، أو «لا» للتراجع.",
        "saved": "✅ تم تسجيل الطلب رقم {id}: يوم {day} على الساعة {time}، باسم {name}. ما زال على العيادة أن تؤكده. {change}",
        "accepted": "✅ خبر سار: العيادة تؤكد موعدك رقم {id}، يوم {day} على الساعة {time}، باسم {name}. {change}",
        "refused": "نأسف، لا يمكن للعيادة استقبالك يوم {day} على الساعة {time} (الطلب رقم {id}). في اليوم نفسه يمكنني أن أقترح: {free}. ما الساعة التي تناسبك؟ يمكنك أيضا اختيار يوم آخر.",
        "refused_day": "نأسف، لا يمكن للعيادة استقبالك يوم {day} على الساعة {time} (الطلب رقم {id}). ما اليوم الآخر الذي يناسبك؟",
        "cancelled": "حسنا، تم إلغاء الطلب. اكتب «موعد» متى أردت أن تبدأ من جديد.",
    },
}


def _short(text: str, limit: int) -> str:
    text = " ".join(text.split()).strip(" .!")
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def format_time(value: time, language: str) -> str:
    return f"{value.hour}h{value.minute:02}" if language == "fr" else f"{value.hour}:{value.minute:02}"


def format_day(value: date, language: str) -> str:
    return f"{_DAY_NAMES[language][value.weekday()]} {value.day:02}/{value.month:02}"


@dataclass
class Draft:
    language: str
    step: str = "day"  # day -> time -> the fields of the business -> name -> phone -> confirm
    day: date | None = None
    at: time | None = None
    name: str = ""
    phone: str = ""
    user_id: str = ""
    details: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Reply:
    text: str
    is_question: bool = False  # The customer asked something else: answer it, then repeat this text


@dataclass(frozen=True)
class Booking:
    id: int
    user_id: str
    language: str
    day: date
    time: time
    name: str
    phone: str
    status: str
    details: dict[str, str]
    stage: str


_COLUMNS = "id, user_id, language, day, time, name, phone, status, details, stage"


def _booking(row: tuple) -> Booking:
    return Booking(*row[:3], date.fromisoformat(row[3]), time.fromisoformat(row[4]), *row[5:8], json.loads(row[8]), row[9])


class BookingDesk:
    def __init__(self, db_path: str, now: Callable[[], datetime] = lambda: datetime.now(TUNIS), business: Business = CLINIC):
        self.business = business
        self._texts = {lang: _TEXTS[lang] | business.texts.get(lang, {}) for lang in _TEXTS}
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._now = now
        self._drafts: dict[str, tuple[Draft, datetime]] = {}
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        with self._lock, self._conn:
            self._conn.execute(
                """CREATE TABLE IF NOT EXISTS bookings (
                       id INTEGER PRIMARY KEY AUTOINCREMENT,
                       user_id TEXT NOT NULL,
                       language TEXT NOT NULL,
                       day TEXT NOT NULL,
                       time TEXT NOT NULL,
                       name TEXT NOT NULL,
                       phone TEXT NOT NULL,
                       status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'refused')),
                       created_at TEXT NOT NULL,
                       staff_notified INTEGER NOT NULL DEFAULT 0
                   )"""
            )
            columns = {row[1] for row in self._conn.execute("PRAGMA table_info(bookings)")}
            for name, kind in (("staff_notified", "INTEGER NOT NULL DEFAULT 0"), ("details", "TEXT NOT NULL DEFAULT '{}'"), ("stage", "TEXT NOT NULL DEFAULT ''")):
                if name not in columns:  # A database from an earlier version
                    self._conn.execute(f"ALTER TABLE bookings ADD COLUMN {name} {kind}")

    # --- Calendar ---
    def opening(self, day: date) -> tuple[time, time] | None:
        if day.weekday() not in self.business.hours or (day.month, day.day) in HOLIDAYS:
            return None
        return self.business.ramadan_hours if RAMADAN[0] <= day <= RAMADAN[1] else self.business.hours[day.weekday()]

    def all_slots(self, day: date) -> list[time]:
        opening = self.opening(day)
        if not opening:
            return []
        slot, end = datetime.combine(day, opening[0]), datetime.combine(day, opening[1])
        slots, length = [], timedelta(minutes=self.business.slot_minutes)
        while slot + length <= end:
            slots.append(slot.time())
            slot += length
        return slots

    def free_slots(self, day: date, user_id: str = "") -> list[time]:
        """Times with a free place. A time refused to this customer is not offered to them again."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT time, COUNT(*) FROM bookings WHERE day = ? AND status != 'refused' GROUP BY time", (day.isoformat(),)
            ).fetchall()
            refused = self._conn.execute(
                "SELECT time FROM bookings WHERE day = ? AND status = 'refused' AND user_id = ?", (day.isoformat(), user_id)
            ).fetchall()
        full = {t for t, count in rows if count >= self.business.places_per_slot} | {t for (t,) in refused}
        now = self._now()
        return [
            s for s in self.all_slots(day)
            if s.isoformat("minutes") not in full and (day > now.date() or (day == now.date() and s > now.time()))
        ]

    # --- Conversation ---
    def active(self, user_id: str) -> bool:
        entry = self._drafts.get(user_id)
        if entry and self._now() > entry[1]:
            del self._drafts[user_id]
            return False
        return entry is not None

    def clear(self, user_id: str) -> None:
        self._drafts.pop(user_id, None)

    def handle(self, user_id: str, text: str, language: str | None) -> Reply | None:
        """The next message of the booking, or None when the customer is not booking."""
        started = self.active(user_id)
        if started and self._drafts[user_id][0].step in ("day", "time") and self._new_problem(text):
            self.clear(user_id)  # He describes another problem instead of choosing a day: the old request is forgotten
            started = False
        if not started and not wants_booking(text, self.business):
            return None
        draft = self._drafts[user_id][0] if started else Draft(language or ("fr" if _has(r"rdv|rendez", normalize(text)) else "en"))
        if draft.step != "name":  # A name says nothing about the language: "Zoé", "علي"
            draft.language = language or draft.language
        draft.user_id = user_id
        self._drafts[user_id] = (draft, self._now() + timedelta(minutes=DRAFT_MINUTES))
        n = normalize(text)
        asked = next((f for f in self.business.fields if f.key == draft.step), None)
        if not started:  # "I need an oil change": the question about the work is already answered
            for item in self.business.fields:
                if item.prefill and _has(item.prefill, n):
                    draft.details[item.key] = _short(text, item.max_length)

        described = asked and len(n.split()) > 4 and not _has(_CANCEL.replace("stop|", "").replace("|توقف", ""), n)  # "It does not stop well" is not "stop"
        if started and not described and (_has(_CANCEL, n) or _has(_ONLY_NO, n)):
            self.clear(user_id)
            return Reply(self._say(draft, "cancelled"))
        if draft.step in ("day", "time", "confirm"):
            return self._day_and_time(user_id, draft, text, first=not started)
        if asked:
            return self._field(draft, asked, text)
        if _has(_QUESTION, n):
            return Reply(self._say(draft, f"again_{draft.step}" if draft.step == "name" else "ask_phone"), is_question=True)
        if draft.step == "name":
            name = " ".join(_NAME_INTRO.sub("", text).split()).strip(" .!,")
            if small_talk_reply(name) or _has(_YES, n) or not 2 <= len(name) <= 60 or len(re.findall(r"[^\W\d_]", name)) < 2:
                return Reply(self._say(draft, "again_name"))
            draft.name, draft.step = name, "phone"
            return Reply(self._say(draft, "ask_phone"))
        phone = parse_phone(text)
        if not phone:
            return Reply(self._say(draft, "again_phone"))
        draft.phone, draft.step = phone, "confirm"
        return Reply(self._say(draft, "confirm"))

    def _new_problem(self, text: str) -> bool:
        n = normalize(text)
        if not self.business.problem or not _has(self.business.problem, n) or not wants_booking(text, self.business):
            return False
        return not parse_day(n, self._now().date())[0] and not parse_time(n)

    def _field(self, draft: Draft, asked: Field, text: str) -> Reply:
        n = normalize(text)
        if _has(r"\?|؟|^\W*(?:combien|how much|كم)\b" if asked.free_text else _QUESTION, n):
            return Reply(asked.ask[draft.language], is_question=True)
        if small_talk_reply(text) or _has(rf"(?:{_YES})\W*$", n) or len(re.findall(r"[^\W\d_]", text)) < asked.min_letters:
            return Reply(asked.ask[draft.language])
        draft.details[asked.key] = _short(text, asked.max_length)
        return self._next_question(draft)

    def _next_question(self, draft: Draft, after_time: bool = False) -> Reply:
        """The first question without an answer, once the day and the time are known."""
        missing = next((f for f in self.business.fields if f.key not in draft.details), None)
        if missing:
            draft.step = missing.key
            chosen = f"{self._say(draft, 'slot_chosen')} " if after_time else ""
            return Reply(chosen + missing.ask[draft.language])
        draft.step = "name"
        return Reply(self._say(draft, "ask_name"))

    def _day_and_time(self, user_id: str, draft: Draft, text: str, first: bool) -> Reply:
        today = self._now().date()
        n = normalize(text)
        day, rest = parse_day(text, today)
        at = parse_time(rest, bare_number=draft.step == "time")

        if draft.step == "confirm" and not day and not at:
            if _has(_YES, n):
                return self._save(user_id, draft)
            if _has(_NO, n):
                self.clear(user_id)
                return Reply(self._say(draft, "cancelled"))
            return Reply(self._say(draft, "again_confirm"), is_question=_has(_QUESTION, n))

        if not day and not at and _has(_SOONEST, n):
            draft.day = next((d for i in range(DAYS_AHEAD) if self.free_slots(d := today + timedelta(days=i), user_id)), None)
            if draft.day:
                draft.step, draft.at = "time", None
                return Reply(self._say(draft, "soonest", around=time(0, 0)))

        if day:
            if not today <= day <= today + timedelta(days=DAYS_AHEAD):
                draft.step, draft.day = "day", None
                return Reply(self._say(draft, "past"))
            if not self.free_slots(day, user_id):
                draft.step = "day"
                message = self._say(draft, "no_slot" if self.opening(day) else "closed", day=day)
                draft.day = None
                return Reply(message)
            draft.day = day
            draft.step = "time" if draft.step == "day" else draft.step
        if at:
            draft.at = at
        if not draft.day:
            if first or (at and not day):
                known_problem = first and self.business.problem and _has(self.business.problem, n)
                return Reply(self._say(draft, "ask_day_problem" if known_problem else "ask_day"))
            return Reply(self._say(draft, "again_day"), is_question=_has(_QUESTION, n))
        if not draft.at:
            if day:
                return Reply(self._say(draft, "ask_time"))
            afternoon = _has(r"apres[- ]midi|\bsoir\b|afternoon|evening|مساء|بعد الظهر", n)
            return Reply(self._say(draft, "again_time", around=time(15, 0) if afternoon else None), is_question=_has(_QUESTION, n))
        if draft.at not in self.free_slots(draft.day, user_id):
            message = self._say(draft, "taken")
            draft.at, draft.step = None, "time"
            return Reply(message)
        if draft.name and draft.phone:  # The customer changed the day or the time at the end
            draft.step = "confirm"
            return Reply(self._say(draft, "confirm"))
        return self._next_question(draft, after_time=True)

    def _save(self, user_id: str, draft: Draft) -> Reply:
        if draft.at not in self.free_slots(draft.day, user_id):  # Taken by someone else in the meantime
            message = self._say(draft, "taken")
            draft.at, draft.step = None, "time"
            return Reply(message)
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "INSERT INTO bookings (user_id, language, day, time, name, phone, details, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (user_id, draft.language, draft.day.isoformat(), draft.at.isoformat("minutes"), draft.name, draft.phone, json.dumps(draft.details, ensure_ascii=False), self._now().isoformat(timespec="seconds")),
            )
        self.clear(user_id)
        return Reply(self._say(draft, "saved", id=cursor.lastrowid))

    def _say(self, draft: Draft, key: str, day: date | None = None, id: int | None = None, around: time | None = None) -> str:
        language, day = draft.language, day or draft.day
        details = "".join(f.summary[language].format(value=draft.details[f.key]) for f in self.business.fields if f.key in draft.details)
        values = {"details": details, "ahead": DAYS_AHEAD, "name": draft.name, "phone": draft.phone, "id": id}
        if day:
            free = self.free_slots(day, draft.user_id)
            wanted = draft.at or around or time(10, 0)
            nearest = sorted(sorted(free, key=lambda s: abs((s.hour - wanted.hour) * 60 + s.minute - wanted.minute))[:3])
            values |= {"day": format_day(day, language), "free": ("، " if language == "ar" else ", ").join(format_time(s, language) for s in nearest)}
            if free:
                values |= {"first": format_time(free[0], language), "last": format_time(free[-1], language)}
        if draft.at and draft.day:
            appointment = datetime.combine(draft.day, draft.at, tzinfo=self._now().tzinfo)
            values["change"] = self._texts[language]["change" if appointment - self._now() > timedelta(hours=24) else "late_change"]
        if draft.at:
            values["time"] = format_time(draft.at, language)
        text = self._texts[language][key].format(**values)
        return text[0].upper() + text[1:]

    # --- Decision of the business ---
    def to_notify(self) -> list[Booking]:
        """Requests the staff has not received yet, except those whose time has passed."""
        with self._lock:
            rows = self._conn.execute(f"SELECT {_COLUMNS} FROM bookings WHERE status = 'pending' AND NOT staff_notified ORDER BY id").fetchall()
        now = self._now()
        return [b for b in map(_booking, rows) if datetime.combine(b.day, b.time, tzinfo=now.tzinfo) > now]

    def mark_notified(self, booking_id: int) -> None:
        with self._lock, self._conn:
            self._conn.execute("UPDATE bookings SET staff_notified = 1 WHERE id = ?", (booking_id,))

    def decide(self, booking_id: int, accept: bool) -> tuple[Booking | None, bool]:
        """Accept or refuse a request. The second value is False when it was already decided (or does not exist)."""
        with self._lock, self._conn:
            changed = self._conn.execute(
                "UPDATE bookings SET status = ? WHERE id = ? AND status = 'pending'", ("accepted" if accept else "refused", booking_id)
            ).rowcount
            row = self._conn.execute(f"SELECT {_COLUMNS} FROM bookings WHERE id = ?", (booking_id,)).fetchone()
        return (_booking(row) if row else None), changed == 1

    def outcome(self, booking: Booking) -> str:
        """The message to the customer. After a refusal, their next message can simply be another time."""
        draft = Draft(booking.language, "confirm", booking.day, booking.time, booking.name, booking.phone, booking.user_id, dict(booking.details))
        if booking.status == "accepted":
            return self._say(draft, "accepted", id=booking.id)
        same_day = bool(self.free_slots(booking.day, booking.user_id))
        message = self._say(draft, "refused" if same_day else "refused_day", id=booking.id)
        if not self.active(booking.user_id):  # Do not disturb a request they are already writing
            draft.step, draft.at, draft.day = ("time", None, booking.day) if same_day else ("day", None, None)
            self._drafts[booking.user_id] = (draft, self._now() + timedelta(minutes=REFUSED_MINUTES))
        return message

    # --- Progress of the work ---
    def next_stages(self, booking: Booking) -> tuple[Stage, ...]:
        """The stages the staff can still announce. They can skip one, but not go back."""
        keys = [s.key for s in self.business.stages]
        return self.business.stages[keys.index(booking.stage) + 1 if booking.stage else 0:] if booking.status == "accepted" else ()

    def advance(self, booking_id: int, stage_key: str) -> tuple[Booking | None, bool]:
        """Announce a stage. The second value is False when it is not possible (any more)."""
        booking = self._get(booking_id)
        if not booking or stage_key not in {s.key for s in self.next_stages(booking)}:
            return booking, False
        with self._lock, self._conn:
            changed = self._conn.execute("UPDATE bookings SET stage = ? WHERE id = ? AND stage = ?", (stage_key, booking_id, booking.stage)).rowcount
        return self._get(booking_id), changed == 1

    def stage_message(self, booking: Booking) -> str:
        stage = next(s for s in self.business.stages if s.key == booking.stage)
        values = {f.key: "" for f in self.business.fields} | booking.details | {"name": booking.name}
        return stage.message[booking.language].format(**values)

    def progress_reply(self, user_id: str, text: str, language: str | None) -> str | None:
        """The answer to "is my car ready?", read in the database. None for any other message."""
        if not self.business.ready_question or self.active(user_id) or not _has(self.business.ready_question, normalize(text)):
            return None
        with self._lock:
            row = self._conn.execute(f"SELECT {_COLUMNS} FROM bookings WHERE user_id = ? AND status != 'refused' ORDER BY id DESC LIMIT 1", (user_id,)).fetchone()
        if not row:
            return self.business.ready_replies["none"][language or "en"]
        booking = _booking(row)
        language = language or booking.language
        if booking.stage:
            return self.stage_message(replace(booking, language=language))
        return self.business.ready_replies[booking.status][language].format(id=booking.id, day=format_day(booking.day, language), time=format_time(booking.time, language))

    def _get(self, booking_id: int) -> Booking | None:
        with self._lock:
            row = self._conn.execute(f"SELECT {_COLUMNS} FROM bookings WHERE id = ?", (booking_id,)).fetchone()
        return _booking(row) if row else None

    def requests(self) -> list[tuple]:
        with self._lock:
            return self._conn.execute("SELECT id, day, time, name, phone, status FROM bookings ORDER BY day, time, id").fetchall()


if __name__ == "__main__":
    import sys

    from businesses import load_business
    from config import settings

    sys.stdout.reconfigure(encoding="utf-8")
    saved = BookingDesk(settings.db_path, business=load_business(settings.business)).requests()
    print(f"{len(saved)} request(s)")
    for request in saved:
        print("#{} | {} {} | {} | {} | {}".format(*request))
