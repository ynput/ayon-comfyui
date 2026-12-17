// Reporting the runs this tab shows to the AYON host.
//
// ComfyUI loads every .js file of an extension, so this module must not have
// side effects on import.

// ComfyUI's events of a run that AYON shows or acts on: the running node, and
// that the run ended.
const RUN_EVENTS = [
  "progress_state",
  "execution_success",
  "execution_error",
  "execution_interrupted",
]

// Return the report of ComfyUI's `type` event with `detail` for AYON, or null
// when it isn't about a run.
export function run_report(type, detail) {
  const prompt_id = detail?.prompt_id
  if (!prompt_id) {
    return null
  }
  const report = {type, prompt_id}
  if (type === "progress_state") {
    const running = Object.values(detail.nodes ?? {}).find(
      (node) => node?.state === "running"
    )
    report.node = running?.node_id ?? null
    report.value = running?.value ?? null
    report.max = running?.max ?? null
  }
  return report
}

// Report the runs ComfyUI's `api` tells this tab about with `send` (the AYON
// host's `reportRun`), so a publish waiting for a run shows its running node
// and goes on as soon as it ended. One report is sent at a time; a newer
// report of a run replaces its unsent one.
export function report_runs(api, send) {
  const unsent = new Map()
  let sending = false
  const flush = async () => {
    if (sending) {
      return
    }
    sending = true
    while (unsent.size) {
      const [prompt_id, report] = unsent.entries().next().value
      unsent.delete(prompt_id)
      try {
        await send(report)
      } catch {
        // AYON isn't connected: it reads the run from ComfyUI's history.
      }
    }
    sending = false
  }
  for (const type of RUN_EVENTS) {
    api.addEventListener(type, (event) => {
      const report = run_report(type, event.detail)
      if (report) {
        unsent.set(report.prompt_id, report)
        flush()
      }
    })
  }
}
