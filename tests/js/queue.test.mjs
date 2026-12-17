// Tests of queueing output nodes from the ComfyUI tab (`js/lib/ayon_queue.js`)
// with a stand-in for ComfyUI's app.
//
// Run from the repository root with `node --test tests/js/queue.test.mjs`.
import assert from "node:assert/strict"
import { test } from "node:test"

import {
  queue_output_nodes,
} from "../../client/ayon_comfyui/_comfyui_plugin/ayon_menu/js/lib/ayon_queue.js"

// ComfyUI's `app.queuePrompt`: false when it refused the prompt, and false
// at once while another call is still submitting (which then queues it).
function make_app({queued, processing = false}) {
  return {
    processingQueue: processing,
    calls: [],
    async queuePrompt(...args) {
      this.calls.push(args)
      return queued
    },
  }
}

test("queues the nodes as selected output nodes", async () => {
  const app = make_app({queued: true})
  await queue_output_nodes(app, ["9", "12"])
  assert.deepEqual(app.calls, [[0, 1, ["9", "12"]]])
})

test("rejects when ComfyUI refused the prompt", async () => {
  const app = make_app({queued: false})
  await assert.rejects(
    queue_output_nodes(app, ["9"]),
    /ComfyUI refused to run the workflow/,
  )
})

test("doesn't take a queue call still submitting for a refusal", async () => {
  const app = make_app({queued: false, processing: true})
  await queue_output_nodes(app, ["9"])
  assert.equal(app.calls.length, 1)
})
