"""Ask the data: a typed question becomes a SQL query on the clean orders table.

The reader is a set of plain rules, not a language model, so it cannot make up a number. Each rule
marks the words it used. Words that no rule used are shown to the user, so a half-read question
never looks fully answered.

Optional: if LLM_API_KEY is set in the app's secrets, questions the rules cannot fully read go to a
language model that writes the SQL. That SQL is checked, shown and run the same way.
"""
import re

import pandas as pd
import requests
import streamlit as st

from dashboard import charts
from dashboard.data import BANDS, CITIES, connection, fmt

# ---------------------------------------------------------------- vocabulary
# name: (words that point to it, SQL, number format, name in the answer, is a high value good?). First match wins.
METRICS = {
    "breakeven": (r"break[- ]?even|(?=.*\bneed(s|ed)?\b)orders? (per|a|for a) (night )?store", None, "num", "orders a store needs per night to break even", None),
    "store_load": (r"orders? (per|a|for a) (night )?store( per night|[- ]night| a night)?|store load|how busy|(?=.*\b(each|every) (night )?store)(?<=how many )orders", None, "num", "orders per store per night", True),
    "per_user": (r"\b(up)?lift\b|orders? per (assigned |night )?(user|customer|person)|frequency|how often", None, "num", "orders per assigned customer", True),
    "conversion": (r"conversion|\bconvert(ed)?\b|(?=.*\btried\b)(share|percent|percentage|%|proportion)", None, "pct", "share of assigned customers with at least one order", True),
    "repeat_count": (r"(how many|number of)(?=.*(repeat|came back|come back|returning|ordered again))", None, "int", "customers with 2 or more orders", True),
    "repeat": (r"repeat|(come|came|coming) back|return(ing)? customers?|habit|loyal(ty)?|retention|order(ed)? again|re-?order(ed)?|2 or more|twice", None, "pct", "repeat rate (customers with 2 or more orders)", True),
    "stores": (r"(how many|number of) (night )?stores", "count(DISTINCT store_id)", "int", "stores that delivered orders", None),
    "packaging": (r"packaging( cost)?s?", "avg(packaging_cost)", "rs2", "packaging cost per order", False),
    "net_revenue": (r"net revenue", "avg(net_revenue)", "rs2", "net revenue per order (22% of sales plus delivery fee)", True),
    "rider": (r"(?=.*\briders?\b)\b(spend|spent|pay|paid)\b|riders? (cost|fee|pay|charge)s?|cost of (a |the )?riders?|\bcost\b(?=.*\brider)", "avg(rider_cost)", "rs2", "rider cost per order", False),
    "margin_before_store": (r"before (the )?(night )?stores?( cost)?|variable margin|(without|excluding) (the )?(night )?store( cost)?", "avg(margin_before_store)", "rs2", "margin per order before store cost", True),
    "refund_orders": (r"(how many|number of)(?=.*\brefund)|refunded orders", "count(*) FILTER (WHERE refund_gmv > 0)", "int", "refunded orders", False),
    "refund_value": (r"how much(?=.*\brefund)|refund(ed|s)? (amount|value|gmv|money)|(value|amount) of (the )?refunds?", "sum(refund_gmv)", "rs", "refunded GMV", False),
    "net_gmv": (r"net gmv|net sales|gmv (minus|after|less|net of) refunds?", "sum(gmv - refund_gmv)", "rs", "net GMV (after refunds)", True),
    "refund_rate": (r"refund(s|ed)?", "100.0 * sum(refund_gmv) / sum(gmv)", "pct2", "refund rate (refunded GMV as % of GMV)", False),
    "total_margin": (r"(total|overall|whole) (contribution )?(night |day )?(margin|profit|loss|losses)|(?=.*\b(in total|overall|altogether)\b)(earn(ed)?|los[et]|made?|profit|margin)|how much money(?=.*(los|earn|ma[dk]e|burn))|\bburn\w*|p&l|\bpnl\b", "sum(contribution_margin)", "rs", "total margin", True),
    "margin": (r"(contribution )?margins?|profit(s|able|ability)?|\bloss(es)?\b|\blos(e|es|ing|t)\b|\bearn(s|ed|ing)?\b|\bcm\b|unit economics|make money|perform(s|ing|ance)?", "avg(contribution_margin)", "rs2", "margin per order", True),
    "gmv_share": (r"(share|percent|percentage|proportion|fraction|%) of (the |our )?(gmv|sales|revenue)", "100.0 * sum(gmv) FILTER (WHERE is_night) / sum(gmv)", "pct2", "night share of GMV", None),
    "aov": (r"\baov\b|(average|avg) (order value|order size|order|basket( size)?)|order (value|size)|basket( size)?|ticket size|\bspen[dt]s?\b|spending|\b(smaller|bigger|larger)\b", "avg(gmv)", "rs2", "average order value", True),
    "gmv": (r"\bgmv\b|\bsales\b|\bsells?\b|\bsold\b|selling|revenue|turnover", "sum(gmv)", "rs", "GMV", True),
    "promised": (r"promised? (time|minutes)", "avg(promised_minutes)", "num", "average promised delivery time in minutes", False),
    "late": (r"\blate\b(?! (night|evening))|delayed|not on[- ]time", "100.0 * avg((NOT on_time)::INT)", "pct", "late rate (delivered after the promised minutes)", False),
    "on_time": (r"on[- ]?time( rate)?|punctual(ity)?", "100.0 * avg(on_time::INT)", "pct", "on-time rate", True),
    "minutes": (r"\bminutes\b|how (fast|long|quick(ly)?)|delivery time|speed|\bslow(er|est)?\b|\bfast(er|est)?\b|quick(er|est)?", "avg(delivered_minutes)", "num", "average delivery time in minutes", False),
    "discount": (r"discounts?", "avg(discount)", "rs2", "average discount per order", None),
    "promo_share": (r"(share|percent|percentage|%|proportion)(?=.*(promo|coupon))|(promo|coupon)( codes?)? (use|usage|rate|share)", "100.0 * avg((promo_code IS NOT NULL)::INT)", "pct", "share of orders with a promo code", None),
    "fee": (r"delivery fees?|\bfees?\b", "avg(delivery_fee)", "rs2", "average delivery fee paid", None),
    "night_share": (r"night share|(share|percent|percentage|proportion|fraction|%)(?=.*\bnight)", "100.0 * avg(is_night::INT)", "pct2", "share of orders placed at night", None),
    "customers": (r"(how many|number of|unique|distinct|active) (more )?(night |day )?(customers?|users?|people|buyers?)|more (night |day )?customers", "count(DISTINCT customer_id)", "int", "customers who ordered", True),
    "orders": (r"\borders?\b|deliver(y|ies)|volume|demand|\bbus(y|ier|iest)\b|quiet(er|est)?|\bpeak\b", "count(*)", "int", "orders", True),
}
SUPER = r"highest|lowest|best|worst|most|least|top|bottom|busiest|quietest|biggest|largest|smallest"
ASK = r"by|per|list(?: the)?|each|every|which|what|across|all|for each|\d+|" + SUPER
def noun(words):                       # "by city", "which city", "top 3 cities", "highest margin city"
    return rf"\b(?:{ASK})(?: (?:one|two|three|four|five|\d+))? (?:night |day )?(?:{words})\b|\b(?:{SUPER})(?: \w+){{1,2}} (?:{words})\b"
