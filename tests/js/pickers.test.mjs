// Tests of the AYON node pickers' browser code (`js/lib/ayon_pickers.js`)
// with stand-ins for the ComfyUI graph and the AYON bridge.
//
// Run from the repository root with `node --test tests/js/pickers.test.mjs`.
import assert from "node:assert/strict"
import { test } from "node:test"

import {
  LoadPicker,
  PickerHub,
} from "../../client/ayon_comfyui/_comfyui_plugin/ayon_menu/js/lib/ayon_pickers.js"

// Don't let the pickers' long timeouts (a load waiting minutes for AYON)
// keep the test run alive; short ones (batching) still run normally.
const set_timeout = globalThis.setTimeout
globalThis.setTimeout = (callback, delay, ...args) => {
  const timer = set_timeout(callback, delay, ...args)
  if (delay > 1000) {
    timer.unref?.()
  }
  return timer
}

function make_node(type, container = null) {
  return {
    type,
    widgets: [{
      name: type === "AYON Context" ? "ayon_context_info" : "ayon_container_info",
      value: container === null ? "" : JSON.stringify(container),
    }],
    addWidget(widget_type, name, value, callback, options) {
      const widget = {type: widget_type, name, value, callback, options}
      this.widgets.push(widget)
      return widget
    },
    setDirtyCanvas() {},
  }
}

function make_hub(root) {
  const app = {rootGraph: root, extensionManager: {}}
  const hub = new PickerHub(app)
  hub.bridge = {connected: true}
  return hub
}

test("the status line tells when a node reads its files by path", () => {
  const container = {
    container_uuid: "u1",
    representation: "r",
    path_reference: {files: ["{root[work]}/a.png"]},
    selection: {product_name: "plateMain", version: 1, version_mode: "pinned"},
  }
  const node = make_node("AYON Load Image", container)
  const picker = new LoadPicker(node, make_hub({nodes: [node]}))
  picker.set_state("ok")
  assert.equal(picker.status_widget.label, "↻ plateMain v001 (by path) · refresh")

  node.widgets[0].value = JSON.stringify({...container, path_reference: null})
  picker.set_state("ok")
  assert.equal(picker.status_widget.label, "↻ plateMain v001 · refresh")
})

test("picker widgets are UI only", () => {
  const node = make_node("AYON Load Image")
  new LoadPicker(node, make_hub({nodes: [node]}))
  for (const widget of node.widgets.slice(1)) {
    assert.ok(widget.name.startsWith("ayon_pick_"), widget.name)
    assert.equal(widget.serialize, false)
    assert.equal(widget.options.serialize, false)
  }
})

test("containers without a load node are pruned from the context node", () => {
  const live = make_node("AYON Load Image", {container_uuid: "live"})
  const inner = make_node("AYON Load Video", {container_uuid: "inner"})
  const context = make_node("AYON Context", {
    context: {project: "demo"},
    instances: [{instance_id: "i1"}],
    containers: [
      {container_uuid: "live"},
      {container_uuid: "inner"},
      {container_uuid: "deleted"},
    ],
  })
  const root = {
    nodes: [live, context],
    subgraphs: new Map([["sg", {nodes: [inner]}]]),
  }
  const hub = make_hub(root)
  assert.equal(hub.prune_containers(), 1)
  const data = JSON.parse(context.widgets[0].value)
  assert.deepEqual(
    data.containers.map((item) => item.container_uuid), ["live", "inner"])
  // Everything else on the context node is kept.
  assert.deepEqual(data.instances, [{instance_id: "i1"}])
  assert.equal(hub.prune_containers(), 0)
})

test("containers aren't pruned while a load node has no container widget",
  () => {
    const missing = make_node("AYON Load Image")
    // What ComfyUI makes of a node whose type didn't register.
    missing.widgets = []
    const context = make_node("AYON Context",
      {context: {}, instances: [], containers: [{container_uuid: "u1"}]})
    const hub = make_hub({nodes: [missing, context]})
    assert.equal(hub.prune_containers(), 0)
    assert.equal(JSON.parse(context.widgets[0].value).containers.length, 1)
  })

