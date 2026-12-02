# Letting the browser cache the style sheet, scripts, fonts and icons

Every response the local server sends carries `Cache-Control: no-store`, the static files
included. The browser fetches them again on every page.

## Why this is out of scope

The server runs on the reader's own machine, so a fetch of a static file is a local request:
a few of them per page, with no network between. Nothing a reader notices is slow because of
it.

The header is one of the security headers, set in one place for every response. `no-store`
is wanted on the pages and the API answers, which show the reader's documents. Caching the
static files would mean a second set of headers for one mount, a change to a security header
(a `risk:high` change that the ZAP baseline scan judges), and a way to make sure an updated
app never runs an old script: a version in the path or revalidation on every request.

One rule for every response is easier to keep right than two, and the gain here is a few
milliseconds per page.

This is worth another look if the interface is ever served over a network (a later web
version), where the fetches would cost real time.

## Prior requests

- #1614: "web: static files are served with Cache-Control: no-store"
