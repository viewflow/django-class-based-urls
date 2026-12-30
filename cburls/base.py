# Copyright (c) 2017-2020, Mikhail Podgurskiy
# All Rights Reserved.

# This work is dual-licensed under AGPL defined in file 'LICENSE' with
# LICENSE_EXCEPTION and the Commercial license defined in file 'COMM-LICENSE',
# which is part of this source code package.
import copy
import types
import warnings
from collections import OrderedDict, defaultdict, namedtuple
from functools import lru_cache
from typing import Any, Optional

from django.urls import (
    ResolverMatch,
    URLPattern,
    URLResolver,
    get_resolver,
    get_urlconf,
    include,
    path,
    reverse,
)
from django.urls.resolvers import RoutePattern
from django.views.generic import RedirectView

from .utils import (
    DEFAULT,
    camel_case_to_underscore,
    list_path_components,
    strip_suffixes,
)


class _UrlName(str):
    """Carry the matched viewsets through Django's outer URL resolvers."""

    def __init__(self, value):
        self.extra = {}


class _URLResolver(URLResolver):
    def __init__(self, *args, **kwargs) -> None:
        self.extra = kwargs.pop("extra", {})
        super().__init__(*args, **kwargs)

    def resolve(self, *args, **kwargs) -> ResolverMatch:
        result = super().resolve(*args, **kwargs)
        if not isinstance(result.url_name, _UrlName):
            result.url_name = _UrlName(result.url_name)

        result.url_name.extra = {**self.extra, **result.url_name.extra}
        return result


@lru_cache
def _mount_namespaces(resolver):
    """Index the full namespace of each outer viewset once per URLconf."""
    mounts = defaultdict(set)

    def visit(resolver, names):
        for pattern in resolver.url_patterns:
            if isinstance(pattern, _URLResolver):
                # Nested route() declarations already have a parent chain.
                viewset = pattern.extra.get("viewset")
                mounts[id(viewset)].add(":".join(names))
            elif isinstance(pattern, URLResolver):
                prefix = (pattern.namespace,) if pattern.namespace else ()
                visit(pattern, names + prefix)

    visit(resolver, ())
    # A reused instance can have several mounts. Don't pick one by URL order.
    return {key: names.pop() for key, names in mounts.items() if len(names) == 1}


Route = namedtuple("Route", ["prefix", "viewset"])


def route(prefix, viewset: "BaseViewset") -> Route:
    """Mount a child viewset, e.g. cities_path = route("cities/", CityViewset())."""
    if not isinstance(viewset, BaseViewset):
        raise ValueError(
            f"route(...) second argument should be a viewset instance, got {viewset} instead"
        )
    return Route(prefix, viewset)


