"""Exclude inherited routes without changing the type of a class attribute."""

from django.http import HttpResponse
from django.test import SimpleTestCase, override_settings
from django.urls import NoReverseMatch, Resolver404, URLPattern, path, resolve, reverse

from cburls import IndexViewMixin, Viewset, route


def page(request, **kwargs):
    return HttpResponse("OK")


class Reports(Viewset):
    app_name = "reports"
    index_path = path("", page, name="index")


class Cities(IndexViewMixin, Viewset):
    app_name = "cities"

    @property
    def edit_path(self) -> URLPattern:
        return path("edit/", page, name="edit")

    delete_path = path("delete/", page, name="delete")
    reports_path = route("reports/", Reports())
    list_path = path("list/", page, name="list")
    detail_path = path("<int:pk>/", page, name="detail")


class ReadOnlyCities(
    Cities, exclude_paths=["edit_path", "delete_path", "reports_path"]
):
    pass


class PublicCities(ReadOnlyCities):
    pass


class Editors(ReadOnlyCities):
    @property
    def edit_path(self) -> URLPattern:
        return super().edit_path


class StaffCities(Cities):
    pass


public = PublicCities(namespace="public")
urlpatterns = [
    path("cities/", Cities().urls),
    path("public/", public.urls),
    path("editors/", Editors(namespace="editors").urls),
    path("staff/", StaffCities(namespace="staff").urls),
]


@override_settings(ROOT_URLCONF=__name__)
class ExcludePathTests(SimpleTestCase):
    def test_excluded_paths_are_absent_from_the_urlconf_and_children(self):
        self.assertEqual(public.children, ())
        for suffix, name in (
            ("edit/", "edit"),
            ("delete/", "delete"),
            ("reports/", "reports:index"),
        ):
            with self.subTest(name=name):
                with self.assertRaises(Resolver404):
                    resolve("/public/" + suffix)
                with self.assertRaises(NoReverseMatch):
                    reverse("public:" + name)
                for namespace in ("cities", "staff"):
                    url = f"/{namespace}/{suffix}"
                    self.assertEqual(reverse(f"{namespace}:{name}"), url)
                    self.assertEqual(resolve(url).view_name, f"{namespace}:{name}")

    def test_index_redirect_follows_remaining_declaration_order(self):
        self.assertEqual(
            list(public.declared_patterns), ["list_path", "detail_path", "index_path"]
        )
        self.assertRedirects(self.client.get("/public/"), "/public/list/")
        self.assertEqual(self.client.get("/public/42/").status_code, 200)
        self.assertRedirects(self.client.get("/cities/"), "/cities/edit/")

    def test_redeclaring_a_property_restores_only_that_route(self):
        self.assertEqual(
            list(Editors.declared_patterns),
            ["edit_path", "list_path", "detail_path", "index_path"],
        )
        self.assertRedirects(self.client.get("/editors/"), "/editors/edit/")
        with self.assertRaises(NoReverseMatch):
            reverse("editors:delete")

    def test_excluded_properties_are_never_evaluated(self):
        class Section(Viewset):
            @property
            def edit_path(self):
                raise AssertionError("Tried to build an excluded path")

        class Public(Section, exclude_paths="edit_path"):
            pass

        self.assertEqual(Public().children, ())

    def test_a_shared_base_cannot_reintroduce_excluded_routes(self):
        class Combined(ReadOnlyCities, StaffCities):
            pass

        self.assertEqual(Combined.declared_patterns, ReadOnlyCities.declared_patterns)
        self.assertEqual(Combined().children, ())

    def test_reject_unknown_or_contradictory_exclusions(self):
        with self.assertRaisesRegex(TypeError, "Typo.*edti_path"):

            class Typo(Cities, exclude_paths=["edti_path"]):
                pass

        with self.assertRaisesRegex(TypeError, "Conflict.*edit_path"):

            class Conflict(Cities, exclude_paths=["edit_path"]):
                edit_path = path("another/", page, name="edit")
