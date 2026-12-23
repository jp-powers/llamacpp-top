#!/usr/bin/env python3
"""Tests for llamacpp-top.

Standard library only, and none of them need a running llama-server: the pure helpers
carry the logic worth protecting, because the derived rates and the log-age maths both
fail *silently* when they are wrong. The CLI tests drive the real program against a dead
port, which is enough to check that failure paths stay actionable.
"""

import importlib.util
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
MODULE = ROOT / "llamacpp_top.py"


def load():
    spec = importlib.util.spec_from_file_location("llamacpp_top", MODULE)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


lt = load()


def make_app(*extra):
    return lt.App(lt.build_parser().parse_args(["--port", "9999"] + list(extra)))


class TestFormatting(unittest.TestCase):
    def test_human_groups_thousands(self):
        self.assertEqual(lt.human(183517), "183,517")
        self.assertEqual(lt.human(0), "0")

    def test_human_never_raises(self):
        self.assertEqual(lt.human(None), "None")

    def test_gib(self):
        self.assertIn("1.0 GiB", lt.gib(1073741824))

    def test_gib_degrades_instead_of_raising(self):
        self.assertIn("GiB", lt.gib(None))

    def test_dur(self):
        self.assertEqual(lt.dur(0), "0m")
        self.assertEqual(lt.dur(3700), "1h 1m")
        self.assertEqual(lt.dur(90000), "1d 1h 0m")

    def test_dur_rejects_nonsense(self):
        self.assertEqual(lt.dur("nonsense"), "?")

    def test_bar_is_always_exactly_the_requested_width(self):
        for frac in (None, -1, 0, 0.5, 1, 2):
            self.assertEqual(len(lt.bar(frac, 18)), 18)

    def test_bar_emits_no_escapes_when_colour_is_off(self):
        pal = lt.Palette(False)
        self.assertNotIn("\033", lt.bar(0.5, 10, pal, pal.red))

    def test_spark(self):
        self.assertEqual(lt.spark([]), "")
        self.assertEqual(lt.spark([1, 1, 1]), "\u2581\u2581\u2581")   # flat: no divide by zero
        self.assertEqual(len(lt.spark([1, 2, 3, 4, 5], width=3)), 3)


class TestLogAge(unittest.TestCase):
    """The maths that stops a stale error from looking live."""

    def test_real_lines_from_a_live_server(self):
        # stamps and uptimes taken from the journal of a running server
        self.assertEqual(lt.log_age("31.17.256.878 W srv operator(): unauthorized", 32 * 60), 43)
        self.assertEqual(lt.log_age("24.39.658.408 I slot release: id 0", 34 * 60), 561)
        self.assertEqual(lt.fmt_age(561), "9m")

    def test_child_pid_prefix_is_handled(self):
        self.assertEqual(lt.log_age("[45589] 24.37.386.364 I slot print_timing", 34 * 60),
                         lt.log_age("24.37.386.364 I slot print_timing", 34 * 60))

    def test_no_stamp_is_unknown_not_zero(self):
        self.assertIsNone(lt.log_age("no timestamp here", 100))

    def test_unknown_uptime_is_unknown(self):
        self.assertIsNone(lt.log_age("31.17.256.878 I x", None))

    def test_never_negative(self):
        self.assertEqual(lt.log_age("60.00.000.000 I x", 10), 0)

    def test_fmt_age_units(self):
        self.assertEqual(lt.fmt_age(5), "5s")
        self.assertEqual(lt.fmt_age(59), "59s")
        self.assertEqual(lt.fmt_age(60), "1m")
        self.assertEqual(lt.fmt_age(3599), "59m")
        self.assertEqual(lt.fmt_age(3600), "1h")


