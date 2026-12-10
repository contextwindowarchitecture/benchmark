#!/usr/bin/env bash
# Check and run Domains 2, 6 and 1 on the host scripts/pod-setup.sh prepared, detached from the machine that started it:
# `tmux new-session -d -s runs scripts/pod-run.sh`, then `tmux attach -t runs` to watch.
#
# The steps, in order; a step that fails is recorded and the next one runs:
#
#   1. Domain 2's tests, and its opt-in tests on the reference assembler;
#   2. Domain 2's S6 at pilot size, with S2 and S3 for its comparison with the scripted result;
#   3. Domain 2's recorded run (every family at its recorded size; S0 to S5 and S7) against the model beside it;
#   4. Domain 6's tests, then its recorded run (every suite at recorded size, S1's tokenizer check on the server)
#      against the same model, in `llm` mode: the committed cache answers what it holds and the model the rest;
#   5. Domain 1's S11 in `llm` mode against the same model, filling its summarizer cache for the nightly to replay;
#   6. Domain 1's tests, its opt-in tests on the reference assembler and in the container (once in each engine
#      installed), S2 and S10, the suites that use the container, with Docker (skipped when Docker is not
#      installed), the nightly profile with Podman (every suite but S7, S2's platform and toolchain matrix, S11
#      replaying the cache step 5 filled), and a dedicated S7 run;
#   7. Domain 6's nightly profile, replaying the caches step 4 filled, with no server.
#
# Nothing after step 5 calls the model, so vLLM is stopped then (pod-setup.sh's `cwa-vllm` container or `vllm` tmux
# session, or any running container whose image names vllm), leaving the machine quiet for S7's timings.
# scripts/pod-setup.sh starts it again.
#
# Each domain's reported runs are made last, so the newest is the domain's `latest`: Domain 2's recorded run, Domain
# 1's S7 run after its nightly run (the two runs the results site's Domain 1 overview and docs/domain1.md combine), and
# Domain 6's recorded run, which its nightly profile does not displace (`cwabench ci` publishes under the profile's
# name). The nightly profile reads the checkouts pod-setup.sh pinned, not upstream main (no --fetch).
#
# A model run is made in `llm` mode and made again only when calls failed: the second pass calls the model for just
# what the first could not fill, since everything answered is in the cache. Any other failure is the run's result.
# With FRESH_CACHE=1, Domain 2's and Domain 6's model caches, Domain 6's tokenizer cache and Domain 1's summarizer
# cache are moved aside first (to <cache>.<time>), so every reply comes from this host's server.
#
# Logs go to $CWA_ROOT/logs, each step's verdict to $CWA_ROOT/logs/runs.log, and the runs to each domain's results
# directory as usual. CWA_KEY_FILE names a file holding the server's API key, when it needs one.
set -uo pipefail

CWA_ROOT=${CWA_ROOT:-/workspace/cwa}
BENCH="$CWA_ROOT/cwa-extended/benchmark"
WORKERS=${WORKERS:-$(nproc)}
CONCURRENCY=${CONCURRENCY:-128}
LOGS="$CWA_ROOT/logs"
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:/usr/local/go/bin:/opt/node/bin:$PATH"
if [ -n "${CWA_KEY_FILE:-}" ]; then  # the server's key, when it needs one, as domain2.toml's api_key_env names it
  CWA_BENCH_MODEL_KEY=$(cat "$CWA_KEY_FILE")
  CWA_BENCH_SUMMARIZER_KEY=$CWA_BENCH_MODEL_KEY  # the same server's key, as domain1.toml's [summarizer] names it
  export CWA_BENCH_MODEL_KEY CWA_BENCH_SUMMARIZER_KEY
fi
mkdir -p "$LOGS"

note() { echo "== $*, $(date -u +%FT%TZ)" | tee -a "$LOGS/runs.log"; }

