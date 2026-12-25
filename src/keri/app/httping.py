# -*- encoding: utf-8 -*-
"""
keri.peer.httping module

"""
import datetime
import json
from collections import deque
from dataclasses import dataclass
from http.client import HTTPException
from urllib import parse

import falcon
from ..help import Hict, ogler

from ..kering import (ShortageError, ExtractionError,
                      ColdStartError, sniff, Colds)
from ..core import SerderKERI
from ..end import designature
from ..help import nowUTC
from ..acting import halt
from .clienting import HttpClient


logger = ogler.getLogger()

CESR_CONTENT_TYPE = "application/cesr"
CESR_ATTACHMENT_HEADER = "CESR-ATTACHMENT"
CESR_DESTINATION_HEADER = "CESR-DESTINATION"


class SignatureValidationComponent(object):
    """ Validate SKWA signatures """

    def __init__(self, hby, pre):
        self.hby = hby
        self.pre = pre

    def process_request(self, req, resp):
        """ Process request to ensure has a valid signature from controller

        Parameters:
            req: Http request object
            resp: Http response object

        """
        sig = req.headers.get("SIGNATURE")
        ked = req.media
        ser = json.dumps(ked).encode("utf-8")
        if not self.validate(sig=sig, ser=ser):
            resp.complete = True
            resp.status = falcon.HTTP_401
            return

    def validate(self, sig, ser):
        signages = designature(sig)
        markers = signages[0].markers

        if self.pre not in self.hby.kevers:
            return False

        verfers = self.hby.kevers[self.pre].verfers
        for idx, verfer in enumerate(verfers):
            key = str(idx)
            if key not in markers:
                return False
            siger = markers[key]
            siger.verfer = verfer

            if not verfer.verify(siger.raw, ser):
                return False

        return True


@dataclass
class CesrRequest:
    payload: dict
    attachments: str


def parseCesrHttpRequest(req):
    """
    Parse Falcon HTTP request and create a CESR message from the body of the request and the two
    CESR HTTP headers (Date, Attachment).

    Parameters
        req (falcon.Request) http request object in CESR format:

    """
    if req.content_type != CESR_CONTENT_TYPE:
        raise falcon.HTTPError(falcon.HTTP_NOT_ACCEPTABLE,
                               title="Content type error",
                               description="Unacceptable content type.")

    try:
        data = json.load(req.bounded_stream)
    except ValueError:
        raise falcon.HTTPError(falcon.HTTP_400,
                               title="Malformed JSON",
                               description="Could not decode the request body. The "
                                           "JSON was incorrect.")

    if CESR_ATTACHMENT_HEADER not in req.headers:
        raise falcon.HTTPError(falcon.HTTP_PRECONDITION_FAILED,
                               title="Attachment error",
                               description="Missing required attachment header.")
    attachment = req.headers[CESR_ATTACHMENT_HEADER]

    cr = CesrRequest(
        payload=data,
        attachments=attachment)

    return cr


def createCESRRequest(msg, client, dest, path=None):
    """
    Turns a KERI message into a CESR http request against the provided HttpClient

    Parameters
       msg:  KERI message parsable as Serder.raw
       dest (str): qb64 identifier prefix of destination controller
       client: HttpClient or proxy of one that will send the message as a CESR request
       path (str): path to post to

    Returns
       what client.request returned, so a future of the Response when client is
            a proxy
    """
    path = path if path is not None else "/"

    try:
        serder = SerderKERI(raw=msg)
    except ShortageError as ex:  # need more bytes
        raise ExtractionError("unable to extract a valid message to send as HTTP")
    else:  # extracted successfully
        del msg[:serder.size]  # strip off event from front of ims

    attachments = bytearray(msg)
    body = serder.raw

    headers = Hict([
        ("Content-Type", CESR_CONTENT_TYPE),
        ("Content-Length", len(body)),
        ("connection", "close"),
        (CESR_ATTACHMENT_HEADER, attachments),
        (CESR_DESTINATION_HEADER, dest)
    ])

    return client.request(
        method="POST",
        path=path,
        headers=headers,
        body=body
    )


