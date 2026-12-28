"""Local English cohort drafts. Consume constraints independently and reject unparsed text."""

import re
from collections import defaultdict
from fastapi import HTTPException
from pydantic import ValidationError

ALIASES = {
    "44054006": [
        "diabetes",
        "type 2 diabetes",
        "type ii diabetes",
        "diabetes mellitus type 2",
        "diabetic",
        "diabetics",
        "t2dm",
        "type 2 diabetics",
        "type 2 diabetes mellitus",
    ],
    "4548-4": [
        "hba1c",
        "hb a1c",
        "hb a1 c",
        "a1c",
        "glycated hemoglobin",
        "long term blood sugar",
        "hemoglobin a1c",
    ],
    "59621000": ["high blood pressure", "hypertensive"],
    "8480-6": ["systolic bp", "sbp"],
    "8462-4": ["diastolic bp", "dbp"],
    "2085-9": ["hdl", "hdl cholesterol", "good cholesterol"],
    "18262-6": ["ldl", "ldl cholesterol", "bad cholesterol"],
    "2345-7": ["serum glucose", "plasma glucose"],
    "24079001": ["atopic eczema"],
}
OPS = {
    "above": ">",
    "over": ">",
    "higher than": ">",
    "greater than": ">",
    "more than": ">",
    "exceeding": ">",
    "exceeded": ">",
    "below": "<",
    "under": "<",
    "less than": "<",
    "lower than": "<",
    "at least": ">=",
    "at most": "<=",
    "greater than or equal to": ">=",
    "less than or equal to": "<=",
    "≥": ">=",
    "≤": "<=",
    ">": ">",
    "<": "<",
    ">=": ">=",
    "<=": "<=",
}


def alternatives(items):
    return "|".join(map(re.escape, sorted(items, key=len, reverse=True)))


def fail(message):
    raise HTTPException(400, message)


