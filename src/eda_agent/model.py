"""Run the pinned Qwen GGUF with one local, offline CPU process."""
import os
import subprocess

from eda_snapshot.client import NO_WINDOW, ReadError, sha256

from eda_review.evidence import project_path


MODEL = ".local/stage8/qwen2.5-0.5b-instruct-q4_k_m.gguf"
MODEL_SHA = "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db"
RUNNER = ".local/stage8/llama/llama-completion.exe"
RUNNER_SHA = "0d48d6e2b2ea7893a3e4b9492155b8458482fd7c490056209116356a4fbe4c2a"
GRAMMAR = "src/eda_agent/intent.gbnf"


class ModelError(RuntimeError):
    """The local classifier could not complete one inference."""


def classify(request, run):
    from .intent import prompt

    return infer(prompt(request), run, GRAMMAR, max_tokens=48)


def infer(prompt_text, run, grammar_path, *, max_tokens):
    try:
        model = project_path(MODEL)
        runner = project_path(RUNNER)
        grammar = project_path(grammar_path)
    except (OSError, ReadError, ValueError) as error:
        raise ModelError("项目内的本地模型、运行器或意图语法缺失。") from error
    if sha256(model) != MODEL_SHA or sha256(runner) != RUNNER_SHA:
        raise ModelError("本地模型或推理入口的 SHA-256 核验失败。")
    prompt_file = run / "prompt.txt"
    prompt_file.write_text(prompt_text, encoding="utf-8")
    args = [str(runner), "--offline", "-m", str(model), "-f", str(prompt_file),
            "--grammar-file", str(grammar), "--no-display-prompt", "--no-conversation",
            "--simple-io", "--color", "off", "--seed", "42", "--temp", "0", "-c", "2048",
            "-n", str(max_tokens), "-ngl", "0", "-t", "4", "--no-context-shift", "--no-warmup"]
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith(("LLAMA_", "GGML_", "HF_"))}
    try:
        process = subprocess.run(args, cwd=runner.parent, env=env, stdin=subprocess.DEVNULL,
                                 capture_output=True, timeout=120, creationflags=NO_WINDOW, check=False)
    except subprocess.TimeoutExpired as error:
        (run / "model.stderr.log").write_bytes(error.stderr or b"")
        (run / "model.stdout.raw").write_bytes(error.stdout or b"")
        raise ModelError("本地模型推理超时。") from error
    except OSError as error:
        raise ModelError("本地推理程序无法启动。") from error
    (run / "model.stderr.log").write_bytes(process.stderr)
    (run / "model.stdout.raw").write_bytes(process.stdout)
    if process.returncode:
        raise ModelError(f"本地推理程序退出，退出码 {process.returncode}。")
    try:
        # The pinned completion CLI appends this literal at its end-of-generation event.
        return process.stdout.decode("utf-8", errors="strict").strip().removesuffix(" [end of text]")
    except UnicodeError as error:
        raise ModelError("本地推理程序未输出 UTF-8。") from error
