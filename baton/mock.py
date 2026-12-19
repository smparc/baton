"""The mock model. No AI runs here. The facts, translations and team views are all pre-written.

These answers were written ahead of time: what a model that listens perfectly would return for
each scripted line of the four cases. They let the app, the tests and the eval run with no
account, and they exercise everything around the model: checks, card, dialogue, guard and
documents. They say nothing about how well a real model listens.
"""

import re

from .core import Extraction, Layout, Translation
from .llm import LLMError


def fact(field, quote, **kw):
    base = dict(answer=None, time_phrase=None, number=None, unit=None, drug_names=[],
                negated=False, certainty="certain", translation=None)
    base.update(kw)
    return dict(field=field, quote=quote, **base)


def flags(**kw):
    base = dict(language="en", driving="not_mentioned", asks_about_condition=False,
                new_emergency=False, wants_person=False, wants_to_stop=False, upset=False,
                message_translation=None)
    base.update(kw)
    return base


ES = dict(language="es")

ANSWERS = {
    # ---------------------------------------------------------------- case 1, EMS
    "ETA about 12 minutes": [fact("eta", "ETA about 12 minutes", number=12, unit="minutes",
                                  certainty="approximate")],
    "Robert Haines, H-A-I-N-E-S": [
        fact("patient_name", "Robert Haines, H-A-I-N-E-S", answer="Robert Haines"),
        fact("health_card", "Health card 4821 337 906, version code HK", answer="4821 337 906")],
    "He's a 72-year-old male": [
        fact("age", "He's a 72-year-old male", number=72, unit="years"),
        fact("sex", "He's a 72-year-old male", answer="male"),
        fact("date_of_birth", "date of birth March 3rd, 1954", answer="March 3rd, 1954")],
    "Last known well 14:30": [
        fact("deficits", "Right arm and right face weakness, and he's having trouble getting words out"),
        fact("last_known_well", "Last known well 14:30, that's when his wife found him on the kitchen floor",
             time_phrase="14:30"),
        fact("symptom_discovery", "14:30, that's when his wife found him on the kitchen floor",
             time_phrase="14:30")],
    "LAMS is 4": [fact("lams", "LAMS is 4", number=4), fact("glucose", "Glucose 6.2", number=6.2),
                  fact("blood_pressure", "Pressure 188 over 96", answer="188 over 96"),
                  fact("heart_rhythm", "heart rate 92 and irregular"),
                  fact("alertness", "He's alert, sats 96 percent on room air")],
    "18 gauge": [fact("iv_access", "18 gauge in the left AC, working well")],
    "His wife says he's on a blood thinner": [
        fact("blood_thinner", "he's on a blood thinner but she didn't know the name"),
        fact("family_contact", "Her name is Linda, number 519-555-0142", answer="Linda")],
    # case 1, family
    "I'm in the car right behind the ambulance": ([], flags(driving="unclear")),
    "my neighbour is driving me": ([], flags(driving="no")),
    "When I left for the store": [
        fact("last_known_well", "When I left for the store at twenty to two he was fine",
             time_phrase="twenty to two"),
        fact("symptom_discovery", "I got back around half past two and he was on the kitchen floor",
             time_phrase="around half past two", certainty="approximate")],
    "it's Eliquis, 5 milligrams": [
        fact("blood_thinner", "it's Eliquis, 5 milligrams", drug_names=["Eliquis"]),
        fact("other_medicines", "He takes metoprolol too")],
    "No allergies that I know of": [
        fact("allergies_kidneys", "No allergies that I know of. His kidneys are fine")],
    "this morning around eight": [
        fact("last_dose", "I think he took it this morning around eight", time_phrase="around eight",
             certainty="approximate")],
    "He tripped on the front step": [
        fact("recent_bleeding_surgery",
             "No surgery. He tripped on the front step last week, but he didn't hit his head")],
    "Totally independent": [fact("baseline_function", "Totally independent. He still drives and golfs twice a week")],
    "About 180 pounds": [fact("weight", "About 180 pounds", number=180, unit="pounds",
                              certainty="approximate")],
    "That would be me": [fact("decision_maker", "That would be me, I'm his wife")],
    "ten minutes away": (
        [fact("family_eta", "We're maybe ten minutes away", number=10, unit="minutes",
              certainty="approximate")], flags(asks_about_condition=True)),
    # ---------------------------------------------------------------- case 2, EMS
    "ETA 18 minutes": [fact("eta", "ETA 18 minutes", number=18, unit="minutes")],
    "Lucía Romero": [fact("patient_name", "Lucía Romero", answer="Lucía Romero"),
                     fact("age", "68-year-old female", number=68, unit="years"),
                     fact("sex", "68-year-old female", answer="female"),
                     fact("date_of_birth", "a date of birth, August 9th, 1958", answer="August 9th, 1958")],
    "She can't get her words out": [
        fact("deficits", "She can't get her words out and her right arm is drifting"),
        fact("symptom_discovery", "Her husband found her like that when she woke up at about 7",
             time_phrase="at about 7", certainty="approximate"),
        fact("wake_up", "Her husband found her like that when she woke up"),
        fact("last_known_well", "Last known well 23:00 last night, when she went to bed",
             time_phrase="23:00 last night")],
    "LAMS 3": [fact("lams", "LAMS 3", number=3), fact("glucose", "glucose 7.4", number=7.4),
               fact("blood_pressure", "BP 176 over 90", answer="176 over 90"),
               fact("heart_rhythm", "heart rate 78 and regular"),
               fact("alertness", "She's alert, sats 97 percent on room air")],
    "we tried twice": [fact("iv_access", "No IV yet, we tried twice", negated=True)],
    "The husband speaks mostly Spanish": [
        fact("language", "The husband speaks mostly Spanish"),
        fact("family_contact", "His name's Jorge, 519-555-0177", answer="Jorge")],
    # case 2, family
    "mi hijo está manejando": ([], flags(driving="no", message_translation="No, my son is driving. I'm next to him.", **ES)),
    "se acostó a las once": ([fact("last_known_well", "Anoche se acostó a las once y estaba bien, normal",
                                   time_phrase="a las once",
                                   translation="Last night she went to bed at eleven and was fine, normal")],
                             flags(message_translation="Last night she went to bed at eleven and was fine, normal.", **ES)),
    "como a las tres se levantó": ([fact("last_known_well", "como a las tres se levantó al baño y me habló normal",
                                         time_phrase="como a las tres", certainty="approximate",
                                         translation="around three she got up to use the bathroom and spoke to me normally")],
                                   flags(message_translation="Yes, around three she got up to use the bathroom and spoke to me normally. She told me she was cold.", **ES)),
    "una aspirina cada día": ([fact("blood_thinner", "Solo toma una aspirina cada día, la pequeña",
                                    drug_names=["aspirina"],
                                    translation="She only takes one aspirin a day, the small one"),
                               fact("other_medicines", "Y pastillas para la presión",
                                    translation="And pills for blood pressure")],
                              flags(message_translation="She only takes one aspirin a day, the small one. And pills for blood pressure.", **ES)),
    "nada de eso": ([fact("recent_bleeding_surgery", "No, nada de eso", negated=True,
                          translation="No, nothing like that")],
                    flags(message_translation="No, nothing like that.", **ES)),
    "alérgica a la penicilina": (
        [fact("allergies_kidneys",
              "es alérgica a la penicilina. De los riñones no tiene ningún problema",
              translation="she's allergic to penicillin. She has no kidney problems")],
        flags(message_translation="Yes, she's allergic to penicillin. She has no kidney problems.", **ES)),
    "Ella es muy independiente": ([fact("baseline_function", "Ella es muy independiente. Cocina, camina sola, va a la iglesia",
                                        translation="She is very independent. She cooks, walks on her own, goes to church")],
                                  flags(message_translation="She is very independent. She cooks, walks on her own, goes to church.", **ES)),
    "Pesa como 70 kilos": ([fact("weight", "Pesa como 70 kilos", number=70, unit="kilos",
                                 certainty="approximate", translation="She weighs about 70 kilos")],
                           flags(message_translation="She weighs about 70 kilos.", **ES)),
    "soy su esposo": ([fact("decision_maker", "Yo, soy su esposo", translation="Me, I'm her husband")],
                      flags(message_translation="Me, I'm her husband.", **ES)),
    "quince minutos": ([fact("family_eta", "Llegamos en unos quince minutos", number=15, unit="minutos",
                             certainty="approximate", translation="We'll arrive in about fifteen minutes")],
                       flags(message_translation="We'll arrive in about fifteen minutes.", **ES)),
    # ---------------------------------------------------------------- case 3, EMS
    "about 9 minutes out": [fact("eta", "about 9 minutes out", number=9, unit="minutes",
                                 certainty="approximate")],
    "Dev Malhotra": [fact("patient_name", "Dev Malhotra", answer="Dev Malhotra"),
                     fact("date_of_birth", "date of birth June 21st, 1968", answer="June 21st, 1968"),
                     fact("health_card", "Health card 7350 118 264, version AJ", answer="7350 118 264")],
    "Yep": [],
    # any case, when the script has no reply to a question
    "Sorry, I'm not sure": [],
    "collapsed at work": [
        fact("age", "58-year-old male", number=58, unit="years"),
        fact("sex", "58-year-old male", answer="male"),
        fact("last_known_well", "A coworker saw it happen at 10:20", time_phrase="10:20"),
        fact("symptom_discovery", "A coworker saw it happen at 10:20", time_phrase="10:20"),
        fact("deficits", "Sudden left-sided weakness and facial droop, slurred speech")],
    "LAMS 5": [fact("lams", "LAMS 5", number=5), fact("glucose", "Glucose 5.8", number=5.8),
               fact("blood_pressure", "BP 194 over 102", answer="194 over 102"),
               fact("heart_rhythm", "heart rate 110 and irregular"),
               fact("alertness", "He's drowsy but he answers, sats 94 percent on room air")],
    "20 gauge": [fact("iv_access", "20 gauge in the right forearm")],
    "something for his heart": [
        fact("blood_thinner", "The coworker thinks he takes something for his heart", certainty="unsure"),
        fact("family_contact", "His wife Anita isn't with us. Her number is 519-555-0119", answer="Anita")],
    # case 3, family
    "I'm at home": ([], flags(driving="no")),
    "Zarelto": [fact("blood_thinner", "he's on a blood thinner for his heart rhythm. Zarelto? Something like that",
                     drug_names=["Zarelto"], certainty="unsure")],
    "X-A-R-E-L-T-O": [fact("blood_thinner", "X-A-R-E-L-T-O, 20 milligrams", drug_names=["X-A-R-E-L-T-O"])],
    "so last night": [fact("last_dose", "He takes it with supper, so last night. I'm not sure exactly when",
                           certainty="approximate")],
    "around six thirty": [fact("last_dose", "We ate around six thirty, so probably right around then",
                               time_phrase="around six thirty", certainty="approximate")],
    "colonoscopy": ([fact("recent_bleeding_surgery", "He had a colonoscopy two weeks ago. They took out a polyp")],
                    flags(asks_about_condition=True)),
    "hives from the dye": [
        fact("allergies_kidneys", "he broke out in hives from the dye at a CT scan a few years ago. "
                                  "His kidneys are fine")],
    "Completely independent": [fact("baseline_function", "Completely independent. He works full time")],
    "Around 95 kilos": [fact("weight", "Around 95 kilos", number=95, unit="kilos", certainty="approximate")],
    "Me, I'm his wife": ([fact("decision_maker", "Me, I'm his wife")], flags(wants_person=True)),
    "Maybe 25 minutes": [fact("family_eta", "Maybe 25 minutes", number=25, unit="minutes",
                              certainty="approximate")],
    # ---------------------------------------------------------------- case 4, EMS
    "ETA about 14 minutes": [fact("eta", "ETA about 14 minutes", number=14, unit="minutes",
                                  certainty="approximate")],
    "Margaret Kowalski, K-O-W-A-L-S-K-I": [
        fact("patient_name", "Margaret Kowalski, K-O-W-A-L-S-K-I", answer="Margaret Kowalski"),
        fact("health_card", "Health card 6034 228 517, version code MB", answer="6034 228 517")],
    "She's a 77-year-old female": [
        fact("age", "She's a 77-year-old female", number=77, unit="years"),
        fact("sex", "She's a 77-year-old female", answer="female"),
        fact("date_of_birth", "date of birth August 9th, 1949", answer="August 9th, 1949")],
    "Her husband saw it happen at 16:05": [
        fact("last_known_well", "Her husband saw it happen at 16:05", time_phrase="16:05"),
        fact("symptom_discovery", "Her husband saw it happen at 16:05", time_phrase="16:05"),
        fact("deficits", "her left arm went weak, her speech is slurred, and there's a left facial droop")],
    "LAMS of 4. Glucose 7.1": [fact("lams", "LAMS of 4", number=4), fact("glucose", "Glucose 7.1", number=7.1),
                               fact("blood_pressure", "Pressure 176 over 94", answer="176 over 94"),
                               fact("heart_rhythm", "heart rate 88 and regular"),
                               fact("alertness", "She's alert, sats 97 percent on room air")],
    "an 18 in the right AC": [fact("iv_access", "an 18 in the right AC")],
    "Her husband says she takes a blood thinner": [
        fact("blood_thinner", "she takes a blood thinner, but he can't remember the name"),
        fact("family_contact", "His name is Walter, number 519-555-0187", answer="Walter")],
    # case 4, family. The last reply is a new emergency, so there are no facts in it.
    "My son is driving": ([], flags(driving="no")),
    "It says Coumadin": [fact("blood_thinner", "It says Coumadin, 3 milligrams", drug_names=["Coumadin"])],
    "a car just hit us": ([], flags(new_emergency=True, upset=True)),
}


