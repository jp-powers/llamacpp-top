# llamacpp-top

A `top`-style terminal dashboard for **llama.cpp** servers — single-model and
**router mode**. One file, standard library only, **no web server and no extra port**:
it reads the server's own HTTP API plus the host's `sysfs`/`hwmon` and draws in your
terminal.

```
llamacpp-top 0.1.0                              llama.cpp b12633  ·  service up 15m  ·  14:57:56
────────────────────────────────────────────────────────────────────────────────────────────────
  model   qwen3.6-35b-a3b-q8  [loaded]  arch in TEXT IMAGE VIDEO  ctx 262,144  VISION SPEC:mtp
  other   gpt-oss-120b-mxfp4 (unloaded)  gpt-oss-20b-q4 (unloaded)  inkling-2-mini-ud-q4 (unloaded)

┌─ Slots ──────────────────────────────────────────────────────────────────────────────────────┐
│  slot 0  BUSY  ░░░░░░░░░░░░░░░░    1,898/262,144                                             │
│  slot 1  BUSY  ░░░░░░░░░░░░░░░░    1,838/262,144                                             │
│  slot 2  BUSY  ░░░░░░░░░░░░░░░░    1,898/262,144                                             │
│  slot 3  idle  ░░░░░░░░░░░░░░░░      944/262,144                                             │
│  slot 0 sampling: temp 0.00  top_p 0.95  top_k 20  min_p 0.00  repeat 1.00  max 1200  spec on │
│  3 running, 0 queued                                                                         │
└──────────────────────────────────────────────────────────────────────────────────────────────┘

┌─ Throughput ─────────────────────────────────────────────────────────────────────────────────┐
│  prompt             984 tok  @     181 tok/s avg                                             │
│  cache                0 tok    0.0% of prompt tokens served from cache                       │
│  generated       14,765 tok  @    25.9 tok/s avg                                             │
│  longest          1,243 tok                                                                  │
│  right now 87.0 tok/s      ▄▇▅▆▇▇█▇▁▇▆ live, from slot decode counters                       │
└──────────────────────────────────────────────────────────────────────────────────────────────┘

┌─ Speculative decoding ───────────────────────────────────────────────────────────────────────┐
│  accepted   71.6%  8,678/12,124 draft tokens  (6,065 steps)                                  │
│  by draft position: pos0  82.8%   pos1  60.2%                                                │
│  the last position is 23 points below the first - that gap is what a deeper draft has to earn│
└──────────────────────────────────────────────────────────────────────────────────────────────┘

┌─ Hardware ───────────────────────────────────────────────────────────────────────────────────┐
│  GPU   Radeon 8060S Graphics (RADV STRIX_HALO)                                               │
│  load  ██████████████████  98%                                                               │
│  GTT   █████████░░░░░░░░░ 62.5 GiB / 120.0 GiB                                               │
│  pwr   98.7 W  ·  62°C  ·  2900 MHz  ·  mem 937 MHz                                          │
│  CPU   65°C   load 0.56                                                                      │
│  RAM   ██████████░░░░░░░░ 67.6 GiB / 124.9 GiB                                               │
└──────────────────────────────────────────────────────────────────────────────────────────────┘
```

## Why another one

**Router mode is the point.** When `llama-server` runs with `--models-preset`, it
serves several models and proxies `/metrics` and `/slots` per model — those endpoints
then require a `?model=<id>` parameter and return
`400 model name is missing from the request` without it. Most monitors assume a
single-model server and therefore show errors or nothing on a router. This tool always
supplies the model, and falls back to the no-parameter form for single-model servers.

**Speculative-decoding acceptance per draft position.** llama.cpp exposes
`spec_decode_num_accepted_tokens_per_pos_total{position="N"}`, and almost nothing
displays it. It is the number you tune `--spec-draft-n-max` with: if the last position
is accepted far less often than the first, a deeper draft is not earning its keep. On
one box, under long-form generation, position 0 was accepted **82.8%** of the time and
position 1 only **60.2%** — which is why draft depth 2 is marginal for prose.

