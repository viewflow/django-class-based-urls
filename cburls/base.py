# Copyright (c) 2017-2020, Mikhail Podgurskiy
# All Rights Reserved.

# This work is dual-licensed under AGPL defined in file 'LICENSE' with
# LICENSE_EXCEPTION and the Commercial license defined in file 'COMM-LICENSE',
# which is part of this source code package.
from __future__ import annotations

import copy
import inspect
import sys
import types
import warnings
from collections import OrderedDict, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import InitVar
from difflib import get_close_matches
from functools import lru_cache
from typing import (
    Any,
    ClassVar,
    ForwardRef,
    Generic,
    NamedTuple,
    TypedDict,
    Union,
    Unpack,
    dataclass_transform,
    get_args,
    get_origin,
    overload,
)

from django.core.exceptions import ImproperlyConfigured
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
from django.utils.functional import Promise
from django.views.generic import RedirectView

from .utils import (
    DEFAULT,
    Default,
    camel_case_to_underscore,
    list_path_components,
    strip_suffixes,
)

if sys.version_info >= (3, 14):
    from annotationlib import Format

if sys.version_info >= (3, 13):
    from typing import TypeVar
else:
    from typing_extensions import TypeVar

type _URL = URLPattern | URLResolver
type _URLConf = tuple[Sequence[_URL], str | None, str | None]


class _UrlName(str):
    """Carry the matched viewsets through Django's outer URL resolvers."""

    def __init__(self, value: str | None) -> None:
        self.extra: dict[str, object] = {}


class _URLResolver(URLResolver):
    def __init__(
        self, pattern: RoutePattern, urls: Sequence[_URL], *, extra: dict[str, object]
    ) -> None:
        self.extra = extra
        super().__init__(pattern, urls)

    def resolve(self, path: str | Promise) -> ResolverMatch:
        result = super().resolve(str(path))
        if not isinstance(result.url_name, _UrlName):
            result.url_name = _UrlName(result.url_name)

        result.url_name.extra = {**self.extra, **result.url_name.extra}
        return result


@lru_cache
def _mount_namespaces(resolver: URLResolver) -> dict[int, str]:
    """Index the full namespace of each outer viewset once per URLconf."""
    mounts: defaultdict[int, set[str]] = defaultdict(set)

    def visit(resolver: URLResolver, names: tuple[str, ...]) -> None:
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


_Parent = TypeVar("_Parent", bound="BaseViewset[Any]", default="BaseViewset[Any]")


