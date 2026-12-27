// Run from test_modern_adapters.py with an isolated tracker and CLI on PATH.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import omp from "../adapters/omp/index.ts";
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
    await events.session_shutdown({}, ctx);
} else if (host === "omp" || host === "missing") {
    const events = {};
    omp({ on(name, handler) { events[name] = handler; } });
    const ctx = sid => ({ cwd: directory, sessionManager: { getSessionId: () => sid, getLeafId: () => null } });
    const a = ctx(alpha), b = ctx(beta);
    const call = { toolName: "bash", toolCallId: "1", get input() { return forbidden(); } };
    await Promise.all([events.session_start({}, a), events.session_switch({ reason: "resume" }, b)]);
    const prompt = async context => (await events.before_agent_start({ reason: "prompt" }, context))?.message.content;
    if (host === "missing") {
        assert.equal(await prompt(a), undefined);
        assert.equal(await events.tool_call(call, a), undefined);
    } else {
        assert.match(await prompt(b), /Beta detail/);
        assert.match(await prompt(a), /Alpha detail/);
        assert.equal(await prompt(a), undefined);
        await events.session_compact({}, a);
        assert.match(await prompt(a), /Alpha detail/);
        const warning = await events.tool_call(call, a);
        assert.match(warning.additionalContext, /peer/);
        assert.deepEqual(Object.keys(warning), ["additionalContext"]);
        await events.tool_result(call, a);
        await events.session_shutdown({}, a);
    }
} else if (host === "opencode") {
    const callbacks = {};
    const hook = async (name, fn) => { callbacks[name] = fn; };
    const created = Promise.withResolvers(), close = Promise.withResolvers(), ended = Promise.withResolvers();
    const location = { directory };
    const dispose = await opencode.setup({
        location, shell: { hook }, tool: { hook },
        session: { hook, get: async () => ({ location: { directory: process.env.HOME }, subpath: "second" }) },
        event: {
            async *subscribe({ types }) {
                if (types.includes("session.created")) yield { type: "session.created", data: { sessionID: alpha, location } };
                created.resolve();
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
    assert.match(a, /Alpha detail/);
    assert.match(b, /Beta detail/);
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
    assert.match(await context(alpha), /peer/);
    assert.equal(await context(alpha), "");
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
    assert.match(system[0], /Alpha detail/);
    await hooks["tool.execute.before"](event, event);
    await hooks["tool.execute.after"](event, {});
    await hooks["experimental.chat.system.transform"](event, { system });
    assert.match(system[1], /peer/);
    await hooks.event({ event: { type: "session.deleted", properties: { info } } });
} else throw Error(`unknown host: ${host}`);
assert.equal(process.env.INFLIGHT_SESSION_ID, "outer");
