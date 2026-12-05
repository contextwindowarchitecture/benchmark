#!/usr/bin/env bash
# Set up one Linux GPU host (an x86_64 Ubuntu machine with an NVIDIA GPU and CUDA, such as a RunPod PyTorch pod) to
# run the benchmark and the model beside it, so a long `--model llm` run depends on nothing else.
#
# It installs the toolchains the adapters build with, clones the specification and the four assemblers at the
# commits the recorded run used, clones this repository, builds Domain 1's adapters, and starts vLLM on
# 127.0.0.1:8000 as domain2/domain2.toml's [model] describes. With Docker (the default when it is installed), vLLM
# runs in the container `cwa-vllm` from the vLLM image pinned by digest below, which carries its own CUDA toolkit, so
# every host serves the model from the same build. Without Docker (a RunPod pod), vLLM is pip-installed and run in a
# tmux session named `vllm`; that needs a CUDA toolkit on the host, since vLLM compiles DeepGEMM's kernels with nvcc.
# When a vLLM of that version already answers on 127.0.0.1:8000, it is used as it is. Every step is skipped when it is
# already done, so the script can be run again after a restart. Run it as root or as a user with sudo.
#
#   CWA_ROOT   where the checkouts go (default /workspace/cwa): the layout domain1.toml expects,
#              $CWA_ROOT/{contextwindowarchitecture,assembler-*} and $CWA_ROOT/cwa-extended/benchmark
#   HF_HOME    where the model's weights are kept (default /workspace/hf), on a volume that survives restarts
#   BENCH_REF  the benchmark commit or branch to check out (default main)
#   CWA_KEY_FILE  a file holding the server's API key, when it needs one (the runs read it too)
#   VLLM_RUNTIME  docker or venv (default docker when Docker is installed)
#   HF_TOKEN   passed to vLLM when set, for the Hugging Face Hub's higher download limits
set -euo pipefail

CWA_ROOT=${CWA_ROOT:-/workspace/cwa}
export HF_HOME=${HF_HOME:-/workspace/hf}
BENCH_REF=${BENCH_REF:-main}
ORG=https://github.com/contextwindowarchitecture
NODE_VERSION=24.20.0
GO_VERSION=1.27.0
RUST_VERSION=1.99
VLLM_VERSION=0.31.0
VLLM_DIGEST=sha256:c1c9f6fd5c109ba7f0546a59f5b2f15fb87f64c77782e90a27b648b42a8e67c3  # the tag's manifest list
VLLM_IMAGE=docker.io/vllm/vllm-openai:v$VLLM_VERSION@$VLLM_DIGEST
# The server's arguments, as domain2/domain2.toml's [model] gives them. The tool-call parser is for Domain 6, whose
# tool-role and CWA arms send the skills as native tools: vLLM refuses a request with tools unless it parses the
# calls, and this model writes them in Qwen's XML form (qwen3_xml); the harness writes the parsed calls back into
# the reply's text (cwabench.producers.llm_summarizer.reply_text). Requests without tools are not affected.
VLLM_ARGS=(Qwen/Qwen3.6-35B-A3B-FP8 --served-model-name qwen3.6-35b-a3b-fp8 --host 127.0.0.1 --port 8000
  --max-model-len 262144 --gpu-memory-utilization 0.92 --max-num-seqs 256 --max-num-batched-tokens 16384
  --enable-prefix-caching --enable-prompt-tokens-details --generation-config vllm
  --enable-auto-tool-choice --tool-call-parser qwen3_xml)
# The specification as domain1.toml pins it, and the assemblers the recorded run assembled with
declare -A COMMITS=(
  [contextwindowarchitecture]=16de4be0534583f135a597171c927d42c87ee82c
  [assembler-python]=31f82710fdfb766b06f194b9224e26670d10c07c
  [assembler-typescript]=c533e4455073a27a2d5a4c65a3ddd62effa3795e
  [assembler-go]=fdd7e2fc74e53cdcd5da43541ee2959a6a68c98d
  [assembler-rust]=92b4d6f04f9d339d0925676ddbd30a2770a4d385
)

say() { printf '\n== %s\n' "$*"; }
SUDO=$([ "$(id -u)" -eq 0 ] || echo sudo)
mkdir -p "$CWA_ROOT" "$HF_HOME" "$CWA_ROOT/logs"
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:/usr/local/go/bin:/opt/node/bin:$PATH"

say "system packages"
missing=$(for tool in git curl cc make pkg-config tmux zstd xz podman; do
  command -v "$tool" >/dev/null || echo "$tool"
done)
if [ -n "$missing" ]; then
  $SUDO apt-get update -qq
  $SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq git curl ca-certificates build-essential \
    pkg-config tmux zstd xz-utils podman >/dev/null  # Domain 1's container runs in Podman or Docker
fi

say "uv"
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh

say "node $NODE_VERSION and pnpm"
if [ "$(node --version 2>/dev/null)" != "v$NODE_VERSION" ]; then
  $SUDO rm -rf /opt/node && $SUDO mkdir -p /opt/node
  curl -fsSL "https://nodejs.org/dist/v$NODE_VERSION/node-v$NODE_VERSION-linux-x64.tar.xz" \
    | $SUDO tar -xJ -C /opt/node --strip-components=1
fi
$SUDO env PATH="$PATH" corepack enable

say "go $GO_VERSION"
if [ "$(go version 2>/dev/null | awk '{print $3}')" != "go$GO_VERSION" ]; then
  $SUDO rm -rf /usr/local/go
  curl -fsSL "https://go.dev/dl/go$GO_VERSION.linux-amd64.tar.gz" | $SUDO tar -xz -C /usr/local
