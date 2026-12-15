# From the school gate to the office

The gate uses local SQLite for matching and check-ins. A separate worker delivers a small subset of that data to the office over HTTPS. Running Flask alone never starts the worker.

## Lesson 1 · Test an outage

From the server folder, run the example below. It uses a temporary SQLite file and an HTTP server on this computer. It never opens a camera or contacts AWS.

```sh
.venv/bin/python -B -m unittest -v test_sync.SyncTests.test_bootstrap_and_offline_replay
```

The test tells the office to save a fictional check-in, then disconnect before replying. Predict how many attendance rows should exist when the gate retries. Look for these steps in [sync.py](sync.py).

1. **Transaction.** The gate saves an enrollment or attendance row and a message in `sync_outbox` in the same SQLite transaction. If either write fails, both roll back. The outbox survives process restarts.
2. **Delivery.** The worker sends enrollments first, then check-ins. It releases database locks before waiting for a network response, so the gate can continue recording students during an outage.
3. **Acknowledgment.** The office commits a receipt and the new record together. A check-in can also create one notification preview in this transaction. The gate removes the message only after receiving a successful answer with the same event ID.
4. **Idempotency.** A retry reuses the same ID. If the ID and contents match an existing receipt, the office replies `duplicate` without writing attendance again. A reused ID with altered contents is rejected.

The expected result is one check-in, one notification preview, and an empty queue. This is **at-least-once delivery** with duplicate protection. Run all the sync exercises with `.venv/bin/python -B -m unittest -v test_sync`.

## Lesson 2 · Understand the data boundary

Both message types contain a random event ID, a type and a roll number. An enrollment also carries the name and UTC enrollment time. A check-in carries the school date and arrival time in India Standard Time. The office records the original arrival time even if the worker reconnects the next day.

The worker validates an exact set of fields before each request. The office validates the same fields on receipt. Neither the camera image nor the face vector belongs in a message. Names, roll numbers and attendance times remain sensitive. Use fictional students for the pilot, keep the database and backups private, and follow the school's approval process before handling real records.

## Lesson 3 · Run a worker for a configured pilot

Use a fresh gate database and a separate office database. Start the gate and office apps first. In a separate terminal, open the server folder and configure the following environment variables through your local secret settings.

| Setting | Meaning |
| --- | --- |
| `ATTENDANCE_DB` | Absolute path to the same SQLite file as the gate. Defaults to the server folder's `attendance.sqlite3`. |
| `GATEVISION_OFFICE_URL` | Office HTTPS origin without a path, such as `https://office.example.org`. The worker appends `/api/sync`. Plain HTTP is supported only for local tests on `127.0.0.1`. |
| `GATEVISION_SYNC_KEY` | A distinct random secret shared with the office receiver. Use 32–256 printable ASCII characters without spaces. Never paste secrets into chat, a URL or a Git commit. |

Inspect the queue locally. This command makes no network requests.

```sh
.venv/bin/python sync.py status
```

Only if the office needs students enrolled before sync was installed, run `.venv/bin/python sync.py bootstrap`. It queues the **entire existing roster** locally without attendance history. Running it twice before delivery leaves one pending enrollment per student. If the roster had already been delivered, the office recognizes matching records as duplicates.

When the destination and pilot data have been checked, send the current queue once.

```sh
.venv/bin/python sync.py once
```

For continuous delivery, run `.venv/bin/python sync.py run`. Stop with Control+C. Run only one worker per gate. A temporary connection failure increases the delay between attempts from one second to a maximum of one minute. Successful delivery resets the delay.

## Diagnose an unexpected queue

- **Connection failed.** Confirm the configured HTTPS origin, certificate and internet connection. The worker rejects redirects and retains rows with missing or mismatched receipts.
- **HTTP 401 or 403.** Confirm that the destination is in office mode and the two sync secrets match. The enrollment and camera keys are separate.
- **Records need review.** Check for a missing enrollment, inconsistent name, mismatched enrollment or arrival time, or a clock more than five minutes ahead. The office never silently overwrites disagreements. Other valid rows can still reach the office.
- **Database restored from a backup.** Verify both sides against the original school register before relying on totals. An earlier office backup may lack records already acknowledged by the gate. Roster bootstrap alone cannot recover attendance history. Office corrections do not flow back to the gate.
