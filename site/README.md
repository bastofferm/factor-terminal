# The project site

<https://bastofferm.github.io/factor-terminal/> is served from the `gh-pages`
branch. This folder holds its source; the films, captions and posters are built
into `site/media`, which is not tracked on `main` because each build is about
90 MB.

```bash
python -m scripts.make_site_film            # app must be running (start.bat)
python -m scripts.make_site_film --publish  # push site/ to gh-pages
```

`--publish` replaces the branch with a single commit, so old films do not pile
up in the history.

The Barclays CAPE levels in the terminal may not be redistributed. The film
script blanks them on the Relative Value page and stops if it cannot find them.
Keep new scenes away from the CAPE tiles of the euro area, Japan and emerging
markets.