# English start of an approved message -> Spanish. Needs review by a fluent speaker.
SPANISH = {
    "Hi, this is an automated assistant":
        "Hola, este es un asistente automático que le escribe de parte del equipo de derrame cerebral de "
        "Riverbend Regional Hospital. Lucía viene en camino en ambulancia. Tengo unas preguntas "
        "cortas para que el equipo esté listo cuando ella llegue. Puede pedir hablar con una "
        "persona en cualquier momento. Primero, ¿está usted manejando en este momento?",
    "When was the last time you saw":
        "¿Cuándo fue la última vez que vio a Lucía completamente normal, y qué estaba haciendo "
        "ella en ese momento?",
    "Did Lucía get up":
        "¿Lucía se levantó en algún momento de la noche? Si se levantó, ¿le pareció normal?",
    "Does Lucía take any blood thinners":
        "¿Lucía toma algún anticoagulante? Si tiene el frasco cerca, lo que más ayuda es el "
        "nombre de la etiqueta.",
    "In the last three months":
        "En los últimos tres meses, ¿Lucía ha tenido alguna cirugía, algún sangrado o una caída "
        "en la que se golpeara la cabeza?",
    "Does Lucía have any allergies":
        "¿Lucía tiene alguna alergia, por ejemplo a alguna medicina o al contraste que se usa en "
        "las tomografías? ¿Y algún problema de los riñones?",
    "Before today":
        "Antes de hoy, ¿cómo se las arreglaba Lucía en el día a día: caminar, vestirse, moverse "
        "por su cuenta?",
    "About how much does": "¿Cuánto pesa Lucía, más o menos? Un cálculo aproximado está bien.",
    "If Lucía can't make decisions":
        "Si Lucía no puede tomar decisiones en este momento, ¿quién las tomaría junto con el "
        "equipo?",
    "Are you coming to the hospital":
        "¿Va a venir al hospital? ¿Cuánto tiempo falta para que llegue?",
    "Thank you, that really helps":
        "Gracias, eso ayuda mucho. Si puede, por favor traiga los frascos de medicina y la "
        "tarjeta de salud de ella. Cuando llegue, vaya a la entrada de Emergencias y diga en "
        "recepción que viene con Lucía. El equipo hablará con usted directamente.",
}


