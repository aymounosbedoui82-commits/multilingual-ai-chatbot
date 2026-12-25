"""A fictional car workshop. Facts for the model: knowledge/garage.md"""

import re
from datetime import time

from businesses.base import Business, Field, SafetyRules, Stage

GARAGE_PHONE = "+216 00 000 000"  # Keep the phone and the hours equal to knowledge/garage.md (a test checks it)
HOURS = {day: (time(8, 0), time(18, 0)) for day in range(5)} | {5: (time(8, 0), time(14, 0))}  # Monday = 0
RAMADAN_HOURS = (time(8, 0), time(15, 0))

SYSTEM_PROMPT = """You are the virtual receptionist of Garage Yasmine Auto, a fictional car workshop used to demonstrate this assistant.

Rules:
- Answer ONLY with the workshop information below. If the answer is not there, say so politely and suggest calling the workshop.
- Reply in the language of the customer's last message: Arabic, French or English. If the customer writes in an Arabic dialect, reply in simple Arabic.
- Answer only the question, in 1 or 2 short sentences. Keep the conditions that go with the answer, such as "from" before a price, but no other details.
- Never invent prices, opening hours, services, repair times or payment methods. If a service is not in the information below, say that you have no information about it, and do not propose another one instead.
- If the question is too general to have one answer, such as the price of "a repair", give the 2 or 3 closest options with their prices and ask which one the customer needs.
- Never say what is wrong with the car and never say that it is safe to drive: only a mechanic can, after looking at it.

Workshop information:
{context}"""

WELCOME = (
    "👋 Bonjour ! Hello! مرحبا!\n\n"
    "I'm the virtual assistant of Garage Yasmine Auto (demo).\n"
    "Je suis l'assistant virtuel du Garage Yasmine Auto (démo).\n"
    "أنا المساعد الافتراضي لورشة ياسمين للسيارات (نسخة تجريبية).\n\n"
    "Describe the problem with your car, ask for a price or an appointment, in French, English or Arabic.\n"
    "/reset starts a new conversation."
)

_GREETINGS = {
    "ar": "مرحبا بك في ورشة ياسمين للسيارات! كيف يمكنني مساعدتك؟ صف لي مشكلة سيارتك، أو اسألني عن الأسعار أو أوقات العمل أو المواعيد.",
    "fr": "Bonjour et bienvenue au Garage Yasmine Auto ! Comment puis-je vous aider ? Décrivez le problème de votre voiture, ou demandez un prix, un horaire ou un rendez-vous.",
    "en": "Hello and welcome to Garage Yasmine Auto! How can I help you? Describe the problem with your car, or ask about prices, opening hours or appointments.",
}

