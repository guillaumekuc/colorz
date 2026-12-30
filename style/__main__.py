"""python -m style [--summary] [folder ...]: what breaks the coding QC rules."""
import collections
import os
import sys

from . import check

REPOSITORY = os.path.join(os.path.dirname(__file__), "..")


def main():
    folders = [argument for argument in sys.argv[1:] if not argument.startswith("--")]
    violations = check.check_folders(folders or check.default_folders(REPOSITORY))
    if "--summary" in sys.argv:
        for rule, count in collections.Counter(found.rule for found in violations).items():
            print("%4d %s" % (count, rule))
    else:
        for found in violations:
            print("%s:%d %s: %s" % found)

    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main())