DIMENSIONS = {   # name: (words, SQL, column title). Order matters: "hour band" before "hour".
    "weekday": (r"(by |which |what |per |each )?(weekday|days? of (the )?week)s?", "dayname(order_date)", "Weekday"),
    "band": (r"(by |per |each |which )?(hour bands?|time of (the )?day|part of (the )?day|time slots?)", "hour_band", "Hour band"),
    "store": (noun("stores?") + r"|store[- ]wise", "store_id", "Store"),
    "hour": (noun("hours?") + r"|what time|when (?:do|does|are|is)|hourly|hour[- ]wise|hour of (the )?day", "hour_ist", "Hour"),
    "month": (noun("months?") + r"|monthly|month (by|on) month", "strftime(order_date, '%Y-%m')", "Month"),
    "week": (rf"\b(?:by|per|each|every|which|what|across|{SUPER})(?: night| day)? weeks?\b(?! \d)|weekly|week (by|on|over) week|week[- ]wise|over the weeks|trends?|over time", "week_no", "Week"),
    "date": (rf"\b(?:by|per|each|every|which|what|best|worst|busiest|quietest|top(?: \d+)?|\d+) (?:dates?|days?|nights?)\b(?! (?:order|customer|store|aov|margin|gmv|repeat|refund|on|of|share))|daily|day[- ]wise", "order_date", "Date"),
    "city": (noun("city|cities") + r"|city[- ]wise|\bcities\b", "city", "City"),
}
COLUMNS = {k: (v[1], v[2]) for k, v in DIMENSIONS.items()} | {
    "part": ("CASE WHEN is_night THEN 'Night' ELSE 'Day' END", "Part of day"),
    "group": ("experiment_group", "Group"),
    "period": ("CASE WHEN since_launch THEN 'After launch' ELSE 'Before launch' END", "Period")}