class BaseViewset(Generic[_Parent]):
    """Provide namespaced URL reversal for a tree of viewsets.

    ``app_name`` identifies the application. Set ``namespace`` to distinguish
    instances of the same application. For an enclosing Django ``include()``,
    ``parent_namespace`` is inferred when the instance has a single mount.

    ``extra_kwargs`` lists the parameters of the route prefix in path order.
    """

    app_name: str | None = None
    namespace: str | None = None
    parent_namespace: str | None = None
    extra_kwargs: list[str] | None = None

    def __init__(self) -> None:
        super().__init__()
        self._parent: _Parent | None = None

    @property
    def parent(self) -> _Parent | None:
        """
        Get the parent viewset.

        Returns:
            The parent viewset, if any.
        """
        return self._parent

    @parent.setter
    def parent(self, value: _Parent) -> None:
        """
        Set the parent viewset. This can only be set once.

        Args:
            value (BaseViewset): The viewset to set as the parent.

        Raises:
            ImproperlyConfigured: If the parent doesn't match the declared type.
            Warning: If the parent is being set more than once or if the viewset
                     already has an explicit parent namespace.
        """
        _check_parent(self, value)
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
    def urls(self) -> _URLConf:
        raise NotImplementedError("Subclass should override this")

    def get_route_kwargs(
        self, match: ResolverMatch | None, /, **kwargs: object
    ) -> dict[str, object]:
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

    @overload
    def reverse(
        self,
        viewname: str,
        args: Sequence[object] | None = None,
        kwargs: None = None,
        current_app: str | None = None,
    ) -> str: ...

    @overload
    def reverse(
        self,
        viewname: str,
        args: None = None,
        kwargs: Mapping[str, object] | None = None,
        current_app: str | None = None,
    ) -> str: ...

    def reverse(
        self,
        viewname: str,
        args: Sequence[object] | None = None,
        kwargs: Mapping[str, object] | None = None,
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
        current: BaseViewset[Any] | None = self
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

    def has_view_permission(self, user: object, obj: object | None = None) -> bool:
        """Allow access by default. Applications can override this hook."""
        return True


def _parent_hint(alias: object, owner: type) -> tuple[object, type] | None:
    """Follow generic bases to BaseViewset[P], retaining P's defining scope."""
    cls = get_origin(alias) or alias
    if not isinstance(cls, type) or not issubclass(cls, BaseViewset):
        return None
    args = get_args(alias)
    if cls is BaseViewset:
        return (args[0], owner) if args else None

    for base in types.get_original_bases(cls):
        hint = _parent_hint(base, cls)
        if hint is None:
            continue
        parent, _ = hint
        if not isinstance(parent, TypeVar):
            return hint
        # A generic intermediate class may bind P in a different position.
        params = getattr(cls, "__parameters__", ())
        if args and parent in params:
            return args[params.index(parent)], owner
    return None


def _resolve_parent(ref: ForwardRef, owner: type, actual: type) -> object:
    """Look up a class name without executing annotation expressions."""
    name = ref.__forward_arg__
    value: object = sys.modules.get(owner.__module__)
    for part in name.split("."):
        value = inspect.getattr_static(value, part, None)
    # Local classes and imports under TYPE_CHECKING may only be visible in
    # the actual parent's MRO. Prefer a local class over a shadowed global.
    scope = owner.__qualname__.rpartition(".")[0]
    for base in actual.__mro__:
        if (
            base.__module__ == owner.__module__
            and base.__qualname__ == f"{scope}.{name}"
        ):
            return base
        if value is None and base.__name__ == name:
            return base
    return value


def _check_parent(child: BaseViewset[Any], parent: BaseViewset[Any]) -> None:
    cls = type(child)
    hint = _parent_hint(getattr(child, "__orig_class__", cls), cls)
    if hint is None:
        return
    expected, owner = hint
    options = (
        get_args(expected)
        if get_origin(expected) in (Union, types.UnionType)
        else (expected,)
    )
    actual = type(parent).__name__
    names = []
    for option in options:
        if isinstance(option, ForwardRef):
            resolved = _resolve_parent(option, owner, type(parent))
            if resolved is None:
                names.append(option.__forward_arg__)
                continue
            option = resolved
        target = get_origin(option) or option
        if target is Any or not isinstance(target, type) or isinstance(parent, target):
            return
        if target.__name__ == actual:
            names.append(f"{target.__module__}.{target.__qualname__}")
            actual = f"{type(parent).__module__}.{type(parent).__qualname__}"
        else:
            names.append(target.__name__)
    raise ImproperlyConfigured(
        f"{cls.__name__} requires parent {' or '.join(names)}, got {actual}."
    )


_V_co = TypeVar("_V_co", bound=BaseViewset[Any], covariant=True)


# mypy doesn't infer covariance for a generic named tuple.
class Route(NamedTuple, Generic[_V_co]):  # noqa: UP046
    prefix: str
    viewset: _V_co


def route[V: BaseViewset[Any]](prefix: str, viewset: V) -> Route[V]:
    """Mount a child viewset, e.g. cities_path = route("cities/", CityViewset())."""
    if not isinstance(viewset, BaseViewset):
        raise ValueError(
            f"route(...) second argument should be a viewset instance, got {viewset} instead"
        )
    return Route(prefix, viewset)


type _Entry = _URL | Route[BaseViewset[Any]]


def _constructor_fields(cls: type) -> tuple[set[str], tuple[str, ...]]:
    """Collect public data defaults and required options without running descriptors."""
    attrs: dict[str, object] = {}
    annotations: dict[str, object] = {}
    for base in reversed(cls.__mro__):
        attrs.update(vars(base))
        # Forward references may point at classes not yet defined.
        if sys.version_info >= (3, 14):
            annotations.update(inspect.get_annotations(base, format=Format.STRING))
        else:
            annotations.update(inspect.get_annotations(base))

    options = {
        key
        for key, value in attrs.items()
        if not key.startswith("_")
        and not inspect.isroutine(value)
        and not isinstance(value, property)
    }
    required: list[str] = []
    for key, hint in annotations.items():
        if key.startswith("_"):
            continue
        if (
            get_origin(hint) is ClassVar
            or hint is ClassVar
            or isinstance(hint, str)
            and hint.partition("[")[0] in ("ClassVar", "typing.ClassVar")
        ):
            options.discard(key)
        elif key not in attrs:
            options.add(key)
            required.append(key)
    options.discard("extra_kwargs")  # Derived from the route prefix.
    return options, tuple(required)


def _init_arg[T](*, alias: str, default: T) -> T:
    """Describe a constructor parameter whose stored value has a different type."""
    return default


@dataclass_transform(
    kw_only_default=True, eq_default=False, field_specifiers=(_init_arg,)
)
class ViewsetMeta(type):
    """Collect paths in declaration order, with subclass overrides first."""

    _options: set[str]
    _required_options: tuple[str, ...]
    declared_patterns: OrderedDict[str, object]
    own_declared_patterns: OrderedDict[str, object]

    def __new__(
        mcs,
        name: str,
        bases: tuple[type, ...],
        attrs: dict[str, Any],
        *,
        exclude_paths: Sequence[str] = (),
    ) -> ViewsetMeta:
        # Paths declared in this class body, in declaration order.
        own_declared_patterns = OrderedDict(
            (key, value)
            for key, value in attrs.items()
            if key.endswith("_path")
            if not key.startswith("get_")
        )
        attrs["own_declared_patterns"] = own_declared_patterns

        new_class = super().__new__(mcs, name, bases, attrs)
        new_class._options, new_class._required_options = _constructor_fields(new_class)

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

        # Exclude a route from this URLconf without overriding its Python attribute.
        if isinstance(exclude_paths, str):
            exclude_paths = (exclude_paths,)
        for key in exclude_paths:
            if key in own_declared_patterns or key not in declared_patterns:
                raise TypeError(f"{name} can only exclude inherited paths, got {key!r}")
            own_declared_patterns[key] = None

        # An annotated route without a default comes from the constructor.
        for key in new_class._required_options:
            if key.endswith("_path") and not key.startswith("get_"):
                declared_patterns.setdefault(key, DEFAULT)

        # Keep the order above, but choose the declaration by Python's MRO.
        # Another branch of a diamond can still list an excluded path.
        for base in reversed(new_class.__mro__):
            declared_patterns.update(vars(base).get("own_declared_patterns", {}))
        new_class.declared_patterns = OrderedDict(
            (key, value)
            for key, value in declared_patterns.items()
            if value is not None
        )

        return new_class


_Child = TypeVar("_Child", bound=BaseViewset[Any], default=BaseViewset[Any])


class _ViewsetOptions(TypedDict, total=False):
    app_name: str | None | Default
    namespace: str | None | Default
    parent_namespace: str | None | Default
    urlpatterns: Sequence[_Entry] | None | Default


class Viewset(BaseViewset[_Parent], Generic[_Child, _Parent], metaclass=ViewsetMeta):
    """Group Django URL patterns and child viewsets in attributes ending in _path.

    Declare a view with path() and a child viewset with route(). Each mount
    gets its own children, so reverse URLs on the instance under that mount.

    Use ``class ReadOnly(Cities, exclude_paths=["edit_path"])`` to omit an
    inherited route. A subclass can restore it by declaring the path again.

    Annotate class attributes to declare keyword-only options, for example
    ``template_name: str = "cities/list.html"``. Inherited fields and mixins
    with ``ViewsetMeta`` participate in the generated constructor signature.

    The first type parameter describes entries in ``viewsets``. The second
    describes the parent, e.g. ``Viewset[CityViewset, Atlas]``. Both are optional.
    A child with a declared parent can be mounted on that class or a subclass.
    """

    app_name: str | None = None
    namespace: str | None = None
    parent_namespace: str | None = None
    # None clears inherited sections. Readers always see a sequence.
    _sections: InitVar[Sequence[_Child] | None | Default] = _init_arg(
        alias="viewsets", default=DEFAULT
    )
    urlpatterns: Sequence[_Entry] | None = None
    declared_patterns: ClassVar[OrderedDict[str, object]]
    own_declared_patterns: ClassVar[OrderedDict[str, object]]

    def __init__(
        self,
        *,
        viewsets: Sequence[_Child] | None | Default = DEFAULT,
        **options: Unpack[_ViewsetOptions],
    ) -> None:
        super().__init__()
        self._urls_cache: list[_URL] | None = None
        self.viewsets: Sequence[_Child]

        cls = type(self)
        for key, value in options.items():
            if key.startswith("_"):
                raise TypeError(f"{cls.__name__}() received a private keyword {key!r}")
            if key not in cls._options:
                raise TypeError(f"{cls.__name__}() received an invalid keyword {key!r}")
            if value is not DEFAULT:
                setattr(self, key, value)
        for key in cls._required_options:
            if options.get(key, DEFAULT) is DEFAULT:
                raise TypeError(f"{cls.__name__}() missing required keyword {key!r}")

        self._clone_children(viewsets)

    def _clone[V: BaseViewset[Any]](self, viewset: V) -> V:
        # A mount owns the entire route tree. Sharing a grandchild would
        # make its reverse() follow the last site that registered it.
        if not isinstance(viewset, BaseViewset):
            raise ValueError(f"Expected a viewset instance, got {viewset!r}")
        child = copy.copy(viewset)
        child._parent = None
        child.parent = self
        if isinstance(child, Viewset):
            child._urls_cache = None
            child._clone_children()
        return child

    def add_viewset(self, viewset: _Child) -> _Child:
        """Register an automatic section, as if passed in ``viewsets``.

        Call before reading ``urls`` or ``children``. Use the returned copy
        for reversing URLs under this mount.
        """
        if self._urls_cache is not None:
            raise RuntimeError(
                "Cannot register a viewset after reading urls or children."
            )
        child = self._clone(viewset)
        self.viewsets = (*self.viewsets, child)
        return child

    @property
    def children(self) -> tuple[BaseViewset[Any], ...]:
        """Return sections followed by explicit routes in declaration order.

        The first traversal builds the URLconf and closes registration, so
        consumers can cache lookups.
        """
        self._build_urls()
        return (*self.viewsets, *self._route_children)

    def _clone_route[V: BaseViewset[Any]](self, entry: Route[V]) -> Route[V]:
        child = self._clone(entry.viewset)
        child.extra_kwargs = list_path_components(entry.prefix)
        return Route(entry.prefix, child)

    def _clone_children(
        self, viewsets: Sequence[_Child] | None | Default = DEFAULT
    ) -> None:
        children: Sequence[_Child] | None = (
            getattr(self, "viewsets", None) if viewsets is DEFAULT else viewsets
        )
        self.viewsets = tuple(self._clone(viewset) for viewset in children or ())
        self._route_children: tuple[BaseViewset[Any], ...] = ()

        # clone route instances
        for attr_name in self.declared_patterns:
            attr_value = self.__dict__.get(
                attr_name, getattr(type(self), attr_name, None)
            )
            if isinstance(attr_value, Route):
                setattr(self, attr_name, self._clone_route(attr_value))

    def _create_url_pattern(self, value: _Entry) -> _URL:
        if isinstance(value, (URLPattern, URLResolver)):
            return value
        elif isinstance(value, Route):
            patterns, app_name, namespace = value.viewset.urls
            urlconf = (patterns, app_name) if app_name is not None else list(patterns)
            return path(value.prefix or "", include(urlconf, namespace=namespace))
        else:
            raise ValueError(f"{self.__class__.__name__} got unknown url entry {value}")

    def _get_urls(self) -> list[_URL]:
        """
        Collect URLs from the instance attributes.
        """
        entries = [
            self._clone_route(entry) if isinstance(entry, Route) else entry
            for entry in self.urlpatterns or ()
        ]

        # class attributes
        for attr_name in self.declared_patterns:
            attr_value = getattr(self, attr_name)
            if isinstance(attr_value, types.FunctionType) or attr_value is None:
                continue
            # Static routes already have an instance copy. Properties may
            # supply a route only when building the URLconf.
            if isinstance(attr_value, Route) and attr_name not in self.__dict__:
                attr_value = self._clone_route(attr_value)
            entries.append(attr_value)

        # Publish the whole sibling list before descending into any child.
        self._route_children = tuple(
            entry.viewset for entry in entries if isinstance(entry, Route)
        )
        urlpatterns = [self._create_url_pattern(entry) for entry in entries]

        # additional routes
        for viewset in self.viewsets:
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

    def _get_resolver_extra(self) -> dict[str, object]:
        return {"viewset": self}

    def filter_kwargs[T](
        self,
        view_class: type,
        /,
        *defaults: Mapping[str, T | Default],
        **kwargs: T | Default,
    ) -> dict[str, T]:
        """Prepare options for ``view_class.as_view()``.

        Positional mappings supply shared defaults from left to right. Keep
        only those the selected view accepts. Keyword arguments override them
        and raise TypeError for unsupported names. DEFAULT removes a value,
        including an inherited default. None passes through unchanged::

            options = self.filter_kwargs(
                TemplateView, defaults, template_name="cities.html"
            )
            return TemplateView.as_view(**options)
        """
        options = {key: value for group in defaults for key, value in group.items()}
        options.update(kwargs)
        http_methods = getattr(view_class, "http_method_names", ())
        result: dict[str, T] = {}
        for key, value in options.items():
            if value is DEFAULT:
                continue
            if key not in http_methods and hasattr(view_class, key):
                result[key] = value
            elif key in kwargs:
                message = (
                    f"{view_class.__qualname__}.as_view() does not accept "
                    f"{key!r} from {type(self).__name__}."
                )
                candidates = (
                    name for name in dir(view_class) if name not in http_methods
                )
                if matches := get_close_matches(key, candidates, n=1, cutoff=0.75):
                    message += f" Did you mean {matches[0]!r}?"
                raise TypeError(message)
        return result

    def _build_urls(self) -> list[_URL]:
        if self._urls_cache is None:
            # A child can inspect its siblings while building its own URLs.
            self._urls_cache = []
            try:
                self._urls_cache.extend(self._get_urls())
            except Exception:
                self._urls_cache = None
                raise
        return self._urls_cache

    @property
    def urls(self) -> _URLConf:
        namespace = self.namespace
        if namespace is None:
            namespace = self.app_name

        pattern = RoutePattern("", is_endpoint=False)
        resolver = _URLResolver(
            pattern, self._build_urls(), extra=self._get_resolver_extra()
        )
        return [resolver], self.app_name, namespace


def _get_index_url(patterns: Sequence[_URL], prefix: str = "./") -> str | None:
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
    return None


class _IndexRedirectView(RedirectView):
    viewset: BaseViewset | None = None

    def get_redirect_url(self, *args: Any, **kwargs: Any) -> str | None:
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
    def index_path(self) -> URLPattern:
        return path("", _IndexRedirectView.as_view(viewset=self), name="index")