class TestModelWeights(unittest.TestCase):
    def test_single_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "m.gguf")
            with open(p, "wb") as f:
                f.write(b"x" * 1234)
            self.assertEqual(lt.model_weights_bytes(p), 1234)

    def test_shards_are_summed(self):
        with tempfile.TemporaryDirectory() as d:
            for i in range(1, 4):
                with open(os.path.join(d, "m-%05d-of-%05d.gguf" % (i, 3)), "wb") as f:
                    f.write(b"x" * 100)
            self.assertEqual(lt.model_weights_bytes(os.path.join(d, "m-00001-of-00003.gguf")), 300)

    def test_missing_is_none_not_an_exception(self):
        self.assertIsNone(lt.model_weights_bytes(None))
        self.assertIsNone(lt.model_weights_bytes("/nonexistent/x.gguf"))
        self.assertIsNone(lt.model_weights_bytes("/nonexistent/m-00001-of-00003.gguf"))


class TestSlotShape(unittest.TestCase):
    """next_token is an ARRAY in llama.cpp; guessing wrong silently kills every rate."""

    def test_list(self):
        self.assertEqual(lt.slot_next_token({"next_token": [{"n_decoded": 7}]}), {"n_decoded": 7})

    def test_dict(self):
        self.assertEqual(lt.slot_next_token({"next_token": {"n_decoded": 7}}), {"n_decoded": 7})

    def test_null_missing_and_empty(self):
        self.assertEqual(lt.slot_next_token({"next_token": None}), {})
        self.assertEqual(lt.slot_next_token({"next_token": []}), {})
        self.assertEqual(lt.slot_next_token({}), {})


class TestPrometheus(unittest.TestCase):
    SAMPLE = (
        "# HELP llamacpp:requests_processing current\n"
        "# TYPE llamacpp:requests_processing gauge\n"
        "llamacpp:requests_processing 3\n"
        "llamacpp:tokens_predicted_total 42\n"
        'llamacpp:spec_decode_num_accepted_tokens_per_pos_total{position="0"} 100\n'
        'llamacpp:spec_decode_num_accepted_tokens_per_pos_total{position="1"} 50\n'
    )

    def test_scalars(self):
        scalars, _ = lt.parse_prometheus(self.SAMPLE)
        self.assertEqual(scalars["requests_processing"], 3.0)
        self.assertEqual(scalars["tokens_predicted_total"], 42.0)

    def test_labelled_series(self):
        _, series = lt.parse_prometheus(self.SAMPLE)
        key = ("spec_decode_num_accepted_tokens_per_pos_total", frozenset({("position", "0")}))
        self.assertEqual(series[key], 100.0)

    def test_empty_input(self):
        self.assertEqual(lt.parse_prometheus(""), ({}, {}))


class TestKeyDiscovery(unittest.TestCase):
    def test_explicit_key_wins(self):
        self.assertEqual(lt.discover_key("abc", None), ("abc", "--key"))

    def test_key_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "key")
            with open(p, "w") as f:
                f.write("secret123\n")
            self.assertEqual(lt.discover_key(None, p), ("secret123", p))

    def test_only_the_first_token_of_the_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "key")
            with open(p, "w") as f:
                f.write("secret123\n# trailing comment\n")
            self.assertEqual(lt.discover_key(None, p)[0], "secret123")

    def test_a_box_with_no_key_is_not_an_error(self):
        saved = lt.KEY_CANDIDATES
        try:
            setattr(lt, "KEY_CANDIDATES", ["/nonexistent/definitely-not-here"])
            self.assertEqual(lt.discover_key(None, None), (None, None))
        finally:
            setattr(lt, "KEY_CANDIDATES", saved)


