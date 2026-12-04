# Treasure Hunt

Routes: /treasure-hunt/ for participants, /treasure-hunt/manage/ for Super Admin. Added on the existing production UI release, without importing unrelated main-branch feature changes.

## Set up a hunt

1. Sign in as Super Admin and open Treasure Hunt studio (also linked from the Super Admin dashboard).
2. Create a draft with title, six-digit pincode and description.
3. Add existing active businesses in that pincode, numbered consecutively from 1. Each shop needs its clue and exactly five four-option questions, with one correct answer each. Answer options must be distinct.
4. Print or download each shop QR poster and display it at that shop. The clue entered on a shop leads to that same shop.
5. Publish. Publishing is blocked if shops/questions/order are incomplete. No demo hunts or sample shop data are installed in production.
6. View participant progress and private selfies from the hunt page. Pause/resume is available. Content is locked while published and permanently once someone has joined; create a new hunt for a different route.

## Participant sequence

Sign in, start a hunt, read the current clue, find the shop, scan its QR and confirm check-in. Answer all five questions correctly. Upload a shop selfie with consent or choose Skip. Either choice unlocks the next clue; the final shop completes the hunt without waiting for photo review. Skipped or rejected photos can be added again later. Progress resumes across sessions. No purchase is required. Valid QR check-in earns 10 points, all five correct answers earn 10 points, and a Super Admin-approved selfie earns 10 points. Uploaded selfies remain pending until approved; skipped or rejected photos earn no selfie points. These are game scores, not cash.

Camera scanning uses a locally vendored jsQR 1.4.0 decoder (Apache-2.0; registry integrity verified). Rear camera scanning, local QR-photo decoding, a printed-link field and the phone camera app are supported. Camera streams stop when the page hides or scanning ends. Correct answers and future clues are not sent to participant pages.

## Points and game UI

An immutable-by-flow PointEvent ledger has one fixed 10-point event per visit and activity, enforced by database uniqueness and amount constraints. Repeated requests cannot credit the same activity twice. Only active Super Admins can approve or reject pending private selfies; approval records the reviewer and awards credit once. Rejection allows resubmission without resetting completed progress or QR/quiz points.

Confirmed and pending points are displayed separately. Hunt-wide rankings use confirmed points only, with earlier join time then participation ID as tie-breakers. Public names are anonymous Explorer aliases. Migration 0002 credits historical valid scans and passed quizzes idempotently, preserves activity timestamps, and marks historical photos pending without automatically approving them.

Treasure Hunt pages use a focused responsive game shell with forest green, gold, cream, local Poppins, PIN search, score cards and bottom navigation. Other site pages retain their existing layout. Public FLICK posting, referrals, trial limits, Carnival features and prize payouts are outside this change.

## Server and privacy controls

- Every progression mutation requires authentication, POST and CSRF. Hunt/participant row locks serialize state changes. The current shop is calculated from completed visits; client-provided completion flags are ignored.
- Wrong/future-shop QR codes are rejected. Quiz submissions require a prior valid QR check-in. All five answers must be correct; attempts are rate-limited to one per two seconds. Selfie upload requires a passed quiz and affirmative consent. Duplicate submissions cannot complete a shop twice.
- A valid image up to 8 MB and 20 MP is required. It is re-encoded to JPEG, metadata stripped, and limited to 2000px. Image-format validation does not verify the person?s identity or recognise the shop. A printed QR can be copied; this feature does not provide geolocation-based proof of a physical visit.
- Selfies live outside public media/static under TREASURE_HUNT_PRIVATE_ROOT, with owner-only filesystem permissions. Downloads require the participant or an active Super Admin; ordinary staff and other users are forbidden. Responses use private, no-store caching.
- Deleting a participant removes associated selfie files after commit. Existing business-account deletion remains possible: its hunt is paused and the historical shop name retained.
- There is no public selfie gallery, facial recognition, external QR decoding service, automatic prize payment or cash reward balance.

## Deployment

The initial app migration adds five tables. Migration 0002 adds selfie review/skip fields and the points ledger with historical credit backfill. Existing business/profile tables are unchanged. Run migrate, provision TREASURE_HUNT_PRIVATE_ROOT for the application user (0700), collectstatic, then restart Mypincod services. The private root must not overlap MEDIA_ROOT or STATIC_ROOT. Do not expose it through Nginx. Back it up alongside the database for ongoing operation.

If code rollback is needed, preserve the additive tables and private uploads; do not reverse the migration after participants have joined. Other Kedarmart applications/services are not part of this deployment.

## Validation

23 Django tests cover permissions, CSRF, publication, five-question configuration, sequential QR checks, wrong/missing answers, throttling, optional selfie skipping, upload consent, point deduplication, approval/rejection/resubmission, rankings, historical backfill, private media, stripped metadata, duplicate submissions, final completion, pause, and existing business-account deletion. Four existing account/navigation/profile/follow tests also pass. A local browser test creates two real challenge forms, publishes, decodes generated QR images, retries wrong answers, uploads both shop selfies, completes the hunt, and views the private photos as Super Admin. Responsive layouts are checked from 320px to desktop.

Additional browser validation covers a two-shop skip/upload/review/reject/resubmit sequence with confirmed balances 20, 40, 50 and 60; image previews; private review; and 320-1440px layouts. A real 0001-to-0002 migration test verifies historical credits and timestamps.
