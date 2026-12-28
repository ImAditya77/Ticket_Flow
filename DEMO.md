# TicketFlow demo

The same seat can be sold again after cancellation. Only the replacement ticket should admit a guest, and only once.

## Automated rehearsal

Complete the [native Windows setup](README.md#native-windows-setup) and start the project MySQL instance on port 3307. Run these commands from the repository root.

```powershell
npm.cmd test --prefix frontend
npm.cmd run build --prefix frontend
backend/.venv/Scripts/python.exe scripts/check-local.py --demo
```

The last command creates a temporary database, checks migrations and seed replay, runs the backend tests and sends two rounds of 100 competing requests. Each round should have one successful hold and 99 conflicts. It then runs the booking and admission scenario through temporary web and API servers on loopback. Existing development servers can stay open.

Look for the final message ending in **admission and attendance**. The script prints the directory under `.local/checks/` containing the test results, race reports and server log. It stops its servers and removes its temporary database on exit. The automated scan submits the ticket credential directly. Use the walkthrough below to exercise image decoding.

## Live walkthrough

Use [System status](http://127.0.0.1:5173/status) to check connectivity. Use separate browser profiles for a customer and the organiser. Use synthetic data. This walkthrough creates lasting demo records.

1. **Prepare a fresh event.** Follow [event publishing](README.md#event-discovery-and-publishing). Start the event one hour from now and leave sales open until it starts. Publish with an admin account. Open **Manage events → Sales & entry** as the organiser.
2. **Buy one seat.** As the customer, choose an available seat, select **Hold for 5 minutes**, then **Simulate payment**. Open **View my tickets → Show QR**. Save a clear screenshot of the entire QR with its white border as `original.png`. Download the PDF and check the seat label.
3. **Cancel and resell.** Choose **Cancel booking → Confirm cancellation**. Verify the reversal, then purchase the same seat again. Save the new QR as `replacement.png`.
4. **Check entry.** Upload the images in order in the organiser's entry panel. Wait for each response before continuing.

| Image | Expected response | Guests admitted so far |
| --- | --- | --- |
| original.png | Ticket cancelled | 0 |
| replacement.png | Admit one | 1 |
| replacement.png again | Ticket already used | 1 |

Refresh the event totals. Sales should include one ticket and attendance should be one. If a scan times out, check attendance before trying again. Keep ticket images private and discard them after the demo.

## Release checks

- Confirm the integration workflow passed on the proposed commit, including the Nginx proxy and WebSocket checks.
- Before upgrading an existing environment, back up MySQL and test restoring it in isolation. Preserve the signing secret so existing tickets still work.
- For optional staging, configure the public HTTPS origin and proxy both `/api` and `/ws`. Keep a single API worker while live subscriptions are held in memory. Repeat the walkthrough on the target host before announcing the demo.
