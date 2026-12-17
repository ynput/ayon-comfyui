// Tests of reporting runs to AYON from the ComfyUI tab (`js/lib/ayon_runs.js`)
// with a stand-in for ComfyUI's api.
//
// Run from the repository root with `node --test tests/js/runs.test.mjs`.
import assert from "node:assert/strict"
import { test } from "node:test"

import {
  report_runs,
  run_report,
} from "../../client/ayon_comfyui/_comfyui_plugin/ayon_menu/js/lib/ayon_runs.js"

function progress_state(prompt_id, nodes) {
  return {prompt_id, nodes}
}

// Dispatch ComfyUI's `type` event with `detail` on `api`.
function emit(api, type, detail) {
  api.dispatchEvent(new CustomEvent(type, {detail}))
}

// A `send` whose calls stay pending until `answer()`.
function slow_send() {
  const sent = []
  const answers = []
  const send = (report) => {
    sent.push(report)
    return new Promise((resolve, reject) => answers.push({resolve, reject}))
  }
  return {sent, send, answers}
}

test("reports the running node of a run", () => {
  const report = run_report("progress_state", progress_state("p1", {
    "2": {node_id: "2", state: "finished", value: 1, max: 1},
    "3": {node_id: "3", state: "running", value: 12, max: 20},
  }))
  assert.deepEqual(
    report,
    {type: "progress_state", prompt_id: "p1", node: "3", value: 12, max: 20},
  )
})

test("reports no node when none runs", () => {
  const report = run_report("progress_state", progress_state("p1", {}))
  assert.equal(report.node, null)
})

test("ignores events that aren't about a run", () => {
  assert.equal(run_report("execution_success", {}), null)
  assert.equal(run_report("execution_success", null), null)
})

test("sends one report at a time, the newest of each run", async () => {
  const api = new EventTarget()
  const {sent, send, answers} = slow_send()
  report_runs(api, send)

  emit(api, "progress_state", progress_state("p1", {
    "3": {node_id: "3", state: "running", value: 1, max: 20},
  }))
  emit(api, "progress_state", progress_state("p1", {
    "3": {node_id: "3", state: "running", value: 2, max: 20},
  }))
  emit(api, "execution_success", {prompt_id: "p1"})
  emit(api, "execution_error", {prompt_id: "p2"})
  assert.equal(sent.length, 1)

  answers.shift().reject(new Error("AYON is not connected"))
  await new Promise((resolve) => setImmediate(resolve))
  answers.shift().resolve(true)
  await new Promise((resolve) => setImmediate(resolve))
  assert.deepEqual(
    sent.map((report) => [report.type, report.prompt_id]),
    [
      ["progress_state", "p1"],
      ["execution_success", "p1"],
      ["execution_error", "p2"],
    ],
  )
})
