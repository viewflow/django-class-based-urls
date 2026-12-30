"""Registration before Django builds the URLconf."""

import warnings

from django.test import SimpleTestCase
from django.urls import Resolver404, path, resolve, reverse
from django.views.generic import TemplateView

from cburls import Viewset, route


class Reports(Viewset):
    app_name = "reports"
    index_path = path("", TemplateView.as_view(), name="index")


class Site(Viewset):
    # The registration and menu access used by Django Material and Viewflow.
    def register(self, app_class):
        app = app_class()
        app._parent = self
        self.viewsets.append(app)
        return app_class

    def menu_items(self):
        return list(self._children)


class RegistrationTests(SimpleTestCase):
    def test_registered_application_appears_once_in_urls_and_menu(self):
        site = Site()
        site.register(Reports)

        with warnings.catch_warnings():
            warnings.simplefilter("error")

            class URLs:
                urlpatterns = [path("", site.urls)]

            app = site.viewsets[0]
            self.assertEqual(site.menu_items(), [app])
            self.assertIs(app.parent, site)
            match = resolve("/reports/", urlconf=URLs)
            self.assertIs(match.url_name.extra["viewset"], app)
            self.assertEqual(reverse("reports:index", urlconf=URLs), "/reports/")

    def test_sections_precede_explicit_routes_in_child_traversal(self):
        class Portal(Viewset):
            local_path = route("<int:pk>/", Reports(namespace="local"))
            archive_path = route("archive/", Reports(namespace="archive"))

        portal = Portal(viewsets=[Reports(namespace="first")])
        portal.add_viewset(Reports(namespace="second"))
        self.assertEqual(
            [app.namespace for app in portal.viewsets], ["first", "second"]
        )
        self.assertEqual(
            [child.namespace for child in portal.children],
            ["first", "second", "local", "archive"],
        )

    def test_registration_is_closed_after_url_construction(self):
        site = Site()

        class URLs:
            urlpatterns = [path("", site.urls)]

        with self.assertRaisesRegex(AttributeError, "register"):
            site.register(Reports)
        with self.assertRaisesRegex(RuntimeError, "register"):
            site.add_viewset(Reports())
        with self.assertRaises(Resolver404):
            resolve("/reports/", urlconf=URLs)
        self.assertEqual(site.menu_items(), [])

    def test_first_lookup_closes_registration(self):
        portal = Viewset()
        original = Reports()
        app = portal.add_viewset(original)
        self.assertIsNot(app, original)
        self.assertEqual(portal.children, (app,))
        self.assertIs(app.parent, portal)
        with self.assertRaisesRegex(RuntimeError, "register"):
            portal.add_viewset(Reports(namespace="another"))

    def test_registration_requires_an_instance(self):
        with self.assertRaisesRegex(ValueError, "viewset instance"):
            Viewset().add_viewset(Reports)

    def test_child_can_read_all_siblings_while_building_its_urls(self):
        class Navigation(Reports):
            @property
            def index_path(self):
                self.siblings = self.parent.children
                return super().index_path

        class Portal(Viewset):
            nav_path = route("nav/", Navigation(namespace="nav"))
            archive_path = route("archive/", Reports(namespace="archive"))

        portal = Portal(viewsets=[Reports()])
        portal.urls
        self.assertEqual(portal.nav_path.viewset.siblings, portal.children)
        self.assertEqual(len(portal.children), 3)

    def test_explicit_patterns_and_lazy_routes_are_local_to_each_mount(self):
        reports = Reports()

        class Portal(Viewset):
            urlpatterns = [route("<int:year>/", reports)]

            @property
            def local_path(self):
                return route("local/", Reports(namespace="local"))

        first, second = Portal(), Portal()

        class URLs:
            urlpatterns = [path("first/", first.urls), path("second/", second.urls)]

        for prefix, portal in (("first", first), ("second", second)):
            year, local = portal.children
            self.assertEqual(year.extra_kwargs, ["year"])
            for suffix, child in (("2026", year), ("local", local)):
                match = resolve(f"/{prefix}/{suffix}/", urlconf=URLs)
                self.assertIs(child, match.url_name.extra["viewset"])
                self.assertIs(child.parent, portal)
        self.assertIsNone(reports.parent)

    def test_repeated_mounts_do_not_share_registered_children(self):
        section = Viewset(app_name="section")
        section.add_viewset(Reports())
        first = Viewset(viewsets=[section])
        second = Viewset(viewsets=[section])
        first.urls
        second.urls
        for root in (first, second):
            mounted = root.viewsets[0]
            self.assertIs(mounted.viewsets[0].parent, mounted)
        self.assertIsNot(first.viewsets[0].viewsets[0], second.viewsets[0].viewsets[0])