test("status queries are split into batches the host accepts", async () => {
  const hub = make_hub({nodes: []})
  const sizes = []
  hub.call = async (method, params) => {
    assert.equal(method, "picker.status")
    sizes.push(params.representation_ids.length)
    return {items: Object.fromEntries(
      params.representation_ids.map((id) => [id, {representation_id: id}]))}
  }
  const ids = Array.from({length: 1200}, (_, index) => `r${index}`)
  const answers = await Promise.all(ids.map((id) => hub.status_of(id)))
  assert.deepEqual(sizes, [500, 500, 200])
  assert.deepEqual(answers.map((item) => item.representation_id), ids)
})

test("updating to the latest version keeps or replaces the representation",
  async () => {
    const container = {
      container_uuid: "11111111-2222-4333-8444-555555555555",
      representation: "r1",
      selection: {
        folder_id: "f", product_id: "p", product_name: "renderMain",
        version_mode: "latest", version_id: "v1", version: 1,
        representation_name: "exr",
      },
    }
    const node = make_node("AYON Load Image", container)
    const hub = make_hub({nodes: [node]})
    const calls = []
    hub.call = async (method, params) => {
      calls.push([method, params])
      if (method === "picker.options") {
        // The new version has no exr.
        return {
          products: [{id: "p", name: "renderMain"}],
          versions: [{id: "v2", version: 2, label: "v002"}],
          version_id: "v2",
          representations: [{id: "r2", name: "png"}],
        }
      }
      return {scheduled: true}
    }
    const picker = new LoadPicker(node, hub)
    picker.latest = {id: "v2", version: 2}
    picker.state = {kind: "update", text: ""}
    await picker.update_to_latest()
    const apply = calls.find(([method]) => method === "picker.apply")[1]
    assert.equal(apply.version_mode, "latest")
    assert.equal(apply.representation_name, "png")
    assert.equal(apply.container_uuid, container.container_uuid)
  })

// Runs `func` with the pickers' long timers (> 1 s) captured instead of
// started; returns them, for the test to fire.
async function with_long_timers(func) {
  const timers = []
  const saved = globalThis.setTimeout
  globalThis.setTimeout = (callback, delay, ...args) => {
    if (delay > 1000) {
      timers.push(() => callback(...args))
      return 0
    }
    return saved(callback, delay, ...args)
  }
  try {
    await func()
  } finally {
    globalThis.setTimeout = saved
  }
  return timers
}

// A picker that picked renderMain, and the AYON Context node of its graph.
function make_pick() {
  const node = make_node("AYON Load Image")
  const context = make_node("AYON Context",
    {context: {}, instances: [], containers: []})
  const root = {nodes: [node, context]}
  node.graph = root
  const hub = make_hub(root)
  const toasts = []
  hub.toast = (severity, detail) => toasts.push([severity, detail])
  hub.call = async () => ({scheduled: true})
  const picker = new LoadPicker(node, hub)
  // Registered like `onNodeCreated` does, without AYON queries for lists.
  picker.refresh = async () => {}
  hub.register(picker)
  picker.selection = {
    folder_id: "f", product_id: "p", product_name: "renderMain",
    version_mode: "latest", representation_name: "png",
  }
  return {node, context, hub, picker, toasts}
}

// The node gave up waiting for AYON to load what it picked, e.g. while AYON
// was busy publishing; returns the load's token.
async function load_taking_long(picker) {
  const timers = await with_long_timers(() => picker.apply())
  const token = picker.applying
  assert.ok(token)
  timers.forEach((fire) => fire())
  assert.equal(picker.applying, null)
  return token
}

