# -*- encoding: utf-8 -*-
"""Generic send command (EXN only)

Example:
    kli exn send --sender alice --recipient bob --route /challenge/response --topic challenge --data words='["red","blue"]'

Data formats:
    --data key=value               (repeatable)
    --data '{"json":"object"}'     (single JSON object)
    --data @/path/to/data.json     (JSON object loaded from file)
"""
import argparse
from typing import List

from ...common import Parsery, parseDataItems, delivered, existingHab

from ....app import Poster, Organizer, GroupHab
from ....core import exchange


parser = argparse.ArgumentParser(
    description="Send a generic EXN message with user-supplied route/topic/data",
    parents=[Parsery.keystore()],
)
parser.set_defaults(handler=lambda args: send(args))

parser.add_argument(
    "--sender", "-s", help="local identifier alias (sender)", required=True
)
parser.add_argument(
    "--recipient", "-r", help="recipient alias/contact or AID", required=True
)
parser.add_argument(
    "--route", help="message route, e.g. /challenge/response", required=True
)
parser.add_argument(
    "--topic",
    help="postman topic for forwarded messages, defaults to first segment of route, e.g. challenge/credential",
)
parser.add_argument(
    "--data",
    help="message data/payload: key=value (repeatable), JSON object string, or @file.json",
    action="append",
    default=[],
)


def send(args):
    """ Command line handler for sending an exn message """
    sendExn(name=args.name, base=args.base, bran=args.bran, sender=args.sender,
            recipient=args.recipient, route=args.route, topic=args.topic,
            data_items=args.data)


def resolveRecipient(org: Organizer, hby, recipient: str) -> str:
    """Resolve a recipient that may be a contact alias or an AID.

    If the recipient is a known AID in hby.kevers, it is returned directly.
    Otherwise, an exact contact alias lookup is performed.

    Raises:
        ValueError: if no contact or multiple contacts match
    """
    if recipient in hby.kevers:
        return recipient

    matches = org.findExact("alias", recipient)
    if len(matches) == 0:
        raise ValueError(f"no contact found with alias {recipient!r}")
    if len(matches) > 1:
        raise ValueError(f"multiple contacts match alias {recipient!r}, use prefix instead")
    return matches[0]["id"]


def sendExn(name: str, base: str, bran: str, sender: str, recipient: str, route: str,
            topic: str | None, data_items: List[str]):
    """ Send a signed exn message with the given route and data

    Parameters:
        name (str): name of the keystore
        base (str): optional prefix to file location of the keystore
        bran (str): passcode of the keystore
        sender (str): alias of the local identifier that sends
        recipient (str): contact alias or qb64 identifier prefix of the recipient
        route (str): of the message
        topic (str|None): of the mailbox. None means the first segment of route
        data_items (list[str]): payload as key=value, JSON object or @file.json
    """
    topic = topic if topic else route.strip("/").split("/")[0]

    with existingHab(name=name, alias=sender, base=base, bran=bran) as (hby, hab):
        postman = Poster.start(hby=hby).proxy()

        if hab is None:
            raise ValueError(f"invalid sender alias {sender}")

        dest = resolveRecipient(Organizer(hby=hby), hby, recipient)

        payload = dict(parseDataItems(data_items))
        senderHab = hab.mhab if isinstance(hab, GroupHab) else hab

        exn = exchange(route=route, attributes=payload, sender=senderHab.pre)
        ims = hab.endorse(serder=exn, last=False, framed=True)
        del ims[: exn.size]

        delivered(postman.send(
            src=senderHab.pre,
            dest=dest,
            topic=topic,
            serder=exn,
            attachment=ims,
        ))

        print("Sent EXN message")
        print(exn.pretty())
