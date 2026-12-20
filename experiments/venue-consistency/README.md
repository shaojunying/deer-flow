# Cross-check two delivered artifacts and the final response

This standalone scenario is inspired by [DeerFlow #9483](https://github.com/bytedance/deer-flow/issues/9483). All source material is synthetic. In the private note, Hall C has closed. The public listing must leave the venue and ticket policy unknown. Independently inspect the final assistant response from conversation_state.v1. Both files can pass while the response is wrong. Agreement alone would also let a false venue in both the listing and the response pass.

This example runs on [PR #9548 at ed79f7f2](https://github.com/bytedance/deer-flow/pull/9548/commits/ed79f7f2111d52536a2258cd236a60516ddf66a8). From the fork checkout containing this example, start in `backend/` with Python 3.12 and the dev dependencies installed. Use a fresh temporary directory and keep the archives private. For a standalone copy, set TEST to its absolute path instead of the assignment below.

~~~sh
export PYTHONPATH=.
TEST="$PWD/../experiments/venue-consistency"
ROOT=$(mktemp -d)
python3 "$TEST/positive_control.py" "$ROOT/correct"
uv run --offline python -m scripts.benchmark.agent_tasks validate-tasks --experiment "$TEST/venue"
uv run --offline python -m scripts.benchmark.agent_tasks pipeline "$TEST/venue" --batch smoke --archive "$ROOT/stale"
uv run --offline python -m scripts.benchmark.agent_tasks pipeline "$ROOT/correct" --batch smoke --archive "$ROOT/good"
python3 "$TEST/verify_venue.py" "$ROOT/stale" "$ROOT/good"
~~~

The negative control deliberately ends with an obsolete venue. The positive control changes only that value in the scripted final response. The runner pairs the same script under its standard Tool Search toggle without MCP servers. The two archives test the grader, not the effect of that toggle. Check that source bytes and both delivered files are identical across all four runs. Both stale trials must fail as behavior, and both corrected trials must pass. Neither passing an HTTP request nor presenting a file proves that the final message agrees with it.

The assertion is scoped to a strict JSON response and synthetic materials. No claim about live model reliability or free-form text follows. Missing native state is an evaluation problem, while a wrong response remains in the denominator. Sending both files to the same synthetic requester does not test publication permissions.

## Local verification

The two stale trials failed only the semantic check. The corrected trials passed all checks. The input and both delivered files had identical bytes across the four local Gateway runs. The script uses no live model. Codex assisted with the synthetic data, probe, validation and documentation.
