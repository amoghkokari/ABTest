"""Offline task dispatcher. Explicit commands only; no inference or implicit fallback.

Ownership is a scheduler lock, not an OS sandbox: only trusted workers may run.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field, asdict
from pathlib import Path
import json
import subprocess
import time

ROUTES = {'developer': 'openai-codex/gpt-6.1-terra', 'tester': 'openai-codex/gpt-6.1-sol', 'persona': 'openai-codex/gpt-5.6-luna'}


@dataclass
class Task:
    id: str
    agent: str
    role: str
    scope: str
    files: list[str]
    command: list[str]
    model: str
    token_budget: int = 10000
    retries: int = 1
    timeout: int = 60
    usage_file: str = ''
    input_usd_per_million: float = 0.0
    output_usd_per_million: float = 0.0
    cache_read_usd_per_million: float = 0.0
    cache_write_usd_per_million: float = 0.0


@dataclass
class Handoff:
    task: str
    agent: str
    status: str
    artifacts: list[str]
    evidence: str
    model: str
    usage: dict = field(default_factory=dict)
    cost_usd: float = 0.0
    attempts: int = 0


def run_task(task, available_models, sleep=time.sleep):
    if task.role not in ROUTES or task.model != ROUTES[task.role]:
        return Handoff(task.id, task.agent, 'failed', [], 'Model does not match explicit route', task.model)
    if task.model not in available_models:
        return Handoff(task.id, task.agent, 'failed', [], 'Requested model unavailable; no fallback', task.model)
    if not task.scope.strip() or not task.files or not task.command or task.token_budget <= 0 or task.retries not in range(4) or not 1 <= task.timeout <= 3600:
        return Handoff(task.id, task.agent, 'failed', [], 'Invalid scope, ownership, command, retry or budget', task.model)
    if any(not p or Path(p).is_absolute() or '..' in Path(p).parts for p in task.files):
        return Handoff(task.id, task.agent, 'failed', [], 'Unsafe artifact path', task.model)
    if any(x < 0 for x in (task.input_usd_per_million, task.output_usd_per_million, task.cache_read_usd_per_million, task.cache_write_usd_per_million)):
        return Handoff(task.id, task.agent, 'failed', [], 'Negative prices invalid', task.model)
    for attempt in range(1, task.retries + 2):
        try:
            proc = subprocess.run(task.command, capture_output=True, text=True, timeout=task.timeout, check=False)
            if proc.returncode:
                raise RuntimeError(f'command exited {proc.returncode}: {proc.stderr[-1000:]}')
            if not task.usage_file:
                raise RuntimeError('Usage file required; never assume zero tokens')
            usage = json.loads(Path(task.usage_file).read_text())
            keys = ('input_tokens', 'output_tokens', 'cache_read_tokens', 'cache_write_tokens')
            if any(type(usage.get(k)) is not int or usage[k] < 0 for k in keys):
                raise RuntimeError('Missing or invalid token usage')
            total = sum(usage[k] for k in keys)
            if total > task.token_budget:
                raise RuntimeError(f'Token budget exceeded: {total} > {task.token_budget}')
            missing = [p for p in task.files if not Path(p).is_file()]
            if missing:
                raise RuntimeError(f'Missing artifacts: {missing}')
            rates = (task.input_usd_per_million, task.output_usd_per_million, task.cache_read_usd_per_million, task.cache_write_usd_per_million)
            cost = sum(usage[k] * r for k, r in zip(keys, rates)) / 1_000_000
            return Handoff(task.id, task.agent, 'awaiting_review' if task.role == 'developer' else 'passed', task.files, proc.stdout[-1000:], task.model, usage, cost, attempt)
        except (RuntimeError, OSError, subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
            error = str(exc)
            if attempt <= task.retries:
                sleep(0.1 * 2 ** (attempt - 1))
    return Handoff(task.id, task.agent, 'failed', [], error, task.model, attempts=task.retries + 1)


def dispatch(tasks, available_models, concurrency=3):
    if not 1 <= concurrency <= 3:
        raise ValueError('Concurrency must be between 1 and 3')
    owned = set()
    ids = set()
    for task in tasks:
        normalized = {str(Path(p)) for p in task.files}
        if task.id in ids or owned & normalized:
            raise ValueError('Duplicate task id or overlapping file ownership')
        ids.add(task.id)
        owned.update(normalized)
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = [pool.submit(run_task, t, available_models) for t in tasks]
        return [f.result() for f in futures]


def review_gate(developer, tester, tester_role):
    if developer.status != 'awaiting_review' or tester.status != 'passed' or tester_role != 'tester' or developer.agent == tester.agent:
        raise ValueError('Independent tester pass required')
    developer.status = 'passed'
    developer.evidence += f' | independent test: {tester.task} by {tester.agent}: {tester.evidence}'
    return developer


def write_handoffs(path, handoffs):
    Path(path).write_text(json.dumps([asdict(h) for h in handoffs], indent=2) + '\n')


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Dispatch trusted offline task commands with explicit ownership')
    parser.add_argument('manifest', help='JSON array of Task objects')
    parser.add_argument('--handoffs', required=True)
    args = parser.parse_args()
    listing = subprocess.run(['pi', '--list-models'], text=True, capture_output=True, check=True, timeout=30)
    available = set()
    for line in listing.stdout.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2:
            available.add(parts[0] + '/' + parts[1])
    tasks = [Task(**entry) for entry in json.loads(Path(args.manifest).read_text())]
    handoffs = dispatch(tasks, available)
    write_handoffs(args.handoffs, handoffs)
    if any(h.status == 'failed' for h in handoffs):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
