"""Consumer code checked by mypy and Pyright."""

from typing import Any, assert_type

from django.urls import ResolverMatch, URLPattern, URLResolver, path
from django.views.generic import TemplateView

from cburls import (
    DEFAULT,
    BaseViewset,
    IndexViewMixin,
    Viewset,
    get_resolver_extra,
    get_viewset,
    route,
)
from cburls.base import Route
from cburls.utils import first_not_default


class CityViewset(Viewset[BaseViewset, "CountryViewset"]):
    app_name = "cities"
    template_name: str = "cities/detail.html"
    export_path = path("export/", TemplateView.as_view(), name="export")

    def country_title(self) -> str:
        return self.parent.title if self.parent else ""

    @property
    def detail_path(self) -> URLPattern:
        view = TemplateView.as_view(template_name=self.template_name)
        return path("<int:pk>/", view, name="detail")


class CountryViewset(IndexViewMixin, Viewset[CityViewset]):
    app_name = "countries"
    title = "Countries"
    cities_path = route(
        "<int:country_pk>/cities/",
        CityViewset(namespace="local", template_name="local/detail.html"),
    )


class CityList(CityViewset, exclude_paths=["export_path", "detail_path"]):
    pass


class CityDirectory(CityList):
    @property
    def detail_path(self) -> URLPattern:
        return super().detail_path


class CountryList(CountryViewset, exclude_paths=["cities_path"]):
    pass


class Audit(Viewset[BaseViewset, "Reports"]):
    pass


# Heterogeneous sections can share a parent constraint.
class Reports(Viewset[BaseViewset["Reports"]]):
    audit_path: Route[BaseViewset["Reports"]] = route("audit/", Audit())


reports = Reports(viewsets=[Audit()])
assert_type(reports.add_viewset(Audit()).parent, Reports | None)
assert_type(reports.audit_path.viewset.parent, Reports | None)
assert_type(
    CountryList(viewsets=[CityList()]).viewsets[0].parent, CountryViewset | None
)
assert_type(CityList(namespace="list").template_name, str)
assert_type(CityViewset().export_path, URLPattern)
assert_type(CityDirectory().detail_path, URLPattern)
assert not CountryList().children

countries = CountryViewset(viewsets=[CityViewset()])
atlas = Viewset(app_name="atlas", viewsets=[countries])
assert_type(atlas.add_viewset(CountryViewset(namespace="public")), CountryViewset)
alternate = CountryViewset(
    urlpatterns=[route("other/", CityViewset(namespace="other"))]
)
assert_type(path("atlas/", atlas.urls), URLResolver)
assert_type(atlas.viewsets[0], CountryViewset)
assert_type(atlas.viewsets[0].viewsets[0], CityViewset)
assert_type([section.title for section in atlas.viewsets], list[str])
assert_type(countries.index_path, URLPattern)
assert_type(countries.cities_path.viewset, CityViewset)
assert_type(countries.cities_path.viewset.parent, CountryViewset | None)
assert_type(first_not_default(DEFAULT, "detail.html"), str)
assert_type(
    atlas.filter_kwargs(
        TemplateView, template_name="detail.html", extra_context=DEFAULT
    ),
    dict[str, str],
)


def city_url(match: ResolverMatch, pk: int) -> str:
    assert_type(get_resolver_extra(match), dict[str, object])
    assert_type(get_viewset(match), BaseViewset[Any] | None)
    cities = atlas.viewsets[0].cities_path.viewset
    assert_type(cities.detail_path, URLPattern)
    kwargs = cities.get_route_kwargs(match, pk=pk)
    assert_type(cities.reverse("detail", args=(7, pk)), str)
    assert_type(cities.reverse("detail", None, kwargs, "local"), str)
    return cities.reverse("detail", kwargs=kwargs)


def invalid_routes() -> None:
    Reports(audit_path=route("cities/", CityViewset()))  # type: ignore[arg-type]
    Reports(viewsets=[CityViewset()])  # type: ignore[list-item]
    reports.add_viewset(CityViewset())  # type: ignore[arg-type]
    route("cities/", CityViewset)  # type: ignore[type-var]
    Viewset(viewsets=[CityViewset])  # type: ignore[type-var]
    CountryViewset(viewsets=[Viewset()])  # type: ignore[list-item]
    countries.add_viewset(Viewset())  # type: ignore[arg-type]
    countries.cities_path.viewset.parent = CityViewset()  # type: ignore[assignment]
    Viewset(namespace=42)  # type: ignore[arg-type]
    countries.cities_path.viewset.missing_method()  # type: ignore[attr-defined]
    countries.reverse(42)  # type: ignore[call-overload]
    countries.reverse("detail", args=[7], kwargs={"pk": 7})  # type: ignore[call-overload]
