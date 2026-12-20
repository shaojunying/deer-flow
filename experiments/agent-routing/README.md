# Agent routing and execution evidence

These local fixtures target [DeerFlow #9052](https://github.com/bytedance/deer-flow/issues/9052) and the [Agent Tasks proposal](https://github.com/bytedance/deer-flow/pull/9548). They use no external model services. The upstream tree stays unchanged. Pin the experiment to commit ed79f7f2111d52536a2258cd236a60516ddf66a8. Paths below assume a Linux checkout with Python 3.12 and the backend dev environment from uv sync --locked --group dev.

The client computes the choice, explicitly supplies assistant_id to the local Gateway and observes the effective role in the model input. The current Agent Tasks driver pins lead_agent. This example adds no selector to the host. Codex assisted with synthetic data, implementation and testing.

## Reproduce

From the root of this branch, install the backend development environment in advance. The two synthetic policies, a vocabulary ablation and the tests need only the Python standard library. The Gateway commands use this checkout's backend environment. Use a clean checkout without local configuration.

~~~sh
cd experiments/agent-routing
KIT="$PWD"
python3 -B compare.py
python3 -B routing/test_routing.py
python3 -B test_policy.py
cd ../../backend
TEMP_HOME=$(mktemp -d)
for script in gateway_check retry_check admission_race; do
    env -i HOME="$TEMP_HOME" LANG=C.UTF-8 PATH="$PWD/.venv/bin:/usr/bin:/bin" PYTHONPATH=.:tests python -B "$KIT/$script.py"
done
python3 -B "$KIT/verify_dispatch.py"
python3 -B "$KIT/test_dispatch.py"
~~~

## Scope and evidence

- Each synthetic request gets a separate thread per strategy. The order alternates. Pre-bound examples establish a prior run. The local candidate list is a simulation, not a Gateway access-control test.
- For dispatch, compare the terminal run record with the thread run listing and a marker from the custom agent's SOUL in the model's system input. The default lead must have no specialist marker. Each admitted request is posted again under the same key. A clarification or rejection must produce no new run and no model invocation.
- The separate retry experiment holds the first model invocation open. Three concurrent identical requests and one later retry must reuse its ID. A changed prompt or assistant with that key must conflict both during and after execution.
- A fresh paired run writes gateway-results.json. The verifier rejects incomplete pairs, missing or duplicate runs, wrong model markers, duplicate retries and incorrect pre-existing history. A correct execution of a mistaken decision remains in the denominator as an actual routing error.
- The count of new runs excludes six history setup calls. The 108 decisions were made by two local policies, not by the scripted model. The script gives each admitted agent a fixed answer. These tests measure execution and decision correctness against a synthetic contract, not task completion, model quality or billing.

## Outcome

| Split | Baseline | Negative imperative handling only | With fixture-based vocabulary |
|---|---:|---:|---:|
| Development, 32 | 26 | 28 | 32 |
| Frozen challenge, 22 | 7 | 16 | 16 |

The middle column is a policy-only ablation. Only the first and last policies ran through the Gateway. The challenge set was created by the same author before implementing the variant. It is neither independent nor sufficient to support a production accuracy claim. Both policies abstain unnecessarily on six paraphrases, IDs 43–48. Retain these mistakes. A newly supplied evaluation set is needed to measure generalization.

## Integration decision

The current benchmark's private trial scope assumes that each turn already has a run. An automatic selector can instead end in clarification before admission. A future adapter should keep the selection outcome separately from actual run evidence. Capture an explicit no-dispatch outcome and compare run counts before and after the request. Missing evidence must not count as successful abstention. A selected agent must match the recorded assistant and effective configuration. Resolve idempotent retries before reclassification to prevent a second choice from changing an accepted route. The current experiment exercises the admission boundary only.

## Concurrent first submissions

In admission_race.py two concurrent local requests start at a barrier with a single shared key on a fresh thread. The four pairs exercise two identical choices, two differing choices in both orders, and the same other specialist twice. A matched pair must both return 200 and point to one run. A mixed pair must return one 200 and one 409. The accepted assistant must match the winning request. No particular winner is prescribed. Only explicit assistant submissions are tested. This says nothing about how many times a future automatic selector will execute or how independent Gateway replicas will coordinate.

## Overlapping requests before a run exists

Use the same setup as above. From backend, with KIT and TEMP_HOME still set, run:

~~~sh
for script in test_selection classification_race admission_gap; do
    env -i HOME="$TEMP_HOME" LANG=C.UTF-8 PATH="$PWD/.venv/bin:/usr/bin:/bin" PYTHONPATH=.:tests python -B "$KIT/$script.py"
done
~~~

The classifier follows a prescribed sequence. Real local HTTP requests carry the selected assistant into a single Gateway. The scripted model observer verifies the winning role in its system input. No hosted model or external service is used.

- **While selection is in flight**, two callers can share the first decision. Across four synthetic pairs (same, different in either order, and clarify), this reduces classifications from eight to four while each strategy still creates three runs. Clarification ends in the client before dispatch. It does not test a host 422 response.
- **After selection and before admission**, the first caller pauses before its POST. A retry that shares only active classifications can now classify again and submit first. For two different choices the original caller receives 409. Extending the shared operation through admission lets both callers reuse one response. The tests force this ordering using events, not sleeps.
- **Negative control:** the prompt asks about payment. When the first decision is procurement, sharing it can make both callers agree on the wrong agent. Report classification count, caller outcomes, run count and effective role separately.

Results are written to classification-results.json and admission-gap.json. The example only coalesces overlapping calls in this process. It does not settle how to recover across workers, retry after losing the response, or handle live policy changes. Codex assisted with this follow-up.
