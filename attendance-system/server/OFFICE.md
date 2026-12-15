# Staff office

Use this private pilot with synthetic students. Start with the [staff account setup](ACCESS.md), then sign in and open [Staff office](http://127.0.0.1:5055/office) on the local server. On a separate office deployment, use the office server's own `/office` address. Make official review changes in **one** place. Gate corrections stay at the gate. The sync worker copies original events in one direction only.

## A short exercise

1. Pick a date with a test student and a gate check-in. Enter a name or roll number in the search box. Search runs in the browser. Open the name to compare the original scan with the register.
2. As an admin, choose **Mark absent**, enter a test reason, then save. The dashboard and daily and monthly reports use the new status. The scan remains visible and the parent preview goes on hold.
3. Choose **Restore gate record**, provide a reason and save. The original check-in returns to the register. Find both decisions in the history with their staff names and times.
4. In a viewer account, open the same student. The history is readable and the correction form is unavailable. A server-side check also rejects write requests from viewers.
5. Pick a month under **Monthly report**. Download the CSV and import roll numbers as text to retain leading zeros. Protect exports as student records.

A missing scan can have several causes. Verify attendance independently before correcting a record. For a missed scan, choose **Mark present or fix arrival time** and supply the confirmed arrival time in IST. Do not put personal details in reasons. The page preserves each reason in the audit trail.

## How the code works

- **Source record**. `attendance` holds the original check-in for each student and school day. A manual decision adds a row to `corrections` with the previous and new result. The app never edits the scan to make a correction.
- **SQL view**. Think of `effective_attendance` as a saved query. It picks the latest decision per roll and date, falls back to the original scan after a restore, and returns at most one present record per day. Late arrivals from a disconnected gate cannot silently undo a manual decision.
- **Concurrent updates**. The form includes the last correction number and gate timestamp. The database locks briefly and rechecks both before saving. If another staff member or a delayed sync changed the row, the app shows the updated record and asks for another review.
- **Parent preview**. Only a new automatic check-in creates a reference in `notification_previews`. A unique key groups retries into one draft per student per day. Manual attendance creates no draft. A manual override hides any original draft until restored. This pilot stores no phone numbers, sends no messages and does not confirm a child's physical safety.
- **Month totals**. `/api/reports/monthly.csv?month=YYYY-MM` counts days marked present for each eligible roll through the end of the month or today in IST, whichever comes first. It makes no assumptions about holidays, absences or the number of teaching days.

Run `.venv/bin/python -m unittest -v test_office` from the server directory. The tests use temporary accounts and databases.
