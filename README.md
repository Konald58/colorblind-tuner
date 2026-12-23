# Colorblind Tuner

Mac and Windows both have color filters for colorblind people. The hard part is knowing
which one to use, and how strong. Colorblind Tuner tests your color vision on your own
screen, tests you again with filter settings turned on, and gives you two results:

1. **Best for telling colors apart**: of the settings it tries, the one that
   measurably helped you most.
2. **Closest to what others see**: the setting where colors keep the names most people give them.

If nothing helped, it says so.

[![A frame from the demo video](docs/images/video.png)](docs/demo.mp4)

[Watch the 22-second video](docs/demo.mp4) (no sound, made-up results)

> **This is an early version.**
>
> - It is not a medical diagnosis. The result is an estimate for one person on one screen.
>   If you want a diagnosis, see an eye doctor.
> - The current version has not had a full run by a person on a real screen yet. An
>   earlier version had one, on a Mac. The rest was tested with simulated people.
> - Nobody has checked it on a real Windows PC yet. The automatic tests run on Windows,
>   but they cannot show whether the screen colors really change.

## What it looks like

All results shown here are made up.

| The test | Naming colors |
|---|---|
| ![A circle of gray dots. The patches on the right are tinted. Buttons for up, left, right, down and cannot tell.](docs/images/test.png) | ![A colored square with nine numbered color names to choose from.](docs/images/naming.png) |

![Result page. Type red-weak, strong. Best for telling apart: Red/Green filter with the slider at 67 percent. Closest to what others see: the same filter at 33 percent.](docs/images/result.png)

## Install

You do not need Python. A small free tool called [uv](https://docs.astral.sh/uv/) gets
everything, and keeps it apart from the rest of your computer.

### Mac

1. Open the Terminal app.
2. Install uv:
   ```sh
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```
3. Close Terminal and open it again.
4. Install Colorblind Tuner:
   ```sh
   uv tool install https://github.com/Konald58/colorblind-tuner/archive/refs/heads/main.zip
   ```

### Windows

1. Open the Start menu, type `PowerShell` and open it.
2. Install uv:
   ```powershell
   winget install --id=astral-sh.uv -e
   ```
3. Close PowerShell and open it again.
4. Install Colorblind Tuner:
   ```powershell
   uv tool install https://github.com/Konald58/colorblind-tuner/archive/refs/heads/main.zip
   ```

If your computer says `colorblind-tuner` is not found, run `uv tool update-shell`, then
close the window and open it again.

To remove it: `uv tool uninstall colorblind-tuner`.

## Use

```sh
colorblind-tuner --demo   # look around first, your screen filter is not touched
colorblind-tuner          # the real test
```

Open the full address it prints in your browser. It is a new one each time. Press Ctrl-C
in the window to stop.

| | Mac | Windows |
|---|---|---|
| Who changes the filter during the test | The program | You. The page tells you when and how. |
| How long | 30 to 45 minutes | About the same, plus the time to change settings |
| At the end | Press Apply, or set it yourself | Set it yourself with the steps shown |

**Mac:** before your first real run, check that your Mac accepts filter changes. The
screen should turn filtered for 3 seconds and change back:

```sh
colorblind-tuner --check-filter
```

If you would rather move the settings yourself, use `colorblind-tuner --manual`.

**Windows:** write down your current Color filters setting first (on or off, filter,
Intensity and Color boost), and put it back afterward. Newer versions of Windows 11 have
an Intensity slider. If yours does not, the test is shorter and tries each filter at its
one strength.

![Windows steps. The page lists what to change in Settings, with a link that opens Color filters.](docs/images/windows.png)

## What happens in the test

1. You turn off anything that shifts screen colors, like Night Shift or Night light, and
   fix the brightness.
2. You find the side with the odd patches, using the arrow keys. Press Space if you
   cannot tell. It is meant to get hard.
3. You are tested again with several filter settings, with breaks.
4. The best setting and no filter are measured once more. The setting is recommended only
   if it clearly wins this second time.
5. You name colors with and without the filter. That gives the second result, which can
   be no filter at all.

You can stop at any point and finish later. Finished runs are saved, and your past
runs page combines them, so a second run on another day gives a steadier picture.

Nothing on the page is shown by color alone.

## Your settings and your data

- Nothing leaves your computer. The page is only reachable from your own computer, and
  only with the full address the program prints.
- Runs are saved in `~/Library/Application Support/Colorblind Tuner` on a Mac and in
  `%LOCALAPPDATA%\Colorblind Tuner` on Windows. Delete that folder to delete them.
- On a Mac, your filter setting is saved before anything changes. It is put back when the
  test ends, when you stop, when the page has been closed for two and a half minutes, and
  on the next start after a crash. Only Apply keeps a new setting, and the start page can
  undo that.
- On Windows the program never changes your settings.

## Limits

- Apple does not document the filter functions this uses, so a macOS update could break
  them. If that happens, `colorblind-tuner --manual` still works: you move the settings.
  [What is known about them](docs/filter-api.md).
- Microsoft does not document how to set the color filter from a program, or what the
  ends of its sliders mean. That is why you move the settings yourself on Windows.
- No screen filter can show you what other people see. Comparing color names is the
  closest thing that can be measured.
- Screens are not calibrated, so the same person can get a different score on another one.
- The test makes mistakes. With 1,000 simulated runs each, a filter that did help was
  missed in about 1 run in 7, and one was recommended without any real help in about 2 runs
  in 100. On a PC without an Intensity slider, the simulated filter helped less and was
  missed in more than half of the runs. So "no setting clearly helped" does not prove that
  none would. `python tools/simulate.py` repeats this.
- Patches vary in brightness so brightness gives little away. At the largest color
  differences it still hints at the answer.

## Help out

The most useful thing right now is a full run on a real screen, above all on Windows.
Open an issue and say which system you have, whether the screen changed when the page
said it would, and where the steps did not match. Your scores are health information, so
leave them out unless you want them public.

## For developers

Python 3.12 or newer, no runtime dependencies. In a copy of this repository:

```sh
python3 -m venv .venv
.venv/bin/pip install -e . pytest pytest-cov ruff bandit
.venv/bin/pytest --cov
.venv/bin/ruff check && .venv/bin/ruff format --check
.venv/bin/bandit -q -r src
```

On Windows, use `.venv\Scripts\` instead of `.venv/bin/`. Tests never touch the real
screen filter. Use `--demo` while building, because the plain command changes it on a Mac.

The test layout follows the Cambridge Colour Test. The simulated observers use the model of
Machado, Oliveira and Fernandes, "A Physiologically-based Model for Simulation of Color
Vision Deficiency" (2009).

## License

[MIT](LICENSE)