CITY_WORDS = {"Bengaluru": "bengaluru|bangalore|banglore|blr", "Mumbai": "mumbai|bombay", "Gurugram": "gurugram|gurgaon|ggn", "Hyderabad": "hyderabad|hyd"}
NUMBERS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten".split())}
MONTHS = {"aug": 8, "sep": 9, "oct": 10, "nov": 11}
MONTH = r"(aug|sep|oct|nov)(?:ust|t(?:ember)?|tember|ober|ember)?"
# words that carry no meaning of their own here
FILLER = set("""a about after all am an and any are as at be been being but by can come could customer customers day's deliver delivered deliveries delivery did do does done each every find for from
get gets getting give given go goes got had has have having how i if in into is it its just last let like list look made make many me much my no of on one only or order ordered orders our out over
people per place placed please s see shall show since so some take takes tell than that the their them then there these they this those to under up us use used user users using was we were what
what's when where which while who whole will with would you your zippto compare compared comparison against between versus vs during launch number count value rate data nights""".split())
ALSO = {   # extra words that belong to a measure once it is chosen
    "refund_orders": r"refunds?|refunded", "refund_value": r"refunds?|refunded", "margin_before_store": r"margins?|profit|contribution|earn", "margin": r"money|making|positive|negative",
    "total_margin": r"margins?|profit|lost|lose|earn(ed)?|burn(ed)?", "stores": r"open|active|running", "minutes": r"riders?|delivery", "rider": r"riders?|fees?|pay", "repeat": r"rate|times",
    "store_load": r"stores?|busy", "breakeven": r"orders?|stores?|points?|needs?|needed|night", "repeat_count": r"repeat|came|come|back|returning|again", "promo_share": r"codes?", "gmv_share": r"nights?", "conversion": r"nights?|tried"}
EXAMPLES = ["Which city loses the most per night order?", "Night vs day AOV", "On-time rate at night by city", "How many night orders per customer did free delivery get against control?",
            "Margin per order by hour", "Top 3 night stores by margin", "Night orders in Mumbai in week 12", "What is the night repeat rate?"]


# ---------------------------------------------------------------- reading a question
SPLITS = "city|store|week|hour|month|date|day|weekday|group|hour band"


class Reader:
    """Holds the question and remembers which characters some rule has used."""

    def __init__(self, text):
        t = re.sub(r"[?!,;:\"“”()₹]", " ", text.lower().replace("’", "'").replace("'s", " "))
        t = re.sub(r"\s+", " ", t).strip()
        self.q = re.sub(rf"\b(by|per|each) ({SPLITS}) (?:and|&) ({SPLITS})\b", r"\1 \2 by \3", t)      # "by city and week"
        self.used = [False] * len(self.q)

    def hit(self, pattern):
        found = list(re.finditer(pattern, self.q))
        for m in found:
            self.used[m.start():m.end()] = [True] * (m.end() - m.start())
        return found[0] if found else None

    def left_over(self):
        words = [m for m in re.finditer(r"[a-z']{2,}|\d+|%", self.q) if not all(self.used[m.start():m.end()])]
        return [w for w in dict.fromkeys(m[0] for m in words) if w not in FILLER]


def number(text):
    return NUMBERS.get(text) or int(text)


