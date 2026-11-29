# llamacpp-top

A `top`-style terminal dashboard for **llama.cpp** servers — single-model and
**router mode**. One file, standard library only, **no web server and no extra port**:
it reads the server's own HTTP API plus the host's `sysfs`/`hwmon` and draws in your
terminal.

```
llamacpp-top 0.1.0                                      llama.cpp b12633  ·  service up 22m  ·  15:05:09
────────────────────────────────────────────────────────────────────────────────────────────────────────
  model   qwen3.6-35b-a3b-q8  [loaded]  arch in TEXT IMAGE VIDEO  ctx 262,144  VISION SPEC:mtp
  other   gpt-oss-120b-mxfp4 (unloaded)  gpt-oss-20b-q4 (unloaded)  inkling-2-mini-ud-q4 (unloaded)

┌─ Slots ──────────────────────────────────────────────────────────────────────────────────────────────┐
│  slot 0  BUSY prefill ░░░░░░░░░░░░░░      879/262,144                                                │
│  slot 1  BUSY prefill ░░░░░░░░░░░░░░      879/262,144                                                │
│  slot 2  idle         ░░░░░░░░░░░░░░    1,243/262,144                                                │
│  slot 3  BUSY prefill ░░░░░░░░░░░░░░      891/262,144                                                │
│  slot 0 sampling: temp 0.00  top_p 0.95  top_k 20  min_p 0.00  repeat 1.00  max 1500  spec on        │
│  3 running, 0 queued                                                                                 │
└──────────────────────────────────────────────────────────────────────────────────────────────────────┘

┌─ Throughput ─────────────────────────────────────────────────────────────────────────────────────────┐
│  prompt           1,515 tok  @     173 tok/s avg                                                     │
│  cache                0 tok    0.0% of prompt tokens served from cache                               │
│  generated       29,165 tok  @    26.9 tok/s avg                                                     │
│  longest          1,243 tok                                                                          │
│  right now 61.0 tok/s      ▃▁▄█▄▂▁▂▄▁▃▄▄ live, from slot decode counters                             │
└──────────────────────────────────────────────────────────────────────────────────────────────────────┘

┌─ Speculative decoding ───────────────────────────────────────────────────────────────────────────────┐
│  accepted   71.2%  17,103/24,036 draft tokens  (12,024 steps)                                        │
│  rate      1.42 accepted tokens per draft round  (a draft of 2 can yield at most 3)                  │
│  KV cache  K f16 / V f16   (full precision)                                                          │
│  by draft position: pos0  82.6%   pos1  59.6%                                                        │
│  the last position is 23 points below the first - that gap is what a deeper draft has to earn back   │
└──────────────────────────────────────────────────────────────────────────────────────────────────────┘

┌─ Hardware ───────────────────────────────────────────────────────────────────────────────────────────┐
│  GPU   Radeon 8060S Graphics (RADV STRIX_HALO)                                                       │
│  load  █████████████████░  95%                                                                       │
│  GTT   █████████░░░░░░░░░ 62.5 GiB / 120.0 GiB                                                       │
│  split 36.4 GiB weights  ·  26.0 GiB KV + buffers  ·  57.5 GiB free                                  │
│  pwr   81.0 W  ·  51°C  ·  2900 MHz  ·  mem 937 MHz                                                  │
│  CPU   50°C   load 0.62                                                                              │
│  RAM   ██████████░░░░░░░░ 69.8 GiB / 124.9 GiB                                                       │
└──────────────────────────────────────────────────────────────────────────────────────────────────────┘

┌─ Log (llama-server, last 6) ─────────────────────────────────────────────────────────────────────────┐
│  [45589] 21.07.933.486 I slot print_timing: id  0 | task 3949 | n_gen =    272, tg =  19.61 t/s, tg_3│
│  [45589] 21.10.963.423 I slot print_timing: id  0 | task 3949 | n_gen =    332, tg =  19.64 t/s, tg_3│
└──────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

## Features

- **Slots** — per-slot context fill, and the **phase** (idle / prefill / generating), plus the
  sampling parameters actually in force and whether speculation is on for that request
- **Throughput** — prompt and generation averages, prompt-cache reuse, longest sequence,
  and a **live rate with a sparkline** derived from per-slot decode counters
- **Speculative decoding** — overall acceptance, **accepted tokens per draft round**, the
  **KV cache quantisation in force**, and **acceptance broken down by draft position**
- **Hardware** — GPU load, GTT/VRAM, clocks, power, temperature, CPU temperature, RAM, and
  a **memory split** (weights vs KV + buffers vs free)
- **Log** — the server's journal tail, severity-coloured, with **the age of every line**
  and anything older than two minutes dimmed, so a stale error cannot masquerade as a
  live one
- **Events** — model load/unload transitions as the router swaps models
- **Hints** — short, actionable nudges (acceptance near the break-even point, memory close
  to the ceiling, a slot near its context limit, requests queued)
- **Keyboard** — `p` pause, `r` reset history, `q` quit
- **Scriptable** — `--once`, `--json`, `--raw`, `--frames`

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
./llamacpp-top.py
```

