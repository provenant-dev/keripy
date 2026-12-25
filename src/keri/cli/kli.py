# -*- encoding: utf-8 -*-
"""
keri.cli module

"""
import multicommand

from .. import help

from ..cli import commands


logger = help.ogler.getLogger()


def main():
    parser = multicommand.create_parser(commands)
    args = parser.parse_args()

    if not hasattr(args, 'handler'):
        parser.print_help()
        return

    try:
        args.handler(args)

    except KeyboardInterrupt:
        pass

    except Exception as ex:
        import os
        if os.getenv('DEBUG_KLI'):
            import traceback
            traceback.print_exc()
        else:
            print(f"ERR: {ex}")
        return -1


if __name__ == "__main__":
    main()