test("a load answered after the node stopped waiting still updates it",
  async () => {
    const {node, context, hub, picker, toasts} = make_pick()
    const token = await load_taking_long(picker)
    assert.equal(picker.state.kind, "busy")
    assert.equal(toasts.length, 1)

    const container = {container_uuid: "u1", representation: "r1"}
    const answer = {token, container_json: JSON.stringify(container)}
    assert.equal(hub.on_applied(answer), true)
    assert.deepEqual(JSON.parse(node.widgets[0].value), container)
    assert.deepEqual(
      JSON.parse(context.widgets[0].value).containers, [container])
    assert.equal(picker.state.kind, "ok")
    // Only once.
    assert.equal(hub.on_applied(answer), false)
  })

test("a newer load replaces a load the node stopped waiting for",
  async () => {
    const {node, hub, picker} = make_pick()
    const late = await load_taking_long(picker)
    await with_long_timers(() => picker.apply())
    const newer = picker.applying
    assert.ok(newer && newer !== late)

    // The older load's answer comes after all: the newer pick wins.
    const container = {container_uuid: "old", representation: "r1"}
    assert.equal(hub.on_applied(
      {token: late, container_json: JSON.stringify(container)}), false)
    assert.equal(node.widgets[0].value, "")
    assert.equal(picker.applying, newer)
  })

test("a newer load AYON refused keeps the late answer", async () => {
  const {node, hub, picker} = make_pick()
  const late = await load_taking_long(picker)
  hub.call = async () => {
    throw new Error("AYON is still loading into this node.")
  }
  await picker.apply()
  assert.equal(picker.applying, null)

  const container = {container_uuid: "u1", representation: "r1"}
  assert.equal(hub.on_applied(
    {token: late, container_json: JSON.stringify(container)}), true)
  assert.deepEqual(JSON.parse(node.widgets[0].value), container)
})

const tick = (ms = 0) => new Promise((resolve) => set_timeout(resolve, ms))

// What a node loads: plateMain v001 of /sh010.
const LOADED = {
  container_uuid: "11111111-1111-4111-8111-111111111111",
  name: "plateMain",
  representation: "r1",
  project_name: "demo",
  selection: {
    folder_id: "f1", folder_path: "/sh010", product_id: "p1",
    product_name: "plateMain", version_mode: "latest", version_id: "v1",
    version: 1, representation_id: "r1", representation_name: "exr",
  },
}

// AYON's answers to the pickers. `hold(method, params)` may return a
// promise to answer only once it resolves.
function fake_ayon(hold = () => null) {
  const calls = []
  async function call(method, params) {
    calls.push([method, params])
    await hold(method, params)
    if (method === "picker.folders") {
      return {project_name: "demo", folders: [
        {id: "f1", path: "/sh010"}, {id: "f2", path: "/sh020"}]}
    }
    if (method === "picker.status") {
      return {items: {r1: {
        ...LOADED.selection, latest_version_id: "v1", latest_version: 1}}}
    }
    if (method === "picker.options") {
      if (params.folder_id === "f2") {
        return {products: [{id: "p3", name: "bgMain"}], versions: [],
          representations: []}
      }
      const bg = params.product_id === "p2"
      return {
        products: [{id: "p1", name: "plateMain"}, {id: "p2", name: "plateBG"}],
        versions: [bg
          ? {id: "v9", version: 9, label: "v009"}
          : {id: "v1", version: 1, label: "v001"}],
        version_id: bg ? "v9" : "v1",
        representations: [{id: bg ? "r9" : "r1", name: "exr"}],
      }
    }
    return {scheduled: true}
  }
  return {calls, call}
}

// A node that loads LOADED, with its lists loaded from AYON.
async function make_loaded_picker(hold) {
  const root = {nodes: []}
  const node = make_node("AYON Load Image", LOADED)
  node.graph = root
  root.nodes.push(node)
  const hub = make_hub(root)
  const ayon = fake_ayon(hold)
  hub.call = ayon.call
  const picker = new LoadPicker(node, hub)
  hub.register(picker)
  await tick(150)
  return {root, node, hub, picker, calls: ayon.calls}
}

