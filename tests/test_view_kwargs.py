"""Pass shared viewset settings and explicit options to Django's as_view()."""

from django.http import HttpResponse
from django.test import SimpleTestCase
from django.urls import path, resolve
from django.views.generic import TemplateView, View

from cburls import DEFAULT, Viewset


class CityMap(View):
    template_name = "map.html"

    def get(self, request):
        return HttpResponse(self.template_name)


class ViewOptionsTests(SimpleTestCase):
    def test_typo_is_reported_while_building_urls(self):
        class Cities(Viewset):
            @property
            def index_path(self):
                options = self.filter_kwargs(TemplateView, temlpate_name="cities.html")
                return path("", TemplateView.as_view(**options), name="index")

        with self.assertRaisesRegex(
            TypeError, "TemplateView.*temlpate_name.*Cities.*template_name"
        ):
            Cities().urls

    def test_shared_defaults_follow_the_selected_view(self):
        defaults = {"template_name": "cities.html", "extra_context": {"zoom": 5}}
        section = Viewset()
        page = TemplateView.as_view(**section.filter_kwargs(TemplateView, defaults))
        self.assertEqual(page.view_initkwargs, defaults)
        options = section.filter_kwargs(CityMap, defaults, template_name="atlas.html")

        class URLs:
            urlpatterns = [path("cities/", CityMap.as_view(**options))]

        self.assertEqual(
            resolve("/cities/", urlconf=URLs).func.view_initkwargs,
            {"template_name": "atlas.html"},
        )
        with self.settings(ROOT_URLCONF=URLs):
            self.assertContains(self.client.get("/cities/"), "atlas.html")
        self.assertEqual(defaults["template_name"], "cities.html")
        with self.assertRaisesRegex(TypeError, "CityMap.*extra_context"):
            section.filter_kwargs(CityMap, defaults, extra_context=None)

    def test_overrides_apply_before_omitting_default(self):
        options = Viewset().filter_kwargs(
            TemplateView,
            {"template_name": "base.html", "content_type": "text/plain"},
            {"template_name": "cities.html", "extra_context": {"city": "Almaty"}},
            extra_context=None,
            content_type=DEFAULT,
        )
        self.assertEqual(
            TemplateView.as_view(**options).view_initkwargs,
            {"template_name": "cities.html", "extra_context": None},
        )

    def test_http_handlers_cannot_be_passed_to_as_view(self):
        section = Viewset()
        self.assertEqual(section.filter_kwargs(CityMap, {"get": False}), {})
        with self.assertRaisesRegex(TypeError, "CityMap.*'get'"):
            section.filter_kwargs(CityMap, get=False)

    def test_view_option_names_do_not_collide_with_filter_arguments(self):
        class WrapperView(View):
            view_class = None
            defaults = None

        options = Viewset().filter_kwargs(
            WrapperView, view_class=CityMap, defaults={"zoom": 5}
        )
        self.assertEqual(
            WrapperView.as_view(**options).view_initkwargs,
            {"view_class": CityMap, "defaults": {"zoom": 5}},
        )
