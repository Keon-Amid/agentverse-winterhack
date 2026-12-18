# ruff: noqa
# agentverse-call-adapter by AVemmos (https://github.com/AVemmos/sublet-skills), MIT.
# Bought on the Winterhack marketplace. Licence text in agents/scout/vendor_agent_call.LICENSE
#!/usr/bin/env python3
# agent_call.py - call an Agentverse agent by address over the Fetch.ai Agent Chat Protocol.
# Part of the agentverse-call-adapter skill. Author: AVemmos.
#
# Three ways to use it:
#   1. CLI          python agent_call.py --to agent1q... --text 'hello'
#   2. Script/app   from agent_call import StandaloneCaller   (background thread, sync ask)
#   3. In a uAgent  from agent_call import ChatCaller         (async ask, feed, spawn)
#
# Needs: pip install uagents   (it brings uagents-core, which holds the chat protocol)
# No keys live in this file. The caller seed comes from AGENT_CALL_SEED or from a local
# .agent_call_seed file created on first run. Keep that file out of git.

import argparse
import asyncio
import concurrent.futures
import json
import os
import secrets
import sys
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple
from uuid import uuid4

try:
    from uagents import Agent, Protocol
    from uagents_core.contrib.protocols.chat import (
        ChatAcknowledgement,
        ChatMessage,
        TextContent,
        chat_protocol_spec,
    )
except ImportError as exc:
    raise ImportError(
        'agent_call needs uagents with the chat protocol. Run: pip install -U uagents  (' + str(exc) + ')'
    ) from exc


class AgentCallError(RuntimeError):
    '''Raised for setup mistakes and by CallResult.require() on a failed call.'''


@dataclass
class CallResult:
    ok: bool
    text: str = ''
    resources: List[str] = field(default_factory=list)
    seconds: float = 0.0
    acked: bool = False
    attempts: int = 0
    error: str = ''

    def require(self) -> str:
        if not self.ok:
            raise AgentCallError(self.error or 'agent call failed')
        return self.text


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def text_message(text: str) -> ChatMessage:
    return ChatMessage(
        timestamp=now_utc(),
        msg_id=uuid4(),
        content=[TextContent(type='text', text=text)],
    )


def ack_for(msg) -> ChatAcknowledgement:
    return ChatAcknowledgement(timestamp=now_utc(), acknowledged_msg_id=msg.msg_id)


def extract(msg) -> Tuple[str, List[str]]:
    # Returns (joined text, resource URIs). Defensive on purpose: content items are a
    # union of several models and only some of them carry text.
    texts: List[str] = []
    uris: List[str] = []
    for item in getattr(msg, 'content', None) or []:
        if isinstance(item, TextContent) or getattr(item, 'type', None) == 'text':
            value = getattr(item, 'text', '')
            if value:
                texts.append(str(value))
        resource = getattr(item, 'resource', None)
        if resource is not None:
            for one in resource if isinstance(resource, (list, tuple)) else [resource]:
                uri = getattr(one, 'uri', None)
                if uri:
                    uris.append(str(uri))
    return '\n'.join(texts).strip(), uris


def extract_text(msg) -> str:
    return extract(msg)[0]


def _send_failed(status) -> Tuple[bool, str]:
    state = getattr(status, 'status', None)
    name = str(getattr(state, 'value', state) or '').lower()
    detail = str(getattr(status, 'detail', '') or name or 'unknown')
    return ('fail' in name), detail


def _normalise(address: str) -> str:
    address = str(address).strip().split('://')[-1]
    if not address.startswith('agent1'):
        raise AgentCallError('not an agent address (expected agent1q...): ' + address[:24])
    return address


