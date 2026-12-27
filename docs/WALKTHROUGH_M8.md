# M8 walkthrough: dashboard and portfolio notes

Milestone 8 adds a local dashboard page, the portfolio README, the results table, teardown
notes, and interview prep.

**The dashboard was not published.** CloudFront and a public S3 website were not created.
The page runs as a local file and calls `GET /decisions/{event_id}` only after you enter a
deployed API URL.

## Files

- `dashboard/index.html` loads one decision with the tenant id and API key. It does not
  store the key. It does not list other tenants' events.
- `docs/RESULTS.md` keeps every deployed measurement marked not measured.
- `docs/INTERVIEW_PREP.md` has resume bullets that do not invent metrics.
- `README.md` is the portfolio overview: architecture, how to run, license, cost rules,
  and teardown.

## Interview questions

**Q1. Why is the dashboard a local page?**
A CloudFront distribution and a public site are extra resources. The read API already
returns one decision. The page is enough to inspect a flagged event after the API exists.

**Q2. Why does the page ask for the API key each time?**
The key is a secret. Putting it in the page source or in git would expose it. The page
keeps it in the form field for that request only.
