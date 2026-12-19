"""Pinned CPU-only Qwen3 answers. Two local executables, no API, socket or model download."""
from contextlib import contextmanager
from copy import deepcopy
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile


# Same artifacts as benchmark_local_llm.py. Ignore all unpacked files next to them.
_WEIGHT = "Qwen3-0.6B-Q8_0.gguf"
_MODEL = "9465e63a22add5354d9bb4b99e90117043c7124007664907259bd16d043bb031"
_ARCHIVE = "6ddc1b22f4d41c191097cb1474e6ccc64d76f006c2b178cb04c61e64cddc103f"
_RUNTIME = {"llama-tokenize.exe", "llama-completion.exe", "llama-completion-impl.dll",
            "ggml.dll", "ggml-base.dll", "libomp.dll", "llama.dll", "llama-common.dll", "mtmd.dll"}
_TEMPLATE = ("<|im_start|>system\n%s<|im_end|>\n<|im_start|>user\n%s<|im_end|>\n"
             "<|im_start|>assistant\n<think>\n\n</think>\n\n")
_COMMON = ("--offline", "--n-gpu-layers", "0", "--no-escape")
_DECODE = ("--no-conversation", "--no-display-prompt", "--temp", "0", "--simple-io",
           "--no-context-shift", "--special", "--verbose-prompt")
_TOKENIZER = ("--stdin", "--ids")
_EOS = b"<|im_end|> [end of text]\r\n\r\n\r\n"
_TIMEOUT = 300
_TOKEN_LOG = re.compile(rb"^\d+\.\d+\.\d+\.\d+ I +(\d+) -> ", re.M)


def _sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _local(path):
    """Require an ordinary file path on a local Windows disk, including all parents."""
    if sys.platform != "win32":
        raise ValueError("expected the pinned Windows CPU runtime")
    import ctypes
    import stat

    path = Path(path).absolute()
    if (not re.fullmatch(r"[A-Za-z]:", path.drive) or ".." in path.parts
            or any(":" in name for name in path.parts[1:])
            or ctypes.windll.kernel32.GetDriveTypeW(path.anchor) != 3):  # DRIVE_FIXED
        raise ValueError("local fixed disk required")
    # Do not resolve a symlink, junction or cloud placeholder to find out where it leads.
    for part in [*reversed(path.parents), path]:
        if part.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("linked model path")
    return path