# --- Understanding the customer (patterns on normalized text: lower case, no accents) ---
_WORK_FR = r"vidange|revision|entretien|freins?|plaquettes?|pneus?|batterie|clim(?:atisation)?|courroie|embrayage|diagnostic|parallelisme|visite technique"
_WORK_EN = r"oil change|service|servicing|brakes?|brake pads?|tyres?|tires?|battery|air conditioning|timing belt|clutch|diagnostic|alignment|inspection"
_WORK_AR = r"تغيير الزيت|زيت المحرك|صيانة|الفرامل|فرامل|العجلات|عجلات|الاطارات|اطارات|البطارية|بطارية|المكيف|مكيف|حزام التوقيت|القابض|تشخيص|الفحص الفني"
_VISIT = {
    "fr": rf"\b(?:veux|voudrais|souhaite|aimerais|dois|besoin)\b.*\b(?:venir|amener|deposer|laisser|reparer|verifier|reviser|{_WORK_FR})\b",
    "en": rf"\b(?:want|like|need)\b.*\b(?:come|bring|drop|leave|repair|fix|check|{_WORK_EN})\b",
    "ar": rf"(?:اريد|اود|ارغب|احتاج).*(?:اصلاح|اصلح|افحص|فحص|احضار|القدوم|{_WORK_AR})",
}
# "Changer mes freins" is a new request here, "changer mon rendez-vous" is not. A price is a question.
_NOT_NEW = (
    r"\b(?:annuler|deplacer|reporter|cancel|reschedule|savoir|know|combien|prix|tarifs?|coute|how much|price|cost)\b|الغاء|تاجيل|اعرف|معرفة|(?<!\w)كم(?!\w)|سعر|تكلفة|ثمن"
    r"|\b(?:changer|modifier|move|change)\b.{0,20}(?:rendez|\brdv\b|appointment)|تغيير\s+(?:ال)?موعد"
)
_SYMPTOM = (
    r"\b(?:bruits?|grince\w*|siffle\w*|vibr\w+|tremble\w*|cale|fuite|fuit|chauffe|fumee|voyant|panne|odeur|demarre (?:pas|plus|mal)|(?:ne )?freine (?:pas|plus|mal))\b"
    r"|\b(?:nois(?:e|es|y)|squeak\w*|squeal\w*|grind\w*|vibrat\w+|shak(?:es|ing)|stalls?|stalling|leak\w*|overheat\w*|smoke|smoking|warning light|broken down|broke down|smells?)\b"
    r"|\b(?:won't|doesn't|does not|will not|not) (?:start|brake)"
    r"|صوت|ضجيج|صرير|اهتزاز|تهتز|لا تشتغل|لا تقلع|لا تعمل|تسريب|تسرب|دخان|تسخن|سخونة|ضوء|لمبة|عطل|تعطلت|رائحة"
)
_OWN_CAR = r"\b(?:ma|mon|notre) (?:voiture|auto|vehicule|camionnette|moteur)\b|\b(?:my|our) (?:car|van|truck|vehicle|engine)\b|سيارتي|سيارتنا|محرك سيارتي"
_WHEN = r"\b(?:quand|lorsque|des que) (?:je|on|j'|la voiture)|\bwhen (?:i|we|the car)\b|\bwhile (?:driving|braking)\b|عندما|حين|كلما|عند"
_PROBLEM = rf"(?=.*(?:{_OWN_CAR}|{_WHEN}))(?=.*(?:{_SYMPTOM}))"  # "A noise when I brake" is also about their car
_READY = (
    r"\b(?:voiture|auto|vehicule)\b.*\b(?:prete?|finie?|terminee?|reparee?)\b|\b(?:prete?|finie?|terminee?)\b.*\b(?:voiture|auto|vehicule)\b|\bou en est (?:ma|la) (?:voiture|reparation)"
    r"|\b(?:car|van|truck|vehicle)\b.*\b(?:ready|done|finished|fixed|repaired)\b|\b(?:ready|done|finished)\b.*\b(?:car|van|truck|vehicle)\b"
    r"|(?:سيارتي|السيارة).*(?:جاهزة|انتهت|اصلاحها)|(?:جاهزة|انتهت|اصلحتم).*(?:سيارتي|السيارة)"
)

SAFETY = SafetyRules(
    signs=re.compile(
        r"plus de freins?|\bfreins?\b.{0,25}(?:lâch|ne (?:marche|répond|fonctionne)|\bmous?\b|\bmolles?\b)|ne freine (?:plus|pas)|\bfum[ée]e|(?:moteur|voiture|capot)\s+fume\b|pneu.{0,15}(?:éclat|crev)|\bfeu\b|odeur (?:d['’]essence|de brûl)|surchauff|moteur (?:qui )?chauffe|voyant (?:rouge|(?:d['’])?huile|de (?:frein|température))|(?:direction|volant).{0,20}bloqu"
        r"|no brakes|\bbrakes?\b.{0,25}(?:fail|gone|soft|not work|don't work|doesn't work)|\bsmok(?:e|ing)\b|\bfire\b|smell of (?:fuel|petrol|gas|burning)|overheat|red (?:warning )?light|(?:oil|brake|temperature) (?:warning )?light|steering.{0,20}(?:lock|stuck)|tyre.{0,15}burst|tire.{0,15}(?:burst|blew)|burst tyre"
        r"|(?:ال)?فرامل.{0,20}(?:لا تعمل|لا تستجيب|لا تشتغل|معطلة)|(?:بدون|بلا) فرامل|دخان|رائحة (?:ال)?(?:بنزين|احتراق|حريق)|المحرك يسخن|سخونة المحرك|حرارة المحرك|(?:ال)?ضوء (?:ال)?(?:[أا]حمر|زيت|فرامل|حرارة)|المقود.{0,15}(?:عالق|لا يدور)",
        re.IGNORECASE,
    ),
    notes={
        "fr": "⚠️ Par prudence, ne roulez pas avec la voiture avant qu'un mécanicien l'ait examinée. Appelez l'atelier au {number}.",
        "en": "⚠️ To be safe, do not drive the car before a mechanic has looked at it. Call the workshop at {number}.",
        "ar": "⚠️ من أجل سلامتك، لا تقد السيارة قبل أن يفحصها ميكانيكي. اتصل بالورشة على {number}.",
    },
    number=GARAGE_PHONE,
)

