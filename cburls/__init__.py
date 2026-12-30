"""Class-based URL configuration for Django."""

from .base import (
    BaseViewset,
    IndexViewMixin,
    Viewset,
    ViewsetMeta,
    get_resolver_extra,
    get_viewset,
    route,
)
from .utils import DEFAULT

__all__ = (
    "DEFAULT",
    "BaseViewset",
    "IndexViewMixin",
    "Viewset",
    "ViewsetMeta",
    "get_resolver_extra",
    "get_viewset",
    "route",
)