class ChatCaller:
    '''Sends chat messages from an agent and waits for the reply.

    Replies are matched by sender address, so there is one call in flight per
    address; further calls to the same address wait their turn.
    '''

    def __init__(self):
        self.on_ready: Optional[Callable[[], None]] = None
        self._ctx = None
        self._queues: Dict[str, asyncio.Queue] = {}
        self._acked: Dict[str, bool] = {}
        self._locks: Dict[str, asyncio.Lock] = {}
        self._called = set()
        self._tasks = set()

    # ---- wiring -----------------------------------------------------------------

    def attach(self, agent, handle_chat: bool = True, publish_manifest: bool = False):
        '''Call before agent.run().

        handle_chat=True  : this caller owns the chat protocol on the agent.
        handle_chat=False : the agent has its own chat handlers; call feed() and
                            feed_ack() from them (see examples/inside_your_agent.py).
        '''

        @agent.on_event('startup')
        async def _agent_call_startup(ctx):
            self._ctx = ctx
            if self.on_ready is not None:
                self.on_ready()

        if handle_chat:
            agent.include(self.build_protocol(), publish_manifest=publish_manifest)
        return self

    def build_protocol(self):
        protocol = Protocol(spec=chat_protocol_spec)

        @protocol.on_message(ChatMessage)
        async def _agent_call_on_chat(ctx, sender, msg):
            await self.ack(ctx, sender, msg)
            if not self.feed(sender, msg):
                ctx.logger.info('agent_call: chat message from %s ignored (never called)' % sender)

        @protocol.on_message(ChatAcknowledgement)
        async def _agent_call_on_ack(ctx, sender, msg):
            self.feed_ack(sender, msg)

        return protocol

    # ---- inbound ----------------------------------------------------------------

    async def ack(self, ctx, sender, msg) -> None:
        try:
            await ctx.send(sender, ack_for(msg))
        except Exception as exc:
            print('[agent_call] could not acknowledge: ' + str(exc), file=sys.stderr)

    def feed(self, sender: str, msg) -> bool:
        '''Route an inbound ChatMessage. True means it came from an agent this caller
        has called (a reply in flight, or a late one that is dropped), so the host
        agent should not treat it as a user message.'''
        queue = self._queues.get(sender)
        if queue is None:
            return sender in self._called
        text, uris = extract(msg)
        if text or uris:
            queue.put_nowait((text, uris))
        return True

    def feed_ack(self, sender: str, msg=None) -> bool:
        if sender in self._queues:
            self._acked[sender] = True
            return True
        return sender in self._called

    # ---- outbound ---------------------------------------------------------------

    def spawn(self, coro):
        '''Run a flow in the background. Use this from message and startup handlers:
        awaiting ask() there blocks the very reply it waits for.'''
        task = asyncio.ensure_future(coro)
        self._tasks.add(task)
        task.add_done_callback(self._task_done)
        return task

    def _task_done(self, task) -> None:
        self._tasks.discard(task)
        if not task.cancelled() and task.exception() is not None:
            print('[agent_call] background flow failed: ' + repr(task.exception()), file=sys.stderr)

    async def ask(self, address, text, timeout=60.0, retries=1, settle=0.0, ctx=None) -> CallResult:
        '''Send text to address and wait for the first reply that has content.

        timeout : seconds to wait per attempt
        retries : extra attempts after a timeout or failed send (0 for agents that act)
        settle  : after the first reply, keep collecting follow-ups until this many
                  seconds pass without one (for agents that send an interim message)
        '''
        ctx = ctx or self._ctx
        if ctx is None:
            raise AgentCallError('ChatCaller has no context yet: call attach(agent) before agent.run(), or pass ctx=')
        address = _normalise(address)
        lock = self._locks.setdefault(address, asyncio.Lock())
        async with lock:
            queue: asyncio.Queue = asyncio.Queue()
            self._queues[address] = queue
            self._acked[address] = False
            self._called.add(address)
            started = time.monotonic()
            attempts = 0
            delivered = False
            error = 'no attempt made'
            try:
                for _ in range(1 + max(0, int(retries))):
                    attempts += 1
                    try:
                        status = await ctx.send(address, text_message(text))
                    except Exception as exc:
                        error = 'send raised ' + type(exc).__name__ + ': ' + str(exc)
                        await asyncio.sleep(1.0)
                        continue
                    failed, detail = _send_failed(status)
                    if failed:
                        error = 'send failed: ' + detail
                        await asyncio.sleep(1.0)
                        continue
                    delivered = True
                    try:
                        first = await asyncio.wait_for(queue.get(), timeout)
                    except asyncio.TimeoutError:
                        error = 'no reply within %gs' % timeout
                        continue
                    texts = [first[0]]
                    uris = list(first[1])
                    while settle and settle > 0:
                        try:
                            more = await asyncio.wait_for(queue.get(), settle)
                        except asyncio.TimeoutError:
                            break
                        texts.append(more[0])
                        uris.extend(more[1])
                    return CallResult(
                        ok=True,
                        text='\n\n'.join(t for t in texts if t),
                        resources=uris,
                        seconds=round(time.monotonic() - started, 2),
                        acked=self._acked.get(address, False),
                        attempts=attempts,
                    )
                acked = self._acked.get(address, False)
                if not delivered:
                    error += '. Check the address (copy it from the listing) and that the agent is registered.'
                elif acked:
                    error += '. The agent acknowledged, so it is reachable: raise the timeout or check the prompt format.'
                else:
                    error += '. No acknowledgement either: the agent may be offline, or replies cannot reach you (mailbox not connected or no public endpoint).'
                return CallResult(
                    ok=False,
                    seconds=round(time.monotonic() - started, 2),
                    acked=acked,
                    attempts=attempts,
                    error=error,
                )
            finally:
                self._queues.pop(address, None)
                self._acked.pop(address, None)


