"""Django URL checks for a mounted viewset and its descendants."""

from collections import defaultdict
from collections.abc import Iterator
from functools import lru_cache
from itertools import cycle

from django.conf import settings
from django.core.checks import Error
from django.urls import URLPattern, URLResolver, get_resolver

from .base import (
    IndexViewMixin,
    Viewset,
    _get_index_url,
    _IndexRedirectView,
    _URLResolver,
)

type _Branch = tuple[URLResolver, ...]


@lru_cache(maxsize=1)
def _mounts(root: URLResolver) -> dict[_URLResolver, Iterator[_Branch]]:
    """Django calls check() once per mount without passing the enclosing path."""
    mounts: defaultdict[_URLResolver, list[_Branch]] = defaultdict(list)

    def visit(node: URLResolver, parents: _Branch) -> None:
        for entry in node.url_patterns:
            if isinstance(entry, _URLResolver):
                mounts[entry].append(parents)
            if isinstance(entry, URLResolver):
                visit(entry, (*parents, entry))

    visit(root, ())
    # A shared include can contain the very same resolver object twice.
    # Consume one branch per call, in Django's traversal order, on every run.
    return {entry: cycle(paths) for entry, paths in mounts.items()}


def check_routes(resolver: _URLResolver, viewset: Viewset) -> Iterator[Error]:
    # Check a complete tree once, even if a nested viewset was attached via
    # path(..., child.urls) and has no Python parent.
    branch: _Branch = ()
    if getattr(settings, "ROOT_URLCONF", None):
        paths = _mounts(get_resolver()).get(resolver)
        if paths is not None:
            branch = next(paths)
    if any(isinstance(parent, _URLResolver) for parent in branch):
        return
    prefix = "".join(str(parent.pattern) for parent in branch)
    names = frozenset(k for parent in branch for k in parent.pattern.regex.groupindex)
    yield from _walk(resolver, viewset, prefix, names)


def _index_pattern(resolver: URLResolver) -> URLPattern | None:
    """Find the first match for an empty path without running URL converters."""
    for entry in resolver.url_patterns:
        if not isinstance(
            entry, (URLPattern, URLResolver)
        ) or not entry.pattern.regex.search(""):
            continue
        if isinstance(entry, URLPattern):
            return entry
        if index := _index_pattern(entry):
            return index
    return None


def _walk(
    resolver: URLResolver,
    viewset: Viewset,
    prefix: str,
    parents: frozenset[str],
) -> Iterator[Error]:
    if isinstance(resolver, _URLResolver):
        child = resolver.extra.get("viewset")
        if isinstance(child, Viewset):
            viewset = child
        if (
            isinstance(child, IndexViewMixin)
            and (index := _index_pattern(resolver)) is not None
            and getattr(index.callback, "view_class", None) is _IndexRedirectView
            and getattr(index.callback, "view_initkwargs", {}).get("viewset") is child
            and _get_index_url(resolver.url_patterns) is None
        ):
            yield Error(
                f"The automatic index at '/{prefix}' has no redirect destination.",
                hint="Define index_path explicitly or add a list page without URL parameters.",
                obj=type(viewset).__name__,
                id="cburls.E002",
            )

    for entry in resolver.url_patterns:
        if not isinstance(entry, (URLPattern, URLResolver)):
            continue
        route = prefix + str(entry.pattern)
        # Django can copy parent converters onto a child resolver. Only
        # named groups in this segment are captures of its own.
        names = entry.pattern.regex.groupindex.keys()
        for name in sorted(parents.intersection(names)):
            yield Error(
                f"Route '/{route}' captures the parent parameter '{name}' again.",
                hint="Use distinct names for parent and child parameters, e.g. 'country_pk' and 'pk'.",
                obj=type(viewset).__name__,
                id="cburls.E003",
            )
        if isinstance(entry, URLResolver):
            yield from _walk(entry, viewset, route, parents.union(names))