**It does not invent readings.** If a sensor is missing it says so. If GPU telemetry is
absent (non-AMD, no driver counters) it degrades rather than printing zeros.

## Install

No dependencies, no build, no virtualenv:

```sh
curl -O https://raw.githubusercontent.com/lawrencesystems/llamacpp-top/main/llamacpp-top.py
chmod +x llamacpp-top.py
sudo ./llamacpp-top.py --key-file /etc/llama/api-key
```

Or clone and symlink it onto your PATH:

```sh
git clone https://github.com/lawrencesystems/llamacpp-top.git
sudo install -m 755 llamacpp-top/llamacpp-top.py /usr/local/bin/llamacpp-top
```

Requires Python 3.8+ and a llama-server started with **`--metrics`**.

## Usage

```
llamacpp-top                              live dashboard on 127.0.0.1:8080
llamacpp-top --host 10.0.0.5 -i 1         another host, 1 s refresh
llamacpp-top --once                       one snapshot, for scripts or cron
llamacpp-top --once --json                machine-readable snapshot
llamacpp-top --raw                        raw Prometheus metrics, unparsed
llamacpp-top --key-file /etc/llama/api-key
```

| flag | meaning |
|---|---|
| `--host`, `--port` | where the server is (env `LLAMACPP_TOP_HOST`, `LLAMACPP_TOP_PORT`) |
| `--key`, `--key-file` | bearer token (env `LLAMACPP_TOP_KEY`, `LLAMACPP_TOP_KEY_FILE`) |
| `-i`, `--interval` | refresh seconds (default 2) |
| `-n`, `--history` | sparkline history points (default 60) |
| `-W`, `--width` | force output width |
| `--once`, `--json` | snapshot mode, optionally as JSON |
| `--raw` | dump raw metrics and exit |
| `--frames N` | render N frames then exit (tests, screenshots) |
| `--no-color` | plain output (also honours `NO_COLOR`) |

When stdout is not a terminal the live view refuses to run — use `--once` (or
`--force`). This keeps it safe in cron and pipes.

## What it reads

| source | used for |
|---|---|
| `/v1/models` | loaded/unloaded state, per-model `context_length`, tags, **input modalities**, and each model's **effective launch arguments** |
| `/metrics?model=` | throughput counters, prompt-cache reuse, speculative-decode totals and per-position acceptance |
| `/slots?model=` | per-slot context occupancy, live decode counters, and the **sampling parameters actually in force** |
| `hwmon`/`sysfs` | GPU load, GTT/VRAM, clocks, power, temperature; CPU temperature; RAM; load average |
| `systemctl` | the server unit's uptime (optional; skipped if unavailable) |

## Notes and limitations

- **`--metrics` is required.** Without it the endpoint 404s and the panels will be empty.
- **GPU power is an averaged sensor.** On AMD it lags ~10-30 s behind a change in load,
  so a reading taken immediately after work stops is high. The dashboard polls
  continuously so it settles, but a `--once` snapshot right after a burst will overstate
  idle power. Measured on one box: 11-12.7 W read 5 s after load versus **6.4 W** once
  settled.
- **The metric counters advance on request completion**, so cumulative averages update
  in steps. The "right now" rate is therefore derived from per-slot decode counters
  instead, which do advance mid-generation.
- **GPU load on AMD** (`gpu_busy_percent`) reports 0% when idle and tracks fine under
  inference, but it is a graphics-pipe metric and can under-report some compute. Power
  and temperature are the more trustworthy load signals.
- **Hardware support is best-effort**: AMD via `amdgpu` sysfs, NVIDIA via `nvidia-smi`.
  Everything server-side is vendor-independent.
- Context accounting differs by architecture. On a hybrid model (linear-attention /
  SSM layers mixed with full attention) most layers have a *fixed-size* state that does
  not grow with context, so a large context costs far less memory than the layer count
  suggests.

## Licence

MIT — see [LICENSE](LICENSE).

`llamacpp-top` is an unofficial community tool. It is not affiliated with, endorsed by,
or part of the [llama.cpp](https://github.com/ggml-org/llama.cpp) project.
