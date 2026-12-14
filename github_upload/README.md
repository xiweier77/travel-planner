# Does Division of Labor Improve Travel Planning?

CSC5051 | ChinaTravel | Updated sequential planner

Run **python reproduce.py** from this directory with Python 3.12. It checks SHA256SUMS, recomputes the displayed gaps, rebuilds the pilot summaries and checks the Wuhan case. No network, key or third-party dependencies are needed. Use normal Python with assertions enabled.

## Evidence by table

1. results/comparison.csv records the team's full-pass results from the November 9 summary. Single used 30 requests per split and three repetitions. The team confirmed that the updated system ran and achieved 78.1% overall. The equal-weight mean of its three reported split rates matches that result. Single achieved 70.4%, giving a gap of 7.7 percentage points. The separate holdout check remains undocumented. No Full run manifest, per-request records or exact commit are available for this comparison. The offline script verifies arithmetic only for Table 1.
2. lab/config.py sets 40 model and 100 tool calls, enforced by lab/agent.py. lab/workflow.py uses the configured allowance for Single, assigns six rounds per specialist, maps cuisine phrases and implements the three modes. lab/plan_tool.py checks unitless budgets, route duration and midnight crossings, suggests corrections for transport hubs and caps overflowing activity times with an error. The defaults apply to both planners. SHA256SUMS identifies this release. When using Git, retain the included .gitattributes and avoid rewriting file bytes.
3. results/pilot/attempts.csv contains nine logged DeepSeek Flash executions, three requests and three modes. Each attempt allows 40 model calls, 100 tool calls and 4,096 output tokens per response, temperature zero, thinking disabled, MCP. The cumulative 800,000-token threshold is checked before calls. Missing plans count as failures. No pilot results enter Table 1.
4. results/pilot/wuhan.json preserves the ChinaTravel request, selected generated events and one-based Activities rounds. The lunch venue name mentions Yellow Crane Tower. Only the attraction event records a visit.

## Environment and offline checks

Install Python 3.12, Git and uv. Run from the repository root. Use UTF-8 on Windows. Bootstrap downloads the benchmark checkout and four revision-pinned files, verifies SHA-256, then applies a documented spelling correction for the inner-city transport cost column. It does not call an LLM.

~~~sh
uv sync --frozen --python 3.12
uv run --frozen python scripts/bootstrap.py
uv run --frozen python -m pytest -q tests course
uv run --frozen python -m lab.cli smoke
uv run --frozen python -m course.study pilot
~~~

## Optional live evaluation (paid)

The primary implementation is lab.cli, mode multi. Single is the reference. For a new evaluation use a local .env with DEEPSEEK_API_KEY and DEEPSEEK_MODEL=deepseek-chat. Never commit it. The following example requests one paid task. Replace RUN_DIRECTORY with the directory printed by the command.

~~~sh
uv run --frozen python -m lab.cli run --mode multi --transport mcp --split medium --subset all --limit 1
uv run --frozen python -m lab.evaluate RUN_DIRECTORY
~~~

To study the same request selection as Single, use limit 30 on each of easy, medium and human, once per mode per repetition, three repetitions. This is a costly new evaluation. Keep each run.json and evaluation_summary.json, review errors and average the complete_success_rate across repetitions and equally across splits. Inspect the served model identifier. Hosted inference can change. New measurements should be reported separately from the reported results.

course.study pilot previews the separate three-request diagnostic by default. Its no_handoff mode removes only the Logistics report from Activities. Both specialist reports still reach Planner if completed. The optional repeat design is unused in the paper. No results from that design are included.

## Sources

- Jie-Jing Shao et al., [ChinaTravel](https://arxiv.org/abs/2412.13682). [Benchmark source](https://github.com/LAMDA-NeSy/ChinaTravel) is MIT licensed. Public [queries](https://huggingface.co/datasets/LAMDA-NeSy/ChinaTravel) and [sandbox](https://huggingface.co/datasets/LAMDA-NeSy/ChinaTravel-Sandbox) use CC BY 4.0. See benchmark.lock.json for versions. No complete datasets or private credentials are bundled.
- The travel planning implementation was supplied by the project team. This repository defines the controlled handoff ablation, sampling, metering and paired analysis. Record individual contributions and AI assistance in the submitted report.