def _settings(max_new_tokens, max_input_tokens, seed, threads):
    limits = ((max_new_tokens, 1, 2048), (max_input_tokens, 1, 8192),
              (seed, 0, 2**31 - 1), (threads, 1, 16))
    if not all(type(value) is int and low <= value <= high for value, low, high in limits):
        raise ValueError("invalid local model parameters")
    return dict(max_new_tokens=max_new_tokens, max_input_tokens=max_input_tokens,
                seed=seed, threads=threads, temperature=0,
                context_size=max(2048, ((max_new_tokens + max_input_tokens + 271) // 256) * 256))


def identify(model_dir: Path, *, max_new_tokens: int, max_input_tokens: int, seed: int, threads: int = 4):
    """Hash files in a streaming pass. Do not load the inference engine or process any questions."""
    settings = _settings(max_new_tokens, max_input_tokens, seed, threads)
    root = _local(model_dir)
    for name, size, expected in ((_WEIGHT, 639446688, _MODEL), ("runtime.zip", 27446602, _ARCHIVE)):
        file = _local(root / name)
        if not file.is_file() or file.stat().st_size != size or _sha(file) != expected:
            raise ValueError("unexpected model or engine")
    return dict(model=_WEIGHT, model_sha256=_MODEL, engine="llama.cpp-b13368-win-cpu-x64",
                engine_zip_sha256=_ARCHIVE, adapter_sha256=_sha(Path(__file__)),
                settings=settings, template_sha256=hashlib.sha256(_TEMPLATE.encode()).hexdigest(),
                common_flags=list(_COMMON), decode_flags=list(_DECODE), tokenize_flags=list(_TOKENIZER),
                timeout_seconds=_TIMEOUT, network_allowed=False, cost_cny_per_call=0)


@contextmanager
def _runtime(folder):
    # Run only our own copy of the approved bytes. The source directory may
    # also contain unrelated binaries or change between approval and execution.
    with tempfile.TemporaryDirectory(prefix="qa-", dir=folder) as name:
        runtime = Path(name)
        archive = _local(folder / "runtime.zip").read_bytes()
        if hashlib.sha256(archive).hexdigest() != _ARCHIVE:
            raise ValueError("engine changed since identification")
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            for entry in z.namelist():
                if entry in _RUNTIME or re.fullmatch(r"ggml-cpu-[a-z0-9]+\.dll", entry):
                    z.extract(entry, runtime)
        shutil.copyfile(_local(folder / _WEIGHT), runtime / _WEIGHT)
        if _sha(runtime / _WEIGHT) != _MODEL:
            raise ValueError("model changed since identification")
        yield runtime


def _messages(messages):
    if not isinstance(messages, list) or len(messages) != 2:
        raise ValueError("two messages required")
    values = []
    for row, role in zip(messages, ("system", "user")):
        if not isinstance(row, dict) or set(row) != {"role", "content"} or row["role"] != role:
            raise ValueError("unexpected fields or role")
        value = row["content"]
        if (not isinstance(value, str) or not value.strip() or len(value) > 131072
                or any(k in value for k in ("\0", "\r", "\x1a", "<|", "</s>", "<think>", "</think>"))):
            raise ValueError("unsafe message or reserved token")
        values.append(value)
    return (_TEMPLATE % tuple(values)).encode("utf-8")


def _run(runtime, options, exe, flags, data=None):
    # Keep model inputs out of argv and all child logs in memory.
    root = os.environ["SystemRoot"]
    env = {name: str(runtime) for name in ("TEMP", "TMP", "APPDATA", "LOCALAPPDATA", "USERPROFILE")}
    env.update(SystemRoot=root, PATH=str(runtime) + ";" + root + "\\System32", HF_HUB_OFFLINE="1")
    return subprocess.run([runtime / exe, "--model", _WEIGHT, "--threads", str(options["threads"]),
                           *_COMMON, *flags], input=data, stdin=subprocess.DEVNULL if data is None else None,
                          cwd=runtime, env=env, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW,
                          timeout=_TIMEOUT)


def _tokens(payload):
    ids = json.loads(payload)
    if (not isinstance(ids, list) or not all(type(n) is int and n >= 0 for n in ids)
            or [n for n in ids if n >= 151643] != [151644, 151645, 151644, 151645, 151644, 151667, 151668]):
        raise ValueError("unexpected chat token sequence")
    return ids


def _usage(log, expected, limit):
    # A prompt with the same count can still have changed. Compare every ID.
    observed = [int(x) for x in _TOKEN_LOG.findall(log)]
    prompt = re.findall(rb"common_perf_print:\s+prompt eval time = [^\r\n/]+/ +(\d+) tokens", log)
    sample = re.findall(rb"common_perf_print:\s+samplers time = [^\r\n/]+/ +(\d+) tokens", log)
    if len(prompt) != 1 or len(sample) != 1 or observed != expected or int(prompt[0]) != len(expected):
        raise ValueError("prompt mismatch or missing usage")
    generated = int(sample[0]) - len(expected)
    if not 1 <= generated <= limit:
        raise ValueError("output usage mismatch")
    return len(expected), generated


def _finish(output, count, limit):
    if not output.endswith(_EOS):
        return "invalid", "", "output_limit" if count == limit else "missing_eos"
    try:
        text = output[:-len(_EOS)].decode("utf-8").replace("\r\n", "\n")
    except UnicodeDecodeError:
        return "invalid", "", "invalid_utf8"
    if not text.strip() or any(k in text for k in ("<|", "<think>", "</think>", "\0")):
        return "invalid", "", "invalid_content"
    return "succeeded", text, ""


class OfflineModel:
    """Single-writer context manager. Every answer runs with a fresh process and KV state."""

    def __init__(self, model_dir: Path, *, max_new_tokens: int, max_input_tokens: int, seed: int, threads: int = 4):
        self._folder = _local(model_dir)
        self._identity = identify(self._folder, max_new_tokens=max_new_tokens,
                                  max_input_tokens=max_input_tokens, seed=seed, threads=threads)
        self._runtime = None

    @property
    def identity(self):
        return deepcopy(self._identity)

    def __enter__(self):
        if self._runtime is not None:
            raise RuntimeError("local model already open")
        self._context = _runtime(self._folder)
        self._runtime = self._context.__enter__()
        return self

    def __exit__(self, *args):
        self._runtime = None
        return self._context.__exit__(*args)

    def answer(self, messages: list[dict]):
        started = time.perf_counter()
        usage = dict(input_tokens=0, output_tokens=0, cost_cny=0)

        def result(status, text, reason):
            usage["latency_ms"] = round((time.perf_counter() - started) * 1000, 3)
            return dict(status=status, answer=text, reason=reason, usage=usage)

        try:
            prompt = _messages(messages)
        except ValueError:
            return result("invalid", "", "invalid_messages")
        try:
            if self._runtime is None:
                with self:
                    return result(*self._generate(prompt, usage))
            return result(*self._generate(prompt, usage))
        except subprocess.TimeoutExpired:
            return result("failed", "", "engine_timeout")
        except (OSError, subprocess.SubprocessError, ValueError, zipfile.BadZipFile):
            return result("failed", "", "local_engine_error")

    def _generate(self, prompt, usage):
        runtime, options = self._runtime, self._identity["settings"]
        check = _run(runtime, options, "llama-tokenize.exe", _TOKENIZER, prompt)
        if check.returncode:
            return "failed", "", "tokenizer_error"
        ids = _tokens(check.stdout)
        if len(ids) > options["max_input_tokens"]:
            return "invalid", "", "input_limit"
        limit = options["max_new_tokens"]
        params = [*_DECODE, "--file", "question.txt", "--predict", str(limit), "--seed", str(options["seed"]),
                  "--ctx-size", str(options["context_size"])]
        path = runtime / "question.txt"
        with path.open("xb") as file:
            # This pinned CLI consumes one trailing LF on --file. Restore it,
            # then compare actual token IDs with the unmodified stdin preflight.
            file.write(prompt + b"\n")
        try:
            usage.update(input_tokens=None, output_tokens=None)
            proc = _run(runtime, options, "llama-completion.exe", params)
        finally:
            path.unlink(missing_ok=True)
        if proc.returncode:
            return "failed", "", "engine_exit"
        n_in, n_out = _usage(proc.stderr, ids, limit)
        usage.update(input_tokens=n_in, output_tokens=n_out)
        return _finish(proc.stdout, n_out, limit)
