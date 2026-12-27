# ADR-0049: The public demo counts visits with GoatCounter

- **Status:** Accepted (2026-12-27)
- **Date:** 2026-12-27
- **Amends:** ADR-0047 (the public demo counted nothing)

## Context

The owner wants to know whether anyone uses the demo. Google Analytics sets cookies, needs a
consent banner in some countries and sends visitor data to an advertising company, which does
not fit a security project. A counter of our own would show totals only.

## Decision

1. The demo counts visits with [GoatCounter](https://www.goatcounter.com), a hosted open-source
   counter without cookies. It is set only on the demo VM (`PURELANE_WEB_GOATCOUNTER`); every
   other copy counts nothing.
2. The page does not load GoatCounter's script. A few lines of our own (`lib/visits.ts`) send
   the page name, the site the visitor came from (its origin, or a `?ref=` tag), the screen
   width, and that a check was started on an example or on the visitor's own text. The browser
   adds its user agent and IP address, as with any request.
3. The document, its result and the page's query string are never sent. The content security
   policy allows connections to that one counting address only.
4. About says so.

## Consequences

- Visitors who block the counter are not counted, and the page works the same.
- One outside service now sees that a visit happened. It never sees what was checked.
