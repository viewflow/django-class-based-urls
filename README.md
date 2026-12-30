# ![Django Class-Based URLs](https://raw.githubusercontent.com/viewflow/django-class-based-urls/main/assets/cburls.svg)

[![Tests](https://github.com/viewflow/django-class-based-urls/actions/workflows/tests.yml/badge.svg)](https://github.com/viewflow/django-class-based-urls/actions/workflows/tests.yml)
[![PyPI](https://img.shields.io/pypi/v/django-class-based-urls?style=flat-square&color=eaddff&labelColor=352552)](https://pypi.org/project/django-class-based-urls/)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-eaddff?style=flat-square&labelColor=352552)](https://github.com/viewflow/django-class-based-urls/blob/main/pyproject.toml)
[![Django 5.2+](https://img.shields.io/badge/Django-5.2%2B-eaddff?style=flat-square&labelColor=352552)](https://github.com/viewflow/django-class-based-urls/blob/main/pyproject.toml)
[![AGPLv3 with exception](https://img.shields.io/badge/AGPLv3-with_exception-94f5df?style=flat-square&labelColor=352552)](https://github.com/viewflow/django-class-based-urls/blob/main/LICENSE_EXCEPTION)

**Django Class-Based URLs** is a Python library for declarative URL
configuration. It does for entire sections of a site what Django's
class-based views do for individual pages.

You can build a custom admin site by combining and nesting reusable
sections. A single class defines a section's CRUD routes, view settings
and access rules. Subclasses can override individual views.

Consider an atlas where editors update population figures in the city
directory. Each country has a read-only list of its own cities.
The app builds its menu automatically from the same URL configuration.

In `atlas/sections.py`, cities and countries share the list and detail
routes. Each section supplies its own queryset and permissions.

```python
from django.contrib.auth.decorators import permission_required
from django.urls import path
from django.views.generic import DetailView, ListView, UpdateView

from atlas.models import City, Country
from cburls import Viewset, route


class AtlasSection(Viewset):
    list_view_class = ListView
    detail_view_class = DetailView

    def menu_item(self):
        return self.title, self.reverse("index")

    def protected_view(self, view_class, *extra_permissions, **options):
        permissions = self.permissions + extra_permissions
        protect = permission_required(permissions, raise_exception=True)
        return protect(view_class.as_view(queryset=self.queryset, **options))

    @property
    def index_path(self):
        return path("", self.protected_view(self.list_view_class), name="index")

    @property
    def detail_path(self):
        view = self.protected_view(self.detail_view_class)
        return path("<int:pk>/", view, name="detail")
```

When you first access `.urls`, `Viewset` builds and caches URL patterns
from attributes ending in `_path`. Use `@property` for routes that depend
on instance settings and a plain `path()` for fixed routes.

## Add an edit page

Editing requires both `view_city` and `change_city`. After saving,
`EditCity` uses the section's namespace to redirect to the city detail page.

```python
class EditCity(UpdateView):
    section = None
    fields = ["population"]

    def get_success_url(self):
        return self.section.reverse("detail", kwargs={"pk": self.object.pk})


class CityViewset(AtlasSection):
    app_name = "cities"
    title = "Cities"
    queryset = City.objects.select_related("country")
    permissions = ("atlas.view_city",)

    @property
    def edit_path(self):
        view = self.protected_view(EditCity, "atlas.change_city", section=self)
        return path("<int:pk>/edit/", view, name="edit")
```

## Nest cities under a country

For sections in `viewsets`, `app_name` supplies the URL prefix and
default namespace. Here, `route()` captures `country_pk` in the prefix
so the list and detail views can filter by country on each request.
`CountryCities` explicitly requires both `view_country` and `view_city`.
`exclude_paths` removes the inherited edit route from this section.

```python
class CountryScope:
    def get_queryset(self):
        return super().get_queryset().filter(country_id=self.kwargs["country_pk"])


class CountryCityList(CountryScope, ListView):
    template_name = "atlas/country_cities.html"


class CountryCityDetail(CountryScope, DetailView):
    pass


class CountryCities(CityViewset, exclude_paths=["edit_path"]):
    list_view_class = CountryCityList
    detail_view_class = CountryCityDetail
    permissions = ("atlas.view_country", "atlas.view_city")


class CountryViewset(AtlasSection):
    app_name = "countries"
    title = "Countries"
    queryset = Country.objects.all()
    permissions = ("atlas.view_country",)
    cities_path = route("<int:country_pk>/cities/", CountryCities())


atlas = Viewset(app_name="atlas", viewsets=[CityViewset(), CountryViewset()])
```

```python
# myproject/urls.py
from django.urls import path
from atlas.sections import atlas

urlpatterns = [path("atlas/", atlas.urls)]
```

Suppose city 42 belongs to country 7. A reader and an editor can both
view cities and countries. Only the editor has `atlas.change_city`.

| URL | Reader | Editor |
| --- | --- | --- |
| `/atlas/cities/42/` | City details | City details |
| `/atlas/cities/42/edit/` | 403 | Edit form |
| `/atlas/countries/7/cities/` | Cities in country 7 | Cities in country 7 |
| `/atlas/countries/7/cities/42/` | City details | City details |
| `/atlas/countries/8/cities/42/` | 404 | 404 |
| `/atlas/countries/7/cities/42/edit/` | 404 | 404 |

The nested `cities` namespace comes from `CityViewset.app_name`.
In `atlas/country_cities.html`, pass both keys to Django's `url` tag.

```html
{% for city in object_list %}
  {% url 'atlas:countries:cities:detail' city.country_id city.pk as city_url %}
  <a href="{{ city_url }}">{{ city.name }}</a>
{% endfor %}
```

## Build the site menu

The menu follows the order of `atlas.viewsets`. Children mounted with
`route()` stay out of this list. Each section's `menu_item()` calls
`self.reverse("index")` to resolve `atlas:cities:index` or `atlas:countries:index`.

Register `atlas.sections.navigation` as a template context processor.

```python
def navigation(request):
    visible = [s for s in atlas.viewsets if request.user.has_perms(s.permissions)]
    return {"atlas_menu": [section.menu_item() for section in visible]}
```

## Installation

```sh
python -m pip install django-class-based-urls
```

On Python 3.12, pip also installs `typing-extensions`.
There's nothing to add to `INSTALLED_APPS`.

## Origins in Django Material

In 2016 I set out to take the Django admin a step further. I liked how
`ModelAdmin` let me configure a whole set of pages in one class. I wanted
that same convenience when building a custom admin site with my own
views and URL structure.

My [first `ModelViewSet`](https://github.com/viewflow/django-material/commit/065989ff33a3c450785e43cfea2b838d87b6555e)
in Django Material grouped reusable CRUD views with their URL patterns.
Adding [nested routes](https://github.com/viewflow/django-material/commit/0b1d36f38dc2819b49e3101b3e56ed7052141bf0)
let me combine those viewsets into larger sections of a site.

I later brought viewsets to
[Viewflow](https://github.com/viewflow/viewflow/commit/b39e12f38e1e439d0800eabf0ba2e464f4ea1ed8).
I've now extracted the routing code from Django Material as `cburls`
so you can use it in any Django project.

## License

Django Class-Based URLs is available under the [GNU AGPL v3 or later](https://github.com/viewflow/django-class-based-urls/blob/main/LICENSE) with the [Viewflow Library Exception](https://github.com/viewflow/django-class-based-urls/blob/main/LICENSE_EXCEPTION).
The exception lets you distribute a separate proprietary application
linked to an unmodified copy of the library.

For a [commercial license](https://github.com/viewflow/django-class-based-urls/blob/main/COMM-LICENSE), visit [Viewflow](https://viewflow.io/).
