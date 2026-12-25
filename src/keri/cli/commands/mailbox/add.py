# -*- encoding: utf-8 -*-
"""
KERI
keri.kli.commands module

"""
import argparse

from ....help import Hict, ogler

from ...common import Parsery, contactPrefix, existingHab

from ....kering import Roles
from ....app import GroupHab, WitnessPublisher, httpClient
from ....app.clienting import formData
from ....acting import halt


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Add mailbox role',
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: add(args))
parser.add_argument('--alias', '-a', help='human readable alias for the identifier to whom the credential was issued',
                    required=True)
parser.add_argument("--mailbox", '-w', help="the mailbox AID or alias to add", required=True)


def add(args):
    """ Command line handler for adding a mailbox to an identifier """
    addMailbox(name=args.name, alias=args.alias, base=args.base, bran=args.bran,
               mailbox=args.mailbox)


def addMailbox(name, alias, base, bran, mailbox):
    """ Authorize a mailbox for an identifier, at the mailbox and at the witnesses

    Parameters:
        name (str): name of the keystore
        alias (str): of the local identifier
        base (str): optional prefix to file location of the keystore
        bran (str): passcode of the keystore
        mailbox (str): contact alias or qb64 identifier prefix of the mailbox
    """
    with existingHab(name=name, alias=alias, base=base, bran=bran) as (hby, hab):
        eid = contactPrefix(hby, mailbox)
        if not eid:
            raise ValueError(f"unknown mailbox {mailbox}")

        if isinstance(hab, GroupHab):
            raise ValueError("watchers for multisig AIDs not currently supported")

        witpub = WitnessPublisher.start(hby=hby).proxy()

        kel = hab.replay()
        msg = hab.reply(route="/end/role/add", data=dict(cid=hab.pre, role=Roles.mailbox, eid=eid))
        hab.psr.parseOne(ims=bytes(msg))  # make copy to preserve

        contentType, body = formData(dict(kel=kel.decode("utf-8"), rpy=msg.decode("utf-8")))
        client = httpClient(hab, eid)
        try:
            rep = client.request(method="POST", path=f"{client.path.get()}/mailboxes",
                                 headers=Hict([("Content-Type", contentType)]), body=body).get()
        finally:
            halt(client)

        if rep.status == 200:
            msg = hab.replyEndRole(cid=hab.pre, role=Roles.mailbox)
            witpub.publish(pre=hab.pre, msg=bytes(msg)).get()
            print(f"Mailbox {eid} added for {hab.name}")
        else:
            print(rep.status, rep.data)
