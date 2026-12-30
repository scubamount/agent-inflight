// Run from test_modern_adapters.py with an isolated tracker and CLI on PATH.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync } from "node:fs";
import { join } from "node:path";
import omp, { handoffs } from "../adapters/omp/index.ts";
import opencode from "../adapters/opencode/index.ts";

const [alpha, beta] = ["ses_alpha", "ses_beta"];
const directory = process.cwd();
const host = process.argv[2];
const forbidden = () => { throw Error("accessed arguments"); };
const tool = { sessionID: alpha, tool: "shell", id: "a", get input() { return forbidden(); } };
function me(env, sid) {
    assert.equal(execFileSync("inflight", ["me"], { env: { ...process.env, ...env }, encoding: "utf8" }).trim(),
        `[session ${sid}]`);
}

const mode = process.env.INFLIGHT_MODE;
const privateCLI = process.env.PRIVATE_CLI;
const narrow = mode === "handoff" || !!privateCLI;
const notice = "[inflight] No brief for this session now. Recheck the tracker and owner before acting on earlier assignments.";
function change(sid, ...args) {
    execFileSync(privateCLI ?? "inflight", args, { env: { ...process.env, INFLIGHT_SESSION_ID: sid } });
}

async function refresh(prompt) {
    assert.equal(await prompt(), "");
    change(alpha, "update", "aaaaaa", "--next", "Recheck artifact");
    const responses = await Promise.all([prompt(), prompt()]);
    assert.equal(responses.filter(Boolean).length, 1);
    assert.match(responses.join(""), /Recheck artifact/);
    assert.equal(await prompt(), "");

    for (const [reply, code] of [
        ["", 0], ["{", 0], ['{"status":"error","context":"private"}', 0],
        ['{"status":"ok","context":" "}', 0], ['{"status":"empty"}', 0], ['{"status":"empty","context":null}', 0],
        ['{"status":"empty","context":"malformed"}', 0], ['{"status":"empty","context":""}', 1],
    ]) {
        process.env.TEST_REPLY = reply;
        process.env.TEST_EXIT = String(code);
        assert.equal(await prompt(), "");
        delete process.env.TEST_REPLY;
        delete process.env.TEST_EXIT;
        assert.equal(await prompt(), "", "failed read must not forget the previous delivery");
    }
    process.env.TEST_REPLY = '{"status":"empty","context":""}';
    const stale = prompt();
    await Promise.resolve(); // OpenCode awaits session readiness before spawning the CLI.
    delete process.env.TEST_REPLY;
    assert.deepEqual(await Promise.all([stale, prompt()]), ["", ""]);
    process.env.TEST_REPLY = '{"status":"empty","context":""}';
    assert.equal(await prompt(), notice);
    assert.equal(await prompt(), "");
    delete process.env.TEST_REPLY;
    assert.match(await prompt(), /Recheck artifact/);

    if (!narrow) return;

    change(beta, "handoff", "bbbbbb", "--to", alpha, "--next", "Review second release");
    process.env.TEST_REPLY = '{"status":"error","context":""}';
    assert.equal(await prompt(), "");
    delete process.env.TEST_REPLY;
    assert.match(await prompt(), /Review second release/);
    assert.equal(await prompt(), "");
}