If your server needs an API key and it sits in a conventional place, it is found
automatically — no flag, and usually no `sudo`.

Or clone and symlink it onto your PATH:

```sh
git clone https://github.com/lawrencesystems/llamacpp-top.git
sudo install -m 755 llamacpp-top/llamacpp-top.py /usr/local/bin/llamacpp-top
```

Requires Python 3.8+ and a llama-server started with **`--metrics`**.

### The API key

Looked for in this order, first hit wins:

1. `--key` (literal value)
2. `--key-file` (any path)
3. `$LLAMACPP_TOP_KEY`, then `$LLAMACPP_TOP_KEY_FILE`
4. `/etc/llama/api-key`
5. `~/.config/llamacpp-top/key`
6. `~/.config/llama/api-key`
7. `~/.llama/api-key`

The path it used is shown in the footer, so a discovered key is never a mystery. A
server with no auth needs no key at all. A `401` is reported as an authentication
problem with the fix, not as an unreachable server.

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
| `--unit NAME` | systemd unit to tail for the log panel (default `llama-server`) |
| `--log-lines N` | log lines to show (default 6) |
| `--no-log` | hide the log panel |
| `--no-color` | plain output (also honours `NO_COLOR`) |

While running: **`p`** pause/resume, **`r`** reset history, **`q`** quit (Ctrl+C also works).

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

## Prior art and credits

Built after looking at what already exists, and deliberately borrowing the good ideas.
If you want a different take on the same problem, these are worth your time:

| idea | borrowed from |
|---|---|
| per-slot phase (idle / prefill / generating) | [pjl3dm/llama-top](https://github.com/pjl3dm/llama-top) |
| accepted tokens per draft round | [pjl3dm/llama-top](https://github.com/pjl3dm/llama-top) |
| showing the KV cache quantisation in force | [pjl3dm/llama-top](https://github.com/pjl3dm/llama-top) |
| server log tail inside the dashboard | [pjl3dm/llama-top](https://github.com/pjl3dm/llama-top), [TobiaszJ/llama-top](https://github.com/TobiaszJ/llama-top) |
| keyboard controls (pause, reset) | [TobiaszJ/llama-top](https://github.com/TobiaszJ/llama-top) |
| memory composition (weights vs KV vs free) | [gradash/llama-server-dashboard](https://github.com/gradash/llama-server-dashboard) |
| live per-slot sampling parameters | [zerollama-dashboard](https://github.com/jungrok5/zerollama-dashboard) |
| showing each model's effective launch arguments | [zerollama-dashboard](https://github.com/jungrok5/zerollama-dashboard) |
| prescriptive tuning hints | [zerollama-dashboard](https://github.com/jungrok5/zerollama-dashboard) |
| per-model throughput lanes | [lsmtop](https://github.com/chrismarentette/lsmtop), [llm-tps](https://github.com/sjanzon/llm-tps) |

What this adds beyond them: **router mode as the primary case** (`?model=` on `/metrics`
and `/slots`), **per-draft-position acceptance**, vendor-agnostic hardware with a
unified-memory (`GTT`) focus, and `--once` / `--json` / `--raw` / `--frames` so it can be
scripted and tested.

## Licence

MIT — see [LICENSE](LICENSE).

`llamacpp-top` is an unofficial community tool. It is not affiliated with, endorsed by,
or part of the [llama.cpp](https://github.com/ggml-org/llama.cpp) project.
