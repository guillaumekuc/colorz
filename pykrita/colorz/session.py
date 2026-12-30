"""What the dockers of all Krita windows share."""
import functools

import krita

from . import link


class Session:
    def __init__(self):
        self.pairs = {}         # Krita window -> pair.Pair, while linked

    @functools.cached_property
    def link(self):
        return link.Link.loads(krita.Krita.instance().readSetting("colorz", "link", ""))

    def save(self):
        krita.Krita.instance().writeSetting("colorz", "link", self.link.dumps())
