# ![Django Class-Based URLs](assets/cburls.svg)

[![Tests](https://github.com/viewflow/django-class-based-urls/actions/workflows/tests.yml/badge.svg)](https://github.com/viewflow/django-class-based-urls/actions/workflows/tests.yml)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-eaddff?style=flat-square&labelColor=352552)](pyproject.toml)
[![Django 5.2+](https://img.shields.io/badge/Django-5.2%2B-eaddff?style=flat-square&labelColor=352552)](pyproject.toml)
[![AGPLv3 with exception](https://img.shields.io/badge/AGPLv3-with_exception-94f5df?style=flat-square&labelColor=352552)](LICENSE_EXCEPTION)

**Django Class-Based URLs** is a Python library for declarative URL
configuration. A single class can define related URL patterns,
view settings and access rules. Your application can use the same
configuration to build the site menu automatically, showing each
user only the sections they can access.

Consider an atlas with two sections, **Cities** and **Countries**.
Each section has a list page and a detail page. Both pages share
a queryset and a permission check.

This example adapts the [Atlas demo in Django Material](https://github.com/viewflow/django-material/blob/main/demo/crud/atlas/viewset.py)
to use Django's generic views. It assumes an `atlas` app where
`City.country` is a foreign key to `Country`. Both models use the
standard Django template names for list and detail pages.

```python
# myproject/urls.py
from django.contrib.auth.decorators import permission_required
from django.urls import path
from django.views.generic import DetailView, ListView

from atlas.models import City, Country
from cburls import Viewset


class ModelPages(Viewset):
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


cities = ModelPages(
    app_name="cities",
    title="Cities",
    queryset=City.objects.select_related("country"),
    permission="atlas.view_city",
)
countries = ModelPages(
    app_name="countries",
    title="Countries",
    queryset=Country.objects.all(),
    permission="atlas.view_country",
)

atlas = Viewset(viewsets=[cities, countries])
urlpatterns = [path("atlas/", atlas.urls)]
```

Passing `viewsets=[cities, countries]` to the parent registers both
sections. Each child's `app_name` supplies its URL prefix and namespace,
so the lists are at `/atlas/cities/` and `/atlas/countries/`.

When you first access `atlas.urls`, each `ModelPages` instance builds
and caches its URL patterns from the attributes ending in `_path`.
Using `@property` defers the call to `as_view()` until the instance has
its queryset and permission. A direct call in the class body would run
before either instance exists.

## Build the site menu

A Django context processor can build the menu from `atlas.viewsets`,
keeping the sections in order and checking permissions for each user.
Each section supplies its own namespace. For **Cities**,
`section.reverse("index")` is equivalent to Django's `reverse("cities:index")`.

```python
# myproject/context_processors.py
from .urls import atlas


def navigation(request):
    return {
        "atlas_menu": [
            (section.title, section.reverse("index"))
            for section in atlas.viewsets
            if request.user.has_perm(section.permission)
        ]
    }
```

In the Django template engine settings, append
`"myproject.context_processors.navigation"` to `OPTIONS["context_processors"]`.
Render the menu in the base template.

```html
{% if atlas_menu %}
<nav>
  {% for title, url in atlas_menu %}
    <a href="{{ url }}">{{ title }}</a>
  {% endfor %}
</nav>
{% endif %}
```

A user with only `atlas.view_city` sees **Cities**. A user who also has
`atlas.view_country` sees both links.

Django's `permission_required` decorator also checks direct requests.
Without `atlas.view_country`, both `/atlas/countries/` and
`/atlas/countries/42/` return a 403.

## Try nested routes in a new project

This standalone example uses two editions of a newspaper to illustrate
nesting and inheritance. It runs without models or templates.

In an empty directory with a virtual environment active, run

```sh
python -m pip install git+https://github.com/viewflow/django-class-based-urls.git
python -m django startproject myproject .
```

Django is the only dependency. There's nothing to add to `INSTALLED_APPS`.

The daily and weekly editions share an archive. The weekly edition
overrides the front page and drops the crossword by setting
`puzzle_path` to `None`.

The atlas uses `viewsets` to derive each section's URL prefix from
`app_name`. Here, `route()` sets the prefix explicitly for a group of
views. The child's `app_name` still supplies its namespace.

Replace the contents of `myproject/urls.py` with this example.

```python
from django.http import HttpResponse
from django.urls import path

from cburls import Viewset, route


def page(request, city, title):
    return HttpResponse(f"{city.title()} · {title}")


class Daily(Viewset):
    index_path = path("", page, {"title": "Front page"}, name="index")
    archive_path = path("archive/", page, {"title": "Archive"}, name="archive")
    puzzle_path = path("puzzle/", page, {"title": "Crossword"}, name="puzzle")


class Weekly(Daily):
    index_path = path("", page, {"title": "Week in review"}, name="index")
    puzzle_path = None


class Paper(Viewset):
    daily_path = route("daily/", Daily(app_name="daily"))
    weekly_path = route("weekly/", Weekly(app_name="weekly"))


paper = Paper()
urlpatterns = [path("<slug:city>/", paper.urls)]
```

Run `python manage.py runserver` and try these paths. The example
views make no database queries, so you can try them before running
migrations.

| Path | Response |
| --- | --- |
| `/london/daily/` | London · Front page |
| `/london/weekly/` | London · Week in review |
| `/london/daily/archive/` | London · Archive |
| `/london/weekly/archive/` | London · Archive |
| `/london/daily/puzzle/` | London · Crossword |
| `/london/weekly/puzzle/` | 404 Not Found |

## Reverse a nested URL

A viewset can build a URL without an HTTP request. In the newspaper
example, `weekly.reverse()` supplies the namespace from `app_name`, so
the caller only needs the local route name and the city.

```python
from django.urls import reverse
from myproject.urls import paper

weekly = paper.weekly_path.viewset
url = weekly.reverse("archive", kwargs={"city": "london"})
assert url == reverse("weekly:archive", kwargs={"city": "london"})
print(url)  # /london/weekly/archive/
```

## Origins in Django Material

In 2016 I was building a [demo for Django Material](https://github.com/viewflow/django-material/commit/065989ff33a3c450785e43cfea2b838d87b6555e).
I had a city list and two forms, one to add a city and one to edit it.
When it came time to add countries, I missed the convenience of
Django's `ModelAdmin`. One class held the settings for a whole set
of pages.

I wanted to put the URL patterns alongside those settings. That's how
Django Material got its first `ModelViewSet`.
[Nested routes](https://github.com/viewflow/django-material/commit/0b1d36f38dc2819b49e3101b3e56ed7052141bf0)
came later, and the idea found its way into
[Viewflow](https://github.com/viewflow/viewflow/commit/b39e12f38e1e439d0800eabf0ba2e464f4ea1ed8).
I've now extracted `cburls` from Django Material so you can use it in
any Django project.

## License

Django Class-Based URLs is available under the [GNU AGPL v3 or later](LICENSE)
with the [Viewflow Library Exception](LICENSE_EXCEPTION).
The exception lets you distribute a separate proprietary application
linked to an unmodified copy of the library.

For a [commercial license](COMM-LICENSE), visit [Viewflow](https://viewflow.io/).
