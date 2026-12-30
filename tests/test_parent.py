"""Django URL checks for typed parent declarations."""

from typing import TYPE_CHECKING, Any

from django.core.management import call_command
from django.core.management.base import SystemCheckError
from django.test import SimpleTestCase
from django.urls import path, resolve, reverse
from django.views.generic import TemplateView

from cburls import BaseViewset, Viewset, route

if TYPE_CHECKING:

    class Team(Viewset):
        pass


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
    def test_check_reports_all_bad_mounts_and_preserves_django_checks(self):
        class ReportSite(Reports):
            cities_path = route("local/", Cities(namespace="local"))
            bad_path = path("bad/", TemplateView.as_view(), name="bad:name")

        site = ReportSite(viewsets=[Capitals()])

        class URLs:
            urlpatterns = [path("reports/", site.urls)]

        with self.settings(ROOT_URLCONF=URLs):
            for args in ((), ("--tag", "urls")):
                with self.subTest(args=args):
                    with self.assertRaises(SystemCheckError) as error:
                        call_command("check", *args, no_color=True)
                    output = str(error.exception)
                    self.assertEqual(output.count("cburls.E001"), 2)
                    for child in ("Cities", "Capitals"):
                        self.assertIn(
                            f"{child}: (cburls.E001) Expected parent Country, got ReportSite.",
                            output,
                        )
                    self.assertIn("urls.W003", output)

    def test_concrete_parent_on_registered_child(self):
        class Places(Viewset[BaseViewset, Country]):
            pass

        reports = Reports()
        reports.add_viewset(Places())
        errors = path("", reports.urls).check()
        self.assertEqual([error.id for error in errors], ["cburls.E001"])

    def test_compatible_parents_receive_independent_children(self):
        cities = Capitals()
        country = Country(viewsets=[cities])
        region = Region(namespace="region", urlpatterns=[route("local/", cities)])

        class URLs:
            urlpatterns = [path("one/", country.urls), path("two/", region.urls)]

        for pattern in URLs.urlpatterns:
            self.assertEqual(pattern.check(), [])
        for parent, url in ((country, "/one/cities/"), (region, "/two/local/")):
            match = resolve(url, urlconf=URLs)
            child = match.url_name.extra["viewset"]
            self.assertIs(child, parent.children[0])
            self.assertIs(child.parent, parent)
            self.assertEqual(reverse(match.view_name, urlconf=URLs), url)
        self.assertIsNot(country.children[0], region.children[0])
        self.assertIsNone(cities.parent)

    def test_parent_identity_matters_even_for_classes_with_the_same_name(self):
        other_country = type("Country", (Viewset,), {"__module__": "other"})
        errors = path("", other_country(viewsets=[Cities()]).urls).check()
        self.assertEqual([error.id for error in errors], ["cburls.E001"])
        self.assertIn("other.Country", errors[0].msg)

    def test_union_allows_each_declared_parent(self):
        class Maps(Viewset[BaseViewset, Country | Reports]):
            pass

        for parent in (Country, Region, Reports):
            self.assertEqual(path("", parent(viewsets=[Maps()]).urls).check(), [])
        errors = path("", Viewset(viewsets=[Maps()]).urls).check()
        self.assertEqual([error.id for error in errors], ["cburls.E001"])

    def test_skip_missing_or_unknown_parent_types(self):
        class Plain(Viewset):
            pass

        class Sections(Viewset[Cities]):
            pass

        class Flexible(Viewset[BaseViewset, Any]):
            pass

        class Local(Viewset[BaseViewset, "Team"]):
            pass

        reports = Reports(viewsets=[Plain(), Sections(), Flexible(), Local()])
        self.assertEqual(path("", reports.urls).check(), [])
        self.assertEqual(path("", Cities().urls).check(), [])
