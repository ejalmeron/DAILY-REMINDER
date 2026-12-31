# Morning Routine Widget

Waking up, working out, eating, joining class, drinking water: this puts the whole day on your desktop and nudges you through it.

It's a small widget that looks like a printed timetable, and it runs from a single Python file.

## What it does
- Wakes your laptop from sleep before your first task, then rings the alarm
- Opens your online class links in Brave at the right time
- Warns you 10 minutes before each alarm
- Reminds you to drink water, and the button only appears when it's time
- Shows your whole week, scrolls to today, and marks the next task
- Lets you use your own photo as the header, or keep the text title
- Has a Settings window, a Paper theme and a Teal theme, and can be resized

## Get started
You need Windows 10 or 11 and Python 3.8+. Nothing else to install.

1. Download `routine_widget.py` into a folder you'll keep.
2. Run `python routine_widget.py`.
3. Right-click the widget and choose Settings to enter your own schedule and class links.

The first run does the rest. It schedules the wake-up, adds Desktop and Start-menu icons, and starts the widget when you sign in.

## Handy options
| Command | What it does |
|---|---|
| `--test-wake` | 3-minute check that your laptop wakes from sleep |
| `--build` | Makes a standalone `.exe` (needs [uv](https://docs.astral.sh/uv/)) |
| `--uninstall` | Removes the wake-up task and icons |

## Good to know
Waking from sleep depends on the laptop. Some won't wake on a timer when on battery or with the lid closed, so run the wake test first.

## License
MIT
