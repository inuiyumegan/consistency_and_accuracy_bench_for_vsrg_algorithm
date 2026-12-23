#!/usr/bin/env node
// Standalone CAB-VA SP baseline runner: Etterna MinaCalc 0.72.3 (WASM).
// Zero external repository or npm dependencies; requires only Node.js.
//
// Modes:
//   1) One-shot:  node minacalc_0723_cli.mjs <osu_file>   -> prints float Overall MSD
//   2) Server:    node minacalc_0723_cli.mjs --server
//      Reads newline-delimited JSON requests from stdin:
//        {"id": 1, "file": "/path/to/map.osu"}
//      Writes one JSON response line per request to stdout:
//        {"id": 1, "difficulty": 24.51, "status": "ok"}

import fs from "node:fs";
import { readFile } from "node:fs/promises";
import path from "node:path";
import readline from "node:readline";
import { fileURLToPath } from "node:url";
import createMinaCalcModule from "./minacalc_0723.mjs";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const WASM_PATH = path.join(__dirname, "minaclac-72.3.wasm");

const DEFAULT_SCORE_GOAL = 0.93;
const OUTPUT_COUNT = 8; // Overall, Stream, Jumpstream, Handstream, Stamina, JackSpeed, Chordjack, Technical

let wasmModulePromise = null;

async function getModule() {
  if (!wasmModulePromise) {
    wasmModulePromise = (async () => {
      const wasmBinary = new Uint8Array(await readFile(WASM_PATH));
      return createMinaCalcModule({
        locateFile: () => WASM_PATH,
        wasmBinary,
      });
    })();
  }
  return wasmModulePromise;
}

function parseOsuRows(osuText) {
  const lines = osuText.split(/\r?\n/);
  let section = "";
  let keycount = 4;
  const byTime = new Map();

  for (let i = 0; i < lines.length; i += 1) {
    const raw = lines[i].trim();
    if (!raw || raw.startsWith("//")) continue;
    if (raw.startsWith("[") && raw.endsWith("]")) {
      section = raw.slice(1, -1).trim();
      continue;
    }

    if (section === "Difficulty") {
      if (raw.startsWith("CircleSize:")) {
        const cs = Math.round(Number(raw.slice("CircleSize:".length).trim()));
        if (Number.isFinite(cs) && cs >= 1 && cs <= 18) {
          keycount = cs;
        }
      }
    } else if (section === "HitObjects") {
      const parts = raw.split(",");
      if (parts.length < 3) continue;
      const x = Number(parts[0]);
      const t = Math.trunc(Number(parts[2]));
      if (!Number.isFinite(x) || !Number.isFinite(t)) continue;
      const col = Math.min(keycount - 1, Math.max(0, Math.floor((x * keycount) / 512)));
      if (col < 0 || col > 31) continue;
      byTime.set(t, (byTime.get(t) || 0) | (1 << col));
    }
  }

  const times = [...byTime.keys()].sort((a, b) => a - b);
  const masks = new Uint32Array(times.length);
  const seconds = new Float32Array(times.length);
  for (let i = 0; i < times.length; i += 1) {
    const t = times[i];
    masks[i] = byTime.get(t) >>> 0;
    seconds[i] = t / 1000;
  }
  return { keycount, masks, seconds };
}

async function computeFile(filePath, musicRate = 1.0) {
  const text = fs.readFileSync(path.resolve(filePath), "utf8");
  const { keycount, masks, seconds } = parseOsuRows(text);
  if (masks.length <= 1) return 0.0;

  const module = await getModule();
  const masksBytes = masks.length * Uint32Array.BYTES_PER_ELEMENT;
  const timesBytes = seconds.length * Float32Array.BYTES_PER_ELEMENT;
  const outBytes = OUTPUT_COUNT * Float32Array.BYTES_PER_ELEMENT;

  const ptrMasks = module._malloc(masksBytes);
  const ptrTimes = module._malloc(timesBytes);
  const ptrOut = module._malloc(outBytes);

  try {
    module.HEAPU32.set(masks, ptrMasks >>> 2);
    module.HEAPF32.set(seconds, ptrTimes >>> 2);
    const ok = module._minacalc_compute(
      keycount,
      Number(musicRate),
      DEFAULT_SCORE_GOAL,
      ptrMasks,
      ptrTimes,
      masks.length,
      ptrOut,
    );
    if (!ok) {
      throw new Error("minacalc_compute returned failure");
    }
    const overall = Number(module.HEAPF32[ptrOut >>> 2]);
    if (!Number.isFinite(overall)) {
      throw new Error(`Non-finite MinaCalc output: ${overall}`);
    }
    return overall;
  } catch (err) {
    if (/abort/i.test(String(err?.message ?? err))) {
      wasmModulePromise = null;
    }
    throw err;
  } finally {
    module._free(ptrMasks);
    module._free(ptrTimes);
    module._free(ptrOut);
  }
}

async function runServer() {
  await getModule();
  const rl = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
  for await (const line of rl) {
    const trimmed = line.trim();
    if (!trimmed) continue;
    let req;
    try {
      req = JSON.parse(trimmed);
    } catch {
      continue;
    }
    let resp;
    try {
      const diff = await computeFile(req.file);
      resp = { id: req.id, difficulty: diff, status: "ok" };
    } catch (err) {
      resp = { id: req.id, status: "error", error: String(err?.message || err) };
    }
    process.stdout.write(JSON.stringify(resp) + "\n");
  }
}

async function main() {
  const args = process.argv.slice(2);
  if (args.includes("--server")) {
    await runServer();
    return;
  }
  const filePath = args.find(a => !a.startsWith("-"));
  if (!filePath) {
    console.error("Usage: node minacalc_0723_cli.mjs <osu_file> | --server");
    process.exit(2);
  }
  try {
    const diff = await computeFile(filePath);
    console.log(diff.toFixed(6));
  } catch (err) {
    console.error(`MinaCalc-0.72.3 error: ${err?.message || err}`);
    process.exit(3);
  }
}

main();