def load_seed(path: str = '.agent_call_seed') -> str:
    seed = os.environ.get('AGENT_CALL_SEED')
    if seed:
        return seed
    seed_file = Path(path)
    if seed_file.exists():
        return seed_file.read_text().strip()
    seed = secrets.token_hex(32)
    seed_file.write_text(seed + '\n')
    try:
        os.chmod(seed_file, 0o600)
    except OSError:
        pass
    print('[agent_call] created ' + str(seed_file) + ' (your caller identity). Add it to .gitignore.', file=sys.stderr)
    return seed


class StandaloneCaller:
    '''A caller agent on a background thread with a blocking ask().

    For scripts and web apps that are not agents themselves. Create one per
    process and reuse it.

    route: 'mailbox'  replies arrive through an Agentverse mailbox (default)
           'endpoint' replies arrive at a public URL you provide
           'local'    no route; only agents in this process can answer (tests)
    '''

    def __init__(self, name='agent-call', seed=None, port=None, route=None, endpoint=None, warmup=None, companions=None):
        self.name = name
        self.route = route or os.environ.get('AGENT_CALL_ROUTE', 'mailbox')
        self.endpoint = endpoint or os.environ.get('AGENT_CALL_ENDPOINT')
        if self.route not in ('mailbox', 'endpoint', 'local'):
            raise AgentCallError('route must be mailbox, endpoint or local')
        if self.route == 'endpoint' and not self.endpoint:
            raise AgentCallError('route=endpoint needs endpoint=https://your-public-host/submit')
        self.seed = seed or load_seed()
        self.port = int(port or os.environ.get('AGENT_CALL_PORT', '8765'))
        # Give Almanac registration a moment before the first live call.
        self.warmup = (0.0 if self.route == 'local' else 3.0) if warmup is None else float(warmup)
        self.caller = ChatCaller()
        self.address: Optional[str] = None
        self._companions = companions  # test hook: callable(loop) -> list of extra Agents
        self._thread: Optional[threading.Thread] = None
        self._loop = None
        self._main_task = None
        self._ready = threading.Event()
        self._start_lock = threading.Lock()
        self._stopped = False
        self._warmed = False
        self._error: Optional[BaseException] = None

    @property
    def running(self) -> bool:
        return self._thread is not None and not self._stopped

    def _run(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        try:
            kwargs = {}
            if self.route == 'mailbox':
                kwargs['mailbox'] = True
            elif self.route == 'endpoint':
                kwargs['endpoint'] = [self.endpoint]
            agent = Agent(name=self.name, seed=self.seed, port=self.port, loop=loop, **kwargs)
            self.address = agent.address
            self.caller.on_ready = self._ready.set
            self.caller.attach(agent)
            agents = [agent]
            if self._companions is not None:
                agents.extend(self._companions(loop))

            async def _main():
                await asyncio.gather(*(one.run_async() for one in agents))

            self._main_task = loop.create_task(_main())
            loop.run_until_complete(self._main_task)
        except asyncio.CancelledError:
            pass
        except BaseException as exc:  # includes SystemExit from a busy port
            self._error = exc
        finally:
            self._stopped = True
            self._ready.set()

    def start(self, ready_timeout: float = 30.0):
        with self._start_lock:
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name='agent-call', daemon=True)
                self._thread.start()
        if not self._ready.wait(ready_timeout):
            raise AgentCallError('caller agent did not start within %gs' % ready_timeout)
        if self._stopped:
            raise AgentCallError('caller agent is not running: ' + repr(self._error) + ' (port %d busy?)' % self.port)
        return self

    def ask(self, address, text, timeout=60.0, retries=1, settle=0.0) -> CallResult:
        self.start()
        if self.warmup > 0 and not self._warmed:
            time.sleep(self.warmup)
        self._warmed = True
        future = asyncio.run_coroutine_threadsafe(
            self.caller.ask(address, text, timeout=timeout, retries=retries, settle=settle),
            self._loop,
        )
        while True:
            try:
                return future.result(timeout=1.0)
            except concurrent.futures.TimeoutError:
                if self._stopped:
                    future.cancel()
                    raise AgentCallError('caller agent stopped during the call: ' + repr(self._error))

    def stop(self) -> None:
        loop, task, thread = self._loop, self._main_task, self._thread
        if loop is not None and task is not None and not self._stopped:
            loop.call_soon_threadsafe(task.cancel)
        if thread is not None:
            thread.join(timeout=5.0)

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc_info):
        self.stop()
        return False