class TestErrorClassification(unittest.TestCase):
    """A 401 is an authentication problem and must never be called 'unreachable'."""

    def setUp(self):
        self.app = make_app()

    def test_401_says_authentication_and_how_to_fix_it(self):
        msg, hint = self.app._explain(lt.ServerError("HTTP 401 from /v1/models", code=401))
        self.assertIn("authentication failed", msg)
        self.assertNotIn("unreachable", msg)
        self.assertIn("--key-file", hint)

    def test_403_is_also_authentication(self):
        self.assertIn("authentication", self.app._explain(lt.ServerError("x", code=403))[0])

    def test_404_is_not_authentication(self):
        self.assertIn("404", self.app._explain(lt.ServerError("HTTP 404", code=404))[0])

    def test_timeout_is_reported_as_a_timeout(self):
        self.assertIn("timed out", self.app._explain(lt.ServerError("URLError: timed out"))[0])

    def test_refused_connection_is_the_unreachable_case(self):
        msg, hint = self.app._explain(lt.ServerError("URLError: [Errno 111] Connection refused"))
        self.assertIn("cannot reach", msg)
        self.assertIn("systemctl", hint)

    def test_status_code_survives_the_wrap(self):
        self.assertEqual(lt.ServerError("x", code=401).code, 401)
        self.assertIsNone(lt.ServerError("x").code)


class TestCli(unittest.TestCase):
    def test_defaults(self):
        a = lt.build_parser().parse_args([])
        self.assertEqual(a.port, 8080)
        self.assertEqual(a.unit, "llama-server")
        self.assertEqual(a.log_lines, 6)
        self.assertEqual(a.frames, 0)
        self.assertFalse(a.once)
        self.assertFalse(a.no_log)

    def test_version_and_help_exit_zero(self):
        for flag in ("--version", "--help"):
            with self.assertRaises(SystemExit) as cm:
                lt.build_parser().parse_args([flag])
            self.assertEqual(cm.exception.code, 0)


class TestCliSmoke(unittest.TestCase):
    """Drive the real program. Port 9 is the discard port: nothing listens there."""

    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(MODULE)] + list(args),
                              capture_output=True, text=True, timeout=60)

    def test_help(self):
        r = self.run_cli("--help")
        self.assertEqual(r.returncode, 0)
        self.assertIn("--once", r.stdout)

    def test_refuses_to_stream_into_a_pipe(self):
        r = self.run_cli()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--once", r.stdout + r.stderr)

    def test_dead_port_gives_an_actionable_message(self):
        r = self.run_cli("--once", "--port", "9", "--width", "80", "--no-color", "--no-log")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("cannot reach", r.stdout)
        self.assertIn("systemctl", r.stdout)


class TestNeverOrdersALoad(unittest.TestCase):
    """A read-only monitor must never name a model that is not already loaded.

    In router mode /metrics?model=<id> and /slots?model=<id> make llama-server LOAD
    that model, so naming an idle one evicts whatever is resident (routers commonly
    run --models-max 1). Falling back to the first entry of /v1/models did exactly
    that: the list is alphabetical, so the monitor ordered a load of an unrelated
    model every time it caught the server mid-swap. These tests keep it from coming
    back.
    """

    def _server(self, models):
        """A Server with a supplied model list and no HTTP involved."""
        srv = lt.Server("127.0.0.1", 9, None)
        srv.models = lambda: models
        return srv

    @staticmethod
    def _m(mid, status):
        return {"id": mid, "status": {"value": status}}

    def test_active_model_is_none_when_nothing_is_loaded(self):
        srv = self._server([self._m("gpt-oss-120b-mxfp4", "unloaded"),
                            self._m("qwen3.6-35b-a3b-q8", "unloaded")])
        self.assertIsNone(srv.active_model())

    def test_active_model_is_none_for_an_empty_list(self):
        self.assertIsNone(self._server([]).active_model())

    def test_active_model_returns_the_loaded_one(self):
        srv = self._server([self._m("gpt-oss-120b-mxfp4", "unloaded"),
                            self._m("qwen3.6-35b-a3b-q8", "loaded")])
        self.assertEqual(srv.active_model()["id"], "qwen3.6-35b-a3b-q8")

    def test_poll_names_no_model_when_nothing_is_loaded(self):
        """The load-order itself: poll() must not pass an id to metrics/slots."""
        app = make_app("--no-log")
        named = []

        class Fake:
            def models(self):
                return [TestNeverOrdersALoad._m("gpt-oss-120b-mxfp4", "unloaded")]

            def metrics(self, model=None, raw=False):
                named.append(model)
                return ""

            def slots(self, model=None):
                named.append(model)
                return []

        app.srv = Fake()
        out = app.poll()
        self.assertIsNone(out["active"])
        self.assertEqual([m for m in named if m], [],
                         "poll() must never name a model that is not already loaded")

    def test_the_fallback_is_gone_from_the_source(self):
        """Static guard, so the fallback cannot return in another form.

        The comments explaining the fix deliberately name ms[0], so this checks the
        code shapes rather than the bare token.
        """
        src = MODULE.read_text()
        self.assertNotIn("return ms[0] if ms else None", src)
        self.assertNotIn("(ms[0] if ms else None)", src)


