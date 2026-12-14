# Submission note

I built a mobile-first housekeeping board for a fictional ten-room hotel. Checkout creates a turnover task and completing it makes the room ready. Staff can assign cleaners and act from the room detail sheet. I included both stretch goals and a small hotel-local clock so staff can see which rooms need attention first.

I chose PostgreSQL transactions for room changes and saved the guest's original message before attempting AI extraction. Failed and unclear requests stay in the staff inbox and can be resolved there. The demo uses a single reviewer link and shared fictional data, so it opens without an account.

I used AI coding tools to explore implementation options, draft changes, review edge cases, and write regression tests. Live provider verification is pending. My next step is to run the mixed guest request against the configured provider on the hosted link, then use that link to record the walkthrough.
