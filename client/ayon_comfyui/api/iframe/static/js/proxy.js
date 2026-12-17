import {RPCServer} from "./lib/rpc_server.js"
import "./lib/wsrpc.js"
const IFRAME = document.getElementById("server_iframe")

window.onload = async (e) => {

  const IFRAME_RPC = new RPCServer(IFRAME.contentWindow, new URL(IFRAME.src).origin);
  let url = window.location.protocol.replace("http","ws") + "//"+ window.location.hostname + `:${window.rpc_port}` + "/ws/"
  
  const RPC = new WSRPC(url);

  // reroute RPC calls to IFRAME_RPC
  RPC.addRoute('getPublishNodes', async (data) => {
    return await IFRAME_RPC.call('getPublishNodes', data)
  })

  RPC.addRoute('getWorkfile', async (data) => {
    return await IFRAME_RPC.call('getWorkfile', data)
  })

  // Allow host to set arbitrary extra metadata on the currently opened graph
  RPC.addRoute('setGraphExtra', async (data) => {
    return await IFRAME_RPC.call('setGraphExtra', data)
  })

  // Two-step AYON workfile save: serialize (and rename tab), then mark saved
  RPC.addRoute('beginSaveWorkfile', async (data) => {
    return await IFRAME_RPC.call('beginSaveWorkfile', data)
  })

  RPC.addRoute('finishSaveWorkfile', async (data) => {
    return await IFRAME_RPC.call('finishSaveWorkfile', data)
  })

  // Allow host to query the currently stored workfile path (if present)
  RPC.addRoute('getWorkfilePath', async (data) => {
    return await IFRAME_RPC.call('getWorkfilePath', data)
  })

  // Allow host to request the full graph.extra object (stringified JSON)
  RPC.addRoute('getGraphExtra', async (data) => {
    return await IFRAME_RPC.call('getGraphExtra', data)
  })

  RPC.addRoute('addPublishNode', async (data) => {
    return await IFRAME_RPC.call('addPublishNode', data)
  })

  RPC.addRoute('removePublishNodes', async (data) => {
    return await IFRAME_RPC.call('removePublishNodes', data)
  })

  RPC.addRoute('getPublishNodeImages', async (data) => {
    return await IFRAME_RPC.call('getPublishNodeImages', data)
  })

  RPC.addRoute('selectPublishNodes', async (data) => {
    return await IFRAME_RPC.call('selectPublishNodes', data)
  })

  RPC.addRoute('setPublishNodesRecook', async (data) => {
    return await IFRAME_RPC.call('setPublishNodesRecook', data)
  })

  RPC.addRoute('cookPublishNodes', async (data) => {
    return await IFRAME_RPC.call('cookPublishNodes', data)
  })

  RPC.addRoute('addLoadProductNode', async (data) => {
    return await IFRAME_RPC.call('addLoadProductNode', data)
  })

  RPC.addRoute('removeLoadProductNodes', async (data) => {
    return await IFRAME_RPC.call('removeLoadProductNodes', data)
  })

  RPC.addRoute('updateLoadProductNode', async (data) => {
    return await IFRAME_RPC.call('updateLoadProductNode', data)
  })

  RPC.addRoute('setImprintContext', async (data) => {
    return await IFRAME_RPC.call('setImprintContext', data)
  })

  RPC.addRoute('getImprintContext', async (data) => {
    return await IFRAME_RPC.call('getImprintContext', data)
  })

  RPC.addRoute('loadWorkfile', async (data) => {
    
    return await IFRAME_RPC.call('loadWorkfile', data)
  })

  RPC.connect()

  // pop stuff from the stack and pass through to RPC
  async function poll_rpc() {
      let result = await IFRAME_RPC.call("pop_process", {})
      if (result !== null){
        console.log(result)
        await RPC.call(result.function,result.args)
      }
  }

  // spam the polling endpoint.
  const PollProc = setInterval(poll_rpc, 100);

}