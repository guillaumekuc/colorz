import functools

import krita

from . import docker, session

krita.Krita.instance().addDockWidgetFactory(krita.DockWidgetFactory(
    "colorz", krita.DockWidgetFactoryBase.DockRight,
    functools.partial(docker.OklchDocker, session.Session())))