if (host === "handoff") {
    const events = {};
    omp({ on(name, handler) { events[name] = handler; } });
    const ctx = { cwd: directory, sessionManager: { getSessionId: () => beta, getLeafId: () => null } };
    const prompt = (reason = "prompt", context = ctx) => events.before_agent_start({ reason }, context);
    const write = (...args) => execFileSync("inflight", args, {
        encoding: "utf8", env: { ...process.env, PI_SESSION_ID: alpha },
    });
    await events.session_start({}, ctx);
    assert.equal(await prompt("revive"), undefined);
    assert.equal(await prompt(), undefined);
    const { id } = JSON.parse(write("add", "Review release", "Private body", "--json"));
    write("handoff", id, "--to", beta, "--next", "Inspect the release build");
    const first = await prompt();
    assert.equal(first.message.attribution, "agent");
    assert.match(first.message.content, /Inspect the release build/);
    assert.doesNotMatch(first.message.content, /Private body/);
    assert.equal(await prompt(), undefined);
    await events.session_compact({}, ctx);
    assert.match((await prompt()).message.content, /Inspect the release build/);
    const child = { ...ctx, agent: { kind: "sub" } };
    await events.session_start({}, child);
    assert.equal(await prompt("prompt", child), undefined);
    assert.equal(await prompt(), undefined);
    change(beta, "done", id);
    const cleared = await prompt();
    assert.equal(cleared.message.attribution, "agent");
    assert.equal(cleared.message.display, false);
    assert.equal(cleared.message.content, notice);
    assert.equal(await prompt(), undefined);
    await events.session_compact({}, ctx);
    assert.equal(await prompt(), undefined);
    await events.session_shutdown({}, ctx);
} else if (host === "omp" || host === "missing") {
    const events = {};
    const pi = { on(name, handler) { events[name] = handler; } };
    if (privateCLI) handoffs(pi, privateCLI);
    else omp(pi);
    const ctx = sid => ({ cwd: directory, sessionManager: { getSessionId: () => sid, getLeafId: () => null } });
    const a = ctx(alpha), b = { ...ctx(beta), cwd: join(process.env.HOME, "second") };
    const call = { toolName: "bash", toolCallId: "1", get input() { return forbidden(); } };
    await Promise.all([events.session_start({}, a), events.session_switch({ reason: "resume" }, b)]);
    const prompt = async context => {
        const result = await events.before_agent_start({ reason: "prompt" }, context);
        if (result) assert.equal(result.message.attribution, "agent");
        return result?.message.content ?? "";
    };
    if (host === "missing") {
        assert.equal(await prompt(a), "");
        assert.equal(await events.tool_call?.(call, a), undefined);
    } else {
        if (narrow) {
            const sub = { ...ctx("delegated"), agent: { kind: "sub" } };
            await events.session_start({}, sub);
            assert.equal(await prompt(sub), "");
            assert.equal(await events.before_agent_start({ reason: "revive" }, b), undefined);
            assert.equal(existsSync(join(process.env.HOME, "calls.jsonl")), false);
        }
        const switching = prompt(b);
        b.sessionManager = a.sessionManager;
        assert.equal(await switching, "");
        b.sessionManager = ctx(beta).sessionManager;
        const replaced = prompt(b);
        await events.session_switch({ reason: "resume" }, a);
        assert.equal(await replaced, "");
        const second = await prompt(b);
        assert.match(second, narrow ? /publish beta/ : /Beta detail/);
        if (narrow) assert.doesNotMatch(second, /publish alpha|Beta detail|Alpha detail/);
        const expected = narrow ? /publish alpha/ : /Alpha detail/;
        assert.match(await prompt(a), expected);
        assert.equal(await prompt(a), "");
        await events.session_compact({}, a);
        assert.equal(await events.before_agent_start({ reason: "revive" }, a), undefined);
        assert.match(await prompt(a), expected);
        await refresh(() => prompt(a));
        const warning = await events.tool_call?.(call, a);
        if (narrow) assert.equal(warning, undefined);
        else {
            assert.match(warning.additionalContext, /peer/);
            assert.deepEqual(Object.keys(warning), ["additionalContext"]);
        }
        await events.tool_result?.(call, a);
        await events.session_shutdown({}, a);
    }
} else if (host === "opencode") {
    const callbacks = {};
    const hook = async (name, fn) => { callbacks[name] = fn; };
    const created = Promise.withResolvers(), close = Promise.withResolvers(), ended = Promise.withResolvers();
    const compact = Promise.withResolvers(), compacted = Promise.withResolvers();
    const location = { directory };
    const dispose = await opencode.setup({
        location, shell: { hook }, tool: { hook },
        session: { hook, get: async () => ({ location: { directory: process.env.HOME }, subpath: "second" }) },
        event: {
            async *subscribe({ types }) {
                if (types.includes("session.created")) yield { type: "session.created", data: { sessionID: alpha, location } };
                created.resolve();
                await compact.promise;
                if (types.includes("session.compaction.ended")) yield { type: "session.compaction.ended", data: { sessionID: alpha } };
                compacted.resolve();
                await close.promise;
                if (types.includes("session.archived")) yield { type: "session.archived", data: { sessionID: alpha } };
                ended.resolve();
            }
        },
    });
    await created.promise;
    const context = async sessionID => {
        const system = [];
        await callbacks.context({ sessionID, system });
        return system.map(part => part.text).join("\n");
    };
    const [a, b] = await Promise.all([context(alpha), context(beta)]);
    assert.match(a, narrow ? /publish alpha/ : /Alpha detail/);
    assert.match(b, narrow ? /publish beta/ : /Beta detail/);
    assert.equal(await context(alpha), "");
    compact.resolve();
    await compacted.promise;
    assert.match(await context(alpha), narrow ? /publish alpha/ : /Alpha detail/);
    const other = { sessionID: beta, tool: "write", id: "a" };
    await Promise.all([callbacks["execute.before"](tool), callbacks["execute.before"](other)]);
    for (const event of [other, tool]) {
        const env = { PATH: process.env.PATH };
        await callbacks["create.before"]({ env, get command() { return forbidden(); } });
        // The shell tool sets this only after create.before returns.
        env.OPENCODE_SESSION_ID = event.sessionID;
        me(env, event.sessionID);
        await callbacks["execute.after"](event);
    }
    assert.equal(await context(beta), "");
    if (narrow) assert.equal(await context(alpha), "");
    else assert.match(await context(alpha), /peer/);
    await refresh(() => context(alpha));
    close.resolve();
    await ended.promise;
    dispose();
} else if (host === "v1") {
    const hooks = await opencode.server({ directory });
    const info = { id: alpha, directory };
    await hooks.event({ event: { type: "session.created", properties: { info } } });
    const event = { sessionID: alpha, tool: "bash", callID: "1", get args() { return forbidden(); } };
    const env = {}, system = [];
    await hooks["shell.env"](event, { env });
    me(env, alpha);
    await hooks["experimental.chat.system.transform"](event, { system });
    assert.match(system[0], narrow ? /publish alpha/ : /Alpha detail/);
    await hooks["tool.execute.before"](event, event);
    await hooks["tool.execute.after"](event, {});
    await hooks["experimental.chat.system.transform"](event, { system });
    if (narrow) assert.equal(system.length, 1);
    else assert.match(system[1], /peer/);
    const prompt = async () => {
        const system = [];
        await hooks["experimental.chat.system.transform"](event, { system });
        return system.join("\n");
    };
    assert.equal(await prompt(), "");
    await hooks.event({ event: { type: "session.compacted", properties: { sessionID: alpha } } });
    assert.match(await prompt(), narrow ? /publish alpha/ : /Alpha detail/);
    await refresh(prompt);
    await hooks.event({ event: { type: "session.deleted", properties: { info } } });
} else throw Error(`unknown host: ${host}`);
assert.equal(process.env.INFLIGHT_SESSION_ID, "outer");
assert.equal(process.env.INFLIGHT_MODE, mode);
