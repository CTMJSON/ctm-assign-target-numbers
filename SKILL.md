---
name: ctm-assign-target-numbers
description: Resolve human-formatted CTM tracking phone numbers to TPN IDs and existing target phone numbers to their API IDs, then add and verify target-number associations through the CTM REST API. Use for individual mappings, pasted tables, CSV batches, or dry-run reconciliation of tracking numbers to DNI target numbers.
---

# Assign CTM target numbers

Resolve both sides from the specified CTM account, then use the target-number add endpoint. Treat IDs returned by the API as opaque strings.

## Scope

This operation associates a DNI target number with a tracking number. It does not set the receiving/forwarding destination for calls. Preserve existing target associations. Never remove targets, create missing target records, purchase numbers, or alter call routing as part of this workflow. If the user means call forwarding or replacement of all targets, clarify the intended operation before writing.

## Inputs and authorization

Obtain:

- The account ID for every mapping; never infer the account solely from a phone number.
- Tracking-number/target-number pairs, provided individually or as a table/CSV with `account_id,tracking_number,target_number` columns. A single explicitly supplied account may apply to all rows.
- Country/region context for numbers without an international prefix. Use an explicitly supplied US/Canada default for ten-digit NANP numbers; otherwise ask when country is ambiguous.
- Credentials already configured in the environment: `CTM_AUTHORIZATION` containing the complete `Basic BASE64_VALUE` header, or `CTM_API_KEY` and `CTM_API_SECRET` to construct Basic authentication in memory.

Keep phone numbers as strings, including leading zeros and `+`. Do not put credentials in the skill, reports, source files, logs, command history, or generated examples. Do not request that the user paste secrets into chat; request secure environment configuration if absent. Disable verbose HTTP tracing. Never forward credentials to a different host or follow redirects automatically.

Treat a request to add/update the supplied mappings as authorization to execute after validation. A request to reconcile, preview, or dry-run authorizes GET requests only. Do not ask for repeated approval for an already authorized add operation. Creating this skill does not authorize running it against a live account.

## 1. Fetch account inventories

Use HTTPS with base `https://api.calltrackingmetrics.com/api/v1` and the Authorization header.

| Purpose | Method and path | Response |
| --- | --- | --- |
| Tracking inventory | `GET /accounts/{account_id}/numbers` | `numbers[]` |
| Target inventory | `GET /accounts/{account_id}/target_numbers` | `numbers[]` |
| Fresh tracking detail | `GET /accounts/{account_id}/numbers/{tracking_id}` | Tracking object |
| Fresh target detail | `GET /accounts/{account_id}/target_numbers/{target_id}` | Target object |
| Add association | `POST /accounts/{account_id}/numbers/{tracking_id}/target_numbers/{target_id}/add` | `status`, `target_number` |

Fetch every inventory page before determining uniqueness or declaring no match. Follow `next_page` until null; it may be a relative path or absolute URL. Resolve relative paths against the API origin. Before every follow-up, require HTTPS, the exact `api.calltrackingmetrics.com` host, no embedded credentials, and the same account and collection path. Stop on repeated page URLs, malformed responses, or pagination failure; never treat a partial inventory as complete. Deduplicate records by API ID across pages.

Both list endpoints support `number`, but their implementation uses substring matching. Do not assume a filtered response is an exact match. Prefer complete unfiltered inventories for batches; if using a filter for a single pair, URL-encode it and still paginate and exact-match the candidates.

Tracking records expose `id`, `number`, `formatted`, `country_code`, `extension`, `active`, `status`, and `target_numbers[]` with target `id` and `number`. Use `id` as the TPN ID, never `filter_id`, the dialable number, a decoded database ID, or a GraphQL global ID.

Target records expose `id`, `number`, `display_number`, `name`, `exact`, and `tracking_numbers[]` containing tracking API IDs. Use target `id` exactly as returned. Scope every lookup to the requested account; do not reuse an inventory from another account.

## 2. Normalize and reconcile

Normalize input and inventory phone values to the same international representation using a phone-number library such as Python `phonenumbers` when available. Require explicit region context for national-format input. Never install dependencies silently if the environment prohibits it; use a small, explicitly scoped NANP normalizer for US/Canada only, or report the missing capability for other regions.

For a NANP-only fallback with confirmed US/Canada context: allow only digits, spaces, parentheses, periods, hyphens, and a single leading `+`; remove formatting; turn ten digits into `+1` plus those digits, or eleven digits beginning with `1` into `+` plus those digits. Require valid NANP area-code and exchange initial digits (2–9). Do not silently reinterpret an explicit non-NANP `+` prefix. This is format checking, not proof that a number is assigned.

For tracking inventory, prefer a valid international `formatted` value. Otherwise derive the international value from `country_code` and national `number` using the actual response and phone parser; do not blindly double-prefix a number that already includes its country code. For target inventory, use `number`, not its label. Reject or isolate extensions, vanity numbers, SIP addresses, selectors, exact text patterns, and malformed or country-ambiguous values; do not strip them into a plausible match. A target's `exact` flag does not make a non-phone value a phone number.