def streamCESRRequests(client, ims, dest, path=None, headers=None):
    """
    Turns a stream of KERI messages into CESR http requests against the provided HttpClient

    Parameters
       client (Client): HttpClient or proxy of one that will send the message as a CESR request
       ims (bytearray):  stream of KERI messages parsable as Serder.raw
       dest (str): qb64 identifier prefix of destination controller
       path (str): path to post to

    Returns
       list: what client.request returned for each request posted, so futures
            of the Responses when client is a proxy

    """
    path = path if path is not None else "/"
    path = parse.urljoin("/", path)

    cold = sniff(ims)  # check for spurious counters at front of stream
    if cold in (Colds.txt, Colds.bny):  # not message error out to flush stream
        # replace with pipelining here once CESR message format supported.
        raise ColdStartError("Expecting message counter tritet={}"
                                    "".format(cold))

    # Otherwise its a message cold start
    reps = []
    while ims:  # extract and deserialize message from ims
        try:
            serder = SerderKERI(raw=ims)
        except ShortageError as ex:  # need more bytes
            raise ExtractionError("unable to extract a valid message to send as HTTP")
        else:  # extracted successfully
            del ims[:serder.size]  # strip off event from front of ims

        attachment = bytearray()
        while ims and ims[0] != 0x7b:  # not new message so process attachments, must support CBOR and MsgPack
            attachment.append(ims[0])
            del ims[:1]

        body = serder.raw

        headers = headers if headers is not None else Hict()
        heads = (Hict([
            ("Content-Type", CESR_CONTENT_TYPE),
            ("Content-Length", len(body)),
            (CESR_ATTACHMENT_HEADER, attachment),
            (CESR_DESTINATION_HEADER, dest)
        ]))
        heads.update(headers)

        reps.append(client.request(
            method="POST",
            path=path,
            headers=heads,
            body=body
        ))

    return reps


class Inquiry:
    """One HTTP request made with a Clienter and, once it arrives, its response

    Attributes:
        responses (deque): holds the Response once it arrives
        client (ActorRef|None): of the actor that makes the request"""

    def __init__(self):
        self.responses = deque()
        self.client = None


class _Inquirer(HttpClient):
    """Makes one request, delivers its response to an Inquiry and stops"""

    def inquire(self, inquiry, notify, **kwa):
        try:
            inquiry.responses.append(self.request(**kwa))
            if notify is not None:
                notify.defer()
        except (HTTPException, OSError, ValueError) as ex:
            logger.error("HTTP request to %s failed: %s", self.hostname, ex)
        finally:
            self.stop()


class Clienter:
    """Makes HTTP requests that do not wait for one another. Each has its own
    short lived actor.

    Attributes:
        inquiries (list): (Inquiry, datetime) of requests not yet removed"""

    TimeoutClient = 300  # seconds to keep a request before removing it, default is 5 minutes

    def __init__(self):
        self.inquiries = []

    def request(self, method, url, body=None, headers=None, notify=None):
        """Make request without waiting for the response.

        Parameters:
            method (str): HTTP method
            url (str): of the request
            body (str|bytes|None): of the request
            headers (Mapping|None): of the request
            notify (CallableProxy|None): actor method called without arguments
                once the response is in

        Returns:
            Inquiry: whose .responses gets the response. None when there can be no
                connection such as for an unknown host"""
        purl = parse.urlparse(url)
        inquiry = Inquiry()
        try:
            inquiry.client = _Inquirer.start(scheme=purl.scheme,
                                             hostname=purl.hostname,
                                             port=purl.port)
        except Exception as e:
            print(f"error establishing client connection={e}")
            return None

        self.prune()
        self.inquiries.append((inquiry, nowUTC()))
        inquiry.client.proxy().inquire.defer(inquiry, notify, method=method,
                path=f"{purl.path or '/'}{'?' + purl.query if purl.query else ''}",
                headers=headers, body=body)
        return inquiry

    def remove(self, inquiry):
        """Drop inquiry and break off its request if still under way"""
        self.inquiries = [(i, dt) for (i, dt) in self.inquiries if i is not inquiry]
        if inquiry.client is not None:
            halt(inquiry.client, block=False)

    def prune(self):
        """Remove requests that are older than .TimeoutClient"""
        now = nowUTC()
        for inquiry, dt in list(self.inquiries):
            if (now - dt) > datetime.timedelta(seconds=self.TimeoutClient):
                self.remove(inquiry)

    def close(self):
        """Break off all requests"""
        for inquiry, _ in list(self.inquiries):
            self.remove(inquiry)
