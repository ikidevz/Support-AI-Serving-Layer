"""Step 1 of truth -> render -> corrupt (blueprint 7.3): topics, products, articles with versions and scenarios,
customers, agents, tickets with topic labels, messages, the relevance map and the evaluation set."""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta

import polars as pl

from ..settings import Settings, profile, rng
from . import fields as F
from .topic_bank import Topic, load_bank, tag_map

PRODUCTS = {"orbit_web": "web", "orbit_mobile": "mobile", "orbit_api": "api"}
RELEASES = ["1.0", "2.0", "2.5", "3.0", "3.5", "4.0", "4.5", "5.0"]
OLD_UI = [("Settings", "Preferences"), ("admin console", "admin panel"), ("billing page", "billing tab"),
          ("sign-in page", "login page")]
GREETINGS = ["Hi,", "Hello team,", ""]
CLOSINGS = ["Thanks", "Thank you", ""]
BILLING = {"Billing"}


def products_for(t: Topic) -> list[str]:
    if t.area == "Mobile":
        return ["orbit_mobile"]
    if t.area == "Integrations":
        return ["orbit_api"]
    return ["orbit_web", "orbit_mobile"] if t.area in {"Accounts", "Billing", "Security"} else ["orbit_web"]


def topic_weights(topics: list[Topic]) -> list[float]:
    w = [1 / (i + 1) ** 0.7 for i in range(len(topics))]
    s = sum(w)
    return [x / s for x in w]


def make_releases(s: Settings) -> list[dict]:
    out = []
    for p in PRODUCTS:
        r = rng(s.seed, "release", p)
        # 8 releases spread over the 18 months (548 days) before start_date, strictly increasing
        for i, v in enumerate(RELEASES):
            days_before = int(548 - (548 / 8) * i - r.randint(0, 20))
            out.append({"release_id": f"{p}-{v}", "product_id": p, "version": v,
                        "released_on": (s.start_date - timedelta(days=days_before)).isoformat()})
    return out


def nearest_release(releases: list[dict], product: str, on: date) -> str:
    rel = [r for r in releases if r["product_id"] == product]
    best = rel[0]["version"]
    for r in rel:
        if date.fromisoformat(r["released_on"]) <= on:
            best = r["version"]
    return best


def make_articles(s: Settings, topics: list[Topic], releases: list[dict]) -> tuple[list[dict], list[dict]]:
    n_scen = profile(s)["scenarios"]
    tagmap = {}
    for tg, tid in tag_map(topics):
        tagmap.setdefault(tid, []).append(tg)
    articles, versions = [], []
    aid = 0
    for t in topics:
        for product in products_for(t):
            for si in range(n_scen):
                aid += 1
                r = rng(s.seed, "article", aid)
                sc = F.scenario(r, mobile=(product == "orbit_mobile"), web=(product == "orbit_web"))
                nver = r.choices([1, 2, 3, 4], weights=[10, 20, 40, 30])[0]
                v1_days = r.randint(180, 540)
                published = s.start_date - timedelta(days=v1_days)
                title = f"{t.title} ({sc['operating_system'].split()[0]}, error {sc['error_code']})"
                articles.append({"article_id": aid, "product": product, "topic_id": t.id, "tags": tagmap[t.id],
                                 "created_on": published.isoformat(), "scenario": sc, "title": title,
                                 "n_versions": nver})
                dates = [published]
                for _ in range(nver - 1):
                    dates.append(min(dates[-1] + timedelta(days=r.randint(20, 120)), s.start_date - timedelta(days=2)))
                for vi, pub in enumerate(dates, start=1):
                    from_rel = nearest_release(releases, product, pub)
                    versions.append({"article_id": aid, "version": vi, "title": title, "published_on": pub,
                                     "applies_from_release": from_rel, "scenario": sc, "topic_id": t.id,
                                     "product": product, "n_versions": nver})
    # applicability: version n ends where n+1 begins; status/deprecated_on; D-D06 stale-published applied later by render
    by_art: dict[int, list[dict]] = {}
    for v in versions:
        by_art.setdefault(v["article_id"], []).append(v)
    for aid_, vs in by_art.items():
        vs.sort(key=lambda x: x["version"])
        for i, v in enumerate(vs):
            nxt = vs[i + 1] if i + 1 < len(vs) else None
            v["applies_to_release"] = nxt["applies_from_release"] if nxt else None
            v["deprecated_on"] = nxt["published_on"] if nxt else None
            v["status"] = "deprecated" if nxt else "published"
    topics_by_id = {t.id: t for t in topics}
    for v in versions:
        v["body"] = render_article_body(v, topics_by_id[v["topic_id"]])
    return articles, versions