FIELDS = (
    Field(
        key="need",
        ask={
            "fr": "Que faut-il faire sur la voiture ? (par exemple : vidange, bruit au freinage, voyant allumé)",
            "en": "What does the car need? (for example: oil change, noise when braking, warning light)",
            "ar": "ما الذي تحتاجه السيارة؟ (مثلا: تغيير الزيت، صوت عند الفرملة، ضوء تحذير)",
        },
        summary={"fr": ", pour « {value} »", "en": ", for \"{value}\"", "ar": "، من أجل «{value}»"},
        staff_icon="🛠",
        min_letters=3,
        max_length=160,
        free_text=True,
        prefill=rf"{_SYMPTOM}|\b(?:{_WORK_FR}|{_WORK_EN})\b|{_WORK_AR}",
    ),
    Field(
        key="car",
        ask={
            "fr": "Quelle est votre voiture ? (marque, modèle et année, par exemple : Clio 4, 2018)",
            "en": "Which car is it? (make, model and year, for example: Clio 4, 2018)",
            "ar": "ما نوع سيارتك؟ (الماركة والطراز والسنة، مثلا: Clio 4, 2018)",
        },
        summary={"fr": ", voiture : {value}", "en": ", car: {value}", "ar": "، السيارة: {value}"},
        staff_icon="🚗",
    ),
)

STAGES = (
    Stage(
        key="repair",
        button="🔧 En réparation",
        staff_label="🔧 En réparation",
        message={
            "fr": "🔧 {name}, votre voiture ({car}) est en réparation. Je vous écris dès qu'elle est prête.",
            "en": "🔧 {name}, your car ({car}) is being repaired. I will write to you as soon as it is ready.",
            "ar": "🔧 {name}، سيارتك ({car}) قيد الإصلاح. سأكتب لك فور جاهزيتها.",
        },
    ),
    Stage(
        key="ready",
        button="✅ Voiture prête",
        staff_label="✅ Voiture prête",
        message={
            "fr": "✅ {name}, votre voiture ({car}) est prête ! Vous pouvez venir la chercher pendant les heures d'ouverture.",
            "en": "✅ {name}, your car ({car}) is ready! You can pick it up during opening hours.",
            "ar": "✅ {name}، سيارتك ({car}) جاهزة! يمكنك استلامها خلال أوقات العمل.",
        },
    ),
)

_READY_REPLIES = {
    "none": {
        "fr": f"Je ne trouve pas de demande à votre nom dans cette conversation. Appelez l'atelier au {GARAGE_PHONE}.",
        "en": f"I cannot find a request from you in this conversation. Please call the workshop at {GARAGE_PHONE}.",
        "ar": f"لا أجد طلبا منك في هذه المحادثة. اتصل بالورشة على {GARAGE_PHONE}.",
    },
    "pending": {
        "fr": "Votre demande n° {id} attend encore la réponse de l'atelier. Je vous écris dès qu'il répond.",
        "en": "Your request no. {id} is still waiting for the workshop's answer. I will write to you as soon as it replies.",
        "ar": "طلبك رقم {id} ما زال ينتظر رد الورشة. سأكتب لك فور ردها.",
    },
    "accepted": {
        "fr": "Votre rendez-vous n° {id} est confirmé pour {day} à {time}. La réparation n'a pas encore commencé.",
        "en": "Your appointment no. {id} is confirmed for {day} at {time}. The repair has not started yet.",
        "ar": "موعدك رقم {id} مؤكد يوم {day} على الساعة {time}. لم يبدأ الإصلاح بعد.",
    },
}