fi

say "rust $RUST_VERSION"
if ! command -v rustup >/dev/null; then
  curl -fsSL https://sh.rustup.rs | sh -s -- -y --profile minimal --default-toolchain "$RUST_VERSION"
fi
rustup toolchain install "$RUST_VERSION" --profile minimal
rustup default "$RUST_VERSION"

say "checkouts"
for repo in "${!COMMITS[@]}"; do
  if [ ! -d "$CWA_ROOT/$repo/.git" ]; then
    git clone -q "$ORG/$repo" "$CWA_ROOT/$repo"
  fi
  git -C "$CWA_ROOT/$repo" fetch -q origin
  git -C "$CWA_ROOT/$repo" -c advice.detachedHead=false checkout -q "${COMMITS[$repo]}"
done
BENCH="$CWA_ROOT/cwa-extended/benchmark"
if [ ! -d "$BENCH/.git" ]; then
  mkdir -p "$CWA_ROOT/cwa-extended"
  git clone -q "$ORG/benchmark" "$BENCH"
fi
git -C "$BENCH" fetch -q origin
git -C "$BENCH" -c advice.detachedHead=false checkout -q "$BENCH_REF"
git -C "$BENCH" pull -q --ff-only 2>/dev/null || true
(cd "$CWA_ROOT/assembler-typescript" && corepack install >/dev/null && pnpm install --frozen-lockfile --silent)

say "the benchmark's environment and Domain 1's adapters"
(cd "$BENCH" && uv sync -q)
(cd "$BENCH/domain1" && uv run cwabench setup)

say "vLLM $VLLM_VERSION"
running=$(curl -fs -m 5 http://127.0.0.1:8000/version 2>/dev/null || true)
if [ -n "$running" ]; then
  if [ "$running" != "{\"version\":\"$VLLM_VERSION\"}" ]; then
    echo "a server on 127.0.0.1:8000 reports $running, not vLLM $VLLM_VERSION; stop it or use it elsewhere" >&2
    exit 1
  fi
  echo "using the vLLM $VLLM_VERSION already serving on 127.0.0.1:8000; check that it was started with the command"
  echo "domain2/domain2.toml's [model] gives:"
  ps -eo args | grep -E "[v]llm serve" | sed -E 's/(--api-key )[^ ]+/\1…/' || true
fi
VLLM_RUNTIME=${VLLM_RUNTIME:-$(command -v docker >/dev/null && echo docker || echo venv)}
DOCKER="docker"
if [ "$VLLM_RUNTIME" = docker ] && ! docker info >/dev/null 2>&1; then
  DOCKER="$SUDO --preserve-env=HF_TOKEN docker"
fi
alive() {  # whether the server this script started is still up
  case "$VLLM_RUNTIME" in
    docker) [ "$($DOCKER inspect -f '{{.State.Running}}' cwa-vllm 2>/dev/null)" = true ] ;;
    *) tmux has-session -t vllm 2>/dev/null ;;
  esac
}
if [ -z "$running" ] && [ "$VLLM_RUNTIME" = docker ]; then
  if [ "$($DOCKER inspect -f '{{.Config.Image}}' cwa-vllm 2>/dev/null)" = "$VLLM_IMAGE" ]; then
    $DOCKER start cwa-vllm >/dev/null
  else
    $DOCKER rm -f cwa-vllm >/dev/null 2>&1 || true
    $DOCKER pull -q "$VLLM_IMAGE"
    # Host networking keeps --host 127.0.0.1 as it is; the weights are kept in $HF_HOME across restarts
    $DOCKER run -d --name cwa-vllm --gpus all --ipc=host --network host \
      -v "$HF_HOME:/root/.cache/huggingface" -e HF_HOME=/root/.cache/huggingface ${HF_TOKEN:+-e HF_TOKEN} \
      --entrypoint vllm "$VLLM_IMAGE" serve "${VLLM_ARGS[@]}" >/dev/null
  fi
elif [ -z "$running" ]; then
  if [ ! -x "$CWA_ROOT/vllm/bin/vllm" ]; then
    uv venv -q --python 3.12 "$CWA_ROOT/vllm"
    uv pip install -q --python "$CWA_ROOT/vllm/bin/python" "vllm==$VLLM_VERSION"
  fi
  if ! tmux has-session -t vllm 2>/dev/null; then
    tmux new-session -d -s vllm "HF_HOME=$HF_HOME $CWA_ROOT/vllm/bin/vllm serve ${VLLM_ARGS[*]} 2>&1 \
      | tee $CWA_ROOT/logs/vllm.log"
  fi
fi
say "waiting for vLLM (the first start downloads about 35 GB of weights)"
until curl -fs http://127.0.0.1:8000/health >/dev/null; do
  if [ -z "$running" ] && ! alive; then
    if [ "$VLLM_RUNTIME" = docker ]; then
      $DOCKER logs --tail 40 cwa-vllm >&2 || true
      echo "vLLM stopped; see \`$DOCKER logs cwa-vllm\`" >&2
    else
      echo "vLLM stopped; see $CWA_ROOT/logs/vllm.log" >&2
    fi
    exit 1
  fi
  sleep 10
done
curl -fs http://127.0.0.1:8000/version
echo
KEY=$( [ -n "${CWA_KEY_FILE:-}" ] && cat "$CWA_KEY_FILE" || true)
curl -fs ${KEY:+-H "Authorization: Bearer $KEY"} http://127.0.0.1:8000/v1/models
echo
say "ready: $BENCH, vLLM on 127.0.0.1:8000"