Build separate maps of canonical phone → distinct API IDs for tracking and target records. Require exactly one match on each side. Do not choose the first result, match only the last ten digits, or guess from a name. If no match exists, report `not_found`; if multiple IDs match, report `ambiguous` and list candidates without writing that row. Do not create missing targets automatically.

Deduplicate identical account/tracking-ID/target-ID pairs. If one tracking number appears with several different targets, proceed only when the input clearly requests multiple additions; otherwise flag the rows for clarification.

Produce a reconciliation table before writes:

| Row | Account | Tracking number | TPN ID | Target number | Target ID | Planned result |
| --- | --- | --- | --- | --- | --- | --- |

Use results such as `ready`, `already_assigned`, `duplicate_input`, `not_found`, `ambiguous`, and `invalid_input`. If any rows are unresolved, hold the batch by default and ask for corrected input or permission to apply only the resolved subset. If the user already authorized partial processing, continue with valid rows and report blocked rows separately. End here for dry-run requests.

## 3. Add validated associations

Immediately before each write, GET both objects by their resolved IDs. Confirm their normalized phone values still match the plan and both are accessible through the intended account. If the target ID already appears in the tracking object's `target_numbers`, record `already_assigned` and skip POST. Pause a row on changed identity, inactive/stopped/released tracking status, or uncertain status rather than silently updating it.

Send the POST with an empty body and `Content-Type: application/json`. Use validated, URL-encoded path segments; never interpolate arbitrary input into a shell command. With securely configured variables, the request shape is:

```bash
curl --silent --show-error --fail-with-body \
  --connect-timeout 10 --max-time 60 \
  --request POST \
  "https://api.calltrackingmetrics.com/api/v1/accounts/${CTM_ACCOUNT_ID}/numbers/${CTM_TRACKING_ID}/target_numbers/${CTM_TARGET_ID}/add" \
  --header "Authorization: ${CTM_AUTHORIZATION}" \
  --header 'Content-Type: application/json' \
  --data ''
```

Prefer an HTTP library that reads credentials directly from the environment for actual execution, so credentials do not appear in process arguments. Never enable shell tracing. Do not use curl `--location` or `--location-trusted`.

Require both a successful HTTP status and JSON `status: "success"`. A 200 response can contain an application-level error. Check the returned target's ID and `tracking_numbers` association as additional evidence. The server adds only if the association is absent, preserves other targets, and queues tracking-rule publication.

## 4. Verify and handle failures

GET the tracking detail again and verify the intended target ID is in `target_numbers`. Optionally GET target detail and confirm the TPN ID in `tracking_numbers`. Record `added_verified` only after readback. A saved association does not establish that DNI publication has completed or that a website has swapped correctly.

Process writes sequentially with bounded timeouts. Honor `Retry-After` for rate limits and use bounded backoff for transient GET failures. Stop on authentication/authorization errors. Do not blindly retry POST after a timeout, connection loss, or server error: read back first. If present, report `association_verified_after_uncertain_response`; if absent and the readback succeeded, allow a bounded retry within the authorized operation. If readback fails, record `unknown_outcome` and stop further writes until resolved. Do not remove existing associations as an automatic rollback.

Maintain a per-row journal with account, original and normalized phones, resolved IDs, whether the association existed before, HTTP/application result, UTC timestamp, and verification result. Exclude credentials and unnecessary account data. Report partial completion explicitly; never call the batch successful merely because the final request succeeded.

Return the completed reconciliation table and counts for added/verified, already assigned, skipped, failed, and unknown outcomes. Include actionable reasons for unresolved rows. Distinguish API association verification from browser/DNI testing.

## Example task

“In account 12345, add target (301) 555-0199 to tracking number (410) 555-0123. Both are US numbers. Resolve the IDs from CTM and verify the association.”

For a preview, use the same request with “dry run only.” These sample numbers and account are placeholders; never execute them as defaults.

## Implementation references

Reviewed 2026-12-02 in `calltracking/phonetrac`:

- [Tracking lookup and response fields](https://github.com/calltracking/phonetrac/blob/master/app/controllers/api/v1/numbers_controller.rb): `index`, `show`, `show_number`.
- [Target lookup, association behavior, and response fields](https://github.com/calltracking/phonetrac/blob/master/app/controllers/api/v1/target_numbers_controller.rb): `index`, `show`, `add`, `show_number`.
- [Routes](https://github.com/calltracking/phonetrac/blob/master/config/routes/api_v1_accounts_numbers.rb).
- [Pagination](https://github.com/calltracking/phonetrac/blob/master/app/controllers/application_controller.rb): `paginated`.

Use these as provenance, not as a runtime dependency. If live API response shapes differ, stop and inspect before writing; do not invent replacement field names or endpoints.
