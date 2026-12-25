# -*- encoding: utf-8 -*-
"""
KERI
keri.kli.commands module

"""
import argparse
import time
import datetime
import random
import sys

from ....help import ogler

from ...common import Parsery, setupHby, aliasInput, closing, contactPrefix

from ....kering import ConfigurationError
from ....app import MailboxDirector, SeqNoQuerier, Adjudicator
from ....help import helping
from ....app.watching import AdjudicationActor


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Perform key event adjudication on any new key state from watchers.',
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: handle(args))
parser.add_argument('--alias', '-a', help='human readable alias for the identifier to whom the credential was issued',
                    required=True)
parser.add_argument('--toad', '-t', default=None, required=False, type=int,
                    help='int of watcher threshold (threshold of acceptable duplicity)', )
parser.add_argument("--watched", '-W', help="the watched AID or alias to add", required=True)
parser.add_argument("--poll", "-P", help="Poll mailboxes for any issued credentials", action="store_true")


def handle(args):
    """ Command line handler for comparing the key state that watchers of an AID report

    Parameters:
        args(Namespace): parsed command line arguments

    """
    with closing(setupHby(name=args.name, base=args.base, bran=args.bran)) as hby:
        try:
            adjudicate(hby, args)
        except ConfigurationError as e:
            print(f"identifier prefix for {args.name} does not exist, incept must be run first", )


def adjudicate(hby, args):
    """ Compare key states and print the outcome. Updates the local copy when enough
    watchers are ahead

    Parameters:
        hby (Habery): with the local identifier that has the watchers
        args(Namespace): parsed command line arguments
    """
    MailboxDirector.start(hby=hby, topics=['/reply', '/replay'])

    if args.poll:
        end = helping.nowUTC() + datetime.timedelta(seconds=5)
        sys.stdout.write(f"Polling mailboxes")
        sys.stdout.flush()
        while helping.nowUTC() < end:
            sys.stdout.write(".")
            sys.stdout.flush()
            time.sleep(1.0)
        print("\n")

    if not contactPrefix(hby, args.watched):
        raise ValueError(f"unknown watched {args.watched}")

    alias = args.alias if args.alias is not None else aliasInput(hby)
    hab = hby.habByName(alias)
    if hab is None:
        raise ValueError(f"unknown alias {alias}")

    adj = Adjudicator(hby=hby, hab=hab)
    AdjudicationActor.start(adj).proxy().adjudicate(args.watched, args.toad).get()
    cue = adj.cues.pull()

    match cue['kin']:
        case "keyStateConsistent":
            states = cue['states']
            wids = cue["wids"]
            print(f"Local key state is consistent with the {len(states)} (out of "
                  f"{len(wids)} total) watchers that responded")

        case "keyStateLagging":
            bhds = cue["behinds"]
            print("The following watchers are behind the local KEL:")
            for state in bhds:
                print(f"\tWatcher {state.wit} at seq No. {state.sn} with digest: {state.dig}")

            print(f"Recommend the checking those watchers for access to {args.watched} witnesses")

        case "keyStateUpdate":
            ahds = cue["aheads"]
            print(f"Threshold ({args.toad}) satisfying number of watchers ({len(ahds)}) are ahead")
            for state in ahds:
                print(f"\tWatcher {state.wit} at Seq No. {state.sn} with digest: {state.dig}")

            print("Submitting query to update local copy of latest events.")
            state = random.choice(ahds)
            SeqNoQuerier.start(hby=hby, hab=hab, pre=args.watched, sn=state.sn,
                               wits=[state.wit]).proxy().query().get()

        case "keyStateDuplicitous":
            dups = cue["dups"]
            print(f"Duplicity detected for AID {args.watched}, local key state remains intact.")
            for state in dups:
                print(f"\tWatcher {state.wit} at seq No. {state.sn} with digest: {state.dig}")
