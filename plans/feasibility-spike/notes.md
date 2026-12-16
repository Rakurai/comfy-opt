# Feasibility spike

_Historical: spent planning notes from the feasibility spike (2026-12-08), kept as provenance. Not current rules; superseded by the workflow in `docs/agents/workflow.md` as of commit 5faa073._

Working brief for roadmap feature 1. It answers go/no-go questions against the engineer's real environment before feature 2 is specced. Findings go to `spike-results/feasibility.md`; settled consequences go to the roadmap and the owning documents. This file is deleted when the findings are recorded.

## Environment

ComfyUI 0.47.0 in `../ComfyUI`, started by the engineer with `make run` on the default port. Local model access through the LiteLLM proxy on `localhost:4001` (key in the engineer's environment). Ollama for vision. Image checkpoint: Illustrious-XL. Use `localhost` or `--noproxy '*'` for local requests; the shell's proxy swallows `127.0.0.1`.

Image generations in this spike use a small workflow (low resolution, few steps) and run on the engineer's machine. Run the steps in order; stop and report on any question marked blocking.

## Questions

1. **Local requests and the proxy (blocking).** From Python with the shell's environment unchanged, does an HTTP client reach ComfyUI at `localhost:8188` and at `127.0.0.1:8188`, and does the Ollama and LiteLLM client path bypass the proxy? Record which URL forms work for `httpx` and `requests`. Decision affected: the configured ComfyUI URL form and whether the facade must set proxy bypass explicitly.

2. **MCP server tools exist and work on 0.47.0 (blocking).** Launch the pinned `comfyui-mcp` package with `npx` (it must be installable through the proxy) pointed at the running ComfyUI. List its tools and confirm the ones the architecture depends on exist with usable signatures: workflow submission, the graph-shape check, node info, node listing, model listing, workflow analysis, queue and job status. Decision affected: the facade's tool inventory and whether the pin moves.

3. **Graph-shape check agreement.** Build one valid small SDXL text-to-image API workflow with Illustrious-XL. Run the graph-shape check on it and submit it for real. Then run the check and a real submission on deliberately broken variants: missing model file, dangling link, out-of-range value, wrong input type. Record, for each case, what the check said and what ComfyUI actually did. Decision affected: whether the critic's legality probe can rely on the check, or the runner falls back to rejecting at submission.

4. **Run artifacts and the status path.** For the valid workflow, record how a completed job is observed (history payload shape, output file locations and names, how to tell an unfinished or failed job) and how long a small generation takes. Decision affected: the runner's polling and decode design, and the recorded layout for the output directory.

5. **Vision analyst fitness.** Using the installed `llama3.2-vision` through the OpenAI-compatible route, score about ten images (a mix of on-prompt, off-prompt and obviously degraded outputs from step 4) as 2x2 contact sheets against two or three axes. Record: structured-output validity rate against a small schema, per-call latency, and whether the scores separate good from bad. Decision affected: whether `llama3.2-vision` is the default analyst or another model must be installed.

6. **Local models as roles.** Using the model aliases LiteLLM serves, run a few structured-output calls shaped like the four role schemas (plan, proposer rationale, success analysis, failure analysis with a repair-or-revise choice) on the candidate local text models. Record schema-validity rates and obvious failure modes. Decision affected: which aliases the skeleton's smoke test uses, and whether prompt scaffolding must be heavier than planned.

## Pass and fail

A blocking question that fails reshapes feature 2 or 3 and returns to project planning before either is specced. A non-blocking failure is recorded as a constraint and carried into the owning feature. Questions 1 and 2 can be answered without generating any images.

## Inputs still needed from the engineer

The name of the environment variable holding the LiteLLM key, the model aliases LiteLLM serves, and a go-ahead to start the spike with ComfyUI running.
