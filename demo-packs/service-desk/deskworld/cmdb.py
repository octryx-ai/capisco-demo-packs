"""The configuration management database of Valunthi Home: services, applications, servers, databases and network
devices at the company's sites, and how they depend on each other.

Every configuration item (CI) has one row in configuration_items and one in the table of its kind (services,
applications, servers, databases, network_devices), which share its key. ci_relations holds the dependencies,
always from the dependent item to the item it needs: service -> application -> server / database -> network.
"""
from __future__ import annotations

import random
from datetime import date, timedelta

from deskworld.org import STORE_CODE, STORES

# class_code, label, parent_code: the "CI class" tree.
CI_CLASSES = [
    ("service", "Business service", None),
    ("service.customer", "Customer-facing service", "service"),
    ("service.internal", "Internal service", "service"),
    ("application", "Application", None),
    ("application.inhouse", "In-house application", "application"),
    ("application.packaged", "Packaged application", "application"),
    ("application.hosted", "Hosted application", "application"),
    ("server", "Server", None),
    ("server.physical", "Physical server", "server"),
    ("server.virtual", "Virtual machine", "server"),
    ("server.cloud", "Cloud instance", "server"),
    ("database", "Database", None),
    ("database.relational", "Relational database", "database"),
    ("database.keyvalue", "Key-value store", "database"),
    ("database.analytics", "Analytics store", "database"),
    ("network", "Network device", None),
    ("network.router", "Router", "network"),
    ("network.switch", "Switch", "network"),
    ("network.firewall", "Firewall", "network"),
    ("network.accesspoint", "Wireless access point", "network"),
]
KIND_OF_ROOT = {"service": "service", "application": "application", "server": "server", "database": "database",
                "network": "network_device"}

