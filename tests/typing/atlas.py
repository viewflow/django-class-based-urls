"""Consumer code checked by mypy and Pyright."""

from typing import assert_type

from django.urls import ResolverMatch, URLPattern, URLResolver, path
from django.views.generic import TemplateView

from cburls import BaseViewset, IndexViewMixin, Viewset, route


class CityViewset(Viewset):
    app_name = "cities"
    template_name = "cities/detail.html"

    @property
    def detail_path(self) -> URLPattern:
        view = TemplateView.as_view(template_name=self.template_name)
        return path("<int:pk>/", view, name="detail")


class CountryViewset(IndexViewMixin, Viewset):
    app_name = "countries"
    cities_path = route(
        "<int:country_pk>/cities/",
        CityViewset(namespace="local", template_name="local/detail.html"),
    )


countries = CountryViewset()
atlas = Viewset(app_name="atlas", viewsets=[countries])
alternate = Viewset(urlpatterns=[countries.cities_path])
assert_type(path("atlas/", atlas.urls), URLResolver)
assert_type(countries.index_path, URLPattern)
assert_type(countries.cities_path.viewset, CityViewset)


def city_url(match: ResolverMatch, pk: int) -> str:
    cities = countries.cities_path.viewset
    assert_type(cities.parent, BaseViewset | None)
    assert_type(cities.detail_path, URLPattern)
    kwargs = cities.get_route_kwargs(match, pk=pk)
    assert_type(cities.reverse("detail", args=(7, pk)), str)
    return cities.reverse("detail", kwargs=kwargs)


def invalid_routes() -> None:
    route("cities/", CityViewset)  # type: ignore[type-var]
    Viewset(viewsets=[CityViewset])  # type: ignore[list-item]
    Viewset(namespace=42)  # type: ignore[arg-type]
    countries.cities_path.viewset.missing_method()  # type: ignore[attr-defined]
    countries.reverse(42)  # type: ignore[arg-type]