class TestSlotContextAccounting(unittest.TestCase):
    """The slots panel must show how full a slot IS, not how full it would be.

    n_prompt_tokens is published as prompt.tokens.size() -- the slot's whole
    sequence, generation included. Adding next_token.n_decoded on top of it
    double counts the generation, which is how a slot came to read 269,954 /
    262,144 on a 256K window. Every figure below was captured live from
    llama.cpp b12981 on the A9 on 2026-12-07, so these are regressions against
    the real server rather than synthetic cases.
    """

    @staticmethod
    def _slot(prompt_tokens, n_ctx=262144, decoded=None, processed=None, processing=True):
        s = {"id": 2, "n_ctx": n_ctx, "n_prompt_tokens": prompt_tokens,
             "n_prompt_tokens_processed": processed or 0, "is_processing": processing}
        # next_token arrives as a LIST holding one dict from the real server.
        s["next_token"] = [{"n_decoded": decoded}] if decoded is not None else []
        return s

    def test_the_generated_tokens_are_already_included(self):
        """255,236 at n_decoded 679 was prompt 254,557 + 679 -- not 255,236 + 679."""
        s = self._slot(255236, decoded=679, processed=254558)
        self.assertEqual(lt.slot_context_used(s), 255236)
        self.assertLess(lt.slot_context_used(s) / s["n_ctx"], 1.0)

    def test_the_second_live_sample(self):
        s = self._slot(255859, decoded=1299, processed=254558)
        self.assertEqual(lt.slot_context_used(s), 255859)
        self.assertEqual(lt.slot_context_used(s) - 1299, 254560)

    def test_the_truncation_point_is_not_over_100_percent(self):
        """The last live sample before release. The old sum rendered it as 103%."""
        during = self._slot(262101, decoded=7541, processed=254558)
        self.assertLessEqual(lt.slot_context_used(during), during["n_ctx"])
        self.assertLess((262101 + 7541) / during["n_ctx"], 2.0)  # what the old code did

    def test_release_value_is_capped_one_below_n_ctx(self):
        """The server truncates at n_ctx - 1; an idle slot keeps that total."""
        s = self._slot(262143, decoded=None, processing=False)
        self.assertEqual(lt.slot_context_used(s), s["n_ctx"] - 1)

    def test_an_idle_slot_keeps_the_last_turns_total(self):
        s = self._slot(151709, decoded=None, processing=False)
        self.assertEqual(lt.slot_context_used(s), 151709)

    def test_every_shape_of_next_token_is_tolerated(self):
        for nt in ([], None, {}, [None], [{"n_decoded": 5}], {"n_decoded": 5}):
            s = self._slot(1000)
            s["next_token"] = nt
            self.assertEqual(lt.slot_context_used(s), 1000)

    def test_phase_is_gen_once_tokens_are_decoded(self):
        self.assertEqual(lt.slot_phase(self._slot(760, decoded=724, processed=21)), "gen")

    def test_phase_is_prefill_before_any_token_is_decoded(self):
        self.assertEqual(lt.slot_phase(self._slot(254558, decoded=0, processed=254558)), "prefill")

    def test_a_cached_prompt_is_still_labelled_gen(self):
        """n_prompt_tokens_processed counts only freshly processed tokens, so it
        read 21 against a 760-token prompt that had generated 724. Comparing it
        with n_prompt_tokens called that 'prefill'."""
        s = self._slot(760, decoded=724, processed=21)
        self.assertLess(s["n_prompt_tokens_processed"], s["n_prompt_tokens"])
        self.assertEqual(lt.slot_phase(s), "gen")

    def test_the_double_count_is_gone_from_the_source(self):
        """Static guard: the sum cannot come back in either shape."""
        src = MODULE.read_text()
        self.assertNotIn('n_prompt_tokens") or 0) + ', src)
        self.assertNotIn('(nt.get("n_decoded", 0) or 0)', src)