step() {  # step <name> <directory> <command>…: run once, record its verdict
  local name=$1 directory=$2
  shift 2
  note "$name"
  if (cd "$directory" && "$@") > "$LOGS/$name.log" 2>&1; then
    note "$name passed"
  else
    tail -5 "$LOGS/$name.log" | tee -a "$LOGS/runs.log"
    note "$name FAILED"
  fi
}

model_run() {  # model_run <name> <domain> <cwabench run arguments>…: a domain in llm mode, again only if calls failed
  local name=$1 domain=$2
  shift 2
  for pass in 1 2; do
    note "$name, pass $pass"
    if (cd "$BENCH/domain$domain" && uv run cwabench --domain "$domain" run --model llm --no-build \
        --concurrency "$CONCURRENCY" --workers "$WORKERS" "$@") > "$LOGS/$name-$pass.log" 2>&1; then
      note "$name passed"
      return 0
    fi
    tail -5 "$LOGS/$name-$pass.log" | tee -a "$LOGS/runs.log"
    if ! grep -qE 'call\(s\) failed|halted on a model call' "$LOGS/$name-$pass.log" \
        && ! grep -qE '"(endpoint|replay_miss)"' "$BENCH/domain$domain/results/d$domain/latest/findings.jsonl" \
          2>/dev/null; then
      break  # no call failed, so another pass would give the same result
    fi
  done
  note "$name FAILED"
  return 1
}

if [ "${FRESH_CACHE:-0}" = 1 ]; then
  for cache in "$BENCH/domain2/model-cache" "$BENCH/domain6/model-cache" "$BENCH/domain6/tokenize-cache" \
      "$BENCH/domain1/summarizer-cache"; do
    if [ -d "$cache" ]; then
      mv "$cache" "$cache.$(date -u +%Y%m%dT%H%M%SZ)"
      note "${cache#"$BENCH/"} moved aside; starting empty"
    fi
  done
fi

step d2-tests "$BENCH/domain2" uv run pytest -q
step d2-tests-reference "$BENCH/domain2" env CWA_BENCH_REFERENCE=1 uv run pytest -q tests/test_gate.py
model_run d2-s6 2 --no-frames --size pilot --suites S0,S1,S2,S3,S6
model_run d2-recorded 2 --no-frames --size recorded --suites S0,S1,S2,S3,S4,S5,S7
step d6-tests "$BENCH/domain6" uv run pytest -q
model_run d6-recorded 6 --size recorded --tokenize server
step d1-s11-fill "$BENCH/domain1" uv run cwabench run --suites S11 --summarizer llm
tmux kill-session -t vllm 2>/dev/null
if command -v docker >/dev/null; then
  DOCKER="docker"
  docker info >/dev/null 2>&1 || DOCKER="sudo docker"
  for container in $($DOCKER ps --format '{{.ID}} {{.Image}}' | awk 'tolower($2) ~ /vllm/ {print $1}'); do
    $DOCKER stop -t 60 "$container" >/dev/null && note "stopped the vLLM container $container"
  done
fi
for _ in $(seq 60); do curl -fs -m 2 http://127.0.0.1:8000/health >/dev/null || break; sleep 2; done
if curl -fs -m 2 http://127.0.0.1:8000/health >/dev/null; then
  note "a model server still answers on 127.0.0.1:8000; S7's timings share the machine with it"
else
  note "vLLM stopped for Domain 1"
fi
step d1-tests "$BENCH/domain1" uv run pytest -q
step d1-tests-opt-in "$BENCH/domain1" env CWA_BENCH_REFERENCE=1 CWA_BENCH_CONTAINER=1 uv run pytest -q
if command -v docker >/dev/null; then
  step d1-run-docker "$BENCH/domain1" uv run cwabench run --suites S2,S10 --container-engine docker
else
  note "d1-run-docker skipped: Docker is not installed"
fi
step d1-nightly "$BENCH/domain1" uv run cwabench ci nightly
step d1-s7 "$BENCH/domain1" uv run cwabench run --suites S7
step d6-nightly "$BENCH/domain6" uv run cwabench --domain 6 ci nightly --no-build --workers "$WORKERS"
note "done"
