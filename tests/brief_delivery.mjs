// Runs brief-delivery.json against one TypeScript host. Started by test_modern_adapters.py.
// To check another adapter, add a host: start a session, then return prompt() and compact().
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import omp from "../adapters/omp/index.ts";
import opencode from "../adapters/opencode/index.ts";

const sessionID = "ses_alpha";
const directory = process.cwd();

const hosts = {
    async omp() {
        const on = {};
        omp({ on(name, handler) { on[name] = handler; } });
        const ctx = { cwd: directory, sessionManager: { getSessionId: () => sessionID, getLeafId: () => null } };
        await on.session_start({}, ctx);
        return {
            prompt: async () => (await on.before_agent_start({ reason: "prompt" }, ctx))?.message.content,
            compact: () => on.session_compact({}, ctx),
        };
    },
    async opencode() {
        const on = {};
        const hook = async (name, handler) => { on[name] = handler; };
        const compact = Promise.withResolvers(), compacted = Promise.withResolvers();
        await opencode.setup({
            location: { directory }, shell: { hook }, tool: { hook },
            session: { hook, get: async () => ({ location: { directory } }) },
            event: {
                async *subscribe() {
                    await compact.promise;
                    yield { type: "session.compaction.ended", data: { sessionID } };
                    compacted.resolve();
                },
            },
        });
        return {
            async prompt() {
                const system = [];
                await on.context({ sessionID, system });
                return system.map(part => part.text).join("\n");
            },
            compact() {
                compact.resolve();
                return compacted.promise;
            },
        };
    },
    async v1() {
        const hooks = await opencode.server({ directory });
        const send = (type, properties) => hooks.event({ event: { type, properties } });
        await send("session.created", { info: { id: sessionID, directory } });
        return {
            async prompt() {
                const system = [];
                await hooks["experimental.chat.system.transform"]({ sessionID }, { system });
                return system.join("\n");
            },
            compact: () => send("session.compacted", { sessionID }),
        };
    },
};

const { steps } = JSON.parse(readFileSync(new URL("brief-delivery.json", import.meta.url), "utf8"));
const host = await hosts[process.argv[2]]();
for (const { state, reply, stdout = JSON.stringify(reply), exit = 0, compacted, gives } of steps) {
    if (compacted) await host.compact();
    process.env.TEST_REPLY = stdout;
    process.env.TEST_EXIT = String(exit);
    assert.equal(await host.prompt() || null, gives, state);
}