def render_article_body(v: dict, t: Topic) -> str:
    """Template of 7.2.3: Title / Summary / Applies to / Symptoms / Steps / Notes."""
    r = rng(0, "body", v["article_id"], v["version"])
    sc = v["scenario"]
    steps = list(t.steps)
    # deprecated versions differ by older UI labels (more replacements for older versions)
    age = v["n_versions"] - v["version"]
    for old_new in OLD_UI[: min(age, len(OLD_UI))]:
        steps = [x.replace(old_new[0], old_new[1]) for x in steps]
    phr = list(t.article)
    r.shuffle(phr)
    apply_to = v["applies_to_release"] or "current"
    lines = [f"# {v['title']}", "",
             "## Summary", phr[0], "",
             "## Applies to", f"Product: {v['product']}. Versions: {v['applies_from_release']} to {apply_to}. "
             f"Operating system: {sc['operating_system']}.", "",
             "## Symptoms", f"{phr[1]} {phr[2]} Users may see \"{sc['error_message']}\" (HTTP {sc['http_status']}).", "",
             "## Steps"]
    lines += [f"{i}. {x}" for i, x in enumerate(steps, 1)]
    lines += ["", "## Notes", " ".join(r.sample(F.NOTES, r.randint(1, 2)))]
    return "\n".join(lines)


def pick_pii_sentence(r, topic: Topic, cust: dict) -> tuple[str, str | None]:
    kind = r.choices(["email", "phone", "card", "other"], weights=[40, 35, 15 if topic.area in BILLING else 0, 10])[0]
    if kind == "email":
        return f"You can reach me at {cust['email_address']}.", "email"
    if kind == "phone":
        return f"My phone number is {cust['phone']}.", "phone"
    if kind == "card":
        return f"The card I used is {F.luhn_card(r)}.", "card"
    return f"My social security number is {F.ssn(r)}.", "ssn"


def make_people(s: Settings) -> tuple[list[dict], list[dict]]:
    p = profile(s)
    customers, agents = [], []
    for cid in range(1, p["customers"] + 1):
        r = rng(s.seed, "customer", cid)
        fn, ln = F.person(r)
        customers.append({"customer_id": cid, "first_name": fn, "last_name": ln,
                          "email_address": F.email(r, fn, ln), "phone": F.phone(r),
                          "plan_tier": r.choices(["free", "pro", "business"], weights=[50, 35, 15])[0],
                          "created_at": datetime.combine(s.start_date - timedelta(days=r.randint(40, 900)),
                                                         datetime.min.time())})
    for aid in range(1, p["agents"] + 1):
        r = rng(s.seed, "agent", aid)
        fn, ln = F.person(r)
        agents.append({"agent_id": aid, "full_name": f"{fn} {ln}", "username": f"{fn.lower()}.{ln.lower()}{aid}",
                       "email_address": f"{fn.lower()}.{ln.lower()}{aid}@support.example.com",
                       "team": r.choice(["tier1", "tier2"])})
    return customers, agents


