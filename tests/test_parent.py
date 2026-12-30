"""The parent declared by a child must match its actual mount."""

from typing import Any

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase
from django.urls import path, resolve, reverse
from django.views.generic import TemplateView

from cburls import BaseViewset, Viewset, route


class Cities(Viewset[BaseViewset, "Country"]):
    app_name = "cities"
    index_path = path("", TemplateView.as_view(), name="index")


class Capitals(Cities):
    pass


class Country(Viewset[Cities]):
    app_name = "country"


class Region(Country):
    pass


class Reports(Viewset):
    pass


class ParentTests(SimpleTestCase):
    def test_declared_route_checks_the_expected_parent(self):
        class Reports(Viewset):
            cities_path = route("cities/", Cities())

        with self.assertRaisesRegex(ImproperlyConfigured, "Cities.*Country.*Reports"):
            Reports().urls

    def test_automatic_sections_inherit_the_parent_requirement(self):
        with self.assertRaisesRegex(ImproperlyConfigured, "Capitals.*Country.*Reports"):
            Reports(viewsets=[Capitals()]).urls

    def test_registration_rejects_a_bad_parent_without_adding_the_child(self):
        reports = Reports()
        with self.assertRaisesRegex(ImproperlyConfigured, "Cities.*Country.*Reports"):
            reports.add_viewset(Cities())
        self.assertEqual(reports.viewsets, ())

    def test_lazy_routes_check_the_parent_when_built(self):
        class Reports(Viewset):
            @property
            def cities_path(self):
                return route("cities/", Cities())

        reports = Reports()
        with self.assertRaisesRegex(ImproperlyConfigured, "Cities.*Country.*Reports"):
            reports.urls

    def test_compatible_parents_receive_independent_children(self):
        cities = Capitals()
        country = Country(viewsets=[cities])
        region = Region(namespace="region", urlpatterns=[route("local/", cities)])

        class URLs:
            urlpatterns = [path("one/", country.urls), path("two/", region.urls)]

        for parent, url in ((country, "/one/cities/"), (region, "/two/local/")):
            match = resolve(url, urlconf=URLs)
            child = match.url_name.extra["viewset"]
            self.assertIs(child, parent.children[0])
            self.assertIs(child.parent, parent)
            self.assertEqual(reverse(match.view_name, urlconf=URLs), url)
        self.assertIsNot(country.children[0], region.children[0])
        self.assertIsNone(cities.parent)

    def test_local_forward_reference_accepts_a_subclass(self):
        class Districts(Viewset[BaseViewset, "City"]):
            pass

        class City(Viewset):
            districts_path = route("districts/", Districts())

        class Capital(City):
            pass

        capital = Capital()
        self.assertIs(capital.districts_path.viewset.parent, capital)
        with self.assertRaisesRegex(ImproperlyConfigured, "Districts.*City.*Reports"):
            Reports(viewsets=[Districts()])

    def test_generic_base_binds_its_parent_when_specialized(self):
        class Section[P: BaseViewset](Viewset[BaseViewset, P]):
            pass

        class Places(Section[Country]):
            pass

        Region(viewsets=[Places()]).urls
        with self.assertRaisesRegex(ImproperlyConfigured, "Places.*Country.*Reports"):
            Reports(viewsets=[Places()])

    def test_explicit_parent_type_uses_class_identity(self):
        class Places(Viewset[BaseViewset, Country]):
            pass

        other_country = type("Country", (Viewset,), {"__module__": "other"})
        for section in (Places(), Cities()):
            with self.assertRaisesRegex(
                ImproperlyConfigured, r"tests.test_parent.Country.*other.Country"
            ):
                other_country(viewsets=[section])

    def test_specialized_instance_with_a_forward_reference(self):
        section = Viewset[BaseViewset, "Country"]()
        Region(viewsets=[section]).urls
        with self.assertRaisesRegex(ImproperlyConfigured, "Viewset.*Country.*Reports"):
            Reports(viewsets=[section])

    def test_union_allows_each_declared_parent(self):
        class Maps(Viewset[BaseViewset, Country | Reports]):
            pass

        for parent in (Country, Region, Reports):
            parent(viewsets=[Maps()]).urls
        with self.assertRaisesRegex(
            ImproperlyConfigured, "Maps.*Country or Reports.*Viewset"
        ):
            Viewset(viewsets=[Maps()])

    def test_unspecified_parents_are_unrestricted(self):
        class Plain(Viewset):
            pass

        class Sections(Viewset[Cities]):
            pass

        class Flexible(Viewset[BaseViewset, Any]):
            pass

        reports = Reports(viewsets=[Plain(), Sections(), Flexible()])
        for child in reports.children:
            self.assertIs(child.parent, reports)
