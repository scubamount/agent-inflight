// Shared by the two TypeScript hosts. Never pass a host event or invoke a shell.
import { execFile } from "node:child_process";

type Event = "session-start" | "pre-tool" | "post-tool" | "session-end";
type Fields = { source?: string; reason?: string; tool?: string; call_id?: string };

export async function hook(harness: "omp" | "opencode", event: Event, sid: string, cwd: string,
    { source, reason, tool, call_id }: Fields, handoffBin?: string): Promise<string> {
    if (!sid || !cwd || (event !== "session-start" && process.env.INFLIGHT_MODE === "handoff")) return "";
    try {
        const { promise, resolve } = Promise.withResolvers<string>();
        const env: NodeJS.ProcessEnv = { ...process.env, INFLIGHT_SESSION_ID: sid };
        if (handoffBin) env.INFLIGHT_MODE = "handoff";
        const child = execFile(handoffBin ?? "inflight", ["hook", event, "--harness", harness], {
            env,
            timeout: event === "session-start" ? 4500 : 1200,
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
