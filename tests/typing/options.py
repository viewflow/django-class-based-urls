"""Options available to a consumer of the installed package."""

from collections.abc import Sequence
from typing import ClassVar, assert_type

from django.urls import URLPattern, path
from django.views.generic import TemplateView

from cburls import DEFAULT, Viewset, ViewsetMeta, route
from cburls.base import Route
from cburls.utils import Default


class MenuMixin(metaclass=ViewsetMeta):
    title: str | None = "Directory"


class Cities(MenuMixin, Viewset):
    template_name: str = "cities/list.html"
    page_size: int | Default = DEFAULT
    version: ClassVar[int] = 1
    index_path: URLPattern = path("", TemplateView.as_view(), name="index")


class Capitals(Cities):
    page_size: int | Default = 50


class Map(Viewset):
    template_name: str


class Atlas(Viewset[Cities]):
    cities_path: Route[Cities] = route("cities/", Cities())


assert_type(Map(template_name="map.html").template_name, str)
cities = Cities(template_name="cities/map.html")
assert_type(cities.template_name, str)
assert_type(Capitals(title=None, namespace="public").title, str | None)
assert_type(Capitals(page_size=20, app_name=None).page_size, int | Default)
assert_type(Cities(index_path=path("list/", TemplateView.as_view())), Cities)
atlas = Atlas(
    cities_path=route("capitals/", Capitals()), viewsets=None, urlpatterns=None
)
assert_type(atlas.cities_path.viewset, Cities)
assert_type(atlas.viewsets, Sequence[Cities])


def invalid_options() -> None:
    Cities(temlpate_name="cities/map.html")  # type: ignore[call-arg]
    Cities(template_name=42)  # type: ignore[arg-type]
    Cities(reverse=False)  # type: ignore[call-arg]
    Cities(version=2)  # type: ignore[call-arg]
    Cities("cities/map.html")  # type: ignore[call-arg]
    Map()  # type: ignore[call-arg]
    Viewset(reverse=False)  # type: ignore[call-arg]
    Capitals(page_size="large")  # type: ignore[arg-type]
    Capitals(title=42)  # type: ignore[arg-type]
    Atlas(cities_path=route("bad/", Viewset()))  # type: ignore[arg-type]