class TestSmallTerminals(unittest.TestCase):
    """A terminal shorter than the frame must not leave you at the bottom of it.

    The live loop wrote the whole frame after \\033[H\\033[2J, so a frame taller
    than the terminal scrolled the screen: the top went off and what you were left
    looking at was the bottom, with no way back up. htop anchors at the top and
    lets you scroll down, so these cover the arithmetic that does that.
    """

    L = [str(i) for i in range(50)]

    # --- viewport

    def test_a_frame_that_fits_is_shown_whole(self):
        vis, off, above, below = lt.viewport(self.L[:10], 24, 0)
        self.assertEqual(vis, self.L[:10])
        self.assertEqual((off, above, below), (0, 0, 0))

    def test_the_top_is_shown_first(self):
        vis, off, above, below = lt.viewport(self.L, 10, 0)
        self.assertEqual(vis, self.L[:10])
        self.assertEqual((off, above, below), (0, 0, 40))

    def test_scrolling_down_moves_the_window(self):
        vis, off, above, below = lt.viewport(self.L, 10, 5)
        self.assertEqual(vis, self.L[5:15])
        self.assertEqual((above, below), (5, 35))

    def test_scrolling_past_the_end_clamps(self):
        vis, off, above, below = lt.viewport(self.L, 10, 999)
        self.assertEqual(off, 40)
        self.assertEqual(vis, self.L[40:50])
        self.assertEqual(below, 0)

    def test_scrolling_above_the_top_clamps(self):
        vis, off, above, _ = lt.viewport(self.L, 10, -7)
        self.assertEqual((off, above), (0, 0))
        self.assertEqual(vis, self.L[:10])

    def test_a_none_offset_is_the_top(self):
        self.assertEqual(lt.viewport(self.L, 10, None)[1], 0)

    def test_a_degenerate_height_shows_everything(self):
        for h in (0, -3):
            vis, off, _, _ = lt.viewport(self.L, h, 5)
            self.assertEqual(vis, self.L)
            self.assertEqual(off, 0)

    def test_every_line_is_reachable_by_scrolling(self):
        seen, off = set(), 0
        while True:
            vis, off, _, below = lt.viewport(self.L, 10, off)
            seen.update(vis)
            if not below:
                break
            off += 1
        self.assertEqual(len(seen), len(self.L))

    # --- frame_width

    def test_a_wide_terminal_keeps_the_floor_and_the_cap(self):
        self.assertEqual(lt.frame_width(200), 160)

    def test_a_narrow_terminal_is_never_exceeded(self):
        """Wider than the terminal means wrapping, and a wrapped line costs an
        extra ROW -- which makes a short terminal worse, not better."""
        for cols in (20, 40, 60, 71):
            self.assertLessEqual(lt.frame_width(cols), cols)

    def test_a_requested_width_is_capped_at_the_terminal(self):
        self.assertLessEqual(lt.frame_width(50, requested=120), 50)

    def test_a_requested_width_still_meets_the_floor_when_there_is_room(self):
        self.assertEqual(lt.frame_width(200, requested=80), 80)

    def test_the_ordinary_case(self):
        self.assertEqual(lt.frame_width(100), 100)

    # --- scroll_delta (the key map)

    def test_scroll_keys(self):
        self.assertEqual(lt.scroll_delta("j", 10), 1)
        self.assertEqual(lt.scroll_delta("\033[B", 10), 1)
        self.assertEqual(lt.scroll_delta("k", 10), -1)
        self.assertEqual(lt.scroll_delta("\033[A", 10), -1)
        self.assertEqual(lt.scroll_delta(" ", 10), 10)
        self.assertEqual(lt.scroll_delta("\033[6~", 10), 10)
        self.assertEqual(lt.scroll_delta("b", 10), -10)
        self.assertEqual(lt.scroll_delta("\033[5~", 10), -10)
        self.assertEqual(lt.scroll_delta("g", 10), "top")
        self.assertEqual(lt.scroll_delta("G", 10), "bottom")

    def test_other_keys_do_not_scroll(self):
        for k in ("q", "p", "r", "x", None, "\033"):
            self.assertIsNone(lt.scroll_delta(k, 10))