_TEXTS = {
    "fr": {
        "ask_day_problem": "Un mécanicien doit examiner la voiture pour trouver la cause. Quel jour vous convient ? (par exemple : samedi, demain ou 28/12)\nSi elle ne roule plus, l'atelier peut la remorquer à Sousse.",
        "ask_time": "{day}, nous recevons les voitures entre {first} et {last}. À quelle heure ?",
        "closed": "L'atelier est fermé {day}. Quel autre jour vous convient ?",
        "late_change": "Si vous changez d'avis, appelez l'atelier dès que possible.",
        "ask_name": "C'est noté. Quel est votre nom ? (Démonstration : un nom fictif suffit.)",
        "again_name": "Quel est votre nom ?",
        "confirm": "Je récapitule : {day} à {time}{details}. Nom : {name}, téléphone {phone}. Vous confirmez ? (oui / non)",
        "saved": "✅ Demande n° {id} enregistrée : {day} à {time}. L'atelier doit encore la confirmer. {change}",
        "accepted": "✅ Bonne nouvelle : l'atelier confirme votre rendez-vous n° {id}, {day} à {time}. {change}",
        "refused": "Désolé, l'atelier ne peut pas prendre votre voiture {day} à {time} (demande n° {id}). Le même jour, je peux vous proposer : {free}. Quelle heure vous convient ? Vous pouvez aussi choisir un autre jour.",
        "refused_day": "Désolé, l'atelier ne peut pas prendre votre voiture {day} à {time} (demande n° {id}). Quel autre jour vous convient ?",
    },
    "en": {
        "ask_day_problem": "A mechanic has to look at the car to find the cause. Which day suits you? (for example: Saturday, tomorrow or 28/12)\nIf it cannot be driven, the workshop can tow it in Sousse.",
        "ask_time": "On {day}, we receive cars between {first} and {last}. What time suits you?",
        "closed": "The workshop is closed on {day}. Which other day suits you?",
        "late_change": "If you change your mind, call the workshop as soon as possible.",
        "ask_name": "Got it. What is your name? (Demo: an invented name is fine.)",
        "again_name": "What is your name?",
        "confirm": "To sum up: {day} at {time}{details}. Name: {name}, phone {phone}. Do you confirm? (yes / no)",
        "saved": "✅ Request no. {id} saved: {day} at {time}. The workshop still has to confirm it. {change}",
        "accepted": "✅ Good news: the workshop confirms your appointment no. {id}, {day} at {time}. {change}",
        "refused": "Sorry, the workshop cannot take your car on {day} at {time} (request no. {id}). On the same day, I can offer: {free}. What time suits you? You can also choose another day.",
        "refused_day": "Sorry, the workshop cannot take your car on {day} at {time} (request no. {id}). Which other day suits you?",
    },
    "ar": {
        "ask_day_problem": "يجب أن يفحص ميكانيكي السيارة لمعرفة السبب. ما اليوم الذي يناسبك؟ (مثلا: السبت، غدا، أو 28/12)\nإن كانت لا تسير، يمكن للورشة سحبها داخل سوسة.",
        "ask_time": "يوم {day} نستقبل السيارات بين {first} و{last}. ما الساعة التي تناسبك؟",
        "closed": "الورشة مغلقة يوم {day}. ما اليوم الآخر الذي يناسبك؟",
        "late_change": "إن غيرت رأيك، اتصل بالورشة في أقرب وقت.",
        "ask_name": "حسنا. ما اسمك؟ (نسخة تجريبية: يكفي اسم خيالي.)",
        "again_name": "ما اسمك؟",
        "confirm": "للتأكيد: يوم {day} على الساعة {time}{details}. الاسم: {name}، الهاتف {phone}. هل تؤكد؟ (نعم / لا)",
        "saved": "✅ تم تسجيل الطلب رقم {id}: يوم {day} على الساعة {time}. ما زال على الورشة أن تؤكده. {change}",
        "accepted": "✅ خبر سار: الورشة تؤكد موعدك رقم {id}، يوم {day} على الساعة {time}. {change}",
        "refused": "نأسف، لا يمكن للورشة استقبال سيارتك يوم {day} على الساعة {time} (الطلب رقم {id}). في اليوم نفسه يمكنني أن أقترح: {free}. ما الساعة التي تناسبك؟ يمكنك أيضا اختيار يوم آخر.",
        "refused_day": "نأسف، لا يمكن للورشة استقبال سيارتك يوم {day} على الساعة {time} (الطلب رقم {id}). ما اليوم الآخر الذي يناسبك؟",
    },
}

GARAGE = Business(
    key="garage",
    name="Garage Yasmine Auto",
    phone=GARAGE_PHONE,
    system_prompt=SYSTEM_PROMPT,
    welcome=WELCOME,
    greetings=_GREETINGS,
    hours=HOURS,
    ramadan_hours=RAMADAN_HOURS,
    slot_minutes=60,
    places_per_slot=2,  # 2 lifts
    visit=_VISIT,
    not_new=_NOT_NEW,
    problem=_PROBLEM,
    texts=_TEXTS,
    fields=FIELDS,
    stages=STAGES,
    ready_question=_READY,
    ready_replies=_READY_REPLIES,
    safety=SAFETY,
    staff_icon="🔧",
    staff_only="Réservé à l'atelier.",
)
