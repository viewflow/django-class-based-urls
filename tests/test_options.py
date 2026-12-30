"""Constructor options for declarative viewsets."""

from typing import ClassVar

from django.test import SimpleTestCase
from django.urls import URLPattern, path, resolve
from django.views.generic import TemplateView

from cburls import DEFAULT, Viewset, ViewsetMeta, route
from cburls.base import Route
from cburls.utils import Default


class MenuMixin(metaclass=ViewsetMeta):
    title: str | None = "Cities"

    def menu_item(self):
        return self.title


class Cities(MenuMixin, Viewset):
    template_name: str = "cities/list.html"
    page_size: int | Default = DEFAULT
    version: ClassVar[int] = 1
    view_class = TemplateView

    @property
    def index_path(self):
        view = self.view_class.as_view(template_name=self.template_name)
        return path("", view, name="index")


class OptionTests(SimpleTestCase):
    def test_inherited_options_apply_to_one_mount(self):
        class Capitals(Cities):
            page_size = 50

        class CityMap(TemplateView):
            pass

        cities = Capitals(template_name="map.html", title=None, view_class=CityMap)

        class URLs:
            urlpatterns = [path("", cities.urls)]

        callback = resolve("/", urlconf=URLs).func
        self.assertIs(callback.view_class, CityMap)
        self.assertEqual(callback.view_initkwargs["template_name"], "map.html")
        self.assertIsNone(cities.menu_item())
        self.assertEqual(Capitals().title, "Cities")
        self.assertEqual(Capitals().page_size, 50)
        self.assertEqual(Capitals(page_size=25).page_size, 25)
        self.assertIs(Cities().page_size, DEFAULT)

    def test_methods_and_properties_are_not_options(self):
        class Reports(Cities):
            @classmethod
            def build(cls):
                return cls()

            @staticmethod
            def label():
                return "Reports"

        for name in (
            "reverse",
            "add_viewset",
            "has_view_permission",
            "menu_item",
            "build",
            "label",
            "index_path",
            "urls",
            "parent",
            "extra_kwargs",
            "version",
            "declared_patterns",
            "temlpate_name",
        ):
            with self.subTest(name=name), self.assertRaisesRegex(TypeError, name):
                Reports(**{name: False})

    def test_required_option_with_a_forward_reference(self):
        class Report(Viewset):
            source: "DataSource"

        class DataSource:
            pass

        with self.assertRaisesRegex(TypeError, "required.*source"):
            Report()
        source = DataSource()
        self.assertIs(Report(source=source).source, source)

    def test_required_route_is_mounted(self):
        class Atlas(Viewset):
            cities_path: Route[Cities]

        atlas = Atlas(cities_path=route("cities/", Cities()))

        class URLs:
            urlpatterns = [path("", atlas.urls)]

        self.assertEqual(resolve("/cities/", urlconf=URLs).url_name, "index")
        self.assertIs(atlas.cities_path.viewset.parent, atlas)

    def test_declared_path_is_replaceable_on_one_mount(self):
        class Directory(Viewset):
            index_path: URLPattern = path("list/", TemplateView.as_view(), name="list")

        custom = Directory(index_path=path("map/", TemplateView.as_view(), name="map"))

        class URLs:
            urlpatterns = [path("", custom.urls), path("", Directory().urls)]

        self.assertEqual(resolve("/map/", urlconf=URLs).url_name, "map")
        self.assertEqual(resolve("/list/", urlconf=URLs).url_name, "list")