def call_agent(address, text, timeout=60.0, retries=1, settle=0.0, **caller_kwargs) -> CallResult:
    '''One-shot convenience. For more than one call, keep a StandaloneCaller.'''
    caller = StandaloneCaller(**caller_kwargs)
    try:
        return caller.ask(address, text, timeout=timeout, retries=retries, settle=settle)
    finally:
        caller.stop()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='Send one chat message to an Agentverse agent and print the reply.')
    parser.add_argument('--to', help='agent address, agent1q...')
    parser.add_argument('--text', help='message text')
    parser.add_argument('--timeout', type=float, default=60.0, help='seconds to wait per attempt (default 60)')
    parser.add_argument('--retries', type=int, default=1, help='extra attempts; use 0 for agents that act (default 1)')
    parser.add_argument('--settle', type=float, default=0.0, help='seconds to keep collecting follow-up messages (default 0)')
    parser.add_argument('--route', choices=['mailbox', 'endpoint', 'local'], default=None, help='how replies reach you (default mailbox)')
    parser.add_argument('--endpoint', default=None, help='public URL ending in /submit, for --route endpoint')
    parser.add_argument('--port', type=int, default=None, help='local port (default 8765)')
    parser.add_argument('--setup', action='store_true', help='start the caller and keep it running so you can connect the mailbox')
    parser.add_argument('--json', action='store_true', help='print the result as one JSON line (last line of stdout)')
    args = parser.parse_args(argv)

    if not args.setup and not (args.to and args.text):
        parser.error('--to and --text are required (or use --setup)')

    try:
        caller = StandaloneCaller(route=args.route, endpoint=args.endpoint, port=args.port)
        if args.setup:
            caller.start()
            print('[agent_call] caller address: ' + str(caller.address), file=sys.stderr)
            print('[agent_call] open the Agent Inspector link from the log above, choose Connect, then Mailbox, and sign in to Agentverse.', file=sys.stderr)
            print('[agent_call] leave this running until the log shows the mailbox is connected, then press Ctrl+C.', file=sys.stderr)
            try:
                while caller.running:
                    time.sleep(0.5)
            except KeyboardInterrupt:
                pass
            caller.stop()
            return 0
        try:
            result = caller.ask(args.to, args.text, timeout=args.timeout, retries=args.retries, settle=args.settle)
        finally:
            caller.stop()
    except AgentCallError as exc:
        print('[agent_call] ' + str(exc), file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(asdict(result)))
    else:
        if result.ok:
            print(result.text)
            for uri in result.resources:
                print(uri)
        else:
            print('[agent_call] ' + result.error, file=sys.stderr)
    print(
        '[agent_call] ok=%s seconds=%.1f acked=%s attempts=%d' % (result.ok, result.seconds, result.acked, result.attempts),
        file=sys.stderr,
    )
    sys.stdout.flush()
    return 0 if result.ok else 1


if __name__ == '__main__':
    sys.exit(main())
