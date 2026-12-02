# Taking the heading out of the rail so a page's first heading is its h1

The rail's shelf keeps its heading "Reading and recent" as an h2, although the rail stands
before the main content and the heading so comes before the page's h1.

## Why this is out of scope

The rail is the shell around every page: a labelled navigation landmark that comes first in
the document, then the main content with the page's h1. In document order a page that shows
the shelf therefore starts with an h2.

That is no WCAG failure. The h1 is there, the skip link and the `main` landmark lead past the
rail to it, and axe-core reports nothing (its `heading-order` rule looks at jumps downwards).

The heading earns its place: a screen-reader user who moves by headings reaches the shelf
with one key press, on every page. Without a heading element the shelf could only be found by
walking the rail's links. Moving the rail behind the main content to get the order right
would put the navigation after a long table or a long script, for keyboard users too.

## Prior requests

- #1612: "web: the side rail's h2 comes before the page's h1"
