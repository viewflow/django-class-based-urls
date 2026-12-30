# ![Django Class-Based URLs](assets/cburls.svg)

[![Tests](https://github.com/viewflow/django-class-based-urls/actions/workflows/tests.yml/badge.svg)](https://github.com/viewflow/django-class-based-urls/actions/workflows/tests.yml)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-eaddff?style=flat-square&labelColor=352552)](pyproject.toml)
[![Django 5.2+](https://img.shields.io/badge/Django-5.2%2B-eaddff?style=flat-square&labelColor=352552)](pyproject.toml)
[![AGPLv3 with exception](https://img.shields.io/badge/AGPLv3-with_exception-94f5df?style=flat-square&labelColor=352552)](LICENSE_EXCEPTION)

**Django Class-Based URLs** is a Python library for declarative URL
configuration. It does for entire sections of a site what Django's
class-based views do for individual pages.

You can build a custom admin site by combining and nesting reusable
sections. A single class defines a section's CRUD routes, view settings
and access rules. Subclasses can override individual views.

Consider an atlas where editors review city and country records.
The `AtlasSection` class provides list and detail pages for both models.
Each section has its own queryset and permission.

The atlas app uses a context processor to build its menu automatically
from the registered sections. Editors see only the links they can access.

```python
# atlas/sections.py
from django.contrib.auth.decorators import permission_required
from django.urls import path
from django.views.generic import DetailView, ListView

from atlas.models import City, Country
from cburls import Viewset


class AtlasSection(Viewset):
    title = None
    queryset = None
    permission = None

    def protected_view(self, view_class):
        protect = permission_required(self.permission, raise_exception=True)
        return protect(view_class.as_view(queryset=self.queryset))

    @property
    def index_path(self):
        return path("", self.protected_view(ListView), name="index")

    @property
    def detail_path(self):
        return path("<int:pk>/", self.protected_view(DetailView), name="detail")

    @property
    def index_url(self):
        return self.reverse("index")


cities = AtlasSection(
    app_name="cities",
    title="Cities",
    queryset=City.objects.select_related("country"),
    permission="atlas.view_city",
)
countries = AtlasSection(
    app_name="countries",
    title="Countries",
    queryset=Country.objects.all(),
    permission="atlas.view_country",
)

atlas = Viewset(app_name="atlas", viewsets=[cities, countries])
```

```python
# myproject/urls.py
from django.urls import path

from atlas.sections import atlas

urlpatterns = [path("atlas/", atlas.urls)]
```

Django's `path()` mounts the atlas at `/atlas/`. For sections registered
through `viewsets`, `app_name` supplies the URL prefix and default namespace.

When you first access `atlas.urls`, each `AtlasSection` instance builds
and caches its URL patterns from the attributes ending in `_path`.
Using `@property` defers the call to `as_view()` until the instance has
its queryset and permission. A direct call in the class body would run
before either instance exists.

## Build the site menu

The menu follows the order of `atlas.viewsets`. A context processor
filters those sections by the current user's permissions.

```python
# atlas/context_processors.py
from .sections import atlas


def navigation(request):
    sections = [
        section for section in atlas.viewsets
        if request.user.has_perm(section.permission)
    ]
    return {"atlas_menu": sections}
```

Register `"atlas.context_processors.navigation"` in the template engine's
`OPTIONS["context_processors"]` list. The template can then read each
section's title and URL.

```html
{% if atlas_menu %}
<nav>
  {% for section in atlas_menu %}
    <a href="{{ section.index_url }}">{{ section.title }}</a>
  {% endfor %}
</nav>
{% endif %}
```

The `index_url` property calls `self.reverse("index")` in both sections.
The viewset supplies the full namespace, including the parent `atlas`.

| Section | Django URL name | `section.index_url` |
| --- | --- | --- |
| Cities | `atlas:cities:index` | `/atlas/cities/` |
| Countries | `atlas:countries:index` | `/atlas/countries/` |

A user with only `atlas.view_city` sees **Cities** in the menu.
Django's `permission_required` decorator protects both country views.
For that user, `/atlas/countries/` and `/atlas/countries/42/` return a 403.

## Nested routes

Use `route()` to give a child viewset an explicit URL prefix. These
children are separate from the parent's `viewsets` list, so the menu
loop above skips them.

For example, a newspaper offers daily and weekly editions for each city.
Django passes the `city` captured by the parent route to each view.

The weekly edition inherits the daily edition's archive route,
overrides the front page and drops the crossword by setting
`puzzle_path` to `None`.

```python
# myproject/urls.py
from django.http import HttpResponse
from django.urls import path

from cburls import Viewset, route


def page(request, city, title):
    return HttpResponse(f"{city.title()} · {title}")


class Daily(Viewset):
    index_path = path("", page, {"title": "Front page"}, name="index")
    archive_path = path("archive/", page, {"title": "Archive"}, name="archive")
    puzzle_path = path("puzzle/", page, {"title": "Crossword"}, name="puzzle")

    def archive_url(self, city):
        return self.reverse("archive", kwargs={"city": city})


class Weekly(Daily):
    index_path = path("", page, {"title": "Week in review"}, name="index")
    puzzle_path = None


class Paper(Viewset):
    daily_path = route("daily/", Daily(app_name="daily"))
    weekly_path = route("weekly/", Weekly(app_name="weekly"))


paper = Paper()
urlpatterns = [path("<slug:city>/", paper.urls)]
```

| Path | Response |
| --- | --- |
| `/london/daily/` | London · Front page |
| `/london/weekly/` | London · Week in review |
| `/london/daily/archive/` | London · Archive |
| `/london/weekly/archive/` | London · Archive |
| `/london/daily/puzzle/` | London · Crossword |
| `/london/weekly/puzzle/` | 404 Not Found |

You can build archive links without an HTTP request. Each `route()`
exposes the mounted instance as `.viewset`. The same `archive_url()`
method resolves `"archive"` in each instance's namespace.

```python
daily = paper.daily_path.viewset
weekly = paper.weekly_path.viewset

assert daily.archive_url("london") == "/london/daily/archive/"
assert weekly.archive_url("london") == "/london/weekly/archive/"
```

## Installation

```sh
python -m pip install git+https://github.com/viewflow/django-class-based-urls.git
```

Django is the only dependency. There's nothing to add to `INSTALLED_APPS`.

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

Django Class-Based URLs is available under the [GNU AGPL v3 or later](LICENSE)
with the [Viewflow Library Exception](LICENSE_EXCEPTION).
The exception lets you distribute a separate proprietary application
linked to an unmodified copy of the library.

For a [commercial license](COMM-LICENSE), visit [Viewflow](https://viewflow.io/).
