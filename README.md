# ACX Auto Raids

ACX records and plays back game routes on Windows and Linux. It reads the visible Roblox window to follow combat, select cards, switch teams and retry raids. Keep the **game in English** and use automation only where it is allowed.

[Download the latest release](https://github.com/thntx/ACX-Auto-Raids/releases/latest) · [Release history](https://github.com/thntx/ACX-Auto-Raids/releases)

## Daily missions

Open **Task queue** in the Raids sidebar. Choose **Raids**, **Holiday** or **Elemental Tower**, then select **Add task**. Move tasks up or down with the arrows and remove individual tasks with the bin. You can also add a Tower run starting with one particular team. **Save** stores the queue on the device. **Play now** saves the order and starts it immediately. With the queue open, the play shortcut (F7 by default) does the same.

For example, move Raids above Holiday to run Raids → Holiday → Elemental Tower. Existing schedules keep their start time and original Holiday → Raids → Tower sequence until you edit it. Each run uses a snapshot of the saved queue. The player shows the current task and position.

Use **Resume queue** to pick up the current raid, its result, or a Tower floor. In the lobby ACX uses the last saved queue position for the current raid day. The three **Run separately** buttons start Holiday, regular raids or Tower without changing the saved order, progress or schedule. **Play now** starts at the first task from the lobby. If a raid is already in progress, ACX uses the live room counter and the active route.

Keep the game in English. Bring Roblox to the foreground. In **Full** mode, queued raids use your saved routes, including automatic chest and card selection. Play a recorded route from the raid editor inside the matching map. If returning to Champion City leaves the Travel map open, ACX closes its top-right X and waits for the lobby controls before walking. On the first raid of each task, ACX checks the Auto sword in room 1 before the first movement. It presses **T** when the sword is grey and leaves an active blue sword alone. Retry keeps the current setting.

### Raid mode

Choose a mode in **Task queue** and save it for manual and scheduled starts. While a queue is running, **Next run** changes only future starts. The current queue keeps its original mode. Both modes use the same Tower teams and final idle routine.

- **Full** follows your recorded routes, selects cards and opens chests. This is the default for existing schedules.
- **Auto** verifies the configured CHEST team (LOOT by default) at each raid entrance, then starts Roblox’s built-in Auto Raid. It tries the selected tier first, then lower tiers if needed. Raid Key options apply only to Full and stay saved. An active Auto Raid can be resumed without pressing Start again. Keep the game open. ACX waits for results before moving to the next task.

### Daily start

Enable **Run this queue daily** and set a local time. The default time is 09:05. This setting stays on the device, separate from recordings. Leave ACX running and the computer awake with Roblox open in the lobby. Keep Roblox in the foreground on Windows. On Linux, ACX can focus a single Sober window. When Roblox shows a disconnect dialog, ACX can use **Reconnect** to return to the game.

ACX checks for an available game and an idle player for five minutes after the scheduled time. It records the start date before running so restarting the app cannot trigger another scheduled cycle that day. A manual start remains available.

### Daily raids

The default order is Holiday, the regular raid on the right, then all three Tower teams. In **Task queue**, set each raid’s tier, Raid Key and inventory check independently. Both tiers default to 15. Both paid key options and both inventory checks default to off. Free daily chests keep their own settings. The game’s “With key” preview has no effect on ACX.

In Full mode the queue selects the requested tier and starts the matching saved route. It needs a complete route for the featured map. After 60 regular wins ACX selects **Return** even when **Retry** is available. It continues with the next task or uses the idle routine if the queue is finished. If a scheduled queue starts during a manual raid, ACX finishes that round first.

After the final task or the final standalone raid, ACX equips **XP Genious**, travels to the last available world, waits ten seconds, taps **T** unless Auto is already active, mounts with **G** unless already mounted, then holds **Space** for five seconds. It holds **W** and **D** together for 15 seconds, releases **D** and keeps **W** held for three more seconds. It releases the controls and waits for the next task. Stopping manually cancels this sequence.

Before map travel, ACX dismounts only if it previously mounted in the same Roblox window. For Holiday, if Champion City already shows **Return**, ACX travels to Blue Planet first and then back to Champion City to start from spawn.

### Elemental Tower

To play Tower alone, select **Task queue → Run separately → Tower**. ACX can start in the lobby or resume from the entrance, entry menu, an active floor or a result.

**All three teams** is the default. The default names are **Main DPS**, **Sub DPS** and **Infra DPS**. Change each one under **Team names**. ACX uses that order and scrolls the Teams list as needed. To collect just one reward, select a starting team instead. If the game reports “Swap tired champions”, ACX closes the Tower menu with the red X, switches to the next team at the entrance and presses E again. It tries each team at most once per task and continues the queue when the daily claims run out.

From the lobby, ACX opens Travel with M, selects **Champion City → Tower**, waits for arrival and holds D for three seconds. It verifies **Equipped** beside the selected team before pressing E. ACX clicks **Start**, waits for the first floor, presses T once and holds W for two seconds.

ACX waits for the Tower results, selects **Claim**, confirms **Claim rewards?**, and waits for the green check before selecting **Return**. Each reward uses one daily claim and tires that team. ACX returns to the lobby between runs. Pause and stop shortcuts remain available throughout. Tower leaves raid counters and recordings unchanged.

## Included routes

| Raid | Editable recordings | Daily counter |
| --- | --- | --- |
| Holiday (Holiday Raid, Holiday Village) | Rooms 1–4, rooms 5–9 and the boss approach | 25 per day, reset at 09:00 local time by default |
| Desert (Dead Man’s Run) | Empty template for rooms 1–4, rooms 5–7 and the boss approach | 60 wins across all regular maps, reset at 09:00 local time by default |

An update refreshes the built-in routes without adding duplicate raids. Tracked recordings that still match the previous default update in place. Your edited routes and independent copies stay as you saved them.

Choose **Reset to default** next to **Play** to restore the current raid’s route, boss movements, checkpoints and pacing. Confirm the change or cancel it. **Undo** brings your recording back. The raid name, Key Chest setting, teams and counters stay the same. Use **Add raid** to create a separate copy when you want one.

**Save current route as default** in that dialog keeps a local copy for this map. New copies and resets use it. **Use bundled route** removes the local default, leaving your open recording intact until you reset it. Local defaults stay on this computer.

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

1. Click the **RAID → CHEST** names or open **Settings → Team names**. Enter the names shown in Teams. The defaults are **Main DPS** for combat and **LOOT** for chests. Equip your combat team before you begin. ACX leaves Teams closed when starting and resuming movement. It switches to CHEST after the boss dies and restores RAID before Retry.
2. Enter the matching raid and keep Roblox visible in the foreground. ACX leaves your selected difficulty unchanged.
3. Review the movements and room checkpoints. In Holiday, check that the room 5 approach reaches all the enemies on your setup. You can edit the route or record a replacement.
4. Press **F7** to start. On Linux, accept the screen sharing prompt if it appears and return to the game. Press **F12** to pause or resume and **F7** to stop.

ACX scales recorded points to the game window. Raids automatically repeat and select the middle card by position. Regular macros have a separate library with their own timing, preview, target window and loop settings.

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

### Import ACX Raid Macro movements

Choose **Import** and open an `.acxmacro` movement profile from [Ashira RBX’s ACX Raid Macro](https://github.com/ashira-rbx/acx-raid-macro/tree/main/macros). Review the map and room counts, then select **Import copy**. ACX converts holds, overlapping movement keys, jumps and millisecond delays. Each named room fight becomes an enemy checkpoint. The boss approach stops at the fight marker. ACX manages cards, chests and retries. The importer ignores menu keys, clicks, hotkeys and chest settings.

The four 1.9 profiles describe the older three-stage layouts of Curse City, Fire Clan, Marines and Ant Hive. They appear only after explicit import and do not replace the two-section Holiday or Desert templates. Check the stage and room counts before playing an imported route. The repository and Windows package include no third-party profiles.

### Record a segment or insert a take

Record rooms 1–4 first. Then record rooms 5–7 for Desert or 5–9 for Holiday. Use **F3** to mark the end of each room. Stop before choosing cards. In **Boss**, record only the approach. ACX handles the chests and the ending for all raids.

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

Every room has a required final checkpoint at **0 enemies**. Both raids have four room endings in the first segment. Desert has three in the second segment and Holiday has five. ACX adds missing ones at the end for you to reposition. Drag a checkpoint, use the arrows or edit its list position or exact time. An out-of-order marker is highlighted when you try to play.

Use the flag on an action or **+** beside a room ending to add an intermediate checkpoint. Choose a room and a limit from 1 to 99. A limit of 4 means ACX advances with four or fewer enemies. You can move farther into the room and then wait for zero. Only intermediate checkpoints can be removed.

ACX checks the enemy counter to the left of the clock. After seeing the count above the limit, it requires two consecutive valid readings within the limit. If the first reading is already low, it requires six consecutive readings without an increase. An unreadable value interrupts confirmation. ACX skips rooms already cleared. F3 can skip a wait if the counter becomes unreadable. The end of the route still requires a clear room or confirmed cards.

At a room ending, if the preceding room still shows zero enemies ten seconds after the move, ACX retries the first sustained direction recorded between those rooms. If the current room still has enemies after twenty seconds without progress and two frames show **0 DPS**, ACX tries the recorded direction toward the next room. If the way is blocked, it shifts sideways, starting with the last recorded turn if possible. It checks again before trying forward from either side. Each attempt starts with a double jump. Before the next attempt, ACX waits another 20 seconds if enemies remain or 10 seconds if the preceding room is clear. The forward steps together use at most two seconds of the recorded hold. Side steps cover 1.5 seconds to either side. ACX still requires a confirmed clear or room change. A correction never consumes a recorded step.

For other stalls, after twenty seconds with the same visible enemy count above the limit, ACX takes one recovery step and checks again. It waits another twenty seconds without progress before the next step. It moves down, up past the starting point and back to centre (S 0.5 s, W 1 s, S 0.5 s), then right, left and back to centre (D 0.5 s, A 1 s, D 0.5 s). Each full cycle increases the outward duration by 0.5 seconds and doubles that duration for the crossing. The return is timed and can drift around obstacles. Each step starts with a double jump. If the Auto sword is grey in two live combat frames, ACX taps T once during that wait. In the boss room ACX waits for zero enemies. When the digit is obscured, it can also recognise the Results sidebar in room 1/1, the reward prompt or a confirmed victory on two separate frames. A missing counter by itself never unlocks the chest. Only a second chest attempt adds a short step to the left. Changes to the room or enemy count reset the pattern. Pausing, stopping, skipping the wait or losing focus releases both controls.

## Chests and retries

After the boss room clears, ACX equips CHEST and presses **E** even when the prompt is obscured. If the reward has not appeared after five seconds, ACX looks for the normal chest. ACX holds **W** for one second, releases it and presses **E**. It then tries **S** for two seconds, **E**, **W** for three seconds, **E**, and so on. Each leg adds one second and reverses direction. No jumps are used. ACX checks the screen at each stop and after each interaction. A normal prompt or the post-boss Results sidebar with zero enemies is required to proceed. A reward, a possible result, an ambiguous interaction or an interruption ends the search. Movement and retries stop after 95 seconds. ACX can still wait for automatic opening and dismiss the reward in an empty area. It requires a result with **Retry** before switching back to RAID. If it cannot verify that screen it stops with CHEST equipped. Check the team before restarting manually.

**Free chest today** starts on for each raid type. At the first eligible clear of each type, ACX dismisses the normal reward, holds **A** for 0.25 seconds and presses **E** once without checking Inventory. It records the attempt on this computer just before pressing E. Copies of the same raid share that record across restarts. Each type resets independently at 09:00 local time, including during a loop. Changing the Holiday win counter reset does not move the free chest reset.

**Already claimed the free chest manually or on another computer?** Turn off **Free chest today** for that raid before playback. ACX cannot check the server’s free allowance. The game could charge a key if the free chest was already used. The switch comes back on at the next reset.

**Key Chest** enables an additional attempt after the daily free chest. Each successful paid opening consumes one Raid Key. **Check Raid Key** is off by default for each recording. With Key Chest on, ACX steps left and presses **E** once without opening Inventory. Turn on **Check Raid Key** to have ACX press **H** first and skip the attempt if it cannot confirm a key. The daily free attempt skips Inventory in either case. ACX skips paid attempts after normal chest recovery, a reward delay over 15 seconds or a final results screen.

On **Raid Completed**, ACX dismisses the reward, opens Champions with **C**, equips RAID and closes the menu. When attempts remain, ACX checks the panel again and selects **Retry** between **Return** and **Next Tier**. ACX separates the yellow button from its lime neighbour and verifies both the heading and the button text even on small windows. Resuming on a confirmed victory counts that result once, including across restarts. A partial banner blocks **E** until the result is resolved. It also recognises **Out of Time**. ACX aims at the centre of the yellow button on the victory banner and confirms **Retry Raid** if it appears. It checks the first room twice before moving.

A direct load into room 1 can also follow **Next Tier**. Without a verified **Retry Raid** confirmation, ACX continues only when the same explicit tier number is readable on two frames before and after the click. Conflicting tiers stop playback even after a confirmation. ACX stops if the destination cannot be verified. These checks cannot undo a transition already accepted by the game.

Only wins count. All regular raids share a daily limit of **60 wins**, one per free small chest. ACX saves the count across restarts. A smaller in-game balance reduces the number of remaining runs. After the last reward, ACX restores the combat team and returns to the lobby. Starting a queue from the lobby skips regular raids when the limit is reached.

Holiday uses a separate estimate. Its sequence ends when the results show a grey **Retry** button with a countdown. A menu with zero available raids also advances the queue. The default reset is **09:00 local time**, including on days when the clocks change.

In either raid, click the counter next to the team and delay controls. You can edit **Raids remaining** (0–60 in regular raids and 0–25 in Holiday) and **Daily reset** while playback is stopped. The time and count are shared by all recordings in the same group on this device and survive restarts. Changing the reset time keeps the remaining count shown in the editor.

### Resume with F7

ACX takes several readings before moving. It starts at the earliest movement compatible with the visible stage and room. If enemies remain, it starts at the beginning of the room even if an intermediate threshold is already met. A confirmed zero allows it to continue to the next room. It can resume at cards, an advance button, the results screen or the Retry Raid dialog. If it cannot establish a location or transition, it stops.

- ACX accepts both a continuous room counter and separate counters for each section. ACX preserves intermediate waits in the current room.

The counter gives the room number only. Use F12 to resume at the exact same instant. F7 trims the first run only. Subsequent retries use the full route.

## Troubleshooting

### Boss counter disappears

When the boss counter vanishes, ACX keeps the chest locked while it looks for a result. It can identify a defeat from the red results panel and the paired **Return** and **Retry** buttons even if the title changes. A defeat follows the existing retry flow and never adds a win.

If Roblox shows a confirmed disconnect during this wait, the daily queue can reconnect and resume the same task up to twice. Standalone playback stops on disconnect. An unidentified boss screen stops playback after two minutes without readable evidence. A live fight can last longer. The log records `boss.unreadable`, `vision.defeat_panel`, `cycle.raid_reconnect` and `boss.unresolved` without saving screenshots.

### Movement timing

During movement, a background worker checks for **Out of Time**. On Windows, ACX avoids starting a capture in the last 450 ms before a scheduled input. During visual waits, the same frames serve both the current task and defeat detection. If the system stalls, ACX shifts the remaining movement times to preserve the next key hold or gap. Look for `timeline.rebased` in the diagnostic log.

### Cards stay open or the pointer does not move

Stop with F7. In Windows, open the pencil beside the raid name, select **Check screen** and then **Check**. Return to Roblox within 30 seconds with the cards visible. After a few seconds, check the preview, captured dimensions and detected card positions. This test sends no controls and saves no images. A black image can indicate a capture problem. Switch to windowed mode and make the entire game visible. Close the test, return to Roblox and press F7 to resume.

ACX looks for the card bodies and artwork. Text, language and old priority lists do not affect the choice. It clicks the centre of the middle card. For an older two-card offer it selects the left card. If the offer stays open, ACX tries other points inside the same card and backs off after five attempts. A fresh detection is required to retry. The log distinguishes sending a click from confirming that the offer closed.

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

The report includes system and app details, raid settings, playback timing and controls, game-relative clicks, focus changes, capture quality, counters, card positions, team roles, chests and retries. It excludes images, arbitrary screen text, window titles and project files. While recording, ACX logs status, markers and counts without copying recorded keystrokes.

ACX keeps up to ten 4 MiB files and the last error context in the local `logs` directory. Abrupt exits can lose queued events. Export soon after a problem.

## Updates and local data

ACX checks stable GitHub releases at startup and every 15 minutes. **Versions** offers 5, 15, 30 and 60 minute intervals. ACX downloads the update in the background, verifies its Ed25519 signature and installs it in a separate directory. A failed check leaves the current installation available and retries later.

Select **Restart ACX** in the banner after finishing your session, or reopen the app later. Restart saves the library and is available only when recording, playback and card recognition are idle. Pass `--bundled` to launch the original bundled app.

The library, wins and logs live in `%LOCALAPPDATA%\acx-auto-raids` on Windows and `~/.local/share/acx-auto-raids` on Linux. Recognition runs locally. The app does not request Roblox or GitHub passwords or upload recordings or screenshots.

## Maintaining the bundled routes

The release maintainer can refresh the public templates from a local library containing one named project per template (Holiday and Desert). Run the following in a repository checkout. Keep the source library outside Git.

```bash
python3 packaging/sync_routes.py /path/to/projects.json
python3 packaging/sync_routes.py /path/to/projects.json --check
python3 -m unittest discover -s tests -v
```

The first command rebuilds the embedded templates and the inline script hash. The second fails if the templates are stale. Review the diff before publishing. The exporter accepts movement keys (W, A, S, D and Space), timings, step boundaries and room rules. It rejects incomplete routes and unsupported inputs. Chests and retries use the shared app logic. Project IDs, personal settings, unrelated macros, recorded clicks, screenshots and logs are excluded. Node.js is needed to exercise the editor tests.

The English Tesseract model is distributed with its [attribution notice](app/ocr/legal/tesseract-ocr-eng.txt) and [Apache 2.0 licence](app/ocr/legal/Apache-2.0.txt).
