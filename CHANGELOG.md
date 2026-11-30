# Changelog

## 0.2.1

### Fixed
- **A monitor must never order a load.** In router mode `/metrics?model=<id>` and
  `/slots?model=<id>` make llama-server **load** that model, so naming one that is not
  already resident evicts whatever is. When nothing was loaded, `active_model()` and the
  poll fell back to the **first entry of `/v1/models`** — which is alphabetical, not
  preferred — so the dashboard ordered a load of an unrelated model every time it caught
  the server mid-swap. On a router running `--models-max 1` that means it silently evicted
  the production model, repeatedly, for as long as it was left running. Both now report
  "nothing loaded" and name nothing.
- Regression tests cover it (`TestNeverOrdersALoad`), including a guard that the fallback
  cannot return in either of its former shapes.

## 0.2.0

Borrowed the best ideas from the monitors that already existed (see the Prior art table
in the README) and fixed two things that were actively misleading.

### Added
- Per-slot **phase**: idle / prefill / generating, not just busy-or-not
- **Accepted tokens per draft round** — the real speedup, against its ceiling
- The **KV cache quantisation in force** (K/V), which on a unified-memory box is often
  the largest single consumer of the pool
- **Memory split**: weights vs KV + buffers vs free
- **Log tail** of the server's journal, severity-coloured
- **The age of every log line**, with anything older than two minutes dimmed
- Keyboard controls: `p` pause, `r` reset history, `q` quit
- `--unit`, `--log-lines`, `--no-log`

### Fixed
- **A 401 was reported as "unreachable"**, which sends you to check systemd for a server
  that is running fine. Failures are now classified by HTTP status, and a 401 explains how
  to supply a key.
- **The API key had to be passed explicitly**, so the first run against a server with auth
  always failed. Conventional paths are now searched automatically, and the footer names
  the file that was used.
- **The log panel showed no timestamps**, so an error from eight minutes ago looked
  identical to one happening now.

## 0.1.0

First release. Router mode as the primary case (`?model=` on `/metrics` and `/slots`),
per-draft-position speculative acceptance, vendor-agnostic hardware readings that degrade
to "unavailable" rather than lying, and `--once` / `--json` / `--raw` / `--frames`.