class BaseViewset:
    """
    Base class for defining a class-based Django routing configuration.

    Attributes:
        app_name (Optional[str]): The name of the application associated with this viewset.
        namespace (Optional[str]): The namespace for the URLs of this viewset.
        parent_namespace (Optional[str]): Explicit namespace for an enclosing
            Django include(). Inferred when the viewset has one mount.
        extra_kwargs: Parameter names in the route prefix, in path order.
    """

    app_name: str | None = None
    namespace: str | None = None
    parent_namespace: str | None = None
    extra_kwargs: list[str] | None = None

    def __init__(self) -> None:
        super().__init__()
        self._parent: BaseViewset | None = None

    @property
    def parent(self) -> Optional["BaseViewset"]:
        """
        Get the parent viewset.

        Returns:
            Optional[BaseViewset]: The parent viewset, if any.
        """
        return self._parent

    @parent.setter
    def parent(self, value: "BaseViewset") -> None:
        """
        Set the parent viewset. This can only be set once.

        Args:
            value (BaseViewset): The viewset to set as the parent.

        Raises:
            Warning: If the parent is being set more than once or if the viewset
                     already has an explicit parent namespace.
        """
        if self._parent is not None:
            warnings.warn(
                f"Viewset {self.__class__.__name__} parent could be set only once",
                Warning,
            )
        if self.parent_namespace is not None:
            warnings.warn(
                f"Viewset {self.__class__.__name__} already has explicit parent namespace",
                Warning,
            )
        self._parent = value

    @property
    def urls(self):
        raise NotImplementedError("Subclass should override this")

    def get_route_kwargs(
        self, match: ResolverMatch | None, /, **kwargs
    ) -> dict[str, Any]:
        """Fill missing route parameters from the current URL match.

        Views and the reverse template tag pass explicit values such as pk
        in kwargs. Override this method to supply other route defaults.
        """
        if match is not None and self.extra_kwargs:
            prefix = {
                key: match.kwargs[key]
                for key in self.extra_kwargs
                if key in match.kwargs
            }
            kwargs = {**prefix, **kwargs}
        if self.parent is not None:
            return self.parent.get_route_kwargs(match, **kwargs)
        return kwargs

    def reverse(
        self,
        viewname: str,
        args: list[Any] | None = None,
        kwargs: dict[str, Any] | None = None,
        current_app: str | None = None,
    ) -> str:
        """Reverse a local route name on this mounted viewset, without a request.

        Supply all path parameters, including those of the parent routes::

            cities = countries.cities_path.viewset
            cities.reverse("detail", kwargs={"country_pk": 7, "pk": 42})

        In a view, use get_route_kwargs(request.resolver_match, pk=42) to
        fill in the parent parameters from the current URL.
        """
        names = [viewname]
        current = self
        while current is not None:
            namespace = current.namespace or current.app_name
            if current.parent is None and current.parent_namespace is None:
                mounts = _mount_namespaces(get_resolver(get_urlconf()))
                namespace = mounts.get(id(current), namespace)
            if namespace:
                names.append(namespace)
            if current.parent is None and current.parent_namespace:
                names.append(current.parent_namespace)
            current = current.parent

        return reverse(
            ":".join(reversed(names)), args=args, kwargs=kwargs, current_app=current_app
        )

    def has_view_permission(self, user, obj=None):
        """Allow access by default. Applications can override this hook."""
        return True


class ViewsetMeta(type):
    """Collect paths in declaration order, with subclass overrides first."""

    def __new__(mcs, name, bases, attrs):
        # Paths declared in this class body, in declaration order.
        own_declared_patterns = OrderedDict(
            (key, value)
            for key, value in attrs.items()
            if key.endswith("_path")
            if not key.startswith("get_")
        )
        attrs["own_declared_patterns"] = own_declared_patterns

        new_class = super().__new__(mcs, name, bases, attrs)

        # Own paths first (so a class can override which view answers the index
        # url), then the bases' *already collected* order. Taking it from the
        # bases rather than re-deriving it from the MRO is what makes a subclass
        # that declares no paths of its own inherit its parent's order verbatim:
        # otherwise merely subclassing an app reshuffles its url patterns, and
        # `IndexViewMixin` -- which redirects to the first non-parameterized
        # path -- lands somewhere else than the parent does.
        declared_patterns = OrderedDict(own_declared_patterns)
        for base in reversed(bases):
            for key, value in getattr(base, "declared_patterns", {}).items():
                declared_patterns.setdefault(key, value)

        # `some_path = None` in a subclass drops the inherited path. The value
        # kept above is the most derived one, so a re-declaration further down
        # the MRO stays dropped only if the derived class asked for it.
        new_class.declared_patterns = OrderedDict(
            (key, value)
            for key, value in declared_patterns.items()
            if value is not None
        )

        return new_class


