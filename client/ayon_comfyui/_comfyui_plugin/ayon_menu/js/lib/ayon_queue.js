// Running parts of the graph the way the artist does in the ComfyUI tab.
//
// ComfyUI loads every .js file of an extension, so this module must not have
// side effects on import.

// Queue the output nodes `node_ids` (execution ids) like running them as
// selected output nodes: ComfyUI's frontend adds the artist's Comfy.org login
// and shows why it refused them in the tab. Rejects when it refused any of
// them; ComfyUI still runs the others.
export async function queue_output_nodes(app, node_ids) {
  // While another queue call is still submitting, ComfyUI hands these to that
  // call and returns false at once: that's no refusal.
  const busy = Boolean(app.processingQueue)
  const queued = await app.queuePrompt(0, 1, node_ids)
  if (!queued && !busy) {
    throw new Error(
      "ComfyUI refused to run some or all of the nodes, see the errors in " +
      "the ComfyUI tab."
    )
  }
}
