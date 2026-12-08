"""The simulated conversation of a ticket: what requesters write, what agents answer, internal notes, attachments.

The opening message of every ticket still open at AS_OF becomes a seed mail (deskworld/inbox.py). Plain invented
text. Every ticket draws its wording from a random generator of its own (seeded from the world's seed and the ticket
number), so the texts can change without changing a single ticket, time or count of the world. Addresses use the
reserved domain .example.
"""
from __future__ import annotations

import json
import random

DOMAIN = "valunthi.example"
DESK_ADDRESS = f"it-help@{DOMAIN}"
MONITORING_ADDRESS = f"monitoring@{DOMAIN}"
FILES = f"https://files.{DOMAIN}/tickets"


def address(username: str) -> str:
    return f"{username}@{DOMAIN}"


def voice(seed: int, ticket_id: str) -> random.Random:
    """The ticket's own generator for wording (string seeds are stable across Python runs)."""
    return random.Random(f"talk:{seed}:{ticket_id}")


GREETING_IN = ["Hi IT team,", "Hello IT,", "Dear Service Desk,", "Hi,", "Hello,", "Hi Service Desk,"]
SIGN_OFF_IN = ["Thanks,", "Thank you,", "Many thanks,", "Best,", "Regards,", "Thanks a lot,"]
GREETING_OUT = ["Hi {first},", "Hello {first},", "Dear {first},"]
SIGN_OFF_OUT = ["Best regards,", "Kind regards,", "Regards,", "Thanks,"]

# What the requester adds to the one-line title, per category group (one or two sentences are picked).
DETAILS = {
    "hardware": ["It worked fine yesterday evening.", "I already restarted it twice, no change.",
                 "Two colleagues next to me have the same model and theirs work.",
                 "It makes a clicking noise when I switch it on.", "The asset label says VH-{n4}."],
    "hardware.till": ["We are down to the other tills and the queue is growing.",
                      "The screen shows error {code} for a second and then goes dark.",
                      "We switched it off and on as the store guide says, no change.",
                      "It started right after opening this morning."],
    "hardware.printer": ["It is the printer next to the {area}.", "The display says 'ready' but nothing comes out.",
                         "Other people on our floor have the same problem."],
    "software": ["It started after this morning's update.", "The error says '{error}'.",
                 "I tried in another browser, same result.", "It happens every time, not only now and then.",
                 "Colleagues in my team see the same."],
    "network": ["It drops for a few minutes and then comes back.", "Our handhelds show 'no connection' as well.",
                "It is the whole {area}, not only my device.", "The tills switched to offline mode."],
    "infrastructure": ["The folder is \\\\files-01\\{area_slug}.", "I need the version from last Friday.",
                       "Nobody else should have changed it.", "The share shows 'access denied' since this morning."],
    "access": ["I changed my password last week.", "The sign-in page says my account is locked.",
               "I am at the {area} and need it for the shift.", "The code from the text message never arrives."],
    "request": ["My manager knows about it.", "Ideally before the end of next week.",
                "The new colleague starts on Monday.", "Any model is fine as long as it fits the docking station.",
                "Please tell me if you need a cost centre."],
}
IMPACT = {"incident": ["I cannot work on my orders until this is fixed.", "It is not urgent, but it slows us down.",
                       "Customers are waiting at the counter.", "We need it for the stock count tonight.",
                       "Could you have a look today?", "Please call me if that is easier."],
          "request": ["No rush, next week is fine.", "Please let me know what you need from me.",
                      "Could you tell me roughly how long it takes?", "Thank you in advance."]}
LEAD_IN = {"incident": ["{title}.", "Since this morning: {lower}.", "We have an issue here: {lower}.",
                        "Quick one: {lower}.", "Problem here: {lower}."],
           "request": ["Could you help with this: {lower}?", "I would like to ask for the following: {lower}.",
                       "{title}, please.", "A request from our team: {lower}."]}
ERRORS = ["Session expired", "Connection reset", "Server not responding", "Unknown error 500",
          "Item not found", "Timeout while loading"]

# The full question behind each short reason a ticket waits for its requester (tickets.py picks the reason).
WAIT_QUESTIONS = {
    "please try again and tell us": "I have changed a setting on our side. Could you please try again and tell me "
                                    "whether it works now?",
    "please confirm a time we can call": "Could you tell me a time today when I can call you? It is quicker to look "
                                         "at it together on your screen.",
    "manager approval needed": "Before we can go ahead we need your manager's approval. Could you ask them to answer "
                               "this message with a short OK?",
    "please send the item number": "Could you send me the item number, or a photo of the label, so I can check it "
                                   "on our side?",
}
WAIT_ANSWERS = {
    "please try again and tell us": ["I tried again just now and it works. I will keep an eye on it.",
                                     "Tried again: it works on the laptop but not on the desktop yet.",
                                     "Still the same, sorry. Screenshot attached."],
    "please confirm a time we can call": ["You can call me at 14:00 on my mobile.",
                                          "Any time after lunch is fine, I am at my desk.",
                                          "Please call the store phone, ask for me at the back office."],
    "manager approval needed": ["My manager has approved, she answered in copy.",
                                "Approved by my manager this morning, see the forwarded mail attached.",
                                "OK from my manager, he asked me to forward it."],
    "please send the item number": ["Here is the photo of the label.", "The item number is {n4}-{n2}.",
                                    "Photo attached, the number is hard to read on the old label."],
}
FOLLOW_UPS = {"incident": ["Quick update: we found the cause and are testing a fix now.",
                          "Quick update: the spare part has been ordered and should arrive tomorrow.",
                          "We are still working on it; the specialist team is looking at the logs with the vendor.",
                          "Short update: the fix is in place for your site, we are checking the other sites."],
              "request": ["Quick update: we have everything we need and will finish this tomorrow.",
                          "Short update: we are waiting for the cost centre owner's approval, then it is done.",
                          "Quick update: the order is placed; delivery is planned for later this week.",
                          "Short update: this is scheduled for tomorrow morning."]}