class Viewset(BaseViewset, metaclass=ViewsetMeta):
    """Group Django URL patterns and child viewsets in attributes ending in _path.

    Declare a view with path() and a child viewset with route(). Each mount
    gets its own children, so reverse URLs on the instance under that mount.
    """

    viewsets = None
    urlpatterns = None

    def __init__(self, **initkwargs):
        super().__init__()
        self._urls_cache = None

        # customize instance attributes
        for key, value in initkwargs.items():
            if key.startswith("_"):
                raise TypeError(
                    f"You tried to pass the private {key} name as a "
                    f"keyword argument to {self.__class__.__name__}(). Don't do that."
                )
            if not hasattr(self.__class__, key):
                raise TypeError(
                    f"{self.__class__.__name__}() received an invalid keyword {key}. Viewset constructor "
                    "only accepts arguments that are already "
                    "attributes of the class."
                )
            setattr(self, key, value)

        self._clone_children()

    def _clone_children(self):
        # A mount owns the entire route tree. Sharing a grandchild would
        # make its reverse() follow the last site that registered it.
        def clone(viewset):
            child = copy.copy(viewset)
            if isinstance(child, Viewset):
                child._parent = None
                child._urls_cache = None
                child._clone_children()
            return child

        self._children = []
        # clone additional routes
        if self.viewsets:
            self.viewsets = [clone(viewset) for viewset in self.viewsets]
            self._children += self.viewsets

        # clone route instances
        for attr_name in self.declared_patterns:
            attr_value = self.__dict__.get(attr_name, getattr(type(self), attr_name))
            if isinstance(attr_value, Route):
                viewset = clone(attr_value.viewset)
                viewset.extra_kwargs = list_path_components(attr_value.prefix)
                setattr(self, attr_name, Route(attr_value.prefix, viewset))
                self._children.append(viewset)

    def _create_url_pattern(self, value):
        if isinstance(value, (URLPattern, URLResolver)):
            return value
        elif isinstance(value, Route):
            value.viewset.parent = self
            patterns, app_name, namespace = value.viewset.urls
            pattern = path(
                value.prefix if value.prefix else "",
                include((patterns, app_name), namespace=namespace),
            )
            return pattern
        else:
            raise ValueError(f"{self.__class__.__name__} got unknown url entry {value}")

    def _get_urls(self):
        """
        Collect URLs from the instance attributes.
        """
        urlpatterns = []

        # url overrides
        for url_entry in self.urlpatterns or []:
            urlpatterns.append(self._create_url_pattern(url_entry))

        # class attributes
        for attr_name in self.declared_patterns:
            attr_value = getattr(self, attr_name)
            if isinstance(attr_value, types.FunctionType) or attr_value is None:
                continue
            urlpatterns.append(self._create_url_pattern(attr_value))

        # additional routes
        for viewset in self.viewsets or []:
            if viewset.app_name is None:
                viewset.app_name = camel_case_to_underscore(
                    strip_suffixes(
                        viewset.__class__.__name__,
                        ["App", "Application", "Viewset", "Admin", "Flow"],
                    )
                )
                assert viewset.app_name, f"Can't provide auto name for a {viewset}"
            urlpatterns.append(
                self._create_url_pattern(route(f"{viewset.app_name}/", viewset))
            )

        return urlpatterns

    def _get_resolver_extra(self):
        return {"viewset": self}

    def filter_kwargs(self, view_class, **kwargs):
        return {
            name: value
            for name, value in kwargs.items()
            if hasattr(view_class, name)
            if value is not DEFAULT
        }

    @property
    def urls(self):
        namespace = self.namespace
        if namespace is None:
            namespace = self.app_name
        if self._urls_cache is None:
            self._urls_cache = self._get_urls()

        pattern = RoutePattern("", is_endpoint=False)
        resolver = _URLResolver(
            pattern, self._urls_cache, extra=self._get_resolver_extra()
        )
        return [resolver], self.app_name, namespace


def _get_index_url(patterns, prefix="./"):
    """Find a concrete destination without guessing path parameters."""
    for pattern in sorted(
        patterns, key=lambda item: getattr(item, "name", "") != "index"
    ):
        if not isinstance(pattern.pattern, RoutePattern):
            continue
        # Django can copy parent converters onto a namespaced child resolver.
        # Only parameters in the local segment need a value for this redirect.
        segment = str(pattern.pattern)
        if list_path_components(segment):
            continue
        target = prefix + segment
        if isinstance(pattern, URLResolver):
            if result := _get_index_url(pattern.url_patterns, target):
                return result
        elif getattr(pattern.callback, "view_class", None) is not _IndexRedirectView:
            return target


class _IndexRedirectView(RedirectView):
    viewset = None

    def get_redirect_url(self, *args, **kwargs):
        if self.viewset:
            redirect = _get_index_url(self.viewset.urls[0])
            if redirect is None:
                raise ValueError(
                    "Can't determine index url. Please add an explicit "
                    "`index_path = path('', RedirectView.as_view(url='...'), name='index')`"
                    " declaration for the viewset"
                )
            return redirect
        return super().get_redirect_url(*args, **kwargs)


class IndexViewMixin(metaclass=ViewsetMeta):
    """
    Redirect from / to the first non-parameterized view of the Viewset class.
    """

    @property
    def index_path(self):
        return path("", _IndexRedirectView.as_view(viewset=self), name="index")