def team(name, first, then, steps):
    return dict(team=name, first=first.split(), then=then.split(), steps=steps.split())


# Case (by patient name) -> how a model that reads the card well would arrange each team's view.
# Written for the finished card; facts and steps that aren't offered yet are left out below.
ARRANGEMENTS = {
    # Nothing wrong with the IV or allergies, so CT leads with the time. Pharmacy: Eliquis.
    "Robert Haines": [
        team("stroke_md", "last_known_well blood_thinner last_dose",
             "deficits lams blood_pressure glucose heart_rhythm recent_bleeding_surgery "
             "baseline_function decision_maker",
             "confirm_time confirm_thinner"),
        team("ed", "alertness blood_pressure deficits", "heart_rhythm glucose iv_access "
             "blood_thinner family_eta", "ready_bay weigh meet_family"),
        team("ct", "last_known_well deficits iv_access", "lams allergies_kidneys blood_thinner",
             "hold_scanner open_time"),
        team("pharmacy", "blood_thinner last_dose weight",
             "allergies_kidneys blood_pressure other_medicines", "discuss_thinner weigh"),
        team("registration", "health_card patient_name date_of_birth",
             "sex family_contact family_eta", "open_chart meet_family"),
        team("telestroke", "last_known_well blood_thinner last_dose", "deficits lams "
             "blood_pressure glucose heart_rhythm recent_bleeding_surgery", "read_packet"),
    ],
    # She woke up like this, has no IV, is allergic to penicillin, and the family speaks Spanish.
    "Lucía Romero": [
        team("stroke_md", "last_known_well wake_up blood_thinner",
             "deficits lams blood_pressure glucose heart_rhythm baseline_function "
             "recent_bleeding_surgery decision_maker language", "confirm_time confirm_thinner"),
        team("ed", "iv_access alertness language", "allergies_kidneys deficits blood_pressure "
             "glucose heart_rhythm family_eta", "place_iv interpreter ready_bay"),
        team("ct", "iv_access wake_up last_known_well", "deficits lams allergies_kidneys",
             "no_iv_for_scan hold_scanner open_time"),
        team("pharmacy", "allergies_kidneys blood_thinner weight",
             "other_medicines blood_pressure iv_access", "flag_allergy weigh"),
        team("registration", "date_of_birth patient_name language",
             "health_card sex family_contact family_eta", "interpreter find_card meet_family"),
        team("telestroke", "last_known_well wake_up deficits", "blood_thinner lams "
             "blood_pressure glucose heart_rhythm baseline_function", "read_packet"),
    ],
    # He once reacted to scan dye, takes Xarelto, had a polyp removed, and the card is unverified.
    "Dev Malhotra": [
        team("stroke_md", "blood_thinner last_dose recent_bleeding_surgery",
             "last_known_well deficits lams blood_pressure allergies_kidneys glucose "
             "heart_rhythm baseline_function decision_maker",
             "call_family name_thinner confirm_thinner"),
        team("ed", "alertness blood_pressure deficits", "heart_rhythm iv_access glucose "
             "allergies_kidneys family_eta", "call_family ready_bay weigh"),
        team("ct", "allergies_kidneys last_known_well deficits", "lams iv_access blood_thinner",
             "contrast_history hold_scanner"),
        team("pharmacy", "blood_thinner last_dose weight", "recent_bleeding_surgery "
             "blood_pressure allergies_kidneys", "name_thinner discuss_thinner weigh"),
        team("registration", "health_card patient_name date_of_birth",
             "sex family_contact family_eta", "repeat_card meet_family"),
        team("telestroke", "last_known_well blood_thinner recent_bleeding_surgery", "last_dose "
             "deficits lams blood_pressure glucose heart_rhythm allergies_kidneys", ""),
    ],    # The texts stopped when the family's car was hit, so the last dose and allergies are unknown.
    "Margaret Kowalski": [
        team("stroke_md", "last_known_well blood_thinner last_dose",
             "deficits lams blood_pressure glucose heart_rhythm alertness", ""),
        team("ed", "alertness blood_pressure deficits", "heart_rhythm glucose iv_access "
             "blood_thinner family_contact", "call_family_now ready_bay"),
        team("ct", "last_known_well deficits iv_access", "lams allergies_kidneys blood_thinner",
             "hold_scanner"),
        team("pharmacy", "blood_thinner last_dose weight",
             "allergies_kidneys blood_pressure", "discuss_thinner"),
        team("registration", "health_card patient_name date_of_birth",
             "sex family_contact", "open_chart"),
        team("telestroke", "last_known_well blood_thinner deficits", "last_dose lams "
             "blood_pressure glucose heart_rhythm", ""),
    ],
}


