# Field operator guide (1.1.0-rc.1)

**For:** ground teams, forest guards and patrols using FIRELINE 360 on a phone, tablet or laptop.

**In an emergency, use official channels first** (India 112 / fire 101 / disaster 1077). FIRELINE 360 does not alert anyone outside the app.

## 1. Three different things, never mixed up

| You see | What it is | What it is **not** |
|---|---|---|
| **Satellite detection** (cyan, "unverified") | A satellite saw a hot spot somewhere in a pixel of about 375 m or 1 km | A confirmed fire. A missing detection is not proof of no fire |
| **Risk forecast** (orange, "prediction") | The model's probability that a satellite *will detect* a hot spot in a ~28 km cell | A fire forecast, a fire boundary or a spread prediction |
| **Incident** (square marker) | A record a **person** created | Automatic; satellites and models never create or confirm incidents |

## 2. Your incidents

- You see incidents **assigned to you** or created by you.
- The header shows two separate statuses:
  - **Lifecycle:** Draft → Reported → Under investigation → Confirmed → Active response → Monitoring → Resolved → Archived.
  - **Field verification:** Unreviewed → Under review → Field verified / Not verified.

## 3. Field verification: your most important job

1. When you are sent to check an incident, press **Start review** (Field verification panel). Your name and the time are recorded.
2. On site, add a **Field observation**: Add to the record → Entry type *Field observation*. Write what you saw, when, where, and the approximate size. Facts only.
3. Attach evidence references if you have them (Evidence tab → kind *Photo*, *Document* or *Field observation*, with a reference such as a file name or photo ID). Files are referenced, not uploaded.
4. An authorised reviewer (organisation admin or super admin) then records the verdict:
   - **Field verified** needs your field evidence; satellite detections and model outputs never count.
   - **Not verified** for a false alarm, e.g. a controlled burn, an industrial heat source, or nothing found.

   Both need a written basis.
5. If things change, the reviewer can **reopen** the review.

**Rules:**
- Never mark anything verified on the strength of a satellite detection alone.
- Write the basis so someone else could check it later: who, how and when.

## 4. Working offline (Field mode)

- Open **Field mode** while you still have a connection: your incidents are copied to the device.
- Offline, write observations as usual. They are **queued** and the header shows *Offline* / *Server unreachable*.
- When the connection returns, open Field mode and sync. Each queued item is sent **once**, even if it was retried several times (protected by the server since 1.1.0-rc.1).
- If someone else changed the incident meanwhile, you see a **conflict**: review it, then resend or discard. Discarding asks for confirmation.
- The offline copy is stored **unencrypted** on the device. Use a work device and **sign out** at the end of the shift: that removes the copy.

## 5. Resources

- Resource positions and statuses are **as last reported by people**; there is no GPS tracking.
- Report your own status changes through the incident's Resources tab.
- *Suggestions* (dashed box) are straight-line distance rankings, not decisions. An assignment is always a person's decision.

## 6. If something looks wrong

- **Data labelled *Stale*:** the value is old. Its age is shown; don't treat it as current.
- **"Your session ended":** sign in again. Queued field updates are kept.
- **Errors show a *reference*:** give it to your administrator; it identifies the exact log entry.