def make_tickets(s: Settings, topics: list[Topic], articles: list[dict], customers: list[dict],
                 agents: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    """Tickets with truth labels, messages, and the canary registry."""
    p = profile(s)
    n = p["tickets"]
    w = topic_weights(topics)
    topics_by_id = {t.id: t for t in topics}
    scen_by_tp: dict[tuple[str, str], list[dict]] = {}
    for a in articles:
        scen_by_tp.setdefault((a["topic_id"], a["product"]), []).append(a["scenario"])
    n_initial = int(n * p["initial_share"])
    daily = p["daily_tickets"]
    canary_msgs = set(rng(s.seed, "canary-pick").sample(range(1, n + 1), min(max(10, int(0.001 * 2 * n)), n)))
    tickets, messages, canaries = [], [], []
    mid = 0
    next_canary = 0
    for tid in range(1, n + 1):
        r = rng(s.seed, "ticket", tid)
        topic = r.choices(topics, weights=w)[0]
        product = r.choice(products_for(topic))
        sc = r.choice(scen_by_tp[(topic.id, product)])
        # app version: uniform over releases, 50% on the latest two
        versions = RELEASES
        app_version = r.choice(versions[-2:]) if r.random() < 0.5 else r.choice(versions)
        if tid <= n_initial:
            sim_day = 0
            created = datetime.combine(s.start_date, datetime.min.time()) - timedelta(
                days=r.randint(1, 30), hours=r.randint(0, 23), minutes=r.randint(0, 59))
        else:
            sim_day = 1 + (tid - n_initial - 1) // daily
            created = s.day_start(sim_day) + timedelta(hours=r.randint(0, 22), minutes=r.randint(0, 59))
        status = r.choices(["resolved", "closed", "pending", "open"], weights=[40, 40, 12, 8])[0]
        resolved = status in ("resolved", "closed")
        res_hours = math.exp(r.gauss(math.log(18), 0.9))
        resolved_at = created + timedelta(hours=res_hours) if resolved else None
        cust = r.choice(customers)
        agent = r.choice(agents) if status != "open" or r.random() < 0.5 else None
        rating = r.randint(1, 5) if resolved and r.random() < 0.6 else None
        ticket = {"ticket_id": tid, "customer_id": cust["customer_id"], "agent_id": agent["agent_id"] if agent else None,
                  "subject": f"{topic.area}: need help ({sc['operating_system'].split()[0]})",
                  "status": status, "priority": r.choices(["low", "normal", "high", "urgent"], weights=[25, 55, 15, 5])[0],
                  "category": topic.id, "product": product, "app_version": app_version,
                  "operating_system": sc["operating_system"], "browser": sc["browser"],
                  "error_message": sc["error_message"] if r.random() < 0.7 else None,
                  "scenario_error_code": sc["error_code"], "created_at": created, "resolved_at": resolved_at,
                  "satisfaction_rating": rating, "sim_day": sim_day}
        tickets.append(ticket)
        # ---- messages
        app = product
        context = f"I’m using {app} {app_version} on {sc['operating_system']}" + (f", {sc['browser']}" if sc["browser"] else "") + "."
        err = f"I get {sc['error_message']} (HTTP {sc['http_status']})." if ticket["error_message"] else ""
        greeting = r.choice(GREETINGS)
        phr = r.choice(topic.ticket)
        parts = [phr, context]
        if err:
            parts.append(err)
        canary = None
        if r.random() < 0.25 or tid in canary_msgs:
            if tid in canary_msgs:
                next_canary += 1
                kind = "EMAIL" if next_canary % 2 else "PHONE"
                canary = _canary(kind, next_canary)
                pii = (f"You can reach me at {canary['literal']}." if kind == "EMAIL"
                       else f"My phone number is {canary['literal']}.")
                canaries.append({**canary, "ticket_id": tid})
            else:
                pii, _kind = pick_pii_sentence(r, topic, cust)
            parts.append(pii)
        parts.append(F.sentences(r, r.randint(1, 2)))
        body = "\n".join(x for x in [greeting, " ".join(parts), r.choice(CLOSINGS)] if x)
        if product == "orbit_mobile" and r.random() < 0.2:
            body += "\nSent from my phone"
        t0 = created
        mid += 1
        messages.append({"message_id": mid, "ticket_id": tid, "author_type": "customer", "author_id": cust["customer_id"],
                         "body": body, "created_at": t0, "kind": "opening", "canary_id": canary["canary_id"] if canary else None})
        agent_name = agents[(agent["agent_id"] - 1)]["full_name"] if agent else "Support Agent"
        sig = f"\n{r.choice(['Best regards', 'Kind regards', 'Regards', 'Sincerely', 'Cheers'])},\n{agent_name}\nSupport Team\nThis message may contain confidential information."
        n_msgs = 4 if resolved else (3 if status == "pending" else r.randint(1, 2))
        end = resolved_at or (created + timedelta(hours=24))
        span = (end - created).total_seconds()
        if n_msgs >= 2:
            mid += 1
            messages.append({"message_id": mid, "ticket_id": tid, "author_type": "agent", "author_id": agent["agent_id"] if agent else 0,
                             "body": "Thanks for contacting us. Could you tell us which version you use and what you tried so far?" + sig,
                             "created_at": created + timedelta(seconds=span * 0.2), "kind": "agent_reply", "canary_id": None})
        if n_msgs >= 3:
            mid += 1
            fu = f"I use version {app_version} and I already restarted."
            if r.random() < 0.4:
                fu += "\n\n> Thanks for contacting us. Could you tell us which version you use and what you tried so far?\n>"
                fu += f"\nOn Mon, Mar 2, 2026 at 10:15 AM {agent_name} wrote:\n> Thanks for contacting us."
            messages.append({"message_id": mid, "ticket_id": tid, "author_type": "customer", "author_id": cust["customer_id"],
                             "body": fu, "created_at": created + timedelta(seconds=span * 0.5), "kind": "followup", "canary_id": None})
        if n_msgs >= 4:
            mid += 1
            lead = r.choice(["Thanks for the details.", "Thanks for your patience.", "Thank you for the information."])
            steps = "\n".join(f"{i}. {x}" for i, x in enumerate(topic.steps, 1))
            messages.append({"message_id": mid, "ticket_id": tid, "author_type": "agent", "author_id": agent["agent_id"],
                             "body": f"{lead} Please try the following:\n{steps}\nHope this helps." + sig,
                             "created_at": resolved_at, "kind": "resolution", "canary_id": None})
    return tickets, messages, canaries


def _canary(kind: str, n: int) -> dict:
    if kind == "EMAIL":
        lit = f"CANARY-EMAIL-{n:04d}@canary.test"
        return {"canary_id": f"CANARY-EMAIL-{n:04d}", "kind": "email", "literal": lit, "needle": lit.lower()}
    digits = f"555019{n:04d}"
    lit = f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"
    return {"canary_id": f"CANARY-PHONE-{n:04d}", "kind": "phone", "literal": lit, "needle": digits}


def build_all(s: Settings) -> dict[str, list[dict]]:
    topics = load_bank()
    releases = make_releases(s)
    customers, agents = make_people(s)
    articles, versions = make_articles(s, topics, releases)
    tickets, messages, canaries = make_tickets(s, topics, articles, customers, agents)
    # plant canaries in 5 knowledge-base article bodies (blueprint 7.4)
    vers_by_art = {}
    for v in versions:
        vers_by_art.setdefault(v["article_id"], []).append(v)
    base = len(canaries)
    for i in range(5):
        a = articles[i * 7 % len(articles)]
        v = max(vers_by_art[a["article_id"]], key=lambda x: x["version"])
        c = _canary("EMAIL" if i % 2 == 0 else "PHONE", base + i + 1)
        v["body"] += f"\n\nEscalation contact: {c['literal']}"
        canaries.append({**c, "article_id": a["article_id"]})
    topic_rows = [{"topic_id": t.id, "title": t.title, "product_area": t.area} for t in topics]
    return {"topics": topic_rows, "products": [{"product_id": p, "product_name": p, "platform": pl_}
                                                for p, pl_ in PRODUCTS.items()],
            "releases": releases, "customers": customers, "agents": agents, "articles": articles,
            "article_versions": versions, "tickets": tickets, "messages": messages, "canaries": canaries}


def build_eval_set(s: Settings, truth: dict, mask_fn) -> list[dict]:
    """Query = masked opening message; grade 2 = same topic, product and scenario; grade 1 = same topic and product."""
    p = profile(s)
    arts = truth["articles"]
    by_tp: dict[tuple[str, str], list[dict]] = {}
    for a in arts:
        by_tp.setdefault((a["topic_id"], a["product"]), []).append(a)
    resolved = [t for t in truth["tickets"] if t["status"] in ("resolved", "closed")]
    opening = {m["ticket_id"]: m for m in truth["messages"] if m["kind"] == "opening"}
    by_topic: dict[str, list[dict]] = {}
    for t in resolved:
        by_topic.setdefault(t["category"], []).append(t)
    r = rng(s.seed, "eval-set")
    n = p["eval_queries"]
    topics = sorted(by_topic)
    per = max(1, n // len(topics))
    chosen = []
    for tid in topics:                      # stratified by topic
        pool = by_topic[tid]
        chosen += r.sample(pool, min(per, len(pool)))
    if len(chosen) < n:                     # top up so the set has exactly n queries
        rest = [x for x in resolved if x not in chosen]
        chosen += r.sample(rest, min(n - len(chosen), len(rest)))
    chosen = chosen[:n]
    out = []
    for i, t in enumerate(chosen, 1):
        cands = by_tp[(t["category"], t["product"])]
        g2 = [a["article_id"] for a in cands if a["scenario"]["error_code"] == t["scenario_error_code"]
              and a["scenario"]["operating_system"] == t["operating_system"]]
        if not g2:
            g2 = [a["article_id"] for a in cands if a["scenario"]["operating_system"] == t["operating_system"]]
        g1 = [a["article_id"] for a in cands if a["article_id"] not in g2]
        out.append({"query_id": f"q{i:04d}", "ticket_id": t["ticket_id"], "topic_id": t["category"],
                    "product": t["product"], "query_text": mask_fn(opening[t["ticket_id"]]["body"]),
                    "relevant_article_ids_grade2": g2, "relevant_article_ids_grade1": g1})
    return out


def to_parquet(rows: list[dict], path) -> None:
    """Write rows as parquet; dict values (scenario) are stored as JSON strings, lists stay lists."""
    import json as _j
    clean = [{k: (_j.dumps(v, default=str) if isinstance(v, dict) else v) for k, v in r.items()} for r in rows]
    pl.DataFrame(clean, infer_schema_length=None).write_parquet(path)
