<img width="1920" height="1019" alt="{E4E294DF-4BDC-4E31-ADD5-6FF827BEEDD8}" src="https://github.com/user-attachments/assets/eba32d3f-0cd7-405e-9c0b-cf930f5c2719" />

# Daily Reminder

A floating desktop widget for Windows that looks like a printed timetable. It wakes your laptop from sleep before your first task, rings your alarms, opens your online class links, and reminds you to drink water.

Everything lives in one file: `routine_widget.py`.

## Features
- Weekly schedule by day, scrolls to today, and marks your next task
- Wakes the laptop from sleep before each day's first task (uses Windows Task Scheduler)
- Alarms with your own sounds (mp3 or wav), plus a heads-up popup 10 minutes before
- Opens online class links in Brave automatically (falls back to your default browser)
- Water tracker with reminders; the button only appears when it's time to drink
- Header can be text or your own photo
- Resizable, with Paper and Teal themes
- Settings window for tasks, times, links, sounds and water goals
  <img width="647" height="1016" alt="{95C0D457-8B6E-49B2-BBFB-4F3C50C3EC55}" src="https://github.com/user-attachments/assets/a2bff157-98e2-4fab-b321-3034f5990ad7" />
  <img width="1117" height="905" alt="{6D6EDB4E-41AE-4F8A-ACD8-BF479660D131}" src="https://github.com/user-attachments/assets/defbbc23-d292-4d0f-ba38-ee4cd42fd5f0" />



## Requirements
- Windows 10 or 11
- [Python 3.8 or newer](https://www.python.org/downloads/). During install, tick **Add python.exe to PATH**. No other packages are needed.

## Setup
1. Download `routine_widget.py` (open it here, then click the download icon) and put it in a folder you'll keep, for example `Documents\DailyReminder`. Don't move it afterwards.
2. Open that folder, click the address bar, type `powershell` and press Enter.
3. Run:
   ```
   python routine_widget.py
   ```
4. The first run sets everything up: it creates your `routine.json`, schedules the wake-up, adds Desktop and Start-menu icons, and starts the widget at sign-in.
5. Right-click the widget and choose **Settings** to enter your own tasks, times and class links.

After the first run, open it with the **Morning Routine** icon on your Desktop.

## Using it
Right-click the widget for everything: Settings, Size, Theme, Show whole week or today only, Center on screen, test alarm, and more. Drag the corner handle to resize.

In Settings you can:
- Add tasks with times, days, messages and class links (a time range like `08:00-10:00` is allowed)
- Choose an alarm sound from your `sounds` folder
- Use your own photo as the header, or keep text only
- Change the water reminder interval and daily goal

## Command-line options
| Command | What it does |
|---|---|
| `python routine_widget.py --test-wake` | 3-minute check that your laptop wakes from sleep |
| `python routine_widget.py --build` | Makes a standalone `MorningRoutine.exe` (needs [uv](https://docs.astral.sh/uv/)) |
| `python routine_widget.py --uninstall` | Removes the wake-up task and icons |

## Good to know
- Waking from sleep depends on your laptop. Some models won't wake on a timer when on battery or with the lid closed. Run `--test-wake` first and plug in the charger for the best results.
- After waking, Windows shows the lock screen. The alarm still sounds, and your popups and class tab are there once you sign in.
- Your schedule and settings are saved next to the app in `routine.json` and never leave your computer.

## Uninstall
Run `python routine_widget.py --uninstall`, then delete the folder.

## License
MIT
