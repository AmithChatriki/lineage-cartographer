// Runs the tracer itself, in the visitor's browser and off the page's own thread.
import { loadPyodide } from "./python/pyodide.mjs";

const here = new URL(".", import.meta.url).href;

async function start() {
  const [python, code] = await Promise.all([
    loadPyodide({ indexURL: `${here}python/` }),
    fetch(`${here}python/cartographer.zip`).then(answer => answer.arrayBuffer()),
  ]);
  python.unpackArchive(code, "zip");
  return { python, live: python.pyimport("live") };
}

const started = start();

const answers = {
  async open({ bytes, example }) {
    const { python, live } = await started;
    const content = new Uint8Array(bytes ?? await (await fetch(`${here}projects/${example}.manifest`)).arrayBuffer());
    const gzipped = content[0] === 0x1f && content[1] === 0x8b;
    const path = gzipped ? "manifest.json.gz" : "manifest.json";
    python.FS.writeFile(path, content);
    postMessage({ news: "Reading the code of every table" });
    return live.open_project(path);
  },
  async route({ id, column, direction }) {
    return (await started).live.route(id, column, direction);
  },
  async flags() {
    return (await started).live.flags();
  },
};

onmessage = async ({ data }) => {
  try {
    postMessage({ call: data.call, answer: JSON.parse(await answers[data.ask](data)) });
  } catch (error) {
    postMessage({ call: data.call, failed: String(error?.message ?? error).trim().split("\n").at(-1) });
  }
};