HANDOVER_NOTES = ["Passing this to {team}: first-line checks done (restart, cable, sign-in). Needs a specialist.",
                  "Handover to {team}. Requester is reachable on the store phone until 18:00.",
                  "Not a first-line fix. {team}, please take over; details in the requester's message.",
                  "Checked the known problems, nothing matching. Over to {team}."]
EXTRA_NOTES = ["Requester is a head of department, keep them updated.", "Remote session done, screenshots in the share.",
               "Called the requester, no answer; left a voicemail.", "Tested on a spare device: same result.",
               "Similar ticket last month at another store; same fix might apply.",
               "Vendor confirmed it is a known issue in the current version."]
THANKS = ["Thanks a lot, it works again!", "Perfect, thank you for the quick help.", "Confirmed, all good now. Thanks!",
          "Thank you. Everything is fine again.", "Works now, thanks for sorting it out so fast."]
# What people attach, per category group (links only; the files do not exist).
ATTACHMENT_NAMES = {"hardware": ["error-screen.jpg", "till-display.jpg", "printer-display.jpg", "photo-label.jpg"],
                    "software": ["screenshot.png", "error-screen.jpg", "log-export.txt"],
                    "network": ["wifi-test.png", "speed-test.png", "router-lights.jpg"],
                    "infrastructure": ["screenshot.png", "folder-path.txt", "log-export.txt"],
                    "access": ["screenshot.png", "error-screen.jpg"],
                    "request": ["approval-mail.pdf", "quote.pdf", "requirements.docx"]}


def first_name(display_name: str) -> str:
    return display_name.split(" ")[0]


def fill(rng: random.Random, text: str, area: str) -> str:
    return text.format(n4=rng.randint(1000, 9999), n2=rng.randint(10, 99), code=f"E{rng.randint(100, 899)}",
                       error=rng.choice(ERRORS), area=area, area_slug=area.replace(" ", "-"), team="{team}")


def details_for(category: str) -> list:
    return DETAILS.get(category) or DETAILS[category.split(".")[0]]


def attachment(rng: random.Random, ticket_id: str, category: str, preferred: str | None = None) -> str:
    name = preferred or rng.choice(ATTACHMENT_NAMES[category.split(".")[0]])
    return json.dumps([{"name": name, "url": f"{FILES}/{ticket_id}/{name}"}], separators=(",", ":"))


def quote(body: str, author: str, when_local: str, lines: int = 4) -> str:
    """The quoted parent, the way mail programs put it under an answer."""
    quoted = [line for line in body.splitlines() if line.strip()][:lines]
    return f"\n\nOn {when_local}, {author} wrote:\n" + "\n".join("> " + line for line in quoted)


def opening(rng, title: str, kind: str, category: str, person: dict, channel: str, area: str,
            agent_name: str | None) -> str:
    """The requester's first message (portal or mail) or what the desk wrote down from a call or a visit."""
    picked = rng.sample(details_for(category), k=min(2, len(details_for(category))))
    detail = " ".join(fill(rng, d, area) for d in picked)
    impact = rng.choice(IMPACT[kind]) if rng.random() < 0.55 else ""
    plain = title.rstrip(".")
    lead = rng.choice(LEAD_IN[kind]).format(title=plain, lower=plain[0].lower() + plain[1:])
    if channel in ("phone", "walk-in"):
        how = "on the phone" if channel == "phone" else "at the IT counter"
        taker = f" by {agent_name}" if agent_name else ""
        return f"Written down {how}{taker}.\n\n{person['display_name']} reports: {title.rstrip('.')}. {detail}" \
               + (f" {impact}" if impact else "")
    body = [rng.choice(GREETING_IN), "", f"{lead} {detail}"]
    if impact:
        body += ["", impact]
    body += ["", rng.choice(SIGN_OFF_IN), first_name(person["display_name"])]
    if rng.random() < 0.3:
        body += [f"{person['department']}, {person.get('_site', 'Valunthi Home')}"]
    return "\n".join(body)


def alert(title: str, priority: str, when_local: str) -> str:
    return (f"Check failed: {title.rstrip('.')}\nFirst seen: {when_local} (Bangkok)\nSeverity: {priority}\n\n"
            "Raised automatically by Monitoring. Answers to this address are not read.")


def agent_message(rng, person: dict, text: str, agent_name: str, team_name: str, parent=None) -> str:
    """An answer to the requester: greeting, text, sign-off, signature and the quoted message it answers."""
    body = "\n".join([rng.choice(GREETING_OUT).format(first=first_name(person["display_name"])), "", text, "",
                      rng.choice(SIGN_OFF_OUT), agent_name, f"{team_name}, Valunthi Home IT"])
    if parent is not None:
        body += quote(parent["body"], parent["_author"], parent["_when"])
    return body


def requester_message(rng, person: dict, text: str, parent=None, greet=True) -> str:
    lines = ([rng.choice(["Hi,", "Hello,", "Hi again,"]), ""] if greet else []) + \
        [text, "", rng.choice(SIGN_OFF_IN), first_name(person["display_name"])]
    body = "\n".join(lines)
    if parent is not None:
        body += quote(parent["body"], parent["_author"], parent["_when"], lines=3)
    return body
