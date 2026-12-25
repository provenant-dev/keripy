# -*- encoding: utf-8 -*-
"""
KERI
keri.kli.commands module

"""
import argparse
import json

import qrcode
from ....help import Hict, ogler

from ...common import Parsery, contactPrefix, existingHab

from ....app import httpClient, CESR_DESTINATION_HEADER

from ....core import Matter
from ....app.clienting import formData
from ....acting import halt


logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Perform authentication against an witness to get a OTP code',
                                 parents=[Parsery.keystore()])
parser.set_defaults(handler=lambda args: auth(args))
parser.add_argument('--alias', '-a', help='human readable alias for the identifier to whom the credential was issued',
                    required=True)
parser.add_argument("--witness", '-w', help="the witness AID or alias to authenticate against", required=True)
parser.add_argument("--url-only", '-u', dest="url", help="display only the URL (no QR Code).", required=False,
                    action="store_true")


def auth(args):
    """ Command line handler for enrolling for two factor authentication at a witness """
    enroll(name=args.name, alias=args.alias, base=args.base, bran=args.bran,
           witness=args.witness, urlOnly=args.url)


def enroll(name, alias, base, bran, witness, urlOnly):
    """ Get a time based one time passcode (TOTP) secret from a witness and print it as
    otpauth URL

    Parameters:
        name (str): name of the keystore
        alias (str): of the local identifier
        base (str): optional prefix to file location of the keystore
        bran (str): passcode of the keystore
        witness (str): contact alias or qb64 identifier prefix of the witness
        urlOnly (bool): True means do not print a QR code of the URL too
    """
    with existingHab(name=name, alias=alias, base=base, bran=bran) as (hby, hab):
        wit = contactPrefix(hby, witness)
        if not wit:
            raise ValueError(f"unknown witness {witness}")

        body = bytearray()
        for msg in hab.db.clonePreIter(pre=hab.pre, version=hab.kever.serder.pvrsn):
            body.extend(msg)

        fields = dict(kel=body.decode("utf-8"))

        if hab.kever.delegated:
            delkel = bytearray()
            dkever = hab.kevers[hab.kever.delpre]
            for msg in hab.db.clonePreIter(hab.kever.delpre,
                                           version=dkever.serder.pvrsn):
                delkel.extend(msg)

            fields['delkel'] = delkel.decode("utf-8")

        contentType, form = formData(fields)
        client = httpClient(hab, wit)
        try:
            rep = client.request(method="POST", path=f"{client.path.get()}/aids",
                                 headers=Hict([("Content-Type", contentType),
                                               (CESR_DESTINATION_HEADER, wit)]),
                                 body=form).get()
        finally:
            halt(client)

        if rep.status != 200:
            raise ValueError(rep.body)

        data = json.loads(rep.body)
        m = Matter(qb64=data["totp"])  # refactor this to use cipher
        d = Matter(qb64=hab.decrypt(ser=m.raw))
        otpurl = f"otpauth://totp/KERIpy:{wit}?secret={d.raw.decode('utf-8')}&issuer=KERIpy"

        if not urlOnly:
            qr = qrcode.QRCode()
            qr.add_data(otpurl)
            qr.print_ascii()

        print(otpurl)
