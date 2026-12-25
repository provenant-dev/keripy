# -*- encoding: utf-8 -*-
"""
KERI
keri.kli.commands module

"""

import argparse
import time
import datetime
import os
import json
import sys

from ....help import ogler

from ...common import Parsery, Colors, Symbols, setupHby, aliasInput, closing

from ....kering import ConfigurationError
from ....app import MailboxDirector, Notifier
from ....core import Schemer
from ....help import helping
from ....peer import Exchanger, cloneMessage
from ....vc import loadHandlers, Ipex
from ....vdr import Regery, Verifier


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='List notifications related to IPEX protocol messages',
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: listNotes(args))
parser.add_argument('--alias', '-a', help='human readable alias for the identifier to whom the credential was issued',
                    default=None)

parser.add_argument("--verbose", "-V", help="print full JSON of all credentials", action="store_true")
parser.add_argument("--said", "-s", help="display only the SAID of found exn message, one per line.",
                    action="store_true")
parser.add_argument("--type", "-t", help="message type to list, options are (apply, offer, agree, grant, submit)")
parser.add_argument("--poll", "-P", help="Poll mailboxes for any IPEX messages", action="store_true")
parser.add_argument("--sent", help="Show messages sent by a local identifier, default is messages received.",
                    action="store_true")


def listNotes(args):
    """ Command line handler for listing IPEX messages

    """
    hby = setupHby(name=args.name, base=args.base, bran=args.bran)
    rgy = Regery(hby=hby, name=args.name, base=args.base)
    with closing(hby, rgy):
        if args.alias is None:
            aliasInput(hby)

        Lister(hby, rgy, verbose=args.verbose, said=args.said, typ=args.type,
               sent=args.sent).list(poll=args.poll)


