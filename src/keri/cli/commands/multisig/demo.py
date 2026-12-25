import argparse
import json
from concurrent.futures import ThreadPoolExecutor

from .incept import inceptGroup


parser = argparse.ArgumentParser(description="Run a demo collection of witnesses")
parser.set_defaults(handler=lambda args: demo(args))
parser.add_argument('--file', '-f', help='Filename to use to create the identifier', default="", required=True)


def demo(args):
    """ Create the group identifier of the file with three local members at once """
    with open(args.file) as f:
        opts = json.load(f)

    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(inceptGroup, name=f"multisig{i}", group=f"multigroup{i}",
                               **opts) for i in (1, 2, 3)]
        for future in futures:
            future.result()
