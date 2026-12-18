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
  property int probes: 0
  property int workers: 0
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
  onSuspendedChanged: if (!suspended && prefs.sync !== "static") { probeDelay.restart(); settle.restart() }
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
    // Rotation isn't written to state.json. Check playback less often when
    // only tracking pause/speed, and stop while power saving is active.
    interval: root.rows.some(x => x.rotationActive) ? 2500 : 5000
    repeat: true
    running: root.prefs.enabled === true && !root.suspended &&
             (root.rows.some(x => x.rotationActive) ||
              (root.active && root.prefs.sync !== "static"))
    onTriggered: if (!probe.running) probe.running = true
  }
  Process {
    id: probe
    command: ["omarchy-shell", "motion-wallpaper", "status"]
    stdout: StdioCollector { id: response }
    onExited: (code, status) => {
      root.probes++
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
    onLoaded: if (root.prefs.applied && text().trim() !== "omachroma") settle.restart()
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
    running: root.prefs.enabled === true && root.prefs.schedule === true && root.prefs.appearance === "auto"
    repeat: true
    onTriggered: {
      const now = new Date().getHours()
      if (hour !== now) { hour = now; settle.restart() }
    }
  }
  function launch(op, arg) {
    workers++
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
        root.previousAccent = null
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
  property var previousAccent: null
  onPrefsChanged: previousAccent = null
  function tick() {
    if (worker.running || settle.running || !active || suspended) return
    const pos = positions()
    const timeline = prefs.timeline
    if (timeline && timeline.accents.length && timeline.duration > 0) {
      const colors = timeline.accents
      const t = ((pos[timeline.screen] || 0) % timeline.duration) * colors.length / timeline.duration
      const i = Math.floor(t)
      const a = colors[i % colors.length], b = colors[(i + 1) % colors.length]
      const weight = prefs.sync === "live" ? t - i : 0
      const next = [1, 3, 5].map(offset => {
        const x = parseInt(a.slice(offset, offset+2), 16)
        return x + (parseInt(b.slice(offset, offset+2), 16) - x) * weight
      })
      if (previousAccent) {
        const distance = next.reduce((sum, x, k) => sum + Math.abs(x - previousAccent[k]), 0)
        if (distance < (prefs.sync === "scene" ? 52 : 9)) return
      }
      previousAccent = next
    }
    launch("tick", JSON.stringify(pos))
  }
  Timer { id: focusDelay; interval: 150; onTriggered: root.tick() }
  Timer {
    running: root.dynamic
    repeat: true
    interval: root.prefs.sync === "live" ? 1000 : 2000
    onTriggered: root.tick()
  }
  IpcHandler {
    target: "omachroma"
    function refresh(): void { settle.restart() }
    function status(): string {
      return JSON.stringify({active:!!root.active, dynamic:!!root.dynamic, suspended:root.suspended,
        probes:root.probes, workers:root.workers, screens:JSON.parse(root.snapshot), positions:root.positions(), error:root.lastError})
    }
  }
}
