// Starts and stops the MCP Inspector as the dashboard asks, through two small files on a volume of these two only.
// On when the container starts, unless the dashboard turned it off before: that request outlives a restart. Turning off
// ends this process, and with it the container: Docker kills whatever the Inspector started, and starts it again.
// The Inspector makes its own random token at each start; its output is dropped, because its first lines name that token.
import { spawn } from "node:child_process";
import {
  closeSync, constants, lstatSync, mkdirSync, openSync, readSync, readdirSync, renameSync, rmSync, statSync, writeFileSync,
} from "node:fs";
import { connect } from "node:net";
import { networkInterfaces } from "node:os";
import { join } from "node:path";

const env = process.env;
const DIR = env.CONTROL_DIR ?? "/control";
const REQUEST = join(DIR, "inspector.json");
const STATUS = join(DIR, "status.json");
const HOME = env.INSPECTOR_HOME ?? "/tmp/home";
const ENTRY = env.INSPECTOR_ENTRY ?? "/app/node_modules/@modelcontextprotocol/inspector/clients/launcher/build/index.js";
const SERVER_URL = env.MCP_SERVER_URL ?? "http://mcp:8090/mcp";
const PORT = Number(env.INSPECTOR_PORT ?? 6274);
const PUBLISHED = Number(env.PUBLISHED_PORT || PORT);
const START_TIMEOUT_MS = Number(env.START_TIMEOUT_MS ?? 30_000);
const POLL_MS = Number(env.POLL_MS ?? 1_000);
const STATUS_MAX_AGE_MS = 10_000;

// A plain address of this container. Every interface would need the Inspector's own safety check switched off.
const address = () =>
  env.BIND_ADDRESS ??
  Object.values(networkInterfaces()).flat().find((n) => n.family === "IPv4" && !n.internal)?.address ??
  "127.0.0.1";

const write = (path, value) => {
  writeFileSync(`${path}.new`, JSON.stringify(value), { mode: 0o600 });
  renameSync(`${path}.new`, path);
};

// Only a plain file is read: a planted pipe would never answer, and the switch would hang.
const read = () => {
  if (!lstatSync(REQUEST).isFile()) throw new Error("no plain file");
  const fd = openSync(REQUEST, constants.O_RDONLY | constants.O_NONBLOCK | constants.O_NOFOLLOW);
  try {
    const buffer = Buffer.alloc(1024);
    return JSON.parse(buffer.toString("utf8", 0, readSync(fd, buffer, 0, buffer.length, 0)));
  } finally {
    closeSync(fd);
  }
};

const request = () => {
  try {
    const found = read();
    const { mtimeMs, ino } = statSync(REQUEST);
    return { on: found?.on === true, id: `${ino}:${mtimeMs}` };
  } catch {
    return { on: false, id: "" };
  }
};

// A request that cannot be read is none: only a whole "off" keeps it off at a start.
const turnedOff = () => {
  try {
    return read()?.on === false;
  } catch {
    return false;
  }
};

const listens = (host) =>
  new Promise((resolve) => {
    const socket = connect({ host, port: PORT, timeout: 500 });
    const done = (yes) => (socket.destroy(), resolve(yes));
    socket.once("connect", () => done(true)).once("error", () => done(false)).once("timeout", () => done(false));
  });

const killGroup = (child, signal) => {
  try {
    process.kill(-child.pid, signal); // the commands it started, too
  } catch {
    // already gone
  }
};

let child = null;
let state = "off";
let failedRequest = "";
let host = "";
let startedAt = 0;

const start = (id) => {
  rmSync(HOME, { recursive: true, force: true });
  mkdirSync(HOME, { recursive: true, mode: 0o700 });
  host = address();
  startedAt = Date.now();
  state = "starting";
  const mine = spawn(process.execPath, [ENTRY, "--web", "--transport", "http", "--server-url", SERVER_URL], {
    detached: true,
    stdio: "ignore",
    cwd: HOME,
    env: {
      HOME,
      PATH: "/nodejs/bin",
      HOST: host,
      CLIENT_PORT: String(PORT),
      ALLOWED_ORIGINS: `http://127.0.0.1:${PUBLISHED},http://localhost:${PUBLISHED}`,
      MCP_AUTO_OPEN_ENABLED: "false",
      MCP_INSPECTOR_SECRET_STORE: "memory",
      MCP_STORAGE_DIR: join(HOME, "storage"),
    },
  });
  child = mine;
  mine.once("error", () => fail(mine, id));
  mine.once("exit", () => fail(mine, id));
};

const fail = (gone, id) => {
  if (child !== gone) return; // stopped on purpose
  child = null;
  state = "failed";
  failedRequest = id;
  console.log("inspector: ended by itself");
};

// The whole container: a program that left the process group would live on.
const end = (why) => {
  console.log(`inspector: ${why}`);
  if (child) killGroup(child, "SIGKILL");
  rmSync(STATUS, { recursive: true, force: true }); // an old "on" would send the dashboard to a closed port
  process.exit(0);
};

const step = async () => {
  const wanted = request();
  if (!wanted.on) {
    if (child || state !== "off") end("turned off");
  } else if (!child && wanted.id !== failedRequest) {
    if (await listens(address())) end("something else listens on the port");
    start(wanted.id);
  } else if (child && state === "starting") {
    if (await listens(host)) state = child ? "on" : state;
    else if (child && Date.now() - startedAt > START_TIMEOUT_MS) {
      killGroup(child, "SIGKILL"); // its exit is noted as a failure
    }
  }
  write(STATUS, { state });
};

const run = async () => {
  process.umask(0o077);
  const on = !turnedOff();
  for (const name of readdirSync(DIR)) rmSync(join(DIR, name), { recursive: true, force: true });
  write(REQUEST, { on });
  for (const signal of ["SIGTERM", "SIGINT"]) {
    process.once(signal, () => {
      end("stopped");
    });
  }
  console.log(`inspector: ${on ? "starting" : "off, waiting for the dashboard"}`);
  for (;;) {
    try {
      await step();
    } catch (error) {
      console.log(`inspector: ${error?.code ?? error?.name}`);
    }
    await new Promise((resolve) => setTimeout(resolve, POLL_MS));
  }
};

const healthy = () => {
  try {
    return Date.now() - statSync(STATUS).mtimeMs < STATUS_MAX_AGE_MS;
  } catch {
    return false;
  }
};

if (process.argv[2] === "health") process.exit(healthy() ? 0 : 1);
else await run();