def read_question(text):
    """Question -> spec (what to measure, how to split it, which orders). None if no measure is found."""
    r = Reader(text)
    metric = next((name for name, m in METRICS.items() if re.search(m[0], r.q)), None)
    if metric is None:
        return None
    r.hit(METRICS[metric][0])
    r.hit(rf"\b({ALSO.get(metric, 'rate')})\b")
    kind = METRICS[metric][2]
    if kind.startswith("pct"):
        r.hit(r"\b(share|percent|percentage|proportion|fraction)\b|%")
    if metric in ("orders", "gmv", "net_gmv", "total_margin", "refund_value", "customers", "refund_orders"):
        r.hit(r"\b(in )?total\b|\boverall\b|\baltogether\b|\bmoney\b")
    else:
        r.hit(r"\b(average|avg|mean|typical|usual|cost)\b")
    spec = dict(metric=metric, by=[], where=[], notes=[], sort=None, limit=None)

    def keep(condition, note):
        spec["where"].append(condition)
        spec["notes"].append(note)

    def split_by(name, first=True):
        spec["by"] = [name] + [b for b in spec["by"] if b != name] if first else spec["by"] + [name]

    # --- cities and stores: one is a filter, two or more is a comparison
    cities = [c for c, words in CITY_WORDS.items() if r.hit(rf"\b({words})\b")]
    stores = re.findall(r"\bs(?:ben|mum|gur|hyd)\d\d\b", r.q)
    r.hit(r"\b(store )?s(?:ben|mum|gur|hyd)\d\d\b")
    # --- what to split by
    for name, (words, _, _) in DIMENSIONS.items():
        if name == "hour" and "band" in spec["by"] or name in ("week", "date") and "weekday" in spec["by"]:
            continue
        if metric in ("store_load", "breakeven", "margin_before_store") and name in ("store", "date") and not re.search(r"\b(by|each|every|which|what|top|best|worst|busiest)\b (night )?(store|date|day|night)", r.q):
            continue
        if r.hit(words):
            split_by(name, first=False)
    if cities:
        keep("city IN (" + ", ".join(f"'{c}'" for c in cities) + ")", " and ".join(cities))
        spec["by"] = [b for b in spec["by"] if b != "city"]
        if len(cities) > 1:
            split_by("city")
    if stores:
        keep("store_id IN (" + ", ".join(f"'{s.upper()}'" for s in stores) + ")", " and ".join(s.upper() for s in stores))
        spec["by"] = [b for b in spec["by"] if b != "store"]
        if len(stores) > 1:
            split_by("store")

    # --- hours of the day
    clock = r"(\d{1,2}) ?(am|pm)?|midnight|noon"
    span = re.search(rf"(?:between|from)? ?\b({clock}) ?(?:to|and|-|until|till) ?((\d{{1,2}}) ?(am|pm)|midnight|noon)\b", r.q)
    timed = span and re.search(r"am|pm|midnight|noon", span[0]) and not re.search(r"week", span[0])

    def hour(word, half, end=False):
        if word.startswith("midnight"):
            return 24 if end else 0
        if word.startswith("noon"):
            return 12
        n, own = re.match(r"(\d{1,2}) ?(am|pm)?", word).groups()
        return int(n) % 12 + (12 if (own or half) == "pm" else 0)
    if timed:
        r.hit(re.escape(span[0].strip()))
        lo, hi = hour(span[1], span[6]), hour(span[4], span[6], end=True)
        keep(f"hour_ist >= {lo} AND hour_ist < {hi}", f"{lo:02d}:00 to {hi:02d}:00")
    else:
        one = re.search(r"\b(?:at |around |the )?(\d{1,2}) ?(am|pm)\b", r.q)
        if one:
            r.hit(re.escape(one[0]))
            h = hour(one[1] + one[2], one[2])
            keep(f"hour_ist = {h}", f"{h:02d}:00 to {h:02d}:59")

    # --- night, day, or parts of the day
    night = bool(r.hit(r"\b(after )?midnight\b|\b(late )?nights?\b")) and not (timed and "midnight" in span[0] and not re.search(r"\bnights?\b", r.q))
    night = night or metric in ("store_load", "breakeven") or metric == "per_user" and "lift" in r.q
    day = bool(r.hit(r"\b(day ?time|days?)\b")) and not ({"date", "weekday", "band"} & set(spec["by"])) or bool(re.search(r"\b(day orders|day customers|the day|daytime)\b", re.sub(r"(of|time of|part of) the day", "", r.q)))
    bands = [b for word, b in [(r"\bmornings?\b", BANDS[1]), (r"\bmidday\b|\blunch(time)?\b", BANDS[2]), (r"\bafternoons?\b", BANDS[3]), (r"(?<!late )\bevenings?\b", BANDS[4]), (r"\blate evenings?\b", BANDS[5])] if r.hit(word)]
    if metric in ("night_share", "gmv_share"):
        night = day = False
    if bands:
        bands = ([BANDS[0]] if night else []) + bands
        keep("hour_band IN (" + ", ".join(f"'{b}'" for b in bands) + ")", " and ".join(b[6:].lower() for b in bands))
        if len(bands) > 1:
            split_by("band")
    elif night and day:
        split_by("part")
    elif night:
        softer = None if spec["by"] or re.search(r"free|control|group|week \d|\bmonth", r.q) else r.hit(r"\b(slow|fast|high|low|quick|short|long|bigg|small)er\b|\b(better|worse|more|less|fewer)\b")
        split_by("part") if softer else keep("is_night", "night orders")
    elif day:
        keep("NOT is_night", "day orders")
    if r.hit(r"\bweekends?\b"):
        keep("dayofweek(order_date) IN (0, 6)", "Saturdays and Sundays")

    # --- the experiment
    free = bool(r.hit(r"\bfree([- ]delivery)?( group| customers| users)?\b|\btreatment( group)?\b"))
    control = bool(r.hit(r"\bcontrol( group| customers| users)?\b|\bpaying (group|customers|users)\b|\b(who )?(paid|pay|charged) (the |a |for )?(₹? ?25 )?(delivery )?(fee|delivery)\b"))
    both = bool(r.hit(r"\b(which|by|each|both|per|the two)( experiment)? groups?\b|\bexperiment( groups?)?\b|\ba/b\b|\bgroups\b"))
    if both or free and control or metric == "per_user" and "lift" in r.q or free and r.hit(
            r"\b(effect|impact|affect|chang|differ|increas|rais|reduc|hurt|help|boost|work|bring|brought)\w*\b|\b(better|worse|more|less|fewer|higher|lower|bigger|smaller)\b"):
        split_by("group")
    elif free or control:
        keep(f"experiment_group = '{'free_delivery' if free else 'control'}'", "free-delivery group" if free else "control group")
    if "group" in spec["by"]:                              # the groups differ in size, so compare rates per assigned customer
        spec["metric"] = metric = {"orders": "per_user", "customers": "conversion"}.get(metric, metric)

    # --- promo codes
    code = r.hit(r"\b(save15|night15)\b")
    if code:
        keep(f"promo_code = '{code[1].upper()}'", f"promo code {code[1].upper()}")
    elif metric != "promo_share":
        if r.hit(r"\b(without|no) (a )?(promo|coupon)( codes?)?\b"):
            keep("promo_code IS NULL", "without a promo code")
        elif r.hit(r"\b(with |using |used )?(a )?(promo|coupon)( codes?)?\b"):
            keep("promo_code IS NOT NULL", "with a promo code")
    else:
        r.hit(r"\b(promo|coupon)( codes?)?\b")

    # --- dates and weeks
    days = [(int(a), MONTHS[b]) for a, b in re.findall(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?(?: of)? {MONTH}\b", r.q)]
    days = days or [(int(a), MONTHS[b]) for b, a in re.findall(rf"\b{MONTH} (\d{{1,2}})(?:st|nd|rd|th)?\b", r.q)] or [(int(a), int(b)) for b, a in re.findall(r"\b2026-(\d\d)-(\d\d)\b", r.q)]
    r.hit(rf"\b\d{{1,2}}(?:st|nd|rd|th)?(?: of)? {MONTH}\b|\b{MONTH} \d{{1,2}}(?:st|nd|rd|th)?\b|\b2026-\d\d-\d\d\b")
    months = [] if days else [m for m in MONTHS if re.search(rf"\b{m}(?:ust|t(?:ember)?|tember|ober|ember)?\b", r.q)]
    r.hit(rf"\b{MONTH}\b")
    weeks = r.hit(r"\bweeks? \d{1,2}(?: ?(?:to|-|and|through|until|till|vs|versus|against|with)? ?(?:weeks? )?\d{1,2})*\b(?! ?(?:am|pm))")
    last, first = r.hit(r"\b(?:last|latest|final|past) (?:(\w+) )?weeks?\b"), r.hit(r"\bfirst (?:(\w+) )?weeks?\b|\blaunch week\b")
    if days:
        keep("order_date IN (" + ", ".join(f"DATE '2026-{m:02d}-{d:02d}'" for d, m in days) + ")", " and ".join(f"{d} {'Aug Sep Oct Nov'.split()[m - 8]}" for d, m in days) + " 2026")
        if len(days) > 1:
            split_by("date")
    elif months:
        keep(f"month(order_date) IN ({', '.join(str(MONTHS[m]) for m in months)})", " and ".join(m.capitalize() for m in months) + " 2026")
        if len(months) > 1:
            split_by("month")
    elif weeks:
        n = [int(x) for x in re.findall(r"\d+", weeks[0])]
        if len(n) == 2 and re.search(r"to|-|through|until|till", weeks[0]):
            keep(f"week_no BETWEEN {n[0]} AND {n[1]}", f"weeks {n[0]} to {n[1]}")
        else:
            keep(f"week_no IN ({', '.join(map(str, n))})", " and ".join(f"week {x}" for x in n))
            spec["by"] = [b for b in spec["by"] if b != "week"]
            if len(n) > 1:
                split_by("week")
    elif first and last and not first[1] and not last[1]:
        keep("week_no IN (9, 16)", "week 9 (launch) and week 16 (latest)")
        split_by("week")
    elif last:
        n = number(last[1]) if last[1] else 1
        keep(f"week_no > {16 - n}", f"last {n} weeks" if n > 1 else "last week (week 16)")
    elif first:
        n = number(first[1]) if first[1] else 1
        keep(f"week_no BETWEEN 9 AND {8 + n}", f"first {n} weeks since launch" if n > 1 else "launch week (week 9)")
    elif r.hit(r"before and after( the)?( launch)?|before vs after") or re.search(r"\b(after|since) (the )?launch\b", r.q) and r.hit(r"\b(fall|fell|rise|rose|grow|grew|grown|drop|chang|increas|decreas)\w*\b"):
        r.hit(r"\b(after|since) (the )?launch\b|\blaunch\b")
        spec["notes"].append("8 weeks before and 8 weeks after launch")
        split_by("period")
    elif r.hit(r"before (the )?(night )?launch|pre[- ]launch|before nights"):
        keep("NOT since_launch", "before launch (weeks 1 to 8)")
    elif r.hit(r"\ball (16|sixteen) weeks\b|\ball time\b|\bwhole period\b|\bentire\b( period)?|\bsince (the )?(start|beginning)\b|\bfull period\b"):
        spec["notes"].append("all 16 weeks")
    else:
        r.hit(r"\bsince (the )?launch\b|\bafter (the )?launch\b")
        keep("since_launch", "since launch (weeks 9 to 16)")

    if {"Week", "Month", "Date", "Period"} & {COLUMNS[b][1] for b in spec["by"]}:
        r.hit(r"\b(chang|mov|develop|evolv)\w*\b")
    # --- best, worst, top n
    good = METRICS[metric][4]
    n = r.hit(r"\b(?:top|bottom|best|worst|highest|lowest) (\d+|one|two|three|four|five|ten)\b")
    spec["limit"] = number(n[1]) if n else None
    losing = metric in ("margin", "total_margin", "margin_before_store") and re.search(r"\blos|negative|burn", r.q)
    bad_word, low_word = r.hit(r"\b(worst|bottom|worse)\b"), r.hit(r"\b(lowest|lower|least|fewest|smallest|quietest|minimum|cheapest)\b")
    high_word = r.hit(r"\b(highest|higher|most|biggest|largest|busiest|peak|maximum|more|slowest|rank(ed|ing)?|negative)\b")
    good_word = r.hit(r"\b(best|better|top|fastest)\b")
    if spec["by"]:
        if bad_word:
            spec["sort"] = "ASC" if good is not False else "DESC"
        elif low_word:
            spec["sort"] = "DESC" if losing else "ASC"
        elif high_word:
            spec["sort"] = "ASC" if losing else "DESC"
        elif good_word:
            spec["sort"] = "ASC" if good is False else "DESC"
    spec["by"] = spec["by"][:2]
    spec["lead"] = bool(spec["sort"] and spec["limit"] is None and re.search(rf"\b(which|what|who|{SUPER})\b", r.q) and not re.search(r"\brank", r.q))
    spec["unused"] = r.left_over()
    return spec


# ---------------------------------------------------------------- spec to SQL
def build_sql(spec):
    dims = [COLUMNS[b] for b in spec["by"]]
    lead = "".join(f'{sql} AS "{title}", ' for sql, title in dims)
    names = "".join(f'"{title}", ' for _, title in dims)
    clause = "\nWHERE " + " AND ".join(spec["where"]) if spec["where"] else ""
    metric, sort = spec["metric"], spec["sort"]
    in_time = {"Week", "Hour", "Date", "Hour band", "Month"} & {title for _, title in dims}
    order = "" if not dims else f"\nORDER BY value {sort}" if sort else "\nORDER BY ALL" if in_time else "\nORDER BY value DESC"
    tail = order + (f"\nLIMIT {spec['limit']}" if spec["limit"] and dims else "")
    if metric in ("repeat", "repeat_count"):
        value = "100.0 * avg((n >= 2)::INT)" if metric == "repeat" else "count(*) FILTER (WHERE n >= 2)"
        return f"SELECT {names}{value} AS value, count(*) AS customers\nFROM (SELECT {lead}customer_id, count(*) AS n FROM orders{clause}\n      GROUP BY ALL)\nGROUP BY ALL{tail}"
    if metric in ("per_user", "conversion"):          # divide by everyone assigned, not only by those who ordered
        people = [w for w in spec["where"] if w.startswith(("city", "experiment_group"))]
        shared = [(sql, title) for sql, title in dims if sql in ("city", "experiment_group")]
        who = "SELECT " + "".join(f'{sql} AS "{title}", ' for sql, title in shared) + "count(*) AS customers FROM customers" + (" WHERE " + " AND ".join(people) if people else "") + " GROUP BY ALL"
        join = "JOIN people USING (" + ", ".join(f'"{title}"' for _, title in shared) + ")" if shared else "CROSS JOIN people"
        top = "100.0 * count(DISTINCT customer_id)" if metric == "conversion" else "count(*)"
        return f"WITH people AS ({who}),\nplaced AS (SELECT {lead}{top} AS total FROM orders{clause}\n           GROUP BY ALL)\nSELECT {names}total / customers::DOUBLE AS value, customers\nFROM placed {join}{tail}"
    value = {"store_load": "count(*) / count(DISTINCT (store_id, order_date))::DOUBLE", "breakeven": "2300 / avg(margin_before_store)"}.get(metric) or METRICS[metric][1]
    return f"SELECT {lead}{value} AS value, count(*) AS orders\nFROM orders{clause}\nGROUP BY ALL{tail}"


# ---------------------------------------------------------------- result to words
def show(value, kind):
    if kind == "pct2":
        return f"{value:.2f}%"
    if kind == "num":
        return f"{value:.3f}" if abs(value) < 2 else f"{value:.1f}"
    return fmt(value, kind)


def pretty(v, title):
    if title == "Hour":
        return f"{int(v):02d}:00"
    if title == "Date":
        return pd.Timestamp(v).strftime("%a %d %b")
    if title == "Month":
        return pd.Timestamp(f"{v}-01").strftime("%B")
    if title == "Hour band":
        return v[6:]
    return {"free_delivery": "Free delivery", "control": "Control"}.get(v, f"Week {v}" if title == "Week" else str(v))


def answer(df, spec):
    """One plain sentence from the result, then how the question was read."""
    _, _, kind, name, _ = METRICS[spec["metric"]]
    title, scope = name[0].upper() + name[1:], ", ".join(spec["notes"])
    if df.empty or df["value"].isna().all():
        return f"There are no orders for that ({scope}). Nights only started in week 9."
    dims = [c for c in df.columns if c not in ("value", "orders", "customers")]
    rows, label = df.to_dict("records"), lambda r: ", ".join(pretty(r[d], d) for d in dims)
    values = {label(r): r["value"] for r in rows}
    if not dims:
        text = f"{title}: **{show(rows[0]['value'], kind)}**"
    elif dims == ["Group"] and len(rows) == 2:
        f, c = values["Free delivery"], values["Control"]
        gap = f"{100 * (f / c - 1):+.1f}%" if f > 0 and c > 0 else show(f - c, kind)
        text = f"{title}: free delivery **{show(f, kind)}**, control **{show(c, kind)}**. Difference: **{gap}**"
    elif spec["lead"]:
        text = f"**{label(rows[0])}**, at **{show(rows[0]['value'], kind)}** ({name})."
    elif len(rows) <= 4:
        text = f"{title}: " + ", ".join(f"{k} **{show(v, kind)}**" for k, v in values.items())
    else:
        lo, hi = min(values, key=values.get), max(values, key=values.get)
        text = f"{title} runs from **{show(values[lo], kind)}** ({lo}) to **{show(values[hi], kind)}** ({hi})."
    text += f"\n\n*Read as: {name}, {scope}.*"
    if spec["unused"]:
        text += f"\n\n:orange[I did not use: {', '.join(spec['unused'])}. Check that this is what you meant.]"
    return text


# ---------------------------------------------------------------- optional language model
SCHEMA = """Table orders (one row per clean delivered order, times in IST): order_id, customer_id, store_id, city ('Bengaluru','Mumbai','Gurugram','Hyderabad'),
ts_ist TIMESTAMP, order_date DATE, hour_ist INT, hour_band, is_night BOOLEAN (00:00 to 03:59), since_launch BOOLEAN (from 2026-09-28), week_no INT 1 to 16 (launch = 9),
experiment_group ('free_delivery','control'), gmv, discount, delivery_fee, promo_code, refund_gmv, promised_minutes, delivered_minutes, on_time BOOLEAN,
net_revenue, rider_cost, packaging_cost, store_cost, margin_before_store, contribution_margin (all rupees per order).
Table customers (everyone assigned to the experiment): customer_id, city, experiment_group, tenure_days. Table stores: store_id, city, night_enabled."""
BLOCKED = r"\b(insert|update|delete|create|drop|alter|copy|attach|detach|install|load|pragma|set|call|export|import|read_\w+|glob|getenv)\b"


def secret(name, default=None):
    try:
        return st.secrets.get(name, default)
    except Exception:      # no secrets file at all
        return default


def is_safe(sql):
    """Only a single read-only SELECT is ever run. The database also has file and network access switched off."""
    body = sql.strip().rstrip(";")
    return ";" not in body and bool(re.match(r"(select|with)\b", body, re.I)) and not re.search(BLOCKED, body, re.I)


def model_sql(question):
    """Ask any OpenAI-style chat endpoint for one SQL query. Needs LLM_API_KEY, LLM_BASE_URL and LLM_MODEL in secrets."""
    r = requests.post(secret("LLM_BASE_URL").rstrip("/") + "/chat/completions", timeout=30, headers={"Authorization": f"Bearer {secret('LLM_API_KEY')}"},
                      json={"model": secret("LLM_MODEL"), "messages": [
                          {"role": "system", "content": "Write one DuckDB SELECT that answers the question. Reply with SQL only. Use since_launch unless the question says otherwise.\n" + SCHEMA},
                          {"role": "user", "content": question}]})
    r.raise_for_status()
    return re.sub(r"^```\w*\n?|```$", "", r.json()["choices"][0]["message"]["content"].strip()).strip()


# ---------------------------------------------------------------- one question in, one reply out
def run(sql):
    return connection().cursor().execute(sql).df()


def reply(question):
    plain = lambda text, sql=None: dict(text=text, sql=sql, table=None, spec=None)
    if re.search(r"\b(delete|remove|drop table|update|insert|edit)\b", question, re.I):
        return plain("This chat can only read the data. It cannot change it.")
    if re.search(r"cancel|\btest orders?\b|duplicate", question, re.I):
        return plain("This chat only holds clean, delivered orders. Counts of cancelled, test and duplicate rows are on the **Answers and checks** page.")
    spec = read_question(question)
    if secret("LLM_API_KEY") and (spec is None or spec["unused"]):
        try:
            sql = model_sql(question)
            if not is_safe(sql):
                return plain("The model wrote something other than a single read-only query, so it was not run.", sql)
            return dict(text="Written by a language model. Read the SQL before you use this number.", sql=sql, table=run(sql).head(200), spec=None)
        except Exception as e:
            if spec is None:
                return plain(f"The language model could not answer that ({type(e).__name__}). Try one of the examples.")
    if spec is None:
        return plain("I could not find a measure in that question. Ask about orders, GMV, AOV, margin, refunds, on-time, delivery time, repeat rate or customers, "
                     "and add a city, store, hour, week, night or day, or experiment group.")
    sql = build_sql(spec)
    df = run(sql)
    return dict(text=answer(df, spec), sql=sql, table=df, spec=spec)


# ---------------------------------------------------------------- the page
def draw(r, key):
    st.markdown(r["text"].replace("$", "\\$"))
    df, spec, table = r["table"], r["spec"], None
    if df is not None and spec and len(df) > 1:
        kind, name = METRICS[spec["metric"]][2], METRICS[spec["metric"]][3]
        dims = [c for c in df.columns if c not in ("value", "orders", "customers")]
        shown = df.copy()
        for d in dims:
            shown[d] = [pretty(v, d) for v in df[d]]
        heading = name[0].upper() + name[1:]
        table = shown.rename(columns={"value": heading, "orders": "Orders in this row", "customers": "Customers"})
        table = table.style.format({heading: lambda v: show(v, kind), "Orders in this row": "{:,.0f}", "Customers": "{:,.0f}"}, na_rep="", subset=[c for c in table if c not in dims])
        if len(dims) == 1:
            st.plotly_chart(answer_chart(shown, dims[0], kind), config=charts.CONFIG, theme=None, key=key)
        else:
            st.dataframe(table, hide_index=True)
            table = None
    elif df is not None and not spec:
        st.dataframe(df, hide_index=True)
    if r["sql"]:
        with st.expander("Table and SQL behind this answer" if table is not None else "SQL behind this answer"):
            if table is not None:
                st.dataframe(table, hide_index=True)
            st.code(r["sql"], language="sql")


def answer_chart(df, dim, kind):
    text = [show(v, kind) for v in df["value"]]
    fig = charts.base(height=280, legend=False)
    fig.add_bar(x=df[dim], y=df["value"], marker=dict(color=charts.NIGHT, cornerradius=4), text=text if len(df) <= 16 else None, textposition="outside",
                textfont=dict(color=charts.INK), cliponaxis=False, customdata=text, hovertemplate="%{x}<br><b>%{customdata}</b><extra></extra>")
    fig.update_layout(bargap=0.55 if len(df) < 6 else 0.35)
    fig.update_xaxes(type="category")
    lo, hi = min(0, df["value"].min()), max(0, df["value"].max())
    fig.update_yaxes(range=[lo - 0.15 * (hi - lo) if lo < 0 else 0, hi + 0.15 * (hi - lo)], **charts.rupee_ticks(lo, hi, kind.replace("pct2", "pct")))
    return fig


def page():
    st.html("<div class='zp-say'>Type a question about the orders. You get the answer, a chart and the SQL behind it. If a word was not understood, it says so.</div>")
    log = st.session_state.setdefault("chat", [])
    picked = st.pills("Try one", EXAMPLES, key="example", label_visibility="collapsed")
    typed = st.chat_input("For example: margin per order by store in Mumbai at night")
    if picked and picked != st.session_state.get("last_example"):
        st.session_state.last_example = picked
        typed = typed or picked
    if typed:
        log.append((typed, reply(typed)))
    for i, (question, r) in enumerate(log):
        with st.chat_message("user", avatar=":material/person:"):
            st.markdown(question)
        with st.chat_message("assistant", avatar=":material/nights_stay:"):
            draw(r, f"chat_{i}")
