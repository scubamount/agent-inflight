import type { ExtensionAPI, ExtensionContext } from "@oh-my-pi/pi-coding-agent";
import { hook } from "./hook.ts";

const edits = ["bash", "write", "edit", "apply_patch", "ast_edit", "eval"];

function onStart(pi: ExtensionAPI, start: (ctx: ExtensionContext, source: string) => void | Promise<void>) {
    pi.on("session_start", (_, ctx) => start(ctx, ctx.sessionManager.getLeafId() ? "resume" : "startup"));
    pi.on("session_switch", ({ reason }, ctx) => start(ctx, reason === "resume" ? "resume" : "new"));
    pi.on("session_branch", (_, ctx) => start(ctx, "new"));
    pi.on("session_clear", (_, ctx) => start(ctx, "clear"));
    pi.on("session_compact", (_, ctx) => start(ctx, "compact"));
}

// Defer the read, not just delivery: ownership may change while a tab is idle.
export function handoffs(pi: ExtensionAPI, executable = "inflight") {
    const due = new Map<string, string>();
    function schedule(ctx: ExtensionContext, source: string) {
        if (ctx.agent?.kind !== "sub") due.set(ctx.sessionManager.getSessionId(), source);
    }
    onStart(pi, schedule);
    pi.on("session_shutdown", (_, ctx) => { due.delete(ctx.sessionManager.getSessionId()); });
    pi.on("before_agent_start", async (event, ctx) => {
        if (event.reason !== "prompt" || ctx.agent?.kind === "sub") return;
        const sid = ctx.sessionManager.getSessionId();
        const source = due.get(sid);
        if (!source) return;
        due.delete(sid);
        const content = await hook("omp", "session-start", sid, ctx.cwd, { source }, executable);
        if (content) return { message: { customType: "inflight", content, display: false, attribution: "agent" } };
    });
}

export default function inflight(pi: ExtensionAPI) {
    if (process.env.INFLIGHT_MODE === "handoff") return handoffs(pi);
    const pending = new Map<string, Promise<string>>();

    async function start(ctx: ExtensionContext, source: string) {
        const sid = ctx.sessionManager.getSessionId();
        const brief = hook("omp", "session-start", sid, ctx.cwd, { source });
        pending.set(sid, brief);
        await brief;
    }

    onStart(pi, start);

    // During a switch OMP may still replace the transcript. Deliver with the
    // next actual prompt, not via a new turn or a message to the old session.
    pi.on("before_agent_start", async (event, ctx) => {
        if (event.reason === "revive") return;
        const sid = ctx.sessionManager.getSessionId();
        const brief = pending.get(sid);
        pending.delete(sid);
        const content = await brief;
        if (content) return { message: { customType: "inflight", content, display: false, attribution: "user" } };
    });

    pi.on("tool_call", async (event, ctx) => {
        // OMP treats a thrown pre-exec handler as a veto.
        try {
            if (!edits.includes(event.toolName)) return;
            const additionalContext = await hook("omp", "pre-tool", ctx.sessionManager.getSessionId(), ctx.cwd,
                { tool: event.toolName, call_id: event.toolCallId });
            if (additionalContext) return { additionalContext };
        } catch { /* advisory only */ }
    });
    pi.on("tool_result", async ({ toolName, toolCallId }, ctx) => {
        if (edits.includes(toolName)) {
            await hook("omp", "post-tool", ctx.sessionManager.getSessionId(), ctx.cwd,
                { tool: toolName, call_id: toolCallId });
        }
    });
    pi.on("session_shutdown", async (_, ctx) => {
        const sid = ctx.sessionManager.getSessionId();
        pending.delete(sid);
        await hook("omp", "session-end", sid, ctx.cwd, { reason: "shutdown" });
    });
}
