import { spawn } from "node:child_process";

function run(script) {
  const args = ["run", script];
  const [command, argv] =
    process.platform === "win32"
      ? [process.env.ComSpec ?? "cmd.exe", ["/d", "/s", "/c", "npm.cmd", ...args]]
      : ["npm", args];
  return spawn(command, argv, { stdio: "inherit" });
}

const children = [run("dev:member"), run("dev:owner")];

let stopping = false;
function stop(code) {
  if (stopping) return;
  stopping = true;
  for (const child of children) {
    if (child.exitCode === null) child.kill();
  }
  process.exitCode = code;
}

process.on("SIGINT", () => stop(0));
process.on("SIGTERM", () => stop(0));
for (const child of children) {
  child.on("exit", (code) => {
    if (!stopping) {
      for (const other of children) {
        if (other !== child && other.exitCode === null) other.kill();
      }
      process.exitCode = code ?? 1;
    }
  });
}
