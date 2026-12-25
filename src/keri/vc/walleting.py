# -*- encoding: utf-8 -*-
"""
keri.vc.walleting module
"""
from ..acting import Actor
from ..help import ogler

logger = ogler.getLogger()


class Wallet:
    """
    Wallet represents all credentials received or verified"""

    def __init__(self, reger: Reger = None, name="test", temp=False):
        """
        Create a Wallet associated with a Habitat

        Parameters:
            reger: (Reger) the database for the wallet"""
        self.name = name
        self.temp = temp

        from ..vdr import Reger  # dynamic import to avoid circular

        self.reger = reger if reger is not None else Reger(name=self.name, temp=self.temp)

    def getCredentials(self, schema=None):
        """
        Return list of (creder, prefixer, seqner, diger, sigers) for each credential
        that matches schema

        Parameters:
            schema: qb64 SAID of the schema for the credential"""
        saiders = self.reger.schms.get(keys=schema.encode("utf-8"))

        creds = []
        for saider in saiders:
            creder, prefixer, seqner, saider = self.reger.cloneCred(said=saider.qb64)
            creds.append((creder, prefixer, seqner, saider))

        return creds


class WalletActor(Actor):
    """ Processes the escrows and cues of the verifier associated with a wallet"""

    Period = 0.25  # seconds between processing escrows

    def __init__(self, hby, verifier):
        """
        Initialize instance.

        Parameters:
            hby (Habery): database environment
            verifier (Verifier): source of escrows and cues"""
        super().__init__(db=hby.db)
        self.hby = hby
        self.verifier = verifier

    @property
    def witq(self):
        """Proxy of WitnessInquisitor that sends queries"""
        from ..app import WitnessInquisitor  # dynamic to avoid circular
        return self.child(WitnessInquisitor, hby=self.hby)

    def opened(self):
        self.verifier.cues.subscribe(self.me.cue)
        self.sweep()

    def closed(self):
        self.verifier.cues.subscribe(None)

    def sweep(self):
        """Process escrows, again after .Period seconds"""
        self.step(self.verifier.processEscrows)
        self.later(self.Period, self.sweep)

    def cue(self, cue):
        """Handle one cue of the verifier

        Parameters:
            cue (dict): of kind "saved", "query" or "telquery" """
        match cue["kin"]:
            case "saved":
                creder = cue["creder"]
                logger.info("Credential: %s, Schema: %s,  Saved", creder.said, creder.schema)
                logger.info(creder.pretty())
            case "query":
                self.witq.query.defer(**cue["q"])
            case "telquery":
                self.witq.telquery.defer(**cue["q"])
