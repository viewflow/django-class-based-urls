"""Run the URL checks with no installed applications or view calls."""

from io import StringIO

from django.core.management import call_command
from django.core.management.base import SystemCheckError
from django.test import SimpleTestCase
from django.urls import (
    get_resolver,
    include,
    path,
    re_path,
    register_converter,
    resolve,
    reverse,
)

from cburls import IndexViewMixin, Viewset, route


def page(request, **kwargs):
    raise AssertionError("URL checks must not call the view")


class Cities(IndexViewMixin, Viewset):
    app_name = "cities"
    detail_path = path("<int:pk>/", page, name="detail")


class Countries(Viewset):
    cities_path = route("<int:pk>/cities/", Cities())


class URLCheckTests(SimpleTestCase):
    def test_management_commands_report_both_failures(self):
        class URLs:
            urlpatterns = [path("", Countries().urls)]

        with self.settings(ROOT_URLCONF=URLs):
            for args in ((), ("--tag", "urls")):
                with self.subTest(args=args):
                    with self.assertRaises(SystemCheckError) as error:
                        call_command("check", *args, no_color=True)
                    output = str(error.exception)
                    self.assertEqual(output.count("cburls.E002"), 1)
                    self.assertEqual(output.count("cburls.E003"), 1)
                    self.assertIn("Cities", output)
                    self.assertIn("index_path", output)
                    self.assertIn("<int:pk>/cities/<int:pk>/", output)
                    self.assertIn("country_pk", output)

    def test_index_and_parameter_errors_are_independent(self):
        class WithList(Cities):
            list_path = path("list/", page, name="list")

        cases = [
            ("<int:country_pk>/cities/", Cities(), "cburls.E002"),
            ("<int:pk>/cities/", WithList(), "cburls.E003"),
        ]
        for prefix, child, expected in cases:
            with self.subTest(prefix=prefix):
                parent = Countries(cities_path=route(prefix, child))
                self.assertEqual(
                    [e.id for e in path("", parent.urls).check()], [expected]
                )

    def test_fixed_routes_redirect_and_reverse_under_a_namespace(self):
        class WithList(Cities):
            list_path = path("list/", page, name="list")

        countries = Countries(cities_path=route("<int:country_pk>/cities/", WithList()))

        class URLs:
            urlpatterns = [
                path("atlas/", include(([path("", countries.urls)], "atlas")))
            ]

        with self.settings(ROOT_URLCONF=URLs):
            keys = {"country_pk": 7, "pk": 42}
            url = reverse("atlas:cities:detail", kwargs=keys)
            self.assertEqual(resolve(url).kwargs, keys)
            call_command("check", "--tag", "urls", stdout=StringIO())
            self.assertRedirects(
                self.client.get("/atlas/7/cities/"),
                "/atlas/7/cities/list/",
                fetch_redirect_response=False,
            )

    def test_explicit_or_shadowed_index_skips_the_automatic_redirect(self):
        class Explicit(Cities):
            index_path = re_path(r"^$", page, name="index")

        class Shadowed(Cities):
            home_path = re_path(r"^$", page, name="home")

        class NoIndex(Cities, exclude_paths=["index_path"]):
            pass

        for cls in (Explicit, Shadowed, NoIndex):
            with self.subTest(cls=cls):
                self.assertEqual(path("", cls().urls).check(), [])

    def test_only_the_conflicting_branch_of_a_repeated_mount_is_reported(self):
        class Streets(Viewset):
            detail_path = path("<int:pk>/", page, name="detail")

        class Districts(Viewset):
            streets_path = route("streets/", Streets())

        districts = Districts()
        atlas = Viewset(
            urlpatterns=[
                route("bad/<int:pk>/", districts),
                route("ok/<int:country_pk>/", districts),
                path("other/<int:pk>/", page),
            ]
        )
        errors = path("", atlas.urls).check()
        self.assertEqual([e.id for e in errors], ["cburls.E003"])
        self.assertIn("Streets", str(errors[0]))
        self.assertIn("bad/<int:pk>/streets/<int:pk>/", str(errors[0]))

    def test_capture_crosses_an_include_without_leaking_to_siblings(self):
        records = [
            path("city/<int:pk>/", page),
            path("district/<int:district_pk>/", page),
        ]
        atlas = Viewset(
            urlpatterns=[
                path("<int:pk>/", include(records)),
                path("archive/<int:pk>/", page),
            ]
        )
        errors = path("", atlas.urls).check()
        self.assertEqual([e.id for e in errors], ["cburls.E003"])
        self.assertIn("city/<int:pk>/", str(errors[0]))

    def test_django_mounts_supply_their_own_prefixes(self):
        class Places(Viewset):
            detail_path = path("<int:pk>/", page, name="detail")

        shared = [path("cities/", Places().urls)]

        class URLs:
            urlpatterns = [
                path("bad/<int:pk>/", include(shared)),
                path("ok/<int:country_pk>/", include(shared)),
            ]

        with self.settings(ROOT_URLCONF=URLs):
            for _ in range(2):
                errors = get_resolver().check()
                self.assertEqual([e.id for e in errors], ["cburls.E003"])
                self.assertIn("bad/<int:pk>/cities/<int:pk>/", str(errors[0]))

    def test_viewset_in_a_plain_include_is_checked_once(self):
        class URLs:
            pages = [path("<int:pk>/", Cities().urls)]
            urlpatterns = [path("atlas/", Viewset(urlpatterns=pages).urls)]

        with self.settings(ROOT_URLCONF=URLs):
            errors = get_resolver().check()
            self.assertCountEqual(
                [e.id for e in errors], ["cburls.E002", "cburls.E003"]
            )
            for error in errors:
                self.assertIn("atlas/<int:pk>/", str(error))

    def test_named_regex_captures_and_ordinary_url_warnings(self):
        inner = [re_path(r"^record/(?P<key>\d+)/$", page, name="bad:name")]
        pages = Viewset(urlpatterns=[path("<slug:key>/", include(inner))])
        messages = path("", pages.urls).check()
        self.assertCountEqual([m.id for m in messages], ["cburls.E003", "urls.W003"])

    def test_url_checks_do_not_run_converters(self):
        class EmptyConverter:
            regex = ".*"

            def to_python(self, value):
                raise AssertionError("Unexpected conversion during a system check")

        register_converter(EmptyConverter, "cburls_empty")

        class CatchAll(Cities):
            first_path = path("<cburls_empty:slug>", page)

        self.assertEqual(path("", CatchAll().urls).check(), [])
