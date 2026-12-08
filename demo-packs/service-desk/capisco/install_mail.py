"""The desk's mail in Capisco (mail module): mailbox, SMTP profile, identity, signatures and the Mail received trigger.

Every object is found by its name and updated, so a re-run changes nothing that is already right. By default the
desk uses GreenMail from `make mail-up`; DESK_IMAP_HOST / DESK_SMTP_HOST (and the other DESK_IMAP_* / DESK_SMTP_*
values, capisco/README.md) point it at a real mail server. The password is never typed into Capisco: it is stored
once as the secret variable DESK_MAIL_PASSWORD and referenced as ${DESK_MAIL_PASSWORD}.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "pipelines"))

import content_model as model  # noqa: E402
import mail_server  # noqa: E402
from capisco_api import Capisco, CapiscoError  # noqa: E402

TEAMS = [("SD", "Service Desk"), ("EUC", "Workplace and Devices"), ("NET", "Network and Connectivity"),
         ("STORE", "Store Systems"), ("APPS", "Business Applications"), ("INFRA", "Servers and Databases")]
REFERENCE = "${" + model.MAIL_PASSWORD_VARIABLE + "}"


def team_group(team_name: str) -> str:
    return model.TEAM_GROUP_PREFIX + team_name


def require_module(api: Capisco) -> None:
    adapters = {a.get("type") for a in api.get("/api/messaging/adapters") or []}
    nodes = {n.get("id") for n in api.get("/api/workflow-extensions/nodes") or []}
    if "imap" not in adapters or "mail.send" not in nodes:
        raise SystemExit("this Capisco has no mail module: put capisco-mail-<version>.jar into its plugins folder and "
                         "start it with -Dloader.path=plugins/ (capisco/README.md, 'Mail')")


def server_settings() -> dict:
    """IMAP and SMTP of the desk's mailbox: GreenMail on this machine, or what DESK_IMAP_* / DESK_SMTP_* say."""
    local = mail_server.local()
    imap_host, imap_port = mail_server.imap()
    smtp_host, smtp_port = mail_server.smtp()
    smtp_user = os.environ.get("DESK_SMTP_USER", "" if local else os.environ.get("DESK_IMAP_USER", ""))
    return {
        "imap": {"host": imap_host, "port": str(imap_port),
                 "security": os.environ.get("DESK_IMAP_SECURITY", "none" if local else "tls"),
                 "username": os.environ.get("DESK_IMAP_USER", "it-help"), "auth": "password", "password": REFERENCE,
                 "folder": os.environ.get("DESK_IMAP_FOLDER", "INBOX"), "pollSeconds": "10" if local else "60",
                 "afterIntake": "seen", "allowNew": "true", "delegatedDomains": model.DESK_DOMAIN},
        "smtp": {"name": model.MAIL_PROFILE, "transport": "smtp", "host": smtp_host, "port": str(smtp_port),
                 "security": os.environ.get("DESK_SMTP_SECURITY", "none" if local else "starttls"),
                 "username": smtp_user, "auth": "password" if smtp_user else "none",
                 "password": REFERENCE if smtp_user else ""},
        "address": os.environ.get("DESK_MAIL_ADDRESS", model.DESK_ADDRESS),
    }


def store_password(api: Capisco) -> None:
    api.post("/api/environment-variables", {"name": model.MAIL_PASSWORD_VARIABLE, "secret": True,
                                            "description": "Password of the service desk's mailbox (IMAP, SMTP)",
                                            "value": mail_server.password()})


def rows(api: Capisco, section: str) -> list:
    return api.get(f"/api/module-sections/{section}/rows") or []


def upsert(api: Capisco, section: str, values: dict, match) -> str:
    """Saves a record of a mail screen: the first row `match` accepts is updated, else a new one is made."""
    found = next((r for r in rows(api, section) if match(r.get("values") or {})), None)
    if found:
        api.put(f"/api/module-sections/{section}/records/{found['id']}", {"values": values})
        return found["id"]
    return api.post(f"/api/module-sections/{section}/records", {"values": values})["id"]


def ensure_team_groups(api: Capisco) -> dict:
    """One group per team: the mail module picks a team's signature by the sender's groups."""
    present = {g.get("name"): g["id"] for g in api.get("/api/groups")}
    out = {}
    for code, name in TEAMS:
        group = team_group(name)
        out[code] = present.get(group) or api.post("/api/groups", {
            "name": group, "description": f"Service Desk demo pack: members sign mail as {name}"})["id"]
    return out


def ensure_sending(api: Capisco, workspace: int, servers: dict) -> tuple[str, str]:
    profile = upsert(api, "mail.smtp-profiles", servers["smtp"], lambda v: v.get("name") == model.MAIL_PROFILE)
    address = servers["address"]
    identity = upsert(api, "mail.identities", {**model.MAIL_IDENTITY, "workspaceId": str(workspace), "team": "",
                                               "fromAddress": address, "replyTo": address, "profile": profile,
                                               "allowedDomains": address.split("@", 1)[1]},
                      lambda v: v.get("name") == model.MAIL_IDENTITY["name"] and v.get("workspaceId") == str(workspace))
    upsert(api, "mail.signatures", {"name": "Service desk default", "scope": "workspace",
                                    "workspaceId": str(workspace), "team": "", "text": model.SIGNATURE_DEFAULT,
                                    "lockPersonal": "false"},
           lambda v: v.get("scope") == "workspace" and v.get("workspaceId") == str(workspace))
    for _, name in TEAMS:
        upsert(api, "mail.signatures", {"name": f"Team {name}", "scope": "team", "workspaceId": str(workspace),
                                        "team": team_group(name),
                                        "text": model.TEAM_SIGNATURE.replace("{team}", name), "lockPersonal": "false"},
               lambda v, group=team_group(name): v.get("scope") == "team" and v.get("team") == group
               and v.get("workspaceId") == str(workspace))
    return profile, identity


