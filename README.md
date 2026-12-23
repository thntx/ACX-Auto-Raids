# ACX Auto Raids

ACX records and plays back game routes on Windows and Linux. It reads the visible Roblox window to follow combat, select cards, switch teams and retry raids. Keep the **game in English** and use automation only where it is allowed.

[Download the latest release](https://github.com/thntx/ACX-Auto-Raids/releases/latest) · [Release history](https://github.com/thntx/ACX-Auto-Raids/releases)

## Daily missions

Open **Daily missions** in the Raids sidebar. Select **Full cycle** to play Holiday, regular Raids and Elemental Tower in that order. Start in the lobby with the game in English. Click **Play now** and bring Roblox to the foreground, or return to Roblox with the dialog open and use the playback shortcut (F7 by default).

### Daily start

Enable **Run the full cycle daily** and set a local time. The default is 08:00. This setting stays on the device, separate from recordings. Leave ACX running and the computer awake with Roblox open in the lobby. Keep Roblox in the foreground on Windows. On Linux, ACX can focus a single Sober window. When Roblox shows a disconnect dialog, ACX can use **Reconnect** to return to the game.

ACX checks for an available game and an idle player for five minutes after the scheduled time. It records the start date before running so restarting the app cannot trigger another scheduled cycle that day. A manual start remains available.

### Auto Raid

Save a Roblox team named **LOOT**. ACX visits the Holiday portal and then the Raids portal in Champion City. At each portal it checks for **Equipped** beside LOOT before pressing E. Regular raids share a daily allowance, so ACX chooses one of the two featured worlds. It checks the tiers from highest unlocked down, scrolling until it finds the blue **Auto Raid** button. It leaves the **With key** preview unchanged.

The game handles each queue. ACX skips an exhausted allowance and waits through automatic rejoins. If a reset refills an active queue, the game can keep it running longer. ACX waits for the results and **Back to Raids** before moving on. The daily cycle uses the visible in-game allowances separately from the editable route counters below.

### Elemental Tower

Select **Elemental Tower** to run Tower alone from the lobby, its entrance or the entry menu.

**All three teams** is the default. Save teams named **Main DPS**, **Sub DPS** and **Infra DPS** in Roblox. ACX uses that order and scrolls the Teams list as needed. To collect just one reward, select a starting team instead. If the game reports “Swap tired champions”, ACX closes the Tower menu with the red X, switches to the next team at the entrance and presses E again. It tries each team at most once per session and stops when the available daily claims are used.

From the lobby, ACX opens Travel with M, selects **Champion City → Tower**, waits for arrival and holds D for three seconds. It verifies **Equipped** beside the selected team before pressing E. ACX clicks **Start**, waits for the first floor, presses T once and holds W for two seconds.

ACX waits for the Tower results, selects **Claim**, confirms **Claim rewards?**, and waits for the green check before selecting **Return**. Each reward uses one daily claim and tires that team. ACX returns to the lobby between runs. Pause and stop shortcuts remain available throughout. Tower leaves raid counters and recordings unchanged.

## Included routes

| Raid | Editable recordings | Win limit |
| --- | --- | --- |
| Curse | One route shared by all three stages, plus the boss approach | 15 per local clock hour |
| Marine | One route shared by all three stages, plus the boss approach | Part of the same 15 standard wins per local clock hour |
| Holiday | Rooms 1–4, rooms 5–9 and the boss approach | 25 per day, reset at 09:00 local time by default |

An update refreshes the built-in routes without adding duplicate raids. Tracked recordings that still match the previous default update in place. Your edited routes and independent copies stay as you saved them.

Choose **Reset to default** next to **Play** to restore the current raid’s route, boss movements, checkpoints and pacing. Confirm the change or cancel it. **Undo** brings your recording back. The raid name, card priorities, Key Chest setting, teams and counters stay the same. Use **Add raid** to create a separate copy when you want one.

The interface supports **English, Spanish, Catalan, Portuguese and French**. It follows the system language and light or dark theme by default. Unsupported languages fall back to English. Choose **Settings** to override either preference on this computer. The game reader always looks for English text.

## Install

### Windows 10 and 11, x64

Download the installer ending in `-Setup-Windows-x64.exe` or the portable app ending in `-Windows-x64.exe` from the [latest release](https://github.com/thntx/ACX-Auto-Raids/releases/latest). Both include Python, the application dependencies and the English text recognition model. Install the [Microsoft Edge WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/) if needed.

The Windows edition targets the desktop RobloxPlayerBeta client. Automated checks exercise the packaged interface, the route templates and recognition of **Raid Completed** on a test image. Live gameplay depends on the window, game layout and capture settings. Watch the first few runs.

To run from source, install 64-bit Python 3.12 and extract the full archive. Open PowerShell in the folder containing `ACX Auto Raids.py` and run the following commands.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-windows.txt
.\.venv\Scripts\python.exe ".\ACX Auto Raids.py"
```

### Linux with GNOME and Sober

Use Python 3.11 or later with the system packages for PyGObject, GTK 3, WebKit2GTK 4.1, GStreamer 1.0, the PipeWire plugin and the GNOME desktop portal. Enable the CrossMacro window tracking extension for GNOME (`crossmacro@zynix.net`). Close the CrossMacro app to avoid shortcut conflicts. Recording and shortcuts need access to your session’s input devices. Run ACX as your regular user.

```bash
python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install -r requirements-linux.txt
.venv/bin/python "ACX Auto Raids.py"
```

Launch ACX through Python for desktop access. Opening the HTML file directly in a browser allows editing and previewing regular macros.

## First run

1. Select Curse, Marine or Holiday. Open the **RAID 1 › CHEST 4** control below the sequence. Enter the slot numbers shown in **Teams**, counted from 1 to 5 from top to bottom. These settings apply to all raids. Equip your RAID team before starting.
2. Enter the matching raid and keep Roblox visible in the foreground. Curse was recorded in Curse City at Tier 14. ACX leaves your selected difficulty unchanged.
3. Review the movements and room checkpoints. In Holiday, check that the room 5 approach reaches all the enemies on your setup. You can edit the route or record a replacement.
4. Press **F7** to start. On Linux, accept the screen sharing prompt if it appears and return to the game. Press **F12** to pause or resume and **F7** to stop.

The bundled **Marine** route has four rooms per stage. The same 14 steps run in each of the three stages, with waits after steps 6, 8, 13 and 14. Each wait ends at zero enemies or when the room has advanced. The boss approach ends with D for 3.3 seconds followed by W for 1.1 seconds. ACX releases W before waiting for the boss room to clear. Resuming at a cleared boss skips the entire approach.

ACX scales recorded points to the game window. Raids automatically repeat and select cards. To change the order of buffs for a raid, open the pencil beside its name and choose **Card priority**. Regular macros have a separate library with their own timing, preview, target window and loop settings.

### Default shortcuts

| Key | Action |
| --- | --- |
| F8 | Start or finish a recording |
| F7 | Start or stop playback |
| F12 | Pause or resume playback |
| F3 | Mark a checkpoint while recording, or skip a combat wait during playback |

The default profile now uses **F7**. Custom profiles keep their saved keys, including **F9**.

Open **Shortcuts**, select a binding, press the new combination and save. You can use Ctrl, Alt, Shift and Win or Super. Select × to clear a binding before swapping keys. Existing profiles and the last custom profile remain available locally. Undo and Redo only apply in the editor. Avoid keys used by the game and combinations reserved by the operating system. Windows treats the two Enter keys as one.

## Edit a recording

### Record a segment or insert a take

For Curse and Marine, record **Route ×3** once. For Holiday, record rooms 1–4 and 5–9 separately. Use **F3** to mark the end of each room. Stop before choosing cards. In **Boss**, record only the approach. ACX handles the chests and the ending for all raids.

1. Open a macro, route or boss segment. Select **Record** and **Where to insert the take**. Choose the start, the end or an action. A checkpoint between steps gives you a choice of inserting before or after the wait.
2. Use **F8** to start and stop. If you started directly with the shortcut, you can choose the insertion point after recording.
3. Review the position and choose **Insert take** or **Append**. Later actions keep their timings and enemy limits. **Undo** reverses the insertion. **Replace** overwrites the entire segment or macro.

To insert in the middle of a held key, first split the step with the scissors. ACX releases the held controls before the inserted take and presses them again when the second half resumes. Later checkpoints shift with their movements. Review any new markers you added with F3.

### Add simultaneous key presses

Open the step’s pencil and choose **Add key press**. Set a key, a start time in seconds from the beginning of the step and a duration. Each press must fit inside the step. Other keys can remain held. Release a key before pressing it again.

For a step containing W, **Double jump** proposes two 60 ms Space presses starting 230 ms and 80 ms before the last W release. You can adjust them before saving. The step duration and checkpoint positions stay fixed.

### Split, merge or remove steps

Use the scissors to split a step in half. **Merge** on the second half restores the original events, including mouse drags. You can also merge two separate holds of the same main key. For example, two W holds of 2 and 3 seconds become a continuous 5-second hold. The gap disappears, simultaneous events are preserved and later checkpoints move with the steps. Move any checkpoint between the steps before merging them.

When you remove an action, its preceding checkpoint stays with the next remaining action or the end of the segment. Checkpoints at the same time keep their order and enemy limits. **Undo** restores the original steps, gaps and checkpoint positions.

### Timing and room checkpoints

The default delay between ordinary raid movements is **0.1 seconds**. The first movement begins immediately. Change the delay per raid or choose **Use recorded delays**. Key holds, combinations and mouse gestures retain their durations. Combat waits replace the delay at checkpoints. The header shows the base duration. The actual time varies with combat, team changes, cards and buttons.

Every room has a required final checkpoint at **0 enemies**. Each of the three stages shares the same route. Curse has three room checkpoints and Marine has four. Holiday has four room endings in the first segment and five in the second. ACX adds missing ones at the end for you to reposition. Drag a checkpoint, use the arrows or edit its list position or exact time. An out-of-order marker is highlighted when you try to play.

Use the flag on an action or **+** beside a room ending to add an intermediate checkpoint. Choose a room and a limit from 1 to 99. A limit of 4 means ACX advances with four or fewer enemies. You can move farther into the room and then wait for zero. Only intermediate checkpoints can be removed.

ACX checks the enemy counter to the left of the clock. After seeing the count above the limit, it requires two consecutive valid readings within the limit. If the first reading is already low, it requires six consecutive readings without an increase. An unreadable value interrupts confirmation. ACX skips rooms already cleared. F3 can skip a wait if the counter becomes unreadable. The end of the route still requires a clear room or confirmed cards.

If the visible count stays unchanged above the limit for 10 seconds, ACX holds the last movement direction for 0.5 seconds and continues waiting. Each recovery movement starts with two 80 ms Space presses, 50 and 240 ms after the direction goes down. Both jumps fit inside the movement, including after a reversal. Every further 10 seconds without a change it reverses direction (W/S or A/D) and adds 0.5 seconds to the hold. This also applies in the boss room. A room or count change resets the sequence. Pausing, stopping, skipping the wait or losing focus releases both controls.

## Chests and retries

After the boss room clears, ACX equips CHEST and presses **E** even when the prompt is obscured. The normal chest never moves the character. If the same **E Open Chest** prompt is still visible after five seconds, ACX checks it twice before pressing **E** again. It can retry twice, with at least five seconds between attempts. Recovery is limited to the first 15 seconds. A missing or changed prompt, a reward, a possible result or an interruption cancels recovery. ACX can still wait for automatic opening and dismiss the reward in an empty area. It requires a result with **Retry** before switching back to RAID. If it cannot verify that screen it stops with CHEST equipped. Check the team before restarting manually.

**Free chest today** starts on for Curse, Marine and Holiday. At the first eligible clear of each type, ACX dismisses the normal reward, holds **A** for 0.25 seconds and presses **E** once without checking Inventory. It records the attempt on this computer just before pressing E. Copies of the same raid share that record across restarts. Each type resets independently at 09:00 local time, including during a loop. Changing the Holiday win counter reset does not move the free chest reset.

**Already claimed the free chest manually or on another computer?** Turn off **Free chest today** for that raid before playback. ACX cannot check the server’s free allowance. The game could charge a key if the free chest was already used. The switch comes back on at the next reset.

**Key Chest** controls additional paid openings and starts off by default. Each paid opening costs **one Raid Key**. If the daily attempt is unavailable or turned off, ACX presses **H** and checks for **Raid Key** in the visible inventory before moving to the second chest. The paid attempt is skipped if the key is missing, normal chest recovery was attempted or the reward took over 15 seconds. Neither mode attempts a second chest on a final results panel.

On **Raid Completed**, ACX dismisses the reward, opens Champions with **C**, equips RAID and closes the menu. It checks the panel again and selects **Retry** between **Return** and **Next Tier**. ACX separates the yellow button from its lime neighbour and verifies both the heading and the button text even on small windows. Resuming on a confirmed victory counts that result once, including across restarts. A partial banner blocks **E** until the result is resolved. It also recognises **Out of Time**. ACX aims at the centre of the yellow button on the victory banner and confirms **Retry Raid** if it appears. It checks the first room twice before moving.

A direct load into room 1 can also follow **Next Tier**. Without a verified **Retry Raid** confirmation, ACX continues only when the same explicit tier number is readable on two frames before and after the click. Conflicting tiers stop playback even after a confirmation. ACX stops if the destination cannot be verified. These checks cannot undo a transition already accepted by the game.

Defeats do not count as wins. After 15 standard wins ACX waits at Retry until the next local clock hour. Holiday has no hourly cap. After 25 Holiday wins, playback stops until the next daily reset. The default reset is **09:00 local time**, including on days when the clocks change.

In **Holiday**, click the counter next to the team and delay controls. You can edit **Raids remaining** (0–25) and **Daily reset** while playback is stopped. Entering 18 remaining records 7 wins. The time and count are shared by all Holiday routes on this device and survive restarts. Changing the reset time keeps the remaining count shown in the editor.

### Resume with F7

ACX takes several readings before moving. It starts at the earliest movement compatible with the visible stage and room. If enemies remain, it starts at the beginning of the room even if an intermediate threshold is already met. A confirmed zero allows it to continue to the next room. It can resume at cards, an advance button, the results screen or the Retry Raid dialog. If it cannot establish a location or transition, it stops.

- On Curse and Marine, starting in a later zone skips up to the preceding room’s final checkpoint. If a key spans that point, only the remaining hold is played. If the stage title is unclear, ACX uses the shared route and verifies the stage when the cards close.
- Holiday accepts both a continuous nine-room counter and separate four-room and five-room counters. ACX preserves intermediate waits in the current room.

The counter gives the room number only. Use F12 to resume at the exact same instant. F7 trims the first run only. Subsequent retries use the full route.

## Troubleshooting

### Movement timing

During movement, a background worker checks for **Out of Time**. On Windows, ACX avoids starting a capture in the last 450 ms before a scheduled input. During visual waits, the same frames serve both the current task and defeat detection. If the system stalls, ACX shifts the remaining movement times to preserve the next key hold or gap. Look for `timeline.rebased` in the diagnostic log.

### Cards stay open or the pointer does not move

Stop with F7. In Windows, open the pencil beside the raid name, select **Check screen** and then **Check**. Return to Roblox within 30 seconds with the cards visible. After a few seconds, check the preview, captured dimensions and recognised card titles. This test sends no controls and saves no images. A black image can indicate a capture problem. Switch to windowed mode and make the entire game visible. Close the test, return to Roblox and press F7 to resume.

ACX can act on a single clear reading of all buff names. For less certain readings, it checks that the same card wins at the same position, allowing animated borders to move. ACX starts at the centre of the chosen card and leaves a pointer already there in place. If the offer stays open, it rechecks the ranking and tries four other interior points on that card. If the same offer persists in a raid loop, ACX waits four seconds between further attempts. A retry needs a stable card selection before the pointer moves. A newly readable buff can change the ranking. On Windows the player stops if another window covers the selected point. The log distinguishes sending a click from confirming that the offer closed.

### Next Stage or Fight Boss stays visible

After recognising **Next Stage** or **Fight Boss**, ACX moves the pointer and presses the button directly. Hover effects cannot cancel a recognised click by hiding its label. The same rule applies to cards, Teams, rewards and Retry. Pausing, stopping or changing the active window can still cancel a pending click.

ACX checks the result after the click. If Roblox still displays the same advance button, ACX tries again after 2.5 seconds and slows to six seconds between later attempts. It only retries while the HUD still shows the completed stage or is unreadable. If the pointer hides the label after a click, ACX can move it clear to locate the button again.

Playback never asks for manual clicks. The same Teams tab can be retried if the picker has not opened. ACX still verifies the selected team before pressing **E**. A visible Retry or confirmation can be pressed again after a delay. ACX does not replay a paid chest interaction or send a click based on time alone. Loss of focus, an unknown destination or a conflicting tier can stop playback. Diagnostics include `stage.press`, `click.cancelled` and `stage.loaded`.

### Export diagnostics

Stop playback and choose **Logs → Export ZIP**. If the application closed, reopen it to export the report. Review the ZIP before sharing it. ACX never sends it automatically.

- `summary.txt` lists sessions, recent changes and warnings.
- `logs/` contains one JSON event per line with UTC time, session, sequence number and milliseconds since startup. Segment indexes start at zero. During playback or card recognition a trace records active functions every ten seconds.
- `last-error.jsonl` retains up to 1,500 events around the latest error. They can overlap the main logs.

Windows logs the pointer in physical client pixels immediately before and after button down and up. A verified click sends no second pointer movement on button down. The log also records tier readings and whether Retry was confirmed.

The report includes system and app details, raid settings, playback timing and controls, game-relative clicks, focus changes, capture quality, counters, recognised cards and priorities, teams, chests and retries. It excludes images, arbitrary screen text, window titles and project files. While recording, ACX logs status, markers and counts without copying recorded keystrokes.

ACX keeps up to ten 4 MiB files and the last error context in the local `logs` directory. Abrupt exits can lose queued events. Export soon after a problem.

## Updates and local data

ACX checks stable GitHub releases at startup and every 15 minutes. **Versions** offers 5, 15, 30 and 60 minute intervals. ACX downloads the update in the background, verifies its Ed25519 signature and installs it in a separate directory. A failed check leaves the current installation available and retries later.

Select **Restart ACX** in the banner after finishing your session, or reopen the app later. Restart saves the library and is available only when recording, playback and card recognition are idle. Pass `--bundled` to launch the original bundled app.

The library, wins and logs live in `%LOCALAPPDATA%\acx-auto-raids` on Windows and `~/.local/share/acx-auto-raids` on Linux. Recognition runs locally. The app does not request Roblox or GitHub passwords or upload recordings or screenshots.

## Maintaining the bundled routes

The release maintainer can refresh the public templates from a local library containing one named project per template (Curse, Holiday and Marine). Run the following in a repository checkout. Keep the source library outside Git.

```bash
python3 packaging/sync_routes.py /path/to/projects.json
python3 packaging/sync_routes.py /path/to/projects.json --check
python3 -m unittest discover -s tests -v
```

The first command rebuilds the embedded templates and the inline script hash. The second fails if the templates are stale. Review the diff before publishing. The exporter accepts movement keys (W, A, S, D and Space), timings, step boundaries and room rules. It rejects incomplete routes and unsupported inputs. Chests and retries use the shared app logic. Project IDs, personal settings, unrelated macros, recorded clicks, screenshots and logs are excluded. Node.js is needed to exercise the editor tests.

The English Tesseract model is distributed with its [attribution notice](app/ocr/legal/tesseract-ocr-eng.txt) and [Apache 2.0 licence](app/ocr/legal/Apache-2.0.txt).