# Services: key, name, class, hours, owner team, criticality (1 = highest)
SERVICES = [
    ("pos", "Point of sale", "service.customer", "store hours", "STORE", 1),
    ("shop", "Online shop", "service.customer", "24x7", "APPS", 1),
    ("loyalty", "Loyalty programme", "service.customer", "24x7", "APPS", 2),
    ("delivery", "Delivery tracking", "service.customer", "24x7", "APPS", 2),
    ("warehouse", "Warehouse operations", "service.internal", "06:00-22:00", "APPS", 1),
    ("finance", "Finance and accounting", "service.internal", "office hours", "APPS", 2),
    ("people", "Payroll and HR", "service.internal", "office hours", "APPS", 3),
    ("collab", "Email and collaboration", "service.internal", "24x7", "EUC", 2),
    ("wifi", "Store Wi-Fi", "service.customer", "store hours", "NET", 3),
    ("sitenet", "Site network", "service.internal", "24x7", "NET", 1),
    ("reporting", "Reporting", "service.internal", "office hours", "APPS", 3),
    ("identity", "Identity and sign-in", "service.internal", "24x7", "INFRA", 1),
]
# Applications: key, name, class, version, owner team, criticality
APPLICATIONS = [
    ("till", "Till app", "application.inhouse", "4.12", "STORE", 1),
    ("poscentral", "POS central", "application.packaged", "9.3", "STORE", 1),
    ("paygw", "Card payment gateway", "application.packaged", "3.8", "APPS", 1),
    ("storefront", "Shop storefront", "application.inhouse", "2026.11", "APPS", 1),
    ("orderapi", "Order API", "application.inhouse", "2026.11", "APPS", 1),
    ("catalogue", "Product catalogue", "application.inhouse", "1.19", "APPS", 2),
    ("erpfin", "ERP finance", "application.packaged", "12.2", "APPS", 2),
    ("erpinv", "ERP inventory", "application.packaged", "12.2", "APPS", 1),
    ("wms", "Warehouse app", "application.packaged", "7.4", "APPS", 1),
    ("handheld", "Handheld gateway", "application.packaged", "2.6", "STORE", 2),
    ("labels", "Label printing", "application.packaged", "5.1", "STORE", 2),
    ("loyaltyapp", "Loyalty app", "application.inhouse", "3.2", "APPS", 2),
    ("tracker", "Delivery tracker", "application.hosted", "hosted", "APPS", 2),
    ("payroll", "Payroll", "application.hosted", "hosted", "APPS", 3),
    ("hrportal", "HR portal", "application.hosted", "hosted", "APPS", 3),
    ("mail", "Mail and calendar", "application.hosted", "hosted", "EUC", 2),
    ("files", "File share", "application.packaged", "8.0", "EUC", 3),
    ("directory", "Directory and sign-in", "application.packaged", "2022.4", "INFRA", 1),
    ("bi", "Reporting portal", "application.inhouse", "2.3", "APPS", 3),
    ("backup", "Backup", "application.packaged", "11.5", "INFRA", 2),
    ("monitoring", "Monitoring", "application.packaged", "6.2", "INFRA", 2),
    ("vpn", "Remote access", "application.packaged", "7.1", "NET", 2),
    ("wlc", "Wi-Fi controller", "application.packaged", "10.4", "NET", 3),
]
# What each service depends on.
SERVICE_NEEDS = {
    "pos": ["till", "poscentral", "paygw", "labels"], "shop": ["storefront", "orderapi", "catalogue", "paygw"],
    "loyalty": ["loyaltyapp", "poscentral"], "delivery": ["tracker", "orderapi"],
    "warehouse": ["wms", "handheld", "erpinv", "labels"], "finance": ["erpfin", "bi"],
    "people": ["payroll", "hrportal", "directory"], "collab": ["mail", "directory", "files"], "wifi": ["wlc"],
    "sitenet": ["monitoring", "vpn"], "reporting": ["bi"], "identity": ["directory", "vpn"],
}
# Servers: name, class, location, os, cores, memory GB, the applications running on it
SERVERS = [
    ("hv-01", "server.physical", "LOC-SR", "Linux", 48, 512, []),
    ("hv-02", "server.physical", "LOC-SR", "Linux", 48, 512, []),
    ("hv-03", "server.physical", "LOC-SR", "Linux", 32, 384, []),
    ("pos-central-01", "server.virtual", "LOC-SR", "Linux", 8, 32, ["poscentral"]),
    ("pay-gw-01", "server.virtual", "LOC-SR", "Linux", 4, 16, ["paygw"]),
    ("pay-gw-02", "server.virtual", "LOC-SR", "Linux", 4, 16, ["paygw"]),
    ("pim-01", "server.virtual", "LOC-SR", "Linux", 4, 16, ["catalogue"]),
    ("erp-app-01", "server.virtual", "LOC-SR", "Windows", 16, 64, ["erpfin", "erpinv"]),
    ("erp-app-02", "server.virtual", "LOC-SR", "Windows", 16, 64, ["erpfin", "erpinv"]),
    ("erp-db-01", "server.virtual", "LOC-SR", "Linux", 16, 128, []),
    ("pos-db-01", "server.virtual", "LOC-SR", "Linux", 8, 64, []),
    ("wms-01", "server.virtual", "LOC-SR", "Windows", 8, 32, ["wms"]),
    ("label-01", "server.virtual", "LOC-SR", "Windows", 2, 8, ["labels"]),
    ("files-01", "server.virtual", "LOC-SR", "Windows", 4, 16, ["files"]),
    ("dir-01", "server.virtual", "LOC-SR", "Windows", 4, 16, ["directory"]),
    ("dir-02", "server.virtual", "LOC-SR", "Windows", 4, 16, ["directory"]),
    ("bi-01", "server.virtual", "LOC-SR", "Linux", 8, 32, ["bi"]),
    ("dwh-db-01", "server.virtual", "LOC-SR", "Linux", 16, 128, []),
    ("mon-01", "server.virtual", "LOC-SR", "Linux", 4, 16, ["monitoring"]),
    ("wlc-01", "server.virtual", "LOC-SR", "Linux", 2, 8, ["wlc"]),
    ("vpn-01", "server.virtual", "LOC-SR", "Linux", 2, 8, ["vpn"]),
    ("backup-01", "server.physical", "LOC-DC", "Linux", 16, 64, ["backup"]),
    ("hh-gw-01", "server.physical", "LOC-DC", "Linux", 4, 16, ["handheld"]),
    ("web-01", "server.cloud", "LOC-CL", "Linux", 4, 8, ["storefront"]),
    ("web-02", "server.cloud", "LOC-CL", "Linux", 4, 8, ["storefront"]),
    ("web-03", "server.cloud", "LOC-CL", "Linux", 4, 8, ["storefront"]),
    ("api-01", "server.cloud", "LOC-CL", "Linux", 8, 16, ["orderapi"]),
    ("api-02", "server.cloud", "LOC-CL", "Linux", 8, 16, ["orderapi"]),
    ("shop-db-01", "server.cloud", "LOC-CL", "Linux", 8, 64, []),
    ("cache-01", "server.cloud", "LOC-CL", "Linux", 2, 16, []),
    ("loyalty-01", "server.cloud", "LOC-CL", "Linux", 4, 8, ["loyaltyapp"]),
    ("loyalty-db-01", "server.cloud", "LOC-CL", "Linux", 4, 32, []),
] + [(f"pos-srv-{code.lower()}", "server.physical", store, "Linux", 4, 16, ["till"])
     for store, code in STORE_CODE.items()]