class TestMultiModel(unittest.TestCase):
    """A router can hold SEVERAL models at once (--models-max N), each with its OWN
    slots. Reporting only the first one hid the second model and all of its slots,
    which is exactly what a two-model box looked like. These tests pin the
    multi-model collection, the per-model rates, and the fact that each resident
    model is queried (and no unloaded model ever is).
    """

    MODELS = [
        {"id": "small", "status": {"value": "loaded",
                                   "args": ["--ctx-size", "524288", "--parallel", "2"]}},
        {"id": "big", "status": {"value": "loaded",
                                 "args": ["--ctx-size", "1048576", "--parallel", "2",
                                          "--spec-type", "draft-mtp"]}},
        {"id": "idle", "status": {"value": "unloaded"}},
    ]
    SLOTS = {
        "small": [{"id": 0, "n_ctx": 262144, "n_prompt_tokens": 100, "is_processing": False,
                   "next_token": []}],
        "big": [{"id": 0, "n_ctx": 524288, "n_prompt_tokens": 200, "is_processing": True,
                 "next_token": [{"n_decoded": 5}]}],
    }
    METRICS = {
        "small": "llamacpp:tokens_predicted_total 10\nllamacpp:tokens_predicted_seconds_total 1\n",
        "big": ("llamacpp:spec_decode_num_draft_tokens_total 100\n"
                "llamacpp:spec_decode_num_accepted_tokens_total 80\n"
                "llamacpp:spec_decode_num_drafts_total 50\n"),
    }

    class Fake:
        def __init__(self, models, slots, metrics):
            self._m, self._s, self._x = models, slots, metrics
            self.named = []

        def models(self):
            return self._m

        def metrics(self, model=None):
            self.named.append(("metrics", model))
            return self._x.get(model, "")

        def slots(self, model=None):
            self.named.append(("slots", model))
            return self._s.get(model, [])

    def _app(self, *extra):
        app = make_app("--no-log", *extra)
        app.srv = self.Fake(self.MODELS, self.SLOTS, self.METRICS)
        return app

    def test_both_resident_models_are_collected(self):
        out = self._app().poll()
        self.assertEqual([m["id"] for m in out["resident"]], ["small", "big"])

    def test_each_resident_model_has_its_own_slots(self):
        out = self._app().poll()
        by_id = {m["id"]: m for m in out["resident"]}
        self.assertEqual(by_id["small"]["slots"][0]["n_ctx"], 262144)
        self.assertEqual(by_id["big"]["slots"][0]["n_ctx"], 524288)

    def test_every_resident_model_is_queried_and_no_unloaded_one_is(self):
        """Naming an idle model orders a LOAD, so 'idle' must never be asked for."""
        app = self._app()
        app.poll()
        named = set(app.srv.named)
        self.assertIn(("metrics", "small"), named)
        self.assertIn(("slots", "small"), named)
        self.assertIn(("metrics", "big"), named)
        self.assertIn(("slots", "big"), named)
        self.assertEqual([m for _, m in named if m == "idle"], [])

    def test_single_model_compat_keys_point_at_the_first_resident(self):
        out = self._app().poll()
        self.assertEqual(out["active"]["id"], "small")
        self.assertEqual(out["slots"][0]["n_ctx"], 262144)   # the first resident's slots

    def test_rates_are_computed_per_model(self):
        app = self._app()
        app.rates(app.poll())            # prime self.prev
        out = app.poll()
        app.prev["resident"][1]["scalars"]["tokens_predicted_total"] = 5   # big advanced
        r = app.rates(out)
        self.assertIn("small", r["per_model"])
        self.assertIn("big", r["per_model"])

    def test_loaded_models_lists_every_resident(self):
        srv = lt.Server("127.0.0.1", 9, None)
        srv.models = lambda: self.MODELS
        self.assertEqual([m["id"] for m in srv.loaded_models()], ["small", "big"])

    def test_render_names_every_resident_model_and_its_slots(self):
        app = self._app()
        out = app.poll()
        text = app.render(out, app.rates(out))
        self.assertIn("Models (2 resident)", text)
        self.assertIn("small", text)
        self.assertIn("big", text)
        # One Slots panel PER resident model, tagged with the model id.
        self.assertIn("Slots - small", text)
        self.assertIn("Slots - big", text)
        # ...and the unloaded preset is shown but never drawn a panel.
        self.assertNotIn("Slots - idle", text)

    def test_a_single_resident_model_keeps_the_plain_titles(self):
        app = self._app("--model", "small")
        out = app.poll()
        text = app.render(out, app.rates(out))
        self.assertIn("Slots", text)
        self.assertNotIn("Slots - small", text)      # no tag when only one model
        self.assertNotIn("Models (2 resident)", text)

    def test_unloaded_model_filter_refuses_instead_of_loading(self):
        app = self._app("--model", "idle")
        out = app.poll()
        self.assertIn("not resident", out["error"])
        self.assertEqual([m for _, m in app.srv.named if m], [],
                         "an unloaded --model must not be named to metrics/slots")

    def test_hints_are_tagged_with_the_model_they_are_about(self):
        out = self._app().poll()
        # force big's slot over 90% of its window
        for m in out["resident"]:
            if m["id"] == "big":
                m["slots"][0]["n_prompt_tokens"] = int(0.95 * m["slots"][0]["n_ctx"])
        hints = lt.App.hints(out, {"per_model": {}})
        joined = " ".join(msg for _, msg in hints)
        self.assertIn("big: ", joined)
        self.assertNotIn("small: ", joined)


