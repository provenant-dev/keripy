# -*- encoding: utf-8 -*-
"""
KERI
keri.app.apping module
"""

from ..acting import Actor
from ..help import ogler
from ..help.consoling import Console
from ..db import Baser

logger = ogler.getLogger()


class Consoler(Actor):
    """Manages a command-line serial console

    Reads lines from a serial console, parses simple movement commands,
    and echoes feedback.

    Attributes:
        db (Baser): Database instance used by this actor.
        console (Console): Serial console for input/output."""

    Period = 0.25  # seconds between checks for a line

    def __init__(self, db=None, console=None):
        """Initializes Consoler with optional database and console.

        Parameters:
            db (Baser, optional): Database instance. Defaults to a new
                :class:`~keri.db.basing.Baser` instance if None.
            console (Console, optional): Serial console instance.
                Defaults to a new :class:`~keri.help.consoling.Console`
                instance if None.
        """
        db = db if db is not None else Baser()
        super().__init__(db=db)
        self.db = db
        self.console = console if console is not None else Console()

    def opened(self):
        """Opens the serial console.

        Raises:
            IOError: If the console cannot be opened."""
        if not self.console.reopen():
            raise IOError("Unable to open serial console.")
        self.sweep()

    def closed(self):
        self.console.close()

    def sweep(self):
        """Handle a line if any, again after .Period seconds"""
        self.service()
        self.later(self.Period, self.sweep)
    def service(self):
        """Reads one line from the console and dispatches a movement command.

        Recognized commands (matched on the first character, case-insensitive):

        - ``r`` / ``right``: turn right
        - ``l`` / ``left``: turn left
        - ``w`` / ``walk``: walk 1 step
        - ``s`` / ``stop``: stop"""
        line = self.console.get()
        if not line:
            return
        chunks = line.lower().split()

        if not chunks:
            self.console.put(b"Try one of: l[eft] r[ight] w[alk] s[top]\n")
            return
        verb = chunks[0]

        if verb.startswith(b'r'):
            command = ('turn', 'right')

        elif verb.startswith(b'l'):
            command = ('turn', 'left')

        elif verb.startswith(b'w'):
            command = ('walk', 1)

        elif verb.startswith(b's'):
            command = ('stop', '')

        else:
            self.console.put(b"Invalid command: " + verb + b"\n")
            self.console.put(b"Try one of: l[eft] r[ight] w[alk] s[top]\n")
            return

        self.console.put(b"Did: " +
                         command[0].encode("utf-8") + b" " +
                         str(command[1]).encode("utf-8") + b"\n")