class Lister:
    """ Prints received or sent IPEX messages """

    def __init__(self, hby, rgy, verbose=False, said=False, typ=None, sent=False):
        """
        Parameters:
            hby (Habery): whose messages to list
            rgy (Regery): for credentials
            verbose (bool): True means print credentials in full
            said (bool): True means print only the SAID of each message
            typ (str|None): of messages to list, such as "grant". None means any
            sent (bool): True means list sent instead of received messages
        """
        self.hby = hby
        self.type = typ
        self.verbose = verbose
        self.said = said
        self.sent = sent
        self.notes = []

        self.notifier = Notifier(hby=hby)
        self.vry = Verifier(hby=hby, reger=rgy.reger)
        exc = Exchanger(hby=hby, handlers=[])
        loadHandlers(hby, exc, self.notifier)
        self.mbx = MailboxDirector.start(hby=hby, topics=['/replay', '/reply', '/credential'],
                                         exc=exc, verifier=self.vry).proxy()
        # as the original, look only after the escrows have been processed once
        self.mbx.processEscrows().get()

    def list(self, poll=False):
        """ Print the messages

        Parameters:
            poll (bool): True means check mailboxes for messages first
        """
        if poll:
            times = self.mbx.times.get()
            end = helping.nowUTC() + datetime.timedelta(seconds=5)
            if not self.said:
                sys.stdout.write(f"Checking mailboxes for any ipex messages")
            sys.stdout.flush()
            while helping.nowUTC() < end:
                if not self.said:
                    sys.stdout.write(".")
                    sys.stdout.flush()
                if "/credential" in times:
                    end = times['/credential'] + datetime.timedelta(seconds=5)
                time.sleep(1.0)
            if not self.said:
                print()

        if not self.said:
            direction = "Sent" if self.sent else "Received"
            print(f"\n{direction} IPEX Messages:")

        self.notes = []

        qs = ("/xip/ipex", "/exn/ipex")
        if self.type is not None:
            qs = tuple(f"{q}/{self.type}" for q in qs)

        for keys, notice in self.notifier.noter.notes.getTopItemIter():
            if notice.pad['a']['r'].startswith(qs):
                self.notes.append(notice)

        for note in self.notes:
            attrs = note.attrs
            said = attrs['d']
            exn, pathed = cloneMessage(self.hby, said)
            if exn is None:
                continue

            sender = exn.ked['i']
            if (sender in self.hby.habs and not self.sent) or (sender not in self.hby.habs and self.sent):
                continue

            if self.said:
                print(exn.said)
            else:
                print()
                match exn.ked['r']:
                    case "/ipex/agree":
                        self.agree(note, exn, attrs)
                    case "/ipex/apply":
                        self.apply(note, exn, attrs)
                    case "/ipex/offer":
                        self.offer(note, exn, attrs)
                    case "/ipex/grant":
                        self.grant(exn)
                    case "/ipex/admit":
                        self.admit(note, exn, attrs)
                    case "/ipex/spurn":
                        self.spurn(note, exn, attrs)
                    case _:
                        print("Unknown Type")
                print()

    def grant(self, exn):
        print(f"GRANT - SAID: {exn.said}")
        sad = exn.ked['e']["acdc"]
        iss = exn.ked['e']['iss']

        schema = sad['s']
        scraw = self.vry.resolver.resolve(schema)
        if not scraw:
            raise ConfigurationError("Credential schema {} not found".format(schema))

        schemer = Schemer(raw=scraw)
        response = self.hby.db.erpy.get(keys=(exn.said,))

        if response is None:
            accepted = f"No {Colors.FAIL}{Symbols.FAILED}{Colors.ENDC}"
            responseType = None
        else:
            accepted = f"Yes {Colors.OKGREEN}{Symbols.CHECKMARK}{Colors.ENDC}"
            rexn, _ = cloneMessage(self.hby, response.qb64)
            responseType = humanResponse(rexn.ked['r'])

        print(f"Credential {sad['d']}:")
        print(f"    Type: {schemer.sed['title']}")
        print(
            f"    Status: Issued {Colors.OKGREEN}{Symbols.CHECKMARK}{Colors.ENDC}")
        print(f"    Issued by {sad['i']}")
        print(f"    Issued on {iss['dt']}")
        print(f"    Already responded? {accepted}")
        if response is not None:
            print(f"    Response: {responseType} ({response.qb64})")

        if self.verbose:
            bsad = json.dumps(sad, indent=2)
            print("    Full Credential:")
            for line in bsad.splitlines():
                print(f"\t{line}")

    def apply(self, note, exn, pathed):
        pass

    def offer(self, note, exn, pathed):
        pass

    def agree(self, note, exn, pathed):
        pass

    def spurn(self, note, exn, pathed):
        print(f"SPURN - SAID: {exn.said}")
        dig = exn.ked['p']
        spurned, _ = cloneMessage(self.hby, said=dig)

        sroute = spurned.ked['r']
        sverb = os.path.basename(os.path.normpath(sroute))

        print(f"Spurned message type: {sverb.capitalize()}")
        print(f"Spurned message SAID: {spurned.said}")

        if sverb in (Ipex.grant, Ipex.offer):
            sad = spurned.ked['e']["acdc"]

            schema = sad['s']
            scraw = self.vry.resolver.resolve(schema)
            if not scraw:
                raise ConfigurationError("Credential schema {} not found".format(schema))

            schemer = Schemer(raw=scraw)
            print(f"Spurned Credential {sad['d']}:")
            print(f"    Type: {schemer.sed['title']}")

    def admit(self, note, exn, pathed):
        print(f"ADMIT - SAID: {exn.said}")
        dig = exn.ked['p']

        admitted, _ = cloneMessage(self.hby, said=dig)
        sad = admitted.ked['e']["acdc"]

        schema = sad['s']
        scraw = self.vry.resolver.resolve(schema)
        if not scraw:
            raise ConfigurationError("Credential schema {} not found".format(schema))

        schemer = Schemer(raw=scraw)

        print(f"Admitted message SAID: {admitted.said}")

        print(f"Credential {sad['d']}:")
        print(f"    Type: {schemer.sed['title']}")
        print(f"    Status: Accepted {Colors.OKGREEN}{Symbols.CHECKMARK}{Colors.ENDC}")

    def deleteNote(self, keys):
        yn = input(f"\n Delete the notification [Y|n]?")
        if yn in ('', 'y', 'Y'):
            self.notifier.noter.notes.rem(keys=keys)


def humanResponse(route):
    verb = os.path.basename(os.path.normpath(route))
    match verb:
        case "admit":
            return f"{Colors.OKGREEN}Admit{Colors.ENDC}"
        case "spurn":
            return f"{Colors.FAIL}Spurn{Colors.ENDC}"
    return verb.capitalize()
