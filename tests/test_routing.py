"""URL generation and resolution with Django alone."""

from copy import deepcopy

from django.http import HttpResponse
from django.test import SimpleTestCase, override_settings
from django.urls import path, resolve, reverse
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
from cburls.utils import MARKER, first_not_default


def page(request, **kwargs):
    return HttpResponse("OK")


class Issues(Viewset):
    app_name = "issues"
    detail_path = path("<int:pk>/", page, name="detail")


class Team(Viewset):
    app_name = "team"
    issues_path = route("<slug:project>/issues/", Issues(namespace="tickets"))

    def _get_resolver_extra(self):
        return {**super()._get_resolver_extra(), "team": self}


class Portal(IndexViewMixin, Viewset):
    app_name = "portal"
    team_path = route("<slug:org>/<int:team_id>/", Team())
    empty_path = route("empty/", Viewset())
    home_path = path("home/", page, name="home")


portal = Portal()
urlpatterns = [path("portal/", portal.urls)]


@override_settings(ROOT_URLCONF=__name__)
class RoutingTests(SimpleTestCase):
    url = "/portal/acme/7/web/issues/42/"

    def test_route_metadata_survives_django_resolution(self):
        team = portal.team_path.viewset
        issues = team.issues_path.viewset
        match = resolve(self.url)
        self.assertEqual(match.url_name, "detail")
        self.assertIs(type(match.url_name), str)
        self.assertEqual(get_resolver_extra(match), {"viewset": issues, "team": team})
        self.assertIs(get_viewset(match), issues)
        self.assertEqual(match.view_name, "portal:team:tickets:detail")
        self.assertEqual(reverse(match.view_name, kwargs=match.kwargs), self.url)

    def test_reverse_without_request(self):
        issues = portal.team_path.viewset.issues_path.viewset
        keys = {"org": "acme", "team_id": 7, "project": "web", "pk": 42}
        self.assertEqual(issues.reverse("detail", kwargs=keys), self.url)
        self.assertEqual(issues.reverse("detail", args=list(keys.values())), self.url)

    def test_route_parameters_keep_path_order_and_explicit_values(self):
        issues = portal.team_path.viewset.issues_path.viewset
        keys = issues.get_route_kwargs(resolve(self.url), team_id=3, pk=51)
        self.assertEqual(
            list(keys.items()),
            [("org", "acme"), ("team_id", 3), ("project", "web"), ("pk", 51)],
        )
        self.assertEqual(
            issues.reverse("detail", kwargs=keys), "/portal/acme/3/web/issues/51/"
        )

    def test_redirect_skips_parameterized_and_empty_branches(self):
        self.assertRedirects(self.client.get("/portal/"), "/portal/home/")

    def test_index_under_a_parameterized_parent(self):
        class Calendar(Viewset):
            app_name = "calendar"
            index_path = path("", page, name="index")

        class Office(IndexViewMixin, Viewset):
            calendar_path = route("calendar/", Calendar())

        class URLs:
            urlpatterns = (path("<int:office>/", Office().urls),)

        with self.settings(ROOT_URLCONF=URLs):
            url = reverse("calendar:index", kwargs={"office": 7})
            self.assertRedirects(self.client.get("/7/"), url)

    def test_only_declared_view_options_are_passed(self):
        options = portal.filter_kwargs(
            TemplateView, {"ignored": True}, template_name=DEFAULT, extra_context=None
        )
        self.assertEqual(options, {"extra_context": None})

    def test_default_is_distinct_from_other_markers_and_none(self):
        self.assertIs(deepcopy(DEFAULT), DEFAULT)
        self.assertEqual(repr(DEFAULT), "DEFAULT")
        self.assertEqual(list(DEFAULT), [])
        self.assertIs(first_not_default(DEFAULT, None), None)
        self.assertIs(first_not_default(DEFAULT, DEFAULT), DEFAULT)
        auto = MARKER("AUTO")
        self.assertIs(first_not_default(DEFAULT, auto, None), auto)

    def test_typed_children_follow_their_own_mount(self):
        class City(Viewset[BaseViewset, "Country"]):
            app_name = "city"
            index_path = path("", page, name="index")

        class Country(Viewset[City]):
            viewsets = [City()]

        country = Country()
        first = Viewset(viewsets=[country])
        second = Viewset(viewsets=[country])
        first.urls
        second.urls
        for atlas in (first, second):
            mounted = atlas.viewsets[0]
            self.assertIs(mounted.parent, atlas)
            self.assertIs(mounted.viewsets[0].parent, mounted)
        self.assertIs(country.viewsets[0].parent, country)

    def test_empty_sections_are_independent(self):
        first = Viewset()
        second = Viewset(viewsets=None)
        first.add_viewset(Team())
        self.assertEqual(second.viewsets, ())
        self.assertEqual(Viewset().viewsets, ())

    def test_automatic_app_name(self):
        class MonthlyReportViewset(Viewset):
            index_path = path("", page, name="index")

        reports = Viewset(viewsets=[MonthlyReportViewset()])

        class URLs:
            urlpatterns = (path("reports/", reports.urls),)

        with self.settings(ROOT_URLCONF=URLs):
            self.assertEqual(
                reports.viewsets[0].reverse("index"), "/reports/monthly_report/"
            )

    def test_constructor_can_replace_a_child_route(self):
        team = Team(issues_path=route("<slug:repo>/", Issues()))
        self.assertEqual(team.issues_path.viewset.extra_kwargs, ["repo"])
        self.assertEqual(Team().issues_path.viewset.extra_kwargs, ["project"])

    def test_explicit_none_clears_inherited_options(self):
        class Directory(Viewset):
            app_name = "directory"
            namespace = "public"
            parent_namespace = "portal"
            viewsets = [Issues()]
            urlpatterns = [path("", page, name="home")]

        empty = Directory(
            app_name=None,
            namespace=None,
            parent_namespace=None,
            viewsets=None,
            urlpatterns=None,
        )
        self.assertEqual(empty.urls[1:], (None, None))
        self.assertIsNone(empty.parent_namespace)
        self.assertEqual(empty.urls[0][0].url_patterns, [])

        directory = Directory()
        self.assertEqual(directory.urls[1:], ("directory", "public"))
        self.assertEqual(directory.parent_namespace, "portal")
        self.assertEqual(len(directory.urls[0][0].url_patterns), 2)

    def test_constructor_still_validates_custom_options(self):
        class Section(Viewset):
            title = "Cities"

        self.assertEqual(Section(title="Countries").title, "Countries")
        with self.assertRaisesRegex(TypeError, "invalid keyword"):
            Section(unknown=True)
        with self.assertRaisesRegex(TypeError, "private"):
            Section(_parent=Team())

    def test_route_needs_an_instance(self):
        with self.assertRaisesRegex(ValueError, "viewset instance"):
            route("broken/", Issues)
