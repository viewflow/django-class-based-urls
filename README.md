# ![Django Class-Based URLs](assets/cburls.svg)

[![Tests](https://github.com/viewflow/django-class-based-urls/actions/workflows/tests.yml/badge.svg)](https://github.com/viewflow/django-class-based-urls/actions/workflows/tests.yml)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-eaddff?style=flat-square&labelColor=352552)](pyproject.toml)
[![Django 5.2+](https://img.shields.io/badge/Django-5.2%2B-eaddff?style=flat-square&labelColor=352552)](pyproject.toml)
[![AGPLv3 with exception](https://img.shields.io/badge/AGPLv3-with_exception-94f5df?style=flat-square&labelColor=352552)](LICENSE_EXCEPTION)

**Django Class-Based URLs** is a Python library for declarative URL
configuration. A single class can define related URL patterns,
view settings and access rules.

Consider a news application in which the article list and detail page
share a queryset and a permission check.

```python
from django.contrib.auth.decorators import permission_required
from django.urls import path
from django.views.generic import DetailView, ListView

from cburls import Viewset
from news.models import Article


class Articles(Viewset):
    app_name = "articles"
    stories = Article.objects.filter(published=True)
    protect = permission_required("news.view_article", raise_exception=True)

    index_path = path("", protect(ListView.as_view(queryset=stories)), name="index")
    detail_path = path(
        "<int:pk>/", protect(DetailView.as_view(queryset=stories)), name="detail"
    )


urlpatterns = [path("articles/", Articles().urls)]
```

The `Viewset` base class collects URL patterns from attributes whose
names end in `_path`. In this example, `Articles().urls` provides Django
with the two patterns defined by `index_path` and `detail_path`.

Both views use Django's built-in classes directly. At `/articles/42/`,
a user without the permission gets a 403. If article 42 is unpublished,
a user with permission gets a 404.

A subclass can override or remove individual routes. For example,
`Headlines` inherits the list route from `Articles` and removes the
detail route by setting `detail_path` to `None`.

```python
class Headlines(Articles):
    app_name = "headlines"
    detail_path = None


urlpatterns.append(path("headlines/", Headlines().urls))
```

When Python defines `Articles`, each `as_view()` call takes the shared
queryset and `protect()` wraps the resulting view. To vary the settings
per instance, build each path in a property that reads from `self`.

## Try it in a Django project

In an empty directory with a virtual environment active, run

```sh
python -m pip install git+https://github.com/viewflow/django-class-based-urls.git
python -m django startproject myproject .
```

Django is the only dependency. There's nothing to add to `INSTALLED_APPS`.

A newspaper has two editions that share an archive. The weekly edition
overrides the front page. It drops the crossword by setting
`puzzle_path` to `None`.

- Inside a viewset, use `path()` for one view and `route()` for a group.
- In `urlpatterns`, pass the outer viewset's `.urls` to Django's `path()`.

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