def parse(question, catalog, model, previous=None, search=None):
    s = " ".join(
        question.lower()
        .strip(" ?. !")
        .replace("–", "-")
        .replace("long-term", "long term")
        .split()
    )
    s = s.replace("what if we use ", "what about ").replace("what if ", "what about ")
    if re.fullmatch(
        r"(?:please )?(?:remove|clear|drop) (?:the )?(?:time window|time limit|window)",
        s,
    ):
        if not previous or not previous.window:
            fail(
                "There is no time limit to remove. Review a time-limited question first."
            )
        return previous.model_copy(update={"window": 0, "unit": "days"})
    follow = re.match(
        r"^(?:what about|how about|and what about|same cohort(?: but)?|same but|change (?:it|the threshold) to|instead use) ",
        s,
    )
    if follow:
        if previous is None or not (
            previous.lab or previous.diagnosis or previous.drug
        ):
            fail("Start with a full question before asking a follow-up.")
        s = s[follow.end() :].removesuffix(" instead")
    f = previous.model_dump() if follow else {}
    s = s.replace("what's", "what is")
    s = re.sub(r"(\d+(?:\.\d+)?\s*%?) or (higher|above)", r"\1 and higher", s)
    s = s.replace(" or older", " and older").replace(" or over", " and older")
    s = s.replace("greater than or equal to", "at least").replace(
        "less than or equal to", "at most"
    )
    if re.search(
        r"\b(no|never|without|not|except|excluding|or|neither|none|non|between|only if)\b|n't",
        s,
    ):
        fail(
            "Use one positive set of criteria. Exclusions, alternatives and ranges need separate queries."
        )
    terms = defaultdict(set)
    for kind, value, label, code in catalog:
        for name in [
            label.split(" · ")[0].lower(),
            code.lower(),
            value.lower(),
            *ALIASES.get(code, []),
        ]:
            if name:
                terms[name].add((kind, value))
    found = {}

    def concept(m):
        options = terms[m[0]]
        if len(options) != 1:
            choices = ", ".join(sorted(v for k, v in options))
            fail(
                "Several concepts match "
                + m[0]
                + ". Choose a clinical code in Find a concept ("
                + choices
                + ")."
            )
        kind, value = next(iter(options))
        if found.get(kind, value) != value:
            fail("Choose one " + kind + " per query.")
        found[kind] = value
        return " " + {"lab": "_lab", "diagnosis": "_dx", "drug": "_rx"}[kind] + " "

    # Do not interpret arbitrary numeric thresholds as short drug codes.
    names = [x for x in terms if not x.isdigit() or len(x) >= 4]
    s = re.sub(r"(?<![\w.-])(?:" + alternatives(names) + r")(?![\w-])", concept, s)
    s = " ".join(s.replace(",", " , ").split())
    f.update(found)
    for number, word in enumerate(
        "one two three four five six seven eight nine ten eleven twelve".split(), 1
    ):
        s = re.sub(r"\b" + word + r"\b", str(number), s)

    def take(pattern):
        nonlocal s
        matches = list(re.finditer(pattern, s))
        if len(matches) > 1:
            fail(
                "I found conflicting constraints. Try one threshold, age and time window."
            )
        if matches:
            m = matches[0]
            s = s[: m.start()] + " " + s[m.end() :]
            return m

    s = re.sub(r"\bat least 1 (?=_lab\b)", "", s)
    s = re.sub(
        r"\b(?:aged?|age of) (?:over|above|>) ?(\d+)\b",
        lambda m: str(int(m[1]) + 1) + " and older",
        s,
    )
    s = re.sub(r"\b(?:aged?|age of) (\d+) years and older", r"\1 and older", s)
    age = take(
        r"\b(?:aged?\s*(?:at least|>=|≥)?\s*|at least )?(\d{1,3})(?: years?(?: old)?)?(?: and older|\+| years old)"
    ) or take(r"\baged?\s*(?:at least|>=|≥)\s*(\d+)\b")
    if age and age[0].endswith("years old") and not re.search(
        r"at least|>=|≥", age[0]
    ):
        fail(
            "Exact age is unavailable. If you mean a minimum age, "
            f"say “aged {age[1]} or older”."
        )
    adult = take(r"\badults?\b")
    if age or adult:
        if not (f.get("drug") or f.get("lab")):
            fail("Which lab or medication should determine when to check age?")
        f["age"] = int(age[1]) if age else 18
    freq = take(
        r"\b(?:on )?(?:at least )?(\d+) (?:distinct |different |separate )?(?:days? with qualifying results|occasions|visits|readings|tests|measurements|different days)\b|\bon (?:at least )?(\d+) (?:different |distinct |separate )?days?\b|\b(twice)\b"
    )
    if freq:
        f["readings"] = int(freq[1] or freq[2] or 2)
    window = take(
        r"\b(?:within|in|during|over) (?:the )?(?:first )?(\d+) (days?|weeks?|months?|years?)\b"
    )
    s = s.replace(" of starting ", " after starting ").replace(
        " of their first ", " after their first "
    )
    if re.search(r"_rx\s+(?:before|after|prior to|following)\s+(?:an? )?_lab", s):
        fail(
            "Place the lab first, for example HbA1c above 6% after starting metformin."
        )
    original = s
    timing = take(r"\b(after|before|following|prior to)\b")
    if timing:
        f["after"] = timing[1] in ("after", "following")
        f["before"] = not f["after"]
        if not follow:
            f["window"] = 0
    if window:
        n = int(window[1])
        if not n or not (f.get("after") or f.get("before")):
            fail("Specify a positive window before or after the first prescription.")
        unit = window[2].rstrip("s")
        f["window"] = n * {"week": 7, "year": 12}.get(unit, 1)
        f["unit"] = "months" if unit in ("month", "year") else "days"
    if (
        timing
        and not follow
        and not re.search(r"\b(after|before|following|prior to)\b[^,]*?_rx", original)
    ):
        fail("Use before or after followed by the medication name.")
    if (timing or window) and not (f.get("lab") and f.get("drug")):
        fail(
            "Timing needs both a lab and the medication whose first prescription starts the timeline."
        )

    s = re.sub(r"(\d+(?:\.\d+)?)(\s*%?) (and above|and higher|and up)", r">= \1\2", s)
    threshold = take(
        r"(?<!\w)("
        + alternatives(OPS)
        + r")\s*(-?\d+(?:\.\d+)?)\s*(%|percent\b|mg/dl\b|mmhg\b|kg\b|g/dl\b)?"
    )
    if follow and not threshold:
        threshold = take(r"^()(-?\d+(?:\.\d+)?)\s*(%|percent)?$")
    if threshold:
        if not f.get("lab"):
            fail(
                "Which lab should I compare? Use its full name or code, such as HbA1c or 4548-4."
            )
        if threshold[1]:
            f["op"] = OPS[threshold[1]]
        f["value"] = float(threshold[2])
        supplied = threshold[3]
        if supplied:
            expected = {
                label.split(" · ")[-1].lower().replace("[", "").replace("]", "")
                for k, v, label, _ in catalog
                if k == "lab" and v == f["lab"]
            }
            if supplied.replace("percent", "%") not in expected:
                fail(
                    "The unit does not match the selected lab. Check the catalog unit."
                )
    if f.get("lab") and not threshold and (not follow or f["lab"] != previous.lab):
        fail(
            "What threshold should I use for this lab? Include a comparison such as above 5.7%."
        )
    if freq and not f.get("lab"):
        fail("Specify a lab and threshold for repeated readings.")

    filler = """how many number count total of patients patient people individuals subjects those who whose with had have has ever a an the were was are is diagnosed diagnosis been taking take took prescribed received given on treated used use using started starting their first prescription dose date test result results reading measurement level levels value values elevated showed recorded measured tested for in among and also at when they can could would you please tell me give show find get i want to know taken showing out all what s there do we did that got _dx _rx _lab""".split()
    left = " ".join(t for t in s.split() if t not in filler and t != ",")
    if re.search(
        r"\b(?:prescribed|taking|took|started|given|received)\b", s
    ) and not f.get("drug"):
        fail(
            "Which medication? Include the generic name or choose one in Find a concept."
        )
    if left or not any([found, threshold, age, adult, window, timing, freq]):
        hints = search(left)[:3] if left and search else []
        message = "I could not resolve all terms. "
        if hints:
            message += (
                "Possible matches: "
                + "; ".join(dict.fromkeys(h[2] + " (" + h[3] + ")" for h in hints))
                + ". Use an exact name or code."
            )
        else:
            message += "Try “How many patients with diabetes had HbA1c above 5.7%?”"
        fail(message)
    try:
        return model(**f)
    except ValidationError:
        fail("Check the age, threshold, number of days and time window.")
