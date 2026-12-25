# -*- encoding: utf-8 -*-
"""
KERI
keri.kli.commands.vc.schema module

"""
import argparse
import json

from .....help import ogler

from .....kering import ConfigurationError, ValidationError
from ....common import setupHby, closing
from .....core import Schemer

logger = ogler.getLogger()

parser = argparse.ArgumentParser(description='Import ACDC JSON schema file into the schema database')
parser.set_defaults(handler=lambda args: import_schema(args))
parser.add_argument('--name', '-n', help='keystore name and file location of KERI keystore', required=True)
parser.add_argument('--base', '-b', help='additional optional prefix to file location of KERI keystore',
                    required=False, default="")
parser.add_argument('--passcode', '-p', help='21 character encryption passcode for keystore (is not saved)',
                    dest="bran", default=None)  # passcode => bran
parser.add_argument('--schema', '-s', help='path to ACDC JSON schema file to import', required=True)


def import_schema(args):
    """ Command line handler for importing ACDC JSON schema files

    """
    with closing(setupHby(name=args.name, base=args.base, bran=args.bran)) as hby:
        importSchema(hby, args.schema)


def importSchema(hby, path):
    """ Import ACDC JSON schema file into the schema database

    Parameters:
        hby (Habery): to import into
        path (str): of the file

    """
    try:
        # Read the schema file
        with open(path, 'rb') as f:
            raw = f.read()

        # Create Schemer instance which validates the schema
        schemer = Schemer(raw=raw)

        # Store the schema in the database
        hby.db.schema.pin(keys=(schemer.said,), val=schemer)

        print(f"Schema successfully imported with SAID: {schemer.said}")

    except FileNotFoundError:
        raise ConfigurationError(f"Schema file not found: {path}")
    except json.JSONDecodeError as e:
        raise ConfigurationError(f"Invalid JSON in schema file: {e}")
    except ValidationError as e:
        raise ConfigurationError(f"Schema validation failed: {e}")
    except Exception as e:
        raise ConfigurationError(f"Error importing schema: {e}")