# Databases: name, class, server, size GB, backup, the applications using it
DATABASES = [
    ("erp-db", "database.relational", "erp-db-01", 820, "hourly", ["erpfin", "erpinv"]),
    ("pos-central-db", "database.relational", "pos-db-01", 260, "hourly", ["poscentral", "loyaltyapp"]),
    ("catalogue-db", "database.relational", "pos-db-01", 40, "nightly", ["catalogue"]),
    ("wms-db", "database.relational", "wms-01", 150, "hourly", ["wms", "handheld"]),
    ("shop-db", "database.relational", "shop-db-01", 210, "hourly", ["orderapi", "storefront"]),
    ("shop-cache", "database.keyvalue", "cache-01", 12, "none", ["storefront", "orderapi"]),
    ("loyalty-db", "database.relational", "loyalty-db-01", 95, "nightly", ["loyaltyapp"]),
    ("warehouse-dwh", "database.analytics", "dwh-db-01", 1400, "nightly", ["bi"]),
] + [(f"till-db-{code.lower()}", "database.relational", f"pos-srv-{code.lower()}", 18, "nightly", ["till"])
     for code in STORE_CODE.values()]
BIG_STORES = {"LOC-SUK", "LOC-CNX", "LOC-HKT"}


def network_plan() -> list:
    """name, class, location, uplink (name of the device it hangs off), ports."""
    devices = [
        ("rtr-hq-01", "network.router", "LOC-HQ", None, 8), ("rtr-hq-02", "network.router", "LOC-HQ", None, 8),
        ("fw-hq-01", "network.firewall", "LOC-SR", "rtr-hq-01", 16),
        ("fw-hq-02", "network.firewall", "LOC-SR", "rtr-hq-02", 16),
        ("core-sw-01", "network.switch", "LOC-SR", "fw-hq-01", 48),
        ("core-sw-02", "network.switch", "LOC-SR", "fw-hq-02", 48),
    ]
    devices += [(f"sw-hq-{i:02d}", "network.switch", "LOC-HQ", "core-sw-01" if i % 2 else "core-sw-02", 48)
                for i in range(1, 7)]
    devices += [(f"ap-hq-{i:02d}", "network.accesspoint", "LOC-HQ", f"sw-hq-{(i - 1) % 6 + 1:02d}", 2)
                for i in range(1, 7)]
    devices += [("rtr-dc-01", "network.router", "LOC-DC", "rtr-hq-01", 8),
                ("fw-dc-01", "network.firewall", "LOC-DC", "rtr-dc-01", 16),
                ("sw-dc-01", "network.switch", "LOC-DC", "fw-dc-01", 48),
                ("sw-dc-02", "network.switch", "LOC-DC", "fw-dc-01", 48)]
    devices += [(f"ap-dc-{i:02d}", "network.accesspoint", "LOC-DC", "sw-dc-01" if i <= 3 else "sw-dc-02", 2)
                for i in range(1, 7)]
    devices += [("gw-cloud-01", "network.router", "LOC-CL", "rtr-hq-01", 4),
                ("fw-cloud-01", "network.firewall", "LOC-CL", "gw-cloud-01", 8)]
    for store, code in STORE_CODE.items():
        c = code.lower()
        devices += [(f"rtr-{c}-01", "network.router", store, "rtr-hq-01", 8),
                    (f"sw-{c}-01", "network.switch", store, f"rtr-{c}-01", 24)]
        devices += [(f"ap-{c}-{i:02d}", "network.accesspoint", store, f"sw-{c}-01", 2)
                    for i in range(1, (5 if store in BIG_STORES else 4))]
    return devices


def _server_uplink(location: str, name: str) -> str:
    if location == "LOC-SR":
        return "core-sw-01" if hash_index(name) % 2 == 0 else "core-sw-02"
    if location == "LOC-DC":
        return "sw-dc-01"
    if location == "LOC-CL":
        return "fw-cloud-01"
    return f"sw-{STORE_CODE[location].lower()}-01"


def hash_index(text: str) -> int:
    """A stable small number from a name (Python's hash() changes between runs)."""
    return sum(ord(ch) * (i + 1) for i, ch in enumerate(text))


