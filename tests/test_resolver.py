"""Recover the exact mount without changing Django's public match fields."""

from django.test import SimpleTestCase, override_settings
from django.urls import ResolverMatch, include, path, re_path, resolve, reverse
from django.views.generic import TemplateView

from cburls import Viewset, get_resolver_extra, get_viewset, route


class ResolverTests(SimpleTestCase):
    def test_unnamed_route_matches_plain_django(self):
        callback = TemplateView.as_view()
        items = [path("item/<int:pk>/", callback, {"mode": "read"})]
        section = Viewset(urlpatterns=items)

        class Plain:
            urlpatterns = [path("catalog/", include(items))]

        class Wrapped:
            urlpatterns = [path("catalog/", section.urls)]

        url = "/catalog/item/7/"
        plain = resolve(url, urlconf=Plain)
        wrapped = resolve(url, urlconf=Wrapped)
        self.assertIsNone(wrapped.url_name)
        self.assertIs(wrapped.func, callback)
        self.assertIs(get_viewset(wrapped), section)
        self.assertEqual(reverse(callback, urlconf=Wrapped, kwargs={"pk": 7}), url)
        for field in (
            "view_name",
            "route",
            "app_names",
            "namespaces",
            "args",
            "kwargs",
            "captured_kwargs",
            "extra_kwargs",
        ):
            with self.subTest(field=field):
                self.assertEqual(getattr(wrapped, field), getattr(plain, field))

    @override_settings(DEBUG=False)
    def test_shared_callback_and_namespaced_includes_select_the_right_copy(self):
        callback = TemplateView.as_view()
        pages = [re_path(r"^item/(\d+)/$", callback, name="detail")]

        class Catalog(Viewset):
            app_name = "catalog"
            pages_path = route("pages/", Viewset(urlpatterns=pages))

            def _get_resolver_extra(self):
                return {"catalog": self, "viewset": self}

        first, second = Catalog(), Catalog()

        def mount(catalog, prefix):
            urls = [path("", catalog.urls)]
            return path(f"{prefix}/", include((urls, "store"), namespace=prefix))

        class URLs:
            urlpatterns = [mount(first, "first"), mount(second, "second")]

        for prefix, catalog in (("first", first), ("second", second)):
            url = f"/{prefix}/pages/item/12/"
            match = resolve(url, urlconf=URLs)
            self.assertIs(match.func, callback)
            self.assertEqual(match.args, ("12",))
            self.assertEqual(match.view_name, f"{prefix}:catalog:detail")
            self.assertEqual(
                reverse(match.view_name, args=match.args, urlconf=URLs), url
            )
            self.assertIs(get_viewset(match), catalog.pages_path.viewset)
            extra = get_resolver_extra(match)
            self.assertIs(extra.pop("catalog"), catalog)
            self.assertIs(get_resolver_extra(match)["catalog"], catalog)

    def test_failed_branches_cannot_contribute_context(self):
        class Private(Viewset):
            def _get_resolver_extra(self):
                return {"private": self}

        private = Private(urlpatterns=[path("hidden/", TemplateView.as_view())])
        public = Viewset(urlpatterns=[path("public/", TemplateView.as_view())])

        class URLs:
            urlpatterns = [
                path("", private.urls),
                path("", public.urls),
                path("plain/", TemplateView.as_view()),
            ]

        match = resolve("/public/", urlconf=URLs)
        self.assertEqual(get_resolver_extra(match), {"viewset": public})
        self.assertEqual(get_resolver_extra(resolve("/plain/", urlconf=URLs)), {})

    def test_no_context_without_a_resolved_route(self):
        for match in (None, ResolverMatch(TemplateView.as_view(), (), {})):
            self.assertIsNone(get_viewset(match))
            self.assertEqual(get_resolver_extra(match), {})
