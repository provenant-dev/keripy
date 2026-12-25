import argparse

from .....help import ogler

from ....common import Parsery, setupHby, closing

from .....app import MailboxDirector, Counselor
from .....core import SerderKERI
from .....vdr import Regery


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Checks the status of a credential registry', 
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: registryStatus(args))
parser.add_argument('--registry-name', '-r', help='Human readable name for registry, defaults to name of Habitat',
                    default=None, required=True)
parser.add_argument("--verbose", "-V", help="print JSON of all current events", action="store_true")


def registryStatus(args):
    """ Command line handler for printing the status of a credential registry """
    printRegistry(name=args.name, base=args.base, bran=args.bran,
                  registryName=args.registry_name, verbose=args.verbose)


def printRegistry(name, base, bran, registryName, verbose):
    """ Print the status of a credential registry

    Parameters:
        name (str): name of the keystore
        base (str): optional prefix to file location of the keystore
        bran (str): passcode of the keystore
        registryName (str): local name of the registry
        verbose (bool): True means print the events of the registry too
    """
    hby = setupHby(name=name, base=base, bran=bran)
    rgy = Regery(hby=hby, name=name, base=base)
    with closing(hby, rgy):
        Counselor.start(hby=hby)
        mbx = MailboxDirector.start(hby=hby, topics=["/receipt", "/multisig", "/replay"]).proxy()
        # as the original, look only after the escrows have been processed once
        mbx.processEscrows().get()

        reg = rgy.registryByName(registryName)
        print(f"Registry:  {reg.regk}")
        print(f"Seq No.  {reg.tever.sn}")
        print(f"    Controlling Identifier:  {reg.hab.pre}")
        print()
        if reg.tever.noBackers:
            print("Backers: Not supported")
        else:
            print("\nBackers:")
            print("Count:\t\t{}".format(len(reg.tever.baks)))
            print("Threshold:\t{}".format(reg.tever.toad))

        if reg.estOnly:
            print("Events:\tEstablishment Only")
        else:
            print("Events:\tInteraction Allowed")
        print()

        if verbose:
            cloner = reg.reger.clonePreIter(pre=reg.regk, fn=0)  # create iterator at 0
            for msg in cloner:
                srdr = SerderKERI(raw=msg)
                print(srdr.pretty())
                print()