test("a refresh while a pick waits for its lists doesn't cancel the pick",
  async () => {
    let release
    const held = new Promise((resolve) => {
      release = resolve
    })
    const {hub, picker, calls} = await make_loaded_picker(
      (method, params) => (
        method === "picker.options" && params.product_id === "p2"
          ? held
          : null
      ))
    const pick = picker.on_pick("product", "plateBG")
    await tick()
    // E.g. AYON reconnected or its context changed: all nodes refresh.
    hub.refresh_all()
    await tick(150)
    release()
    await pick
    const apply = calls.find(([method]) => method === "picker.apply")?.[1]
    assert.equal(apply?.product_id, "p2")
    assert.equal(picker.widgets.product.value, "plateBG")
  })

test("a refresh keeps a folder picked without a product", async () => {
  const {hub, picker} = await make_loaded_picker()
  await picker.on_pick("folder", "/sh020")
  hub.refresh_all()
  await tick(150)
  assert.equal(picker.widgets.folder.value, "/sh020")
  assert.equal(picker.widgets.product.value, "")
  assert.deepEqual(picker.lists.products.map((item) => item.name), ["bgMain"])
  assert.equal(picker.status_widget.label,
    "Pick a product to load · click to go back")

  // The status click goes back to what the node loads.
  picker.on_status_click()
  await tick(150)
  assert.equal(picker.widgets.folder.value, "/sh010")
  assert.equal(picker.widgets.product.value, "plateMain")
})

test("a Loader load refreshes only the node it added", async () => {
  const {root, hub, picker} = await make_loaded_picker()
  const added = make_node("AYON Load Image")
  added.graph = root
  root.nodes.push(added)
  const added_picker = new LoadPicker(added, hub)
  hub.register(added_picker)
  await tick(150)
  const refreshed = []
  for (const item of [picker, added_picker]) {
    const refresh = item.refresh.bind(item)
    item.refresh = (options) => {
      refreshed.push(item)
      return refresh(options)
    }
  }
  // What `addLoadProductNode` does; then the pickers follow it.
  added.widgets[0].value = JSON.stringify(
    {...LOADED, container_uuid: "22222222-2222-4222-8222-222222222222"})
  hub.sync_container()
  await tick(150)
  assert.deepEqual(refreshed, [added_picker])
  assert.equal(added_picker.widgets.product.value, "plateMain")
})

test("a load answered after the node's workflow was closed says so",
  async () => {
    const {node, context, hub, picker, toasts} = make_pick()
    await with_long_timers(() => picker.apply())
    const token = picker.applying
    // Switching workflows clears the graph, which removes every node.
    const root = node.graph
    root.nodes.length = 0
    node.graph = null
    picker.dispose()
    hub.app.rootGraph = {nodes: []}

    const container = {container_uuid: "u1", representation: "r1"}
    const answer = {token, container_json: JSON.stringify(container)}
    assert.equal(hub.on_applied(answer), false)
    assert.equal(toasts.length, 1)
    assert.match(toasts[0][1], /after the node was removed/)
    assert.equal(hub.pending.size, 0)
    assert.equal(JSON.parse(context.widgets[0].value).containers.length, 0)
  })

test("a load answered after its node was disposed but kept updates it",
  async () => {
    const {node, hub, picker} = make_pick()
    await with_long_timers(() => picker.apply())
    const token = picker.applying
    // E.g. ComfyUI removed and re-added the node: it is still in the graph.
    picker.dispose()
    hub.register(picker)

    const container = {container_uuid: "u1", representation: "r1"}
    assert.equal(hub.on_applied(
      {token, container_json: JSON.stringify(container)}), true)
    assert.deepEqual(JSON.parse(node.widgets[0].value), container)
  })