def build(rng: random.Random, as_of: date) -> dict:
    """Configuration items, their kind tables and relations. Statuses start operational; tickets set the rest."""
    items, services, applications, servers, databases, devices, relations = [], [], [], [], [], [], []
    ids = {}

    def add(key, name, class_code, location, team, criticality, environment="production"):
        ci_id = f"CI-{1001 + len(items)}"
        ids[key] = ci_id
        installed = as_of - timedelta(days=rng.randint(120, 2600))
        items.append({"ci_id": ci_id, "name": name, "class_code": class_code, "status": "operational",
                      "location_id": location, "owner_team": team, "criticality": criticality,
                      "environment": environment, "installed_on": installed.isoformat()})
        return ci_id

    def relate(source, target, kind):
        relations.append({"source_ci": ids[source], "target_ci": ids[target], "relation_kind": kind})

    for key, name, cls, hours, team, crit in SERVICES:
        ci = add("svc:" + key, name, cls, "LOC-HQ", team, crit)
        services.append({"ci_id": ci, "service_hours": hours, "customer_facing": cls == "service.customer"})
    for key, name, cls, version, team, crit in APPLICATIONS:
        location = "LOC-CL" if key in ("storefront", "orderapi", "loyaltyapp") else (
            "LOC-CL" if cls == "application.hosted" else "LOC-SR")
        ci = add("app:" + key, name, cls, location, team, crit)
        applications.append({"ci_id": ci, "platform": cls.split(".")[1].replace("inhouse", "in-house"),
                             "version": version})
    for name, cls, location, os_family, cores, memory, _ in SERVERS:
        team = "STORE" if location in STORES else "INFRA"
        ci = add("srv:" + name, name, cls, location, team, 1 if location in ("LOC-SR", "LOC-CL") else 2)
        octet = 10 + len(servers)
        subnet = {"LOC-SR": 10, "LOC-DC": 20, "LOC-CL": 30}.get(location, 40 + STORES.index(location)
                                                                if location in STORES else 50)
        servers.append({"ci_id": ci, "os_family": os_family, "cpu_cores": cores, "memory_gb": memory,
                        "hosting": {"server.physical": "on premises", "server.virtual": "virtual",
                                    "server.cloud": "cloud"}[cls],
                        "ip_address": f"10.{subnet}.1.{octet}"})
    for name, cls, server, size, backup, _ in DATABASES:
        location = next(s[2] for s in SERVERS if s[0] == server)
        ci = add("db:" + name, name, cls, location, "INFRA", 1 if size > 100 else 2)
        databases.append({"ci_id": ci, "engine": cls.split(".")[1].replace("keyvalue", "key-value"),
                          "size_gb": size, "backup_policy": backup})
    for index, (name, cls, location, _, ports) in enumerate(network_plan()):
        ci = add("net:" + name, name, cls, location, "NET", 1 if "rtr" in name or "fw" in name or "core" in name
                 else (3 if "ap-" in name else 2))
        subnet = {"LOC-HQ": 0, "LOC-SR": 0, "LOC-DC": 20, "LOC-CL": 30}.get(location, 40 + STORES.index(location)
                                                                          if location in STORES else 50)
        devices.append({"ci_id": ci, "device_kind": cls.split(".")[1].replace("accesspoint", "access point"),
                        "ip_address": f"10.{subnet}.0.{1 + index % 250}", "port_count": ports,
                        "firmware": f"{rng.randint(15, 17)}.{rng.randint(0, 9)}.{rng.randint(1, 30)}"})

    for key, needs in SERVICE_NEEDS.items():
        for app in needs:
            relate("svc:" + key, "app:" + app, "depends on")
    relate("svc:wifi", "net:rtr-hq-01", "depends on")
    relate("svc:sitenet", "net:core-sw-01", "depends on")
    relate("svc:sitenet", "net:core-sw-02", "depends on")
    for name, _, location, _, _, _, apps in SERVERS:
        for app in apps:
            relate("app:" + app, "srv:" + name, "runs on")
        if name.startswith("hv-"):
            continue
        if location == "LOC-SR":
            relate("srv:" + name, "srv:" + f"hv-0{1 + hash_index(name) % 3}", "runs on")
        relate("srv:" + name, "net:" + _server_uplink(location, name), "connects to")
    for host in ("hv-01", "hv-02", "hv-03"):
        relate("srv:" + host, "net:core-sw-01", "connects to")
        relate("srv:" + host, "net:core-sw-02", "connects to")
    for name, _, server, _, _, apps in DATABASES:
        relate("db:" + name, "srv:" + server, "hosted on")
        for app in apps:
            relate("app:" + app, "db:" + name, "uses")
    for name, _, location, uplink, _ in network_plan():
        if uplink:
            relate("net:" + name, "net:" + uplink, "uplink")
        if name.startswith("ap-"):
            relate("app:wlc", "net:" + name, "manages")
    relate("app:vpn", "net:fw-hq-01", "uses")
    relate("app:monitoring", "net:core-sw-01", "watches")
    relate("app:paygw", "net:fw-hq-01", "uses")
    for app in ("tracker", "payroll", "hrportal", "mail"):
        relate("app:" + app, "net:fw-hq-01", "reached through")
    seen = set()
    unique = []
    for relation in relations:
        key = (relation["source_ci"], relation["target_ci"])
        if key not in seen:
            seen.add(key)
            unique.append(relation)
    return {"ci_classes": [dict(zip(("class_code", "label", "parent_code"), c)) for c in CI_CLASSES],
            "configuration_items": items, "services": services, "applications": applications, "servers": servers,
            "databases": databases, "network_devices": devices, "ci_relations": unique, "ids": ids}
