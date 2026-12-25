# -*- encoding: utf-8 -*-
"""
keri.app.cli.common.existing module

"""

import getpass
import sys
import time
from contextlib import contextmanager

import pykka

from ...kering import AuthError, ConfigurationError
from ...core import Parser
from ...app import Habery, Keeper, Organizer
from ...help import helping
from ...kering import Version


def setupHby(name, base="", bran=None, cf=None, temp=False, noPrompt=False, version=None):
    """ Create Habery off of existing directory

    Parameters:
        name(str): name of habitat to create
        base(str): optional base directory prefix
        bran(str): optional passcode if the Habery was created encrypted
        cf (Configer): optional configuration for loading reference data
        temp (bool): True means create database in /tmp
        noPrompt (bool): True means not prompt. Default to False

    Returns:
        Habery:  the configured habery

    """
    ks = Keeper(name=name,
                base=base,
                temp=temp,
                cf=cf,
                reopen=True)
    aeid = ks.gbls.get('aeid')
    if aeid is None:
        print("Keystore must already exist, exiting")
        sys.exit(-1)

    ks.close()

    retries = 0
    while True:
        try:
            if bran:
                bran = bran.replace("-", "")

            retries += 1
            hby = Habery(name=name, base=base, bran=bran, cf=cf, free=True, version=version if version is not None else Version)
            break
        except (AuthError, ValueError) as e:
            print(e)
            if noPrompt:
                raise e
            if retries >= 3:
                raise AuthError("too many attempts")
            print("Valid passcode required, try again...")
            bran = getpass.getpass("Passcode: ")
    return hby


@contextmanager
def closing(hby, *others):
    """
    Context manager for a command that has actors at work. On exit stops all actors
    that use hby and then closes its databases.

    Parameters:
        hby (Habery): to close on exit
        others: to close after hby, such as a Regery
    """
    try:
        yield hby
    finally:
        hby.close(clear=hby.temp)
        for other in others:
            other.close()


def delivered(*futures):
    """Wait until every message is delivered

    Parameters:
        futures: from .send of a Poster

    Raises:
        ConfigurationError: when a message could not be delivered"""
    if not all([future.get() for future in futures]):
        raise ConfigurationError("unable to deliver message, recipient has no endpoint "
                                 "that can be reached")


def flush(*futures, timeout=10.0):
    """Give messages that are on their way some time to arrive

    Parameters:
        futures: of the sending actors
        timeout (float): seconds to wait at most"""
    ends = time.monotonic() + timeout
    for future in futures:
        try:
            future.get(timeout=max(0.0, ends - time.monotonic()))
        except pykka.Timeout:
            pass


def propose(mux, exn, ims):
    """ Log own proposal to a group so that it counts with those of the other members

    Parameters:
        mux (Multiplexor): of the group messages
        exn (SerderKERI): exchange message of the proposal
        ims (bytes): attachments of exn
    """
    local = Parser(version=exn.pvrsn).parse(ims=bytearray(exn.raw + ims),
                                            framed=True,
                                            processive=False)[0]
    mux.exc.logEvent(serder=local.serder, pathed=local.ptds,
                     tsgs=local.tsgs, cigars=local.cigars,
                     essrs=local.essrs)
    mux.add(local.serder)


def contactPrefix(hby, name, known=True):
    """Returns qb64 identifier prefix of a contact

    Parameters:
        hby (Habery): whose contacts to search
        name (str): alias of the contact, or its identifier prefix
        known (bool): True means accept the prefix of any identifier with a KEL too

    Raises:
        ValueError: when name is of no contact or of more than one"""
    if known and name in hby.kevers:
        return name

    contacts = Organizer(hby=hby).findExact("alias", name)
    if len(contacts) == 0:
        raise ValueError(f"no contact found with alias {name!r}")
    if len(contacts) > 1:
        raise ValueError(f"multiple contacts match alias {name!r}, use prefix instead")
    return contacts[0]['id']


@contextmanager
def existingHby(name, base="", bran=None):
    """
    Context manager wrapper for existing Habitat instance.
    Will raise exception if Habitat and database has not already been created.
    Context 'with' statements call .close on exit of 'with' block

    Parameters:
        name(str): name of habitat to create
        base(str): optional base directory prefix
        bran(str): optional passcode if the Habery was created encrypted
    """
    with closing(setupHby(name=name, base=base, bran=bran)) as hby:
        yield hby


@contextmanager
def existingHab(name, alias, base="", bran=None):
    """
    Context manager wrapper for existing Habitat instance.
    Will raise exception if Habitat and database has not already been created.
    Context 'with' statements call .close on exit of 'with' block

    Parameters:
        name(str): name of habitat to create
        alias(str): alias for the identifier required
        base(str): optional base directory prefix
        bran(str): optional passcode if the Habery was created encrypted
    """
    with existingHby(name, base, bran) as hby:
        hab = hby.habByName(name=alias)
        yield hby, hab


def aliasInput(hby):
    habs = list(hby.habs.values())
    if len(habs) == 1:
        return habs[0].name

    while True:
        print("Enter the number of your local AID to use:")
        for idx, hab in enumerate(habs):
            print(f"\t{idx+1}: {hab.name} ({hab.pre})")
        try:
            idx = input("Number: ")
            idx = int(idx) - 1
            if 0 <= idx < len(habs):
                return habs[idx].name
            else:
                print("Invalid number\n")
        except ValueError:
            print("Invalid number\n")


def witnessCodes(wits, codes=None, codeTime=None):
    """Returns authentication code with its datetime for each witness, by prefix

    Parameters:
        wits (list): qb64 identifier prefixes of the witnesses
        codes (list|None): codes of the form witness:code. Asks for those of others
        codeTime (str|None): ISO 8601 datetime of codes. None means now"""
    stamp = helping.fromIso8601(codeTime) if codeTime is not None else helping.nowIso8601()
    auths = {}
    for arg in codes or []:
        (wit, code) = arg.split(":")
        auths[wit] = f"{code}#{stamp}"

    for wit in wits:
        if wit not in auths:
            code = input(f"Entire code for {wit}: ")
            auths[wit] = f"{code}#{helping.nowIso8601()}"

    return auths
