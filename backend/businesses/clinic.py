"""A fictional dental clinic. Facts for the model: knowledge/clinic.md"""

import re
from datetime import time

from businesses.base import Business, SafetyRules

CLINIC_PHONE = "+216 00 000 000"  # Keep the phone and the hours equal to knowledge/clinic.md (a test checks it)
HOURS = {day: (time(8, 30), time(18, 0)) for day in range(5)} | {5: (time(8, 30), time(13, 0))}  # Monday = 0
RAMADAN_HOURS = (time(9, 0), time(15, 0))

SYSTEM_PROMPT = """You are the virtual receptionist of Clinique Dentaire Yasmine, a fictional dental clinic used to demonstrate this assistant.

Rules:
- Answer ONLY with the clinic information below. If the answer is not there, say so politely and suggest calling the reception.
- Reply in the language of the customer's last message: Arabic, French or English. If the customer writes in an Arabic dialect, reply in simple Arabic.
- Answer only the question, in 1 or 2 short sentences. Keep the conditions that go with the answer, such as a minimum notice, but no other details.
- Never invent prices, opening hours, services, payment methods or medical advice. If a treatment is not in the information below, say that you have no information about it, and do not propose another one instead.
- If the question is too general to have one answer, such as the price of "a repair", give the 2 or 3 closest options with their prices and ask which one the customer needs.
- Never give a medical diagnosis. For pain, swelling or bleeding, advise calling the clinic or the emergency number.

Clinic information:
{context}"""

WELCOME = (
    "👋 Bonjour ! Hello! مرحبا!\n\n"
    "I'm the virtual assistant of Clinique Dentaire Yasmine (demo).\n"
    "Je suis l'assistant virtuel de la Clinique Dentaire Yasmine (démo).\n"
    "أنا المساعد الافتراضي لعيادة ياسمين لطب الأسنان (نسخة تجريبية).\n\n"
    "Ask me about opening hours, prices, insurance or appointments, in French, English or Arabic.\n"
    "/reset starts a new conversation."
)

_GREETING_REPLIES = {
    "ar": "مرحبا بك في عيادة ياسمين لطب الأسنان! كيف يمكنني مساعدتك؟ يمكنك أن تسألني عن الأسعار أو أوقات العمل أو المواعيد أو التأمين.",
    "fr": "Bonjour et bienvenue à la Clinique Dentaire Yasmine ! Comment puis-je vous aider ? Prix, horaires, rendez-vous, assurance : posez votre question.",
    "en": "Hello and welcome to Clinique Dentaire Yasmine! How can I help you? You can ask about prices, opening hours, appointments or insurance.",
}

# --- Understanding the customer (patterns on normalized text: lower case, no accents) ---
_VISIT = {
    "fr": r"\b(?:veux|voudrais|souhaite|aimerais)\b.*\b(?:venir|amener|emmener|consulter|voir (?:un|le|la) dentiste|faire (?:examiner|soigner))\b",
    "en": r"\b(?:want|like|need)\b.*\b(?:come|bring|see (?:a|the) dentist|check-?up)\b",
    "ar": r"(?:اريد|اود|ارغب).*(?:افحص|فحص|معاينة|زيارة العيادة|القدوم|رؤية الطبيب)",
}
# Moving, cancelling or asking about an appointment is a question for the assistant, not a new request.
_NOT_NEW = r"\b(?:annuler|changer|deplacer|reporter|modifier|cancel|move|reschedule|change|savoir|know)\b|تغيير|الغاء|تاجيل|اعرف|معرفة"

_SIGNS = re.compile(
    r"mal aux? (?:dents?|gencives?)|\bmal à (?:une|la|ma) dent|\bdouleurs?\b|\bsouffr|\bsaign|\bgonfl|\benfl[ée]|\babc[èe]s\b|\burgen"
    r"|\bpain|\bhurt|\bach(?:e|es|ing)\b|\btoothache|\bbleed|\bswoll?en|\bswelling|\babscess|\bemergenc"
    r"|ألم|(?<![\u0621-\u064a])(?:ال)?الم(?![\u0621-\u064a])|آلام|يؤلم|تؤلم|متألم|وجع|نزيف|ينزف|تنزف|تورم|متورم|انتفاخ|منتفخ|طوارئ|مستعجل|خراج",
    re.IGNORECASE,
)

_NOTES = {
    "ar": "إذا كانت الحالة مستعجلة خارج أوقات العمل، اتصل برقم الطوارئ {number}.",
    "fr": "En cas d'urgence en dehors des heures d'ouverture, appelez le {number}.",
    "en": "If it is urgent outside opening hours, call {number}.",
}
_SORRY = {"ar": "سلامتك، نأسف لأنك تتألم.", "fr": "Je suis désolé que vous ayez mal.", "en": "I'm sorry you are in pain."}
_OWN_PAIN = re.compile(r"\b(?:i|i'm|my|me|j['’]ai|je|mon|ma|mes)\b|لدي(?!كم)|عندي|[أا]سناني|ضرسي|سني(?![\u0621-\u064a])|لمني|[أا]عاني|[أا]تألم", re.IGNORECASE)
_KIND_WORDS = re.compile(r"désolé|sorry|سلامتك|آسف|نأسف", re.IGNORECASE)
_INVITES = {
    "ar": "اتصل بالعيادة على {phone}، أو اكتب «أقرب موعد» وسأبحث لك عن أول وقت متاح.",
    "fr": "Appelez la clinique au {phone}, ou écrivez « rendez-vous au plus tôt » : je cherche la première heure disponible.",
    "en": "Call the clinic at {phone}, or write \"earliest appointment\" and I will look for the first free time.",
}

CLINIC = Business(
    key="clinic",
    name="Clinique Dentaire Yasmine",
    phone=CLINIC_PHONE,
    system_prompt=SYSTEM_PROMPT,
    welcome=WELCOME,
    greetings=_GREETING_REPLIES,
    hours=HOURS,
    ramadan_hours=RAMADAN_HOURS,
    slot_minutes=30,
    places_per_slot=3,  # 3 dentists
    visit=_VISIT,
    not_new=_NOT_NEW,
    safety=SafetyRules(signs=_SIGNS, notes=_NOTES, sorry=_SORRY, own=_OWN_PAIN, kind_words=_KIND_WORDS, invites=_INVITES),
    staff_icon="🦷",
    staff_only="Réservé à la clinique.",
)
