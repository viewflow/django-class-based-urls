# Copyright (c) 2017-2020, Mikhail Podgurskiy
# All Rights Reserved.

# This work is dual-licensed under AGPL defined in file 'LICENSE' with
# LICENSE_EXCEPTION and the Commercial license defined in file 'COMM-LICENSE',
# which is part of this source code package.

import re
from collections.abc import Iterable, Iterator
from enum import Enum
from typing import Final, overload


class MARKER:
    """A named value that can't be mixed up with real data."""

    def __init__(self, marker: str) -> None:
        self.marker = marker

    def __iter__(self) -> Iterator[object]:
        return iter(())

    def __repr__(self) -> str:
        return self.marker


class Default(MARKER, Enum):
    """Singleton for an omitted option, distinct from an explicit None."""

    DEFAULT = "DEFAULT"
    __str__ = MARKER.__repr__
    __repr__ = MARKER.__repr__


DEFAULT: Final = Default.DEFAULT


@overload
def first_not_default() -> None: ...


@overload
def first_not_default[T](first: T | Default, second: T, /) -> T: ...


@overload
def first_not_default[T](first: T, /, *args: T) -> T: ...


def first_not_default[T](*args: T) -> T | None:
    """
    Return the first argument that is not the `DEFAULT` marker. If all arguments
    are `DEFAULT`, return the last one.
    """
    if not args:
        return None

    for arg in args:
        if arg is not DEFAULT:
            return arg
    return args[-1]


def camel_case_to_underscore(name: str) -> str:
    """
    Convert a camel-cased string to an underscore-separated string.
    For example, 'SomeString' becomes 'some_string'.
    """

    return re.sub(
        "([a-z0-9])([A-Z])", r"\1_\2", re.sub("(.)([A-Z][a-z]+)", r"\1_\2", name)
    ).lower()


def strip_suffixes(word: str, suffixes: Iterable[str]) -> str:
    """
    Strip the specified suffixes from the given word.
    Never strip the whole word to an empty string.
    """

    for suffix in suffixes:
        if word != suffix and word.endswith(suffix):
            word = word[: -len(suffix)]
    return word


PATH_PARAMETER_COMPONENT_RE = re.compile(
    r"<(?:(?P<converter>[^>:]+):)?(?P<parameter>[^>]+)>"
)


def list_path_components(route: str) -> list[str]:
    """
    Extract keyword arguments from a Django path expression, which are used as
    input parameters for a view function.

    Example Usage:

     >>> list_path_components('/prefix/<str:pk>')
     ['pk']
     >>> list_path_components('<str:pk>/<int:id>')
     ['pk', 'id']
    """
    return [match["parameter"] for match in PATH_PARAMETER_COMPONENT_RE.finditer(route)]
