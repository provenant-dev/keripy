# -*- encoding: utf-8 -*-
"""
KERI
keri.help.consoling module

Non blocking terminal console. Taken from hio.core.serial.serialing of the hio
package, https://github.com/WebOfTrust/hio, licensed under Apache 2.0. See NOTICE
"""
import errno
import os
import platform
import sys

from . import ogler

logger = ogler.getLogger()


class Console:
    """
    Class to manage non blocking interactive I/O on serial console

    Opens non blocking read file descriptor on console
    Use instance method .close to close file descriptor
    Use instance methods .getline to read & .put to write to console
    Needs os module

    Attributes:
        bs (int): max buffer size for each read, defaults to 256
        fd (int):  file descriptor for console
        opened (bool): True means .fd opened, False means .fd closed
        rxbs (bytearray): of received characters (bytes)

    Methods:
        - reopen: closes and reopens .fd, sets .opened
        - close: closes .fd and unsets .opened
        - get: returns chars including newline but no more than bs characters
        - put: puts characters

    Hidden:
        ._line is bytearray of line buffer

    """
    MaxBufSize = 256

    def __init__(self, bs=None):
        """
        Initialization method for instance.
        Creates attributes.
        """
        self.bs = bs if bs is not None else self.MaxBufSize
        self.fd = None  # console file descriptor needs to be opened
        self.opened =  False
        self.rxbs = bytearray()


    def open(self, port=''):
        """
        Opens fd on terminal console in non blocking mode.

        port is the serial port device path name
        or if '' then use os.ctermid() which
        returns path name of console usually '/dev/tty'

        os.O_NONBLOCK makes non blocking io
        os.O_RDWR allows both read and write.
        os.O_NOCTTY don't make this the controlling terminal of the process
        O_NOCTTY is only for cross platform portability BSD never makes it the
        controlling terminal

        Don't use print at same time since it will mess up non blocking reads.

        Works in both canonical and non-canonical input mode.
        In canonical mode, no chars are available to read until eol newline
        is entered and eol is included in the read characters.

        It appears that canonical mode is the default for fd console os.ctermid().
        For other serial port fds  the characters may be  available immediately.

        To debug use os.isatty(fd) which returns True if the file descriptor
        fd is open and connected to a tty-like device, else False.

        On UNIX/macOS systems uses os.ctermid() to get console
        On Windows systems uses console directly via msvcrt
        """
        if not port:
            system = platform.system()
            if system == 'Windows':
                # Windows doesn't need a specific port for console access via msvcrt
                port = None
            else:
                # Unix/macOS use ctermid
                port = os.ctermid()  # default to console

        try:
            if platform.system() == 'Windows':
                # Windows handling through msvcrt
                import msvcrt
                # For Windows, we'll use stdin/stdout file descriptors
                # and rely on msvcrt for non-blocking operations
                self.fd = 0  # Use 0 as a placeholder value for Windows console
                # Check if stdin is a terminal on Windows
                if not os.isatty(sys.stdin.fileno()):
                    logger.error("Error: stdin is not a terminal on Windows\n")
                    return False
                # No specific open operation needed for Windows console via msvcrt
            else:
                # Unix/macOS handling
                self.fd = os.open(port, os.O_NONBLOCK | os.O_RDWR | os.O_NOCTTY)
        except OSError as ex:
            logger.error("Error opening console serial port, %s\n", ex)
            return False

        self.opened = True
        return self.opened


    def reopen(self, **kwa):
        """
        Idempotently opens console
        """
        self.close()
        return self.open()


    def close(self):
        """
        Closes fd.
        """
        if self.fd:
            os.close(self.fd)
        self.fd = None
        del self.rxbs[:]
        self.opened = False


    def put(self, data = b'\n'):
        """
        Writes data bytes to console and return number of bytes from data written.
        """
        if platform.system() == 'Windows':
            # Windows-specific console output
            import msvcrt
            # Write bytes to stdout
            for b in data:
                msvcrt.putch(bytes([b]))
            return len(data)
        else:
            # Unix/macOS
            return os.write(self.fd, data)  # returns number of bytes written


    def get(self, bs=None):
        """
        Gets nonblocking line of bytes from console of up to bs characters
        including eol newline if in bs characters otherwise
        must repeat get until a newline appears.

        Returns empty string if no characters available else returns line.
        Works in both canonical and non-canonical mode
        In canonical mode, no chars are available to read until eol newline
        is entered and eol is included in the read characters.

        Strips eol newline before returning line.
        """
        bs = bs if bs is not None else self.bs
        line = bytearray()

        try:
            if platform.system() == 'Windows':
                # Windows-specific non-blocking read using msvcrt
                import msvcrt
                # Check if any keys are available
                while msvcrt.kbhit():
                    # Read a character and add it to our buffer
                    char = msvcrt.getch()
                    self.rxbs.extend(char)
            else:
                # Unix/macOS non-blocking read
                self.rxbs.extend(os.read(self.fd, bs))
        except OSError as ex1:  # if no chars available generates exception
            # ex.args[0] == ex.errno for better os compatibility
            # the value of a given errno.XXXXX may be different on each os
            # EAGAIN: BSD 35, Linux 11, Windows 11
            # EWOULDBLOCK: BSD 35 Linux 11 Windows 140
            if ex1.args[0] in (errno.EAGAIN, errno.EWOULDBLOCK):
                pass  # No characters available
            else:
                logger.error("Error: Get on Console '%s'."
                              " '%s'\n", self.fd, ex1)
                raise  # re-raise exception ex1

        # Process any complete lines in the buffer
        if (idx := self.rxbs.find(ord(b'\n'))) != -1:
            line.extend(self.rxbs[:idx])  # copy all but newline
            del self.rxbs[:idx+1]  # delete including newline
        elif platform.system() == 'Windows' and (idx := self.rxbs.find(ord(b'\r'))) != -1:
            # On Windows, handle CR as line terminator too
            line.extend(self.rxbs[:idx])  # copy all but CR
            del self.rxbs[:idx+1]  # delete including CR

        return line


    def service(self):
        """
        Service puts and gets
        """
