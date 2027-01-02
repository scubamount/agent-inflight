// Shared by the two TypeScript hosts. Never pass a host event or invoke a shell.
import { execFile } from "node:child_process";

type Event = "session-start" | "brief" | "pre-tool" | "post-tool" | "session-end";
type Fields = { source?: string; reason?: string; tool?: string; call_id?: string };

export async function hook(harness: "omp" | "opencode", event: Event, sid: string, cwd: string,
    { source, reason, tool, call_id }: Fields, handoffBin?: string): Promise<string> {
    if (!sid || !cwd || (event !== "brief" && process.env.INFLIGHT_MODE === "handoff")) return "";
    try {
        const { promise, resolve } = Promise.withResolvers<string>();
        const env: NodeJS.ProcessEnv = { ...process.env, INFLIGHT_SESSION_ID: sid };
        if (handoffBin !== undefined) env.INFLIGHT_MODE = "handoff";
        const child = execFile(handoffBin ?? "inflight", ["hook", event, "--harness", harness], {
            env,
            timeout: event === "session-start" || event === "brief" ? 4500 : 1200,
            killSignal: "SIGKILL", maxBuffer: 32768, encoding: "utf8",
        }, (error, stdout) => resolve(error ? "" : stdout.trimEnd()));
        // A missing or early-exiting CLI can also close stdin before our write.
        child.stdin?.on("error", () => resolve(""));
        child.stdin?.end(JSON.stringify({ session_id: sid, cwd, source, reason, tool, call_id }));
        return promise;
    } catch {
        return "";
    }
}

// One instance per transcript generation. A failed read is not evidence that
// the previous brief disappeared. A successful empty read is.
export class Brief {
    private last = "";
    private requested = 0;

    async read(harness: "omp" | "opencode", sid: string, cwd: string, executable?: string) {
        const request = ++this.requested;
        const raw = await hook(harness, "brief", sid, cwd, { source: "refresh" }, executable);
        if (!raw) return;
        try {
            const { status, reason, context } = JSON.parse(raw);
            if (typeof context !== "string") return;
            // An unreadable tracker may hide assigned work, so its notice is delivered like a brief.
            const shown = status === "ok" || (status === "error" && reason === "unreadable");
            if (status === "empty" ? context !== "" : !shown || !context.trim()) return;
            return { request, context };
        } catch {
            return;
        }
    }

    // Commit only after the host has checked the destination is still current.
    accept(result: { request: number; context: string } | undefined): string {
        if (!result || result.request !== this.requested || result.context === this.last) return "";
        this.last = result.context;
        return result.context || "[inflight] No brief for this session now. Recheck the tracker and owner before acting on earlier assignments.";
    }
}
