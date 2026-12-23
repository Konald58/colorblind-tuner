# Changelog

All notable changes to this project are documented here, following
[Keep a Changelog](https://keepachangelog.com/).

## [Unreleased]

## [0.1.0] - 2026-12-23

### Added
- Windows support. The page tells you which Color filters settings to change and when.
  Without an Intensity slider the test is shorter and tries each filter once.
- The `colorblind-tuner` command.
- Runs saved under the earlier name, hueshift, are copied over on the first start.
- Color vision test with protan, deutan and tritan thresholds, and a fit of type
  and strength.
- Retest with color filter settings, a fresh confirm step, and a check of similar shades
  at the person's own level.
- Local page with Apply and Restore on a Mac (Restore survives a restart), restore after
  stop or crash, a demo mode, a `--manual` mode and `--check-filter`.
- The page opens only with the full address the program prints, which changes each time,
  so other accounts on the same computer cannot read your results.
- One copy at a time on the real filter.
- Plain-language result page: what the scores mean, before and after charts against
  the normal limit, and how far to trust them.
- Second result: the setting closest to what others see, found by naming colors
  without a filter, with gentle settings and with the best one.
- Practice questions, a progress bar and the time left at the person's own speed.
- Stop and finish later, also after closing the program.
- Every finished run is saved, charted over time and combined with the others.
- A chart of every setting tried, and why colors look different with the filter on.
- A second look at red and green when the two types are too close to call.

### Changed
- Renamed from hueshift to Colorblind Tuner.