class TestSpecBreakdownTakesOneModel(unittest.TestCase):
    """spec_breakdown now takes scalars+series of ONE model, so it works per model."""

    def test_with_scalars_and_series(self):
        scalars = {"spec_decode_num_draft_tokens_total": 100,
                   "spec_decode_num_accepted_tokens_total": 80,
                   "spec_decode_num_drafts_total": 50}
        series = {("spec_decode_num_accepted_tokens_per_pos_total",
                   frozenset({("position", "0")})): 40}
        spec = lt.App.spec_breakdown(scalars, series)
        self.assertEqual(spec["overall_pct"], 80.0)
        self.assertEqual(spec["per_pos"], [(0, 80.0)])

    def test_scalars_only_is_valid(self):
        spec = lt.App.spec_breakdown({"spec_decode_num_draft_tokens_total": 0})
        self.assertIsNone(spec["overall_pct"])

    def test_empty_is_none_not_an_exception(self):
        self.assertIsNone(lt.App.spec_breakdown({}, {})["overall_pct"])

    def test_draft_depth_gives_the_real_ceiling(self):
        """The ceiling comes from the child's own --spec-draft-n-max, not a constant. A
        round can yield depth+1, because the target model contributes its own token."""
        scalars = {"spec_decode_num_draft_tokens_total": 100,
                   "spec_decode_num_accepted_tokens_total": 80,
                   "spec_decode_num_drafts_total": 50}
        self.assertEqual(lt.App.spec_breakdown(scalars, {}, 3)["ceiling"], 4)
        self.assertEqual(lt.App.spec_breakdown(scalars, {}, 2)["ceiling"], 3)
        self.assertEqual(lt.App.spec_breakdown(scalars, {}, 1)["ceiling"], 2)

    def test_no_reported_depth_is_no_ceiling_rather_than_a_guess(self):
        """A server that does not report a depth must not have one invented for it."""
        spec = lt.App.spec_breakdown({}, {}, None)
        self.assertIsNone(spec["draft_depth"])
        self.assertIsNone(spec["ceiling"])


