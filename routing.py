"""Validated, declarative call routing. Never interpolate unvalidated configuration."""
import ipaddress
import re

EXT = re.compile(r"[1-9][0-9]{2,5}")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}")
ID = re.compile(r"[a-z][a-z0-9-]{0,31}")
DID = re.compile(r"\+?[0-9]{3,15}")
PREFIX = re.compile(r"[0-9]{1,6}")
KINDS = ("groups", "trunks", "inbound", "outbound")


def empty():
    return {key: [] for key in KINDS}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def fields(item, keys):
    require(isinstance(item, dict) and set(item) == set(keys), "Unexpected or missing routing fields.")


def integer(value, low, high):
    return type(value) is int and low <= value <= high


def member_list(values, available, label):
    require(isinstance(values, list) and 1 <= len(values) <= 64, label + ": select 1–64 extensions.")
    require(all(isinstance(x, str) and x in available for x in values), label + ": unknown extension.")
    require(len(set(values)) == len(values), label + ": duplicate extension.")


def validate_config(config, extensions):
    fields(config, KINDS)
    available = set(extensions)
    for kind in KINDS:
        require(isinstance(config[kind], list) and len(config[kind]) <= 100,
                "Each routing list can contain up to 100 entries.")

    targets = set(available)
    for g in config["groups"]:
        fields(g, ("number", "name", "members", "timeout"))
        require(matches(EXT, g["number"]) and g["number"] not in targets,
                "Ring group number must be unique and cannot overlap an extension.")
        require(matches(NAME, g["name"]), "Invalid ring group name.")
        member_list(g["members"], available, "Ring group")
        require(integer(g["timeout"], 5, 120), "Ring timeout must be 5–120 seconds.")
        targets.add(g["number"])

    trunks, ips = set(), set()
    for t in config["trunks"]:
        fields(t, ("id", "peer_ip", "port"))
        require(matches(ID, t["id"]) and t["id"] not in trunks, "Invalid or duplicate trunk ID.")
        require(isinstance(t["peer_ip"], str), "Trunk requires an exact IPv4 address.")
        try:
            ip = ipaddress.IPv4Address(t["peer_ip"])
        except (ValueError, TypeError):
            raise ValueError("Trunk requires an exact IPv4 address.") from None
        require(not (ip.is_unspecified or ip.is_loopback or ip.is_multicast or ip.is_link_local or ip.is_reserved),
                "Trunk requires a usable unicast IPv4 peer.")
        require(str(ip) not in ips, "Each trunk must have a distinct peer IP.")
        require(integer(t["port"], 1, 65535), "Invalid trunk port.")
        ips.add(str(ip))
        trunks.add(t["id"])

    inbound = set()
    for r in config["inbound"]:
        fields(r, ("trunk", "did", "target"))
        require(isinstance(r["trunk"], str) and r["trunk"] in trunks, "Unknown inbound trunk.")
        require(matches(DID, r["did"]), "Invalid inbound DID.")
        require(isinstance(r["target"], str) and r["target"] in targets, "Unknown inbound target.")
        key = (r["trunk"], r["did"])
        require(key not in inbound, "Duplicate inbound DID on trunk.")
        inbound.add(key)

    patterns = []
    for r in config["outbound"]:
        fields(r, ("trunk", "prefix", "length", "strip", "extensions"))
        require(isinstance(r["trunk"], str) and r["trunk"] in trunks, "Unknown outbound trunk.")
        require(matches(PREFIX, r["prefix"]), "Outbound prefix must contain 1–6 digits.")
        require(integer(r["length"], 7, 21) and len(r["prefix"]) < r["length"],
                "Outbound total length must be 7–21 digits, longer than the prefix.")
        require(integer(r["strip"], 0, len(r["prefix"])) and 7 <= r["length"] - r["strip"] <= 15,
                "After stripping the access prefix, destination must be 7–15 digits.")
        member_list(r["extensions"], available, "Outbound route")
        for old in patterns:
            overlap = r["prefix"].startswith(old["prefix"]) or old["prefix"].startswith(r["prefix"])
            require(not (overlap and r["length"] == old["length"] and
                         set(r["extensions"]) & set(old["extensions"])),
                    "Overlapping outbound patterns for the same extension.")
        patterns.append(r)
    return config


def outbound_users(config):
    return {n for r in config["outbound"] for n in r["extensions"]}


def render_routing(pjsip, dial, config):
    # All inputs have already passed validate_config.
    for g in sorted(config["groups"], key=lambda g: g["number"]):
        destinations = "&".join("PJSIP/" + n for n in g["members"])
        dial.extend([f"exten => {g['number']},1,Dial({destinations},{g['timeout']})",
                     " same => n,Hangup()"])

    for t in sorted(config["trunks"], key=lambda t: t["id"]):
        name = "trunk-" + t["id"]
        ip = t["peer_ip"]
        pjsip.extend([
            f"\n[{name}]", "type=endpoint", "transport=pbx2-udp",
            f"context=pbx2-in-{t['id']}", "disallow=all", "allow=ulaw,alaw",
            f"aors={name}", "identify_by=ip", "direct_media=no",
            "force_rport=yes", "rewrite_contact=yes", "rtp_symmetric=yes",
            "deny=0.0.0.0/0", f"permit={ip}/32",
            f"\n[{name}]", "type=aor", f"contact=sip:{ip}:{t['port']}",
            "qualify_frequency=60",
            f"\n[{name}-identify]", "type=identify", f"endpoint={name}", f"match={ip}/32",
        ])
        # An inbound peer must never inherit an outbound calling context.
        dial.extend(["", f"[pbx2-in-{t['id']}]"])
        for r in sorted(config["inbound"], key=lambda r: r["did"]):
            if r["trunk"] == t["id"]:
                dial.append(f"exten => {r['did']},1,Goto(pbx2-internal,{r['target']},1)")

    for user in sorted(outbound_users(config)):
        dial.extend(["", f"[pbx2-user-{user}]", "include => pbx2-internal"])
        for r in config["outbound"]:
            if user not in r["extensions"]:
                continue
            pattern = "_" + r["prefix"] + "X" * (r["length"] - len(r["prefix"]))
            # EXTEN is constrained by the fixed digit pattern above.
            number = "${EXTEN:" + str(r["strip"]) + "}"
            dial.extend([f"exten => {pattern},1,Dial(PJSIP/{number}@trunk-{r['trunk']},60)",
                         " same => n,Hangup()"])
