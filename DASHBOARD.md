# F1 25 Pit Wall desktop dashboard

A standalone, resizable Python/Tk desktop window for the F1 25 UDP receiver.
The terminal launcher remains available as `python3 live_telemetry.py`.

## Run a preview

From the repository root on the computer with your display:

```sh
python3 desktop_dashboard.py --demo
```

The demo is labelled **DEMO DATA**. It simulates a lap, including changing gears
and driver inputs, without opening a UDP socket or writing any session files.

Requirements: Python 3.10 or later and Tkinter. To check Tk, run
`python3 -m tkinter`. It should open a small test window. If it doesn't and
Python reports that Tkinter is missing, install a Tk-enabled Python on macOS,
or the `python3-tk` system package on Ubuntu.

## Use it with F1 25 on PS5

1. Run the dashboard locally on the computer that will display it. Use the Mac
   mini's IP if that is where you run the dashboard, rather than an IP for an
   SSH server.
2. In F1 25 telemetry settings, enable UDP Telemetry, choose the 2025 UDP
   format, and point it at that computer's local IP and port **20777**. Keep
   the PS5 and computer on the same local network and allow Python through
   the computer's firewall if prompted. No router port forwarding is needed.
3. Stop any existing terminal receiver on the same computer and run:

   ```sh
   python3 desktop_dashboard.py
   ```

The badge changes from **WAITING FOR F1 25** to **LIVE** when decoded packets
arrive. **SIGNAL LOST** means the latest values are being held, not that they
are still updating. The track trace grows as you drive; it does not depend on
a preloaded circuit map. The speed graph displays the last ten seconds.

Append `--record` to save the same session CSV format to `data/sessions`.
As with the terminal recorder, rows begin after the first observed lap change.
Append `--port 20778` for another UDP port and make the same change in-game.
Close the window to stop the receiver and flush the CSV.

## Analysis tab

Analysis charts throttle and brake together, shows signed steering over the
last 12 seconds, and plots times for the last 12 completed laps. The table
tracks laps seen finishing since the dashboard opened, marks invalid laps,
and compares valid times against the fastest captured valid lap. Analysis is
session-local; it resets when you restart the dashboard or the game starts
a new session. The Live tab and the UDP relay work as before.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

The desktop/UDP integration test needs a display. It uses loopback and
simulated F1 25-format packets, not a console.