class TestMouse(unittest.TestCase):
    """The SGR (1006) mouse encoding -- easy to get subtly wrong, so it is pinned."""

    def test_wheel_down_and_up(self):
        self.assertEqual(lt.parse_mouse("\033[<65;12;4M"), ("wheeldown", 12, 4))
        self.assertEqual(lt.parse_mouse("\033[<64;12;4M"), ("wheelup", 12, 4))

    def test_wheel_horizontal(self):
        self.assertEqual(lt.parse_mouse("\033[<66;1;1M")[0], "wheelleft")
        self.assertEqual(lt.parse_mouse("\033[<67;1;1M")[0], "wheelright")

    def test_button_press_and_release(self):
        self.assertEqual(lt.parse_mouse("\033[<0;5;5M"), ("press", 5, 5))
        self.assertEqual(lt.parse_mouse("\033[<0;5;5m"), ("release", 5, 5))

    def test_modifiers_do_not_confuse_the_wheel(self):
        # shift(4) / alt(8) / ctrl(16) are OR-ed into the button code
        self.assertEqual(lt.parse_mouse("\033[<68;1;1M")[0], "wheelup")      # 64 | 4
        self.assertEqual(lt.parse_mouse("\033[<81;1;1M")[0], "wheeldown")    # 65 | 16

    def test_non_mouse_sequences_are_none(self):
        for s in ("\033[A", "\033[5~", "q", "", None, "\033[<not;a;mouse>"):
            self.assertIsNone(lt.parse_mouse(s))

    def test_wheel_scrolls_three_rows(self):
        self.assertEqual(lt.scroll_delta_mouse("wheelup"), -3)
        self.assertEqual(lt.scroll_delta_mouse("wheeldown"), 3)
        self.assertIsNone(lt.scroll_delta_mouse("press"))
        self.assertIsNone(lt.scroll_delta_mouse(None))


class TestFixedFrame(unittest.TestCase):
    """render_parts splits the frame so ONLY the body scrolls (htop-style)."""

    @staticmethod
    def _app():
        app = TestMultiModel()._app()
        return app

    def _parts(self):
        app = self._app()
        snap = app.poll()
        return app, snap, app.render_parts(snap, app.rates(snap))

    def test_three_parts_each_a_list(self):
        _, _, (H, B, F) = self._parts()
        self.assertIsInstance(H, list)
        self.assertIsInstance(B, list)
        self.assertIsInstance(F, list)

    def test_header_holds_the_title_and_the_models_summary(self):
        _, _, (H, B, F) = self._parts()
        self.assertTrue(H[0].startswith("llamacpp-top"))
        self.assertIn("Models", "\n".join(H))
        # the summary must NOT be in the scrolling body, or it would scroll away
        self.assertNotIn("Models (2 resident)", "\n".join(B))

    def test_body_holds_the_scrolling_panels(self):
        _, _, (H, B, F) = self._parts()
        self.assertTrue(any("Slots" in ln for ln in B))
        self.assertTrue(any("Hardware" in ln for ln in B))

    def test_footer_holds_the_key_hints(self):
        _, _, (H, B, F) = self._parts()
        self.assertTrue(any("q quit" in ln for ln in F))

    def test_render_lines_is_header_plus_body_plus_footer(self):
        app, snap, (H, B, F) = self._parts()
        rates = app.rates(snap)
        self.assertEqual(app.render_lines(snap, rates), H + B + F)


if __name__ == "__main__":
    unittest.main(verbosity=2)
