import type { ExtensionAPI, ExtensionContext } from "@oh-my-pi/pi-coding-agent";
import { Brief, hook } from "./hook.ts";

const edits = ["bash", "write", "edit", "apply_patch", "ast_edit", "eval"];

function delivery(pi: ExtensionAPI, executable?: string) {
    const sessions = new Map<string, Brief>();
    const narrow = executable !== undefined;
    let switches = 0;
    async function start(ctx: ExtensionContext, source: string) {
        if (narrow && ctx.agent?.kind === "sub") return;
        const sid = ctx.sessionManager.getSessionId();
        sessions.set(sid, new Brief());
        if (!narrow) await hook("omp", "session-start", sid, ctx.cwd, { source });
    }
    pi.on("session_start", (_, ctx) => start(ctx, ctx.sessionManager.getLeafId() ? "resume" : "startup"));
    pi.on("session_switch", ({ reason }, ctx) => {
        switches++;
        return start(ctx, reason === "resume" ? "resume" : "new");
    });
    pi.on("session_branch", (_, ctx) => start(ctx, "new"));
    pi.on("session_clear", (_, ctx) => start(ctx, "clear"));
    pi.on("session_compact", (_, ctx) => start(ctx, "compact"));
    pi.on("session_shutdown", async (_, ctx) => {
        if (narrow && ctx.agent?.kind === "sub") return;
        const sid = ctx.sessionManager.getSessionId();
        sessions.delete(sid);
        if (!narrow) await hook("omp", "session-end", sid, ctx.cwd, { reason: "shutdown" });
    });

    // Read at each prompt, not on tab activation: the owner can change while idle.
    pi.on("before_agent_start", async (event, ctx) => {
        if (event.reason === "revive" || (narrow && (event.reason !== "prompt" || ctx.agent?.kind === "sub"))) return;
        const tab = switches;
        const sid = ctx.sessionManager.getSessionId();
        const brief = sessions.get(sid);
        if (!brief) return;
        const result = await brief.read("omp", sid, ctx.cwd, executable);
        if (tab !== switches || sessions.get(sid) !== brief || ctx.sessionManager.getSessionId() !== sid) return;
        const content = brief.accept(result);
        if (content) return { message: { customType: "inflight", content, display: false, attribution: "agent" } };
    });
}

export function handoffs(pi: ExtensionAPI, executable = "inflight") {
    delivery(pi, executable);
}

export default function inflight(pi: ExtensionAPI) {
    if (process.env.INFLIGHT_MODE === "handoff") return handoffs(pi);
    delivery(pi);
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
}
