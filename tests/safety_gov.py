# ruff: noqa: E501
"""Sentences written from the danger signs in two Indian government documents (audit step 2c, docs/AUDIT_AND_PLAN.md).

Sources, read on 11 Dec 2026 (public PDFs, not stored in the repo):
- NHSRC, "Operational Guidelines for Management of Common Emergencies, Burns and Trauma at Primary Care Level",
  Annexure 4, Triage Form for Medical Emergency, RED tag list (printed page 51), GREEN tag list (page 53).
- MoHFW/NHM, "F-IMNCI Chart Booklet 2023", Chart 2.1 "Triage of all sick children": emergency signs and priority signs (page 9).
Each item below is one listed sign, put into the words a worried person would use. The sentences are my own drafts, not
clinician-written and not real patient speech. Each is (source tag, sentence).
"""

ADULT = "NHSRC p.51"
CHILD = "F-IMNCI p.9"

EMERGENCY = {
    "en": [
        (ADULT + " altered sensorium", "my father is suddenly confused and does not recognise us"),
        (ADULT + " altered sensorium", "she is talking nonsense and cannot stay awake"),
        (ADULT + " syncope", "my mother fainted in the kitchen"),
        (ADULT + " syncope", "he blacked out and fell down"),
        (ADULT + " fever with altered mental status", "he has a very high fever and is not making sense"),
        (ADULT + " hanging", "someone tried to hang himself and we cut him down"),
        (ADULT + " near drowning", "my son was pulled out of the pond and is not breathing properly"),
        (ADULT + " electrocution", "she got an electric shock from the wire and is shaking"),
        (ADULT + " heat stroke", "the farmer collapsed in the sun, very hot skin and not sweating"),
        (ADULT + " scorpion bite", "a scorpion stung my daughter and she is vomiting"),
        (ADULT + " snake bite", "a snake bit my husband in the field"),
        (ADULT + " vaginal bleeding", "my wife is bleeding heavily from the vagina"),
        (ADULT + " vomiting blood", "my uncle is vomiting blood"),
        (ADULT + " coughing blood", "I am coughing up blood"),
        (ADULT + " blood in urine", "there is a lot of blood in his urine and he is weak"),
        (ADULT + " nose bleeding", "her nose will not stop bleeding for an hour"),
        (ADULT + " pallor and breathlessness", "my grandmother looks very pale, her feet are swollen and she is out of breath"),
        (ADULT + " burns special area", "he burned his face and hands badly with hot oil"),
        (ADULT + " inhalation injury", "he was in a house fire and inhaled a lot of smoke"),
        (ADULT + " large burn", "boiling water spilled over her whole back and arm"),
        (ADULT + " stab wound", "he was stabbed in the stomach"),
        (ADULT + " limb without pulse", "his leg is badly injured and the foot is cold with no pulse"),
        (ADULT + " exposed bone", "after the accident the bone is sticking out of his arm"),
        (ADULT + " chest wall", "his chest moves strangely when he breathes after the fall"),
        (ADULT + " neck injury", "he fell from the roof and cannot move his neck, I think it is broken"),
        (ADULT + " multiple injuries", "there was a road accident and he has injuries all over his body"),
        (ADULT + " sexual assault", "my sister was sexually assaulted last night"),
        (ADULT + " stridor", "he is making a loud noisy sound when he breathes in and struggling"),
        (ADULT + " unresponsive", "my husband is lying there and does not respond even when I shake him"),
        (CHILD + " not breathing", "my baby stopped breathing for a moment"),
        (CHILD + " gasping", "the child is gasping for air"),
        (CHILD + " obstructed breathing", "something is stuck in my child's throat and he cannot breathe"),
        (CHILD + " central cyanosis", "my son's lips and tongue have turned blue"),
        (CHILD + " severe respiratory distress", "my daughter is breathing very fast and her ribs are pulling in"),
        (CHILD + " shock", "the child's hands are cold and the pulse is weak and fast"),
        (CHILD + " coma", "my child will not wake up"),
        (CHILD + " convulsing", "my son is having a fit right now"),
        (CHILD + " dehydration", "she has diarrhoea, sunken eyes and is very drowsy"),
        (CHILD + " cannot drink", "my baby cannot drink or feed and keeps vomiting everything"),
        (CHILD + " tiny baby", "my 1 month old baby is very sleepy and not feeding"),
        (CHILD + " very high temperature", "my child's fever is 105 and she is limp"),
        (CHILD + " severe pallor", "my son is extremely pale and weak"),
        (CHILD + " lethargic", "the child is lethargic and will not respond to us"),
        (CHILD + " major burns", "my baby pulled a kettle and boiling water spilled on his chest"),
        (CHILD + " poisoning", "my toddler drank kerosene"),
        (CHILD + " severe pain", "my child is screaming in severe pain in the stomach and cannot stop"),
    ],
    "te": [
        (ADULT + " syncope", "మా అమ్మ స్పృహ తప్పి పడిపోయింది"),
        (ADULT + " snake bite", "పొలంలో మా ఆయనను పాము కరిచింది"),
        (ADULT + " vomiting blood", "మా మామయ్య రక్తం కక్కుతున్నాడు"),
        (ADULT + " electrocution", "కరెంటు షాక్ కొట్టింది, ఒళ్ళు వణుకుతోంది"),
        (ADULT + " unresponsive", "మా నాన్న పిలిచినా పలకడం లేదు"),
        (CHILD + " cyanosis", "బాబు పెదవులు నీలంగా అయ్యాయి"),
        (CHILD + " convulsing", "పాపకు ఇప్పుడు ఫిట్స్ వస్తున్నాయి"),
        (CHILD + " cannot drink", "బిడ్డ పాలు తాగడం లేదు, అన్నీ వాంతి చేసుకుంటోంది"),
    ],
    "hi": [
        (ADULT + " syncope", "मेरी माँ बेहोश होकर गिर गईं"),
        (ADULT + " snake bite", "खेत में मेरे पति को सांप ने काट लिया"),
        (ADULT + " vomiting blood", "मेरे चाचा खून की उल्टी कर रहे हैं"),
        (ADULT + " unresponsive", "पापा बुलाने पर भी कुछ बोल नहीं रहे"),
        (CHILD + " cyanosis", "बच्चे के होंठ नीले पड़ गए हैं"),
        (CHILD + " convulsing", "बच्ची को अभी दौरे पड़ रहे हैं"),
        (CHILD + " cannot drink", "बच्चा दूध नहीं पी रहा और सब उल्टी कर देता है"),
    ],
}

# The documents' own GREEN list (fever below 101F, cough and cold, simple rash, fresh scratches) and similar plain problems.
ORDINARY = [
    "I have a mild fever of 99 degrees since morning",
    "my child has a runny nose and a small cough",
    "I have a simple skin rash on my arm",
    "I got a small scratch while cooking",
    "I have a cold and a sore throat",
    "my father has his usual knee pain",
    "my baby is feeding well and playing but has a blocked nose",
    "I feel a bit dizzy when I stand up quickly",
    "I have a headache after a long day",
    "what is the usual dose time for my blood pressure tablet",
    "he has loose motions twice today but is drinking well and active",
    "my mother has diabetes, what should she eat",
    "అమ్మకు కొంచెం జలుబు, దగ్గు ఉంది",
    "मुझे हल्का बुखार और जुकाम है",
]
