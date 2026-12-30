# ![Django Class-Based URLs](assets/cburls.svg)

[![Tests](https://github.com/viewflow/django-class-based-urls/actions/workflows/tests.yml/badge.svg)](https://github.com/viewflow/django-class-based-urls/actions/workflows/tests.yml)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-eaddff?style=flat-square&labelColor=352552)](pyproject.toml)
[![Django 5.2+](https://img.shields.io/badge/Django-5.2%2B-eaddff?style=flat-square&labelColor=352552)](pyproject.toml)
[![AGPLv3 with exception](https://img.shields.io/badge/AGPLv3-with_exception-94f5df?style=flat-square&labelColor=352552)](LICENSE_EXCEPTION)

**Django Class-Based URLs** lets you reuse a whole group of Django views
as easily as you reuse a single class-based view.

Imagine a newspaper with two editions. Both have a front page and an
archive. The weekly edition needs its own headline and no crossword.
With `cburls`, you can express both changes in one subclass.

```python
class Weekly(Daily):
    index_path = path("", page, {"title": "Week in review"}, name="index")
    puzzle_path = None
```

The archive stays where readers expect it. Add a new section to
`Daily` and `Weekly` inherits it automatically.

## Try it in a Django project

```sh
python -m pip install git+https://github.com/viewflow/django-class-based-urls.git
```

Django is the only dependency. There's nothing to add to `INSTALLED_APPS`.

In a fresh project's `urls.py`, group the patterns in a `Viewset`.
Give each route an attribute ending in `_path`. Use Django's `path()`
for a view and `route()` for a group. Setting an inherited path to
`None` removes it from the subclass.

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

Run `python manage.py runserver` and try these paths.

| Path | Response |
| --- | --- |
| `/london/daily/` | London · Front page |
| `/london/weekly/` | London · Week in review |
| `/london/weekly/archive/` | London · Archive |
| `/london/daily/puzzle/` | London · Crossword |
| `/london/weekly/puzzle/` | 404 Not Found |

## Reverse a nested URL

The weekly edition gets its namespace from `app_name`. Even in a
background job you can build a link with just the route name and the
city. The mounted viewset knows the rest.

Open `python manage.py shell` in another terminal. In the import below,
replace `myproject` with the Python package that contains `urls.py`.

```python
from django.urls import reverse
from myproject.urls import paper

weekly = paper.weekly_path.viewset
url = weekly.reverse("archive", kwargs={"city": "london"})
assert url == reverse("weekly:archive", kwargs={"city": "london"})
print(url)  # /london/weekly/archive/
```

## Share settings across class-based views

Suppose your `news` app already has Django list and detail templates.
The example uses a `published` flag and a `section` field on `Article`.
Adapt the filters to your model.

In `urls.py`, define `Articles` above `Paper` to give both views the
same queryset.

```python
from django.views.generic import DetailView, ListView
from news.models import Article


class Articles(Viewset):
    queryset = Article.objects.filter(published=True)

    @property
    def index_path(self):
        view = ListView.as_view(queryset=self.queryset)
        return path("", view, name="index")

    @property
    def detail_path(self):
        view = DetailView.as_view(queryset=self.queryset)
        return path("<int:pk>/", view, name="detail")
```

The properties read the queryset from the instance. For a sports
section, add this route inside `Paper`. Here the city is part of
the URL only. All cities share the same sports coverage.

```python
    sports_path = route(
        "sports/",
        Articles(
            app_name="sports",
            queryset=Articles.queryset.filter(section="sports"),
        ),
    )
```

If article 42 is a published sports story, it appears in
`/london/sports/` and opens at `/london/sports/42/`. Unpublish it or
move it to another section and it disappears from the list. The same
direct link now returns 404.

## The missing piece

Django's admin already groups a model's pages around shared settings.
Register a [`ModelAdmin`](https://docs.djangoproject.com/en/stable/ref/contrib/admin/#django.contrib.admin.ModelAdmin.get_urls)
and Django supplies the URLs for listing, adding and editing records.
The routes are implicit in that registration. In the words of
[The Zen of Python](https://peps.python.org/pep-0020/), “Explicit is better
than implicit.”

What if you could keep the shared settings and declare the routes
yourself, anywhere in a Django project? That's the idea behind `cburls`.

In June 2016, [Django Material](https://github.com/viewflow/django-material/commit/065989ff33a3c450785e43cfea2b838d87b6555e)
gained its first `ModelViewSet` for a demo about cities and countries.
In October 2017, Django Material added [a general-purpose Viewset](https://github.com/viewflow/django-material/commit/72ba6f10ddf164f912e753f61f729fb259426c90)
and [nested routes](https://github.com/viewflow/django-material/commit/0b1d36f38dc2819b49e3101b3e56ed7052141bf0).
[Viewflow](https://github.com/viewflow/viewflow/commit/b39e12f38e1e439d0800eabf0ba2e464f4ea1ed8)
published the source for its base viewsets in 2020. Today you can use
the routing code on its own, with plain Django.

## License

Django Class-Based URLs is available under the [GNU AGPL v3 or later](LICENSE)
with the [Viewflow Library Exception](LICENSE_EXCEPTION).
The exception lets you distribute a separate proprietary application
linked to an unmodified copy of the library.

For a [commercial license](COMM-LICENSE), visit [Viewflow](https://viewflow.io/).
