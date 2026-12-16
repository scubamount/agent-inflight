import { delimiter, join } from "node:path";
import { fileURLToPath } from "node:url";
import type { Plugin } from "@opencode/plugin";
import type { Plugin as V1Plugin } from "@opencode-ai/plugin";
import { hook } from "../omp/hook.ts";

const edits = ["shell", "bash", "write", "edit", "patch", "apply_patch", "multiedit"];
type Session = { cwd: string; brief?: Promise<string>; warning?: string };

// A server hosts multiple sessions, even within one directory. Neither an idle
// event nor unloading a plugin means the user has closed a session.
function tracker(directory: string) {
    const sessions = new Map<string, Session>();

    function start(sid: string, cwd: string, source: string) {
        const state = { cwd, brief: hook("opencode", "session-start", sid, cwd, { source }) };
        sessions.set(sid, state);
        return state;
    }
    return {
        created(sid: string, cwd: string) {
            if (!sessions.has(sid)) start(sid, cwd, "new");
        },
        compact(sid: string) {
            const state = sessions.get(sid);
            if (state) state.brief = hook("opencode", "session-start", sid, state.cwd, { source: "compact" });
        },
        async context(sid: string, locate?: () => Promise<string>) {
            if (!sid) return "";
            if (!sessions.has(sid)) {
                // First request after resuming an existing session or reloading the plugin.
                const cwd = locate ? await locate().catch(() => directory) : directory;
                if (!sessions.has(sid)) start(sid, cwd, "resume");
            }
            const state = sessions.get(sid)!;
            const { brief, warning } = state;
            delete state.brief;
            delete state.warning;
            return [await brief, warning].filter(Boolean).join("\n");
        },
        async tool(event: "pre-tool" | "post-tool", sid: string, tool: string, call_id: string) {
            if (!sid || !edits.includes(tool)) return;
            const state = sessions.get(sid);
            const text = await hook("opencode", event, sid, state?.cwd ?? directory, { tool, call_id });
            // No permission decision or result rewriting. Context is per model call.
            if (state && text) state.warning = text;
        },
        async end(sid: string, reason: string) {
            const state = sessions.get(sid);
            sessions.delete(sid);
            if (!state || reason === "session.moved") return;
            await state.brief;
            await hook("opencode", "session-end", sid, state.cwd, { reason });
        },
    };
}

async function setup(ctx: Plugin.Context) {
    const current = tracker(ctx.location.directory);
    const bin = fileURLToPath(new URL(".", import.meta.url));
    await ctx.shell.hook("create.before", ({ env }) => {
        // V2 sets OPENCODE_SESSION_ID *after* this hook. Resolve it at exec,
        // not from the server environment or another concurrent tool call.
        if (env.PATH) env.PATH = bin + delimiter + env.PATH;
    });
    await ctx.session.hook("context", async ({ sessionID, system }) => {
        const text = await current.context(sessionID, async () => {
            const info = await ctx.session.get({ sessionID }, { signal: AbortSignal.timeout(800) });
            return join(info.location.directory, info.subpath ?? "");
        });
        if (text) system.push({ type: "text", text });
    });
    await ctx.tool.hook("execute.before", ({ sessionID, tool, id }) => current.tool("pre-tool", sessionID, tool, id));
    await ctx.tool.hook("execute.after", ({ sessionID, tool, id }) => current.tool("post-tool", sessionID, tool, id));

    const controller = new AbortController();
    const events = ctx.event.subscribe({ signal: controller.signal, types: [
        "session.created", "session.compaction.ended", "session.archived", "session.deleted", "session.moved",
    ] });
    async function observe() {
        for await (const event of events) {
            const sid = event.data.sessionID;
            if (event.type === "session.created") {
                const { location, subpath } = event.data;
                if (location.directory === ctx.location.directory && location.workspaceID === ctx.location.workspaceID) {
                    current.created(sid, join(location.directory, subpath ?? ""));
                }
            } else if (event.type === "session.compaction.ended") current.compact(sid);
            else await current.end(sid, event.type);
        }
    }
    void observe().catch(() => { /* The stream also closes on unload. */ });
    return () => controller.abort();
}

// OpenCode 1.18.29+ reads server(); V2 reads setup(). Both SDK imports are type-only.
const server: V1Plugin = async ({ directory }) => {
    const current = tracker(directory);
    return {
        async event({ event }) {
            if (event.type === "session.created") {
                const { id, directory } = event.properties.info;
                current.created(id, directory);
            } else if (event.type === "session.compacted") current.compact(event.properties.sessionID);
            else if (event.type === "session.deleted") await current.end(event.properties.info.id, event.type);
        },
        async "shell.env"({ sessionID }, { env }) {
            if (sessionID) env.INFLIGHT_SESSION_ID = sessionID;
        },
        async "experimental.chat.system.transform"({ sessionID }, { system }) {
            if (!sessionID) return;
            const text = await current.context(sessionID);
            if (text) system.push(text);
        },
        "tool.execute.before": ({ sessionID, tool, callID }) => current.tool("pre-tool", sessionID, tool, callID),
        "tool.execute.after": ({ sessionID, tool, callID }) => current.tool("post-tool", sessionID, tool, callID),
    };
};

export default { id: "agent-inflight", setup, server };
