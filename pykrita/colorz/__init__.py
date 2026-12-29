from krita import DockWidgetFactory, DockWidgetFactoryBase, Krita

from .docker import OklchDocker

Krita.instance().addDockWidgetFactory(
    DockWidgetFactory("colorz", DockWidgetFactoryBase.DockRight, OklchDocker))
