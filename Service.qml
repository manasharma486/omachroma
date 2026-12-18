import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Hyprland
import Quickshell.Services.UPower

Item {
  id: root
  property var shell: null
  property var manifest: null
  property var pluginRegistry: null
  property string omarchyPath: Quickshell.env("OMARCHY_PATH")
  readonly property string home: Quickshell.env("HOME")
  readonly property string cli: decodeURIComponent(String(Qt.resolvedUrl("scripts/omachroma")).replace(/^file:\/\//, ""))
  property bool fullscreen: false
  property int revision: 0
  property var prefs: ({})
  property bool dirty: false
  property string operation: ""
  property string lastError: ""
  property var rows: []
  readonly property string snapshot: JSON.stringify(rows.map(x => ({name:x.name, video:x.fileExists ? x.video : ""})))
  readonly property bool suspended: (!!prefs.battery && PowerProfiles.profile === PowerProfile.PowerSaver)
      || (!!prefs.fullscreen && fullscreen)
  readonly property bool active: !!prefs.active && !!prefs.enabled && !!prefs.auto && !prefs.locked && rows.length > 0
  readonly property bool dynamic: active && !suspended && prefs.sync !== "static" && rows.some(x => x.playing)
  readonly property string focused: Hyprland.focusedMonitor ? Hyprland.focusedMonitor.name : ""
  onSnapshotChanged: settle.restart()
  onFocusedChanged: if (active && prefs.perMonitor) focusDelay.restart()
  onSuspendedChanged: if (!suspended) settle.restart()
  Component.onCompleted: probeDelay.restart()
  FileView {
    path: root.home + "/.local/state/motion-wallpaper/state.json"
    watchChanges: true
    preload: true
    printErrors: false
    onFileChanged: { reload(); probeDelay.restart() }
  }
  Connections {
    target: Quickshell
    function onScreensChanged() { probeDelay.restart() }
  }
  Connections {
    target: Hyprland
    function onRawEvent(event) {
      if (root.prefs.sync !== "static" && ["fullscreen","fullscreenv2","workspace","workspacev2"].includes(event.name))
        probeDelay.restart()
    }
  }
  Timer { id: probeDelay; interval: 350; onTriggered: probe.running = true }
  Timer {
    interval: 2000
    repeat: true
    running: root.prefs.enabled === true && (root.rows.some(x => x.rotationActive) || (root.prefs.sync !== "static" && !root.prefs.locked && root.prefs.auto))
    onTriggered: if (!probe.running) probe.running = true
  }
  Process {
    id: probe
    command: ["omarchy-shell", "motion-wallpaper", "status"]
    stdout: StdioCollector { id: response }
    onExited: (code, status) => {
      try {
        if (code || response.text.length > 262144) throw Error("Motion Wallpaper is unavailable")
        const data = JSON.parse(response.text)
        root.positions()
        root.fullscreen = (data.fullscreenMonitors || []).length > 0
        root.rows = data.enabled ? (data.screens || []) : (data.screens || []).map(x => ({name:x.name}))
        root.retries = 0
        root.positions()
        if (!root.initialized) { root.initialized = true; settle.restart() }
      } catch (e) {
        root.lastError = String(e)
        root.rows = []
        if (root.retries++ < 6) probeDelay.restart()
      }
    }
  }
  property bool initialized: false
  property int retries: 0

  FileView {
    id: control
    path: root.home + "/.local/state/omachroma/control.json"
    watchChanges: true
    preload: true
    printErrors: false
    onFileChanged: reload()
    onLoaded: {
      try {
        if (text().length < 16384) root.prefs = JSON.parse(text())
      } catch (e) { root.lastError = String(e) }
      root.revision++
    }
  }
  FileView {
    path: root.home + "/.local/state/omarchy/current/theme.name"
    watchChanges: true
    preload: true
    printErrors: false
    onFileChanged: reload()
    onLoaded: if (root.prefs.active && text().trim() !== "omachroma") settle.restart()
  }
  Timer {
    id: settle
    interval: 650
    onTriggered: {
      if (root.suspended && root.prefs.sync !== "static") return
      if (worker.running) { root.dirty = true; return }
      root.launch("sync", root.snapshot)
    }
  }
  Timer {
    id: schedule
    property int hour: new Date().getHours()
    interval: 30000
    running: root.prefs.enabled === true && root.prefs.schedule === true
    repeat: true
    onTriggered: {
      const now = new Date().getHours()
      if (hour !== now) { hour = now; settle.restart() }
    }
  }
  function launch(op, arg) {
    operation = op
    worker.command = [cli, op, arg]
    worker.running = true
  }
  Process {
    id: worker
    stdout: StdioCollector { id: output }
    stderr: StdioCollector { id: errors }
    onExited: (code, status) => {
      if (code) {
        root.lastError = (output.text || errors.text).slice(0, 400)
        console.warn("Omachroma", root.lastError)
      } else root.lastError = ""
      if (root.operation === "sync") { control.reload(); root.revision++ }
      if (root.dirty) { root.dirty = false; settle.restart() }
    }
  }

  // Public IPC reports playback state and speed, but no decoder timestamp.
  // Integrate elapsed time between observations and reset on clip changes.
  property var clocks: ({})
  function positions() {
    const now = Date.now()
    const result = {_focus: focused}
    for (const row of rows) {
      let c = clocks[row.name]
      if (!c || c.video !== row.video) c = {video:row.video, t:0, at:now}
      if (c.playing) c.t += (now - c.at) * c.speed / 1000
      c.playing = row.playing
      c.speed = row.speed
      c.at = now
      clocks[row.name] = c
      result[row.name] = c.t
    }
    return result
  }
  function tick() {
    if (!worker.running && !settle.running && active && !suspended)
      launch("tick", JSON.stringify(positions()))
  }
  Timer { id: focusDelay; interval: 150; onTriggered: root.tick() }
  Timer {
    running: root.dynamic
    repeat: true
    interval: root.prefs.sync === "live" ? 850 : 2000
    onTriggered: root.tick()
  }
  IpcHandler {
    target: "omachroma"
    function refresh(): void { settle.restart() }
    function status(): string {
      return JSON.stringify({active:!!root.active, dynamic:!!root.dynamic, suspended:root.suspended,
        screens:JSON.parse(root.snapshot), positions:root.positions(), error:root.lastError})
    }
  }
}