def personal_signature(base_url: str) -> str:
    """The personal signature of one agent, saved as that agent on their own profile screen."""
    password = os.environ.get("DEMO_USER_PASSWORD")
    spec = model.PERSONAL_SIGNATURE
    if not password:
        return "personal signature not set (needs DEMO_USER_PASSWORD)"
    agent = Capisco(base_url)
    agent.login(spec["username"], password)
    agent.post("/api/module-sections/mail.personal-signature/records", {"values": {"text": spec["text"]}})
    return f"personal signature of {spec['username']} saved"


def ensure_account(api: Capisco, workspace: int, tenant: int, servers: dict) -> dict:
    body = {"adapterType": "imap", "name": model.MAIL_ACCOUNT, "workspaceId": workspace, "tenantId": tenant,
            "enabled": False, "settings": servers["imap"]}
    found = next((a for a in api.get("/api/messaging/accounts") if a.get("name") == model.MAIL_ACCOUNT), None)
    account = api.put(f"/api/messaging/accounts/{found['id']}", body) if found \
        else api.post("/api/messaging/accounts", body)
    test = api.post(f"/api/messaging/accounts/{account['id']}/test", {})
    if not test.get("ok"):
        raise SystemExit(f"the mailbox does not answer: {test.get('message')} (is `make mail-up` running, and does "
                         "the egress policy list the mail server? capisco/README.md, 'Mail')")
    api.post(f"/api/messaging/accounts/{account['id']}/start", {})
    return account


def ensure_trigger(api: Capisco, workflow: int, account: int) -> str:
    for sub in api.get("/api/messaging/subscriptions"):
        if sub.get("triggerType") == "mail.received" and sub.get("workflowId") == workflow:
            if sub.get("accountId") == account:
                return "kept"
            api.delete(f"/api/messaging/subscriptions/{sub['id']}")
    api.post("/api/messaging/subscriptions", {"triggerType": "mail.received", "workflowId": workflow,
                                              "accountId": account})
    return "subscribed"


def install(api: Capisco, workspace: int, tenant: int, workflow: int, note_setting) -> list:
    require_module(api)
    servers = server_settings()
    store_password(api)
    groups = ensure_team_groups(api)
    profile, identity = ensure_sending(api, workspace, servers)
    note_setting("mail_identity", identity)
    test = api.post("/api/module-sections/mail.smtp-profiles/actions/test-connection",
                    {"recordId": profile, "input": {}})
    account = ensure_account(api, workspace, tenant, servers)
    trigger = ensure_trigger(api, workflow, account["id"])
    imap, smtp = servers["imap"], servers["smtp"]
    return [f"mailbox '{model.MAIL_ACCOUNT}' {imap['username']} at {imap['host']}:{imap['port']} "
            f"({imap['security']}), folder {imap['folder']}, every {imap['pollSeconds']} s: connection test ok",
            f"SMTP profile '{model.MAIL_PROFILE}' {smtp['host']}:{smtp['port']} ({smtp['security']}): "
            + ("connection test ok" if test.get("ok") else f"connection test FAILED: {test.get('message')}"),
            f"identity '{model.MAIL_IDENTITY['fromName']} <{servers['address']}>', ticket reference in the subject",
            f"signatures: desk default and {len(groups)} team rules (groups '{model.TEAM_GROUP_PREFIX}...')",
            f"trigger Mail received -> workflow {model.WF_MAIL_IN}: {trigger}"]


def uninstall(api: Capisco, workspace: int | None) -> list:
    notes = []
    try:
        require_module(api)
    except SystemExit:
        return ["no mail module: nothing to remove"]
    for sub in api.get("/api/messaging/subscriptions"):
        if sub.get("triggerType") == "mail.received" and sub.get("accountId") in {
                a["id"] for a in api.get("/api/messaging/accounts") if a.get("name") == model.MAIL_ACCOUNT}:
            api.delete(f"/api/messaging/subscriptions/{sub['id']}")
    for account in api.get("/api/messaging/accounts"):
        if account.get("name") == model.MAIL_ACCOUNT:
            api.delete(f"/api/messaging/accounts/{account['id']}")
            notes.append("mailbox account removed")
    for section, match in (("mail.signatures", lambda v: v.get("workspaceId") == str(workspace)),
                           ("mail.identities", lambda v: v.get("workspaceId") == str(workspace)),
                           ("mail.smtp-profiles", lambda v: v.get("name") == model.MAIL_PROFILE)):
        for row in rows(api, section):
            if match(row.get("values") or {}):
                try:
                    api.delete(f"/api/module-sections/{section}/records/{row['id']}")
                except CapiscoError as error:
                    notes.append(f"could not delete {section} {row['id']}: HTTP {error.status}")
    for group in api.get("/api/groups"):
        if str(group.get("name", "")).startswith(model.TEAM_GROUP_PREFIX):
            api.delete(f"/api/groups/{group['id']}")
    for variable in api.get("/api/environment-variables"):
        if variable["name"] == model.MAIL_PASSWORD_VARIABLE:
            api.delete(f"/api/environment-variables/{variable['id']}")
    notes.append("identity, signatures, SMTP profile, team groups and the password variable removed")
    return notes