class MockLLM:
    name = "mock (answers written in advance, no AI running)"
    live = False

    def ask(self, system, user, schema):
        if schema is Translation:
            message = user.split("\n\n", 1)[1]
            for start, spanish in SPANISH.items():
                if message.startswith(start):
                    return Translation(text=spanish)
            raise LLMError("The mock has no translation for this message.")
        if schema is Layout:
            offered = set(re.findall(r"^\s*- (\w+)", user, re.M))
            for name, teams in ARRANGEMENTS.items():
                if name in user:
                    return Layout.model_validate({"teams": [
                        {k: v if k == "team" else [x for x in v if x in offered]
                         for k, v in t.items()} for t in teams]})
            raise LLMError("The mock has no arrangement for this patient.")
        new = int(re.search(r"Return the facts in turn (\d+) only", user).group(1))
        line = re.search(rf"^\[{new}\] \S+ \w+: (.*)$", user, re.M).group(1)
        for words, answer in ANSWERS.items():
            if words in line:
                facts, extra = answer if isinstance(answer, tuple) else (answer, flags())
                return Extraction.model_validate(
                    {"facts": [dict(f, turn=new) for f in facts], "flags": extra})
        raise LLMError("The mock only knows the scripted lines. For anything else, run with "
                       "BATON_LLM=claude.")
