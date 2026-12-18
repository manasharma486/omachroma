pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls as Controls
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui

Item {
  id: panel
  property var widget: null
  readonly property bool opened: !!widget && widget.opened
  readonly property bool editing: hexField.activeFocus || nameField.activeFocus || pathField.activeFocus ||
                                  styleMenu.popupOpen || syncMenu.popupOpen || monitorMenu.popupOpen ||
                                  roleMenu.popupOpen || dayMenu.popupOpen || nightMenu.popupOpen
  readonly property color fg: Commons.Color.popups.text
  readonly property color dim: Qt.alpha(fg, 0.72)
  readonly property color accent: Commons.Color.accent
  readonly property int gap: Style.space(8)
  readonly property string cli: decodeURIComponent(String(Qt.resolvedUrl("scripts/omachroma")).replace(/^file:\/\//, ""))
  property var reply: ({})
  readonly property var prefs: reply.settings || ({})
  readonly property var colors: reply.colors || ({})
  readonly property var locks: prefs.locks || ({})
  readonly property var swatches: (reply.swatches || []).slice(0, 32)
  readonly property var excluded: prefs.excluded || []
  property int tab: 0
  property string role: "accent"
  property string notice: ""
  property string error: ""
  property var pending: []
  property bool refreshNeeded: false
  property string commandName: ""
  property int favoritesPage: 0
  property int historyPage: 0
  readonly property bool busy: process.running && commandName !== "status"
  readonly property var tabs: [strings.t("Theme"), strings.t("Colors"), strings.t("Sync"), strings.t("Library")]
  readonly property var components: [
    ["shell", strings.t("Shell")], ["hyprland", "Hyprland"], ["terminal", strings.t("Terminals")],
    ["btop", "btop"], ["neovim", "Neovim"], ["vscode", "VS Code"], ["obsidian", "Obsidian"],
    ["browser", strings.t("Browser")], ["qt", "Qt"], ["keyboard", strings.t("Keyboard")],
    ["helix", "Helix"], ["gtk", "GTK"], ["icons", strings.t("Icons")], ["splash", strings.t("Boot splash")], ["fastfetch", "Fastfetch"]
  ]
  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }
  function navigate(dx, dy) {
    if (dx) tab = (tab + dx + tabs.length) % tabs.length
    if (dy) scroll.contentY = Math.max(0, Math.min(scroll.contentHeight - scroll.height, scroll.contentY + dy * Style.space(54)))
  }
  onTabChanged: scroll.contentY = 0
  onOpenedChanged: if (opened) refresh()
  Connections {
    target: panel.widget ? panel.widget.engine : null
    function onRevisionChanged() { if (panel.opened) refreshTimer.restart() }
  }
  Timer { id: refreshTimer; interval: 250; onTriggered: panel.refresh() }
  Timer { id: clearNotice; interval: 4500; onTriggered: panel.notice = "" }
  function refresh() { refreshNeeded = true; drain() }
  function run(...args) {
    pending.push(args)
    drain()
  }
  function set(key, value) { run("set", key, JSON.stringify(value)) }
  function drain() {
    if (process.running) return
    if (!pending.length && !refreshNeeded) return
    const args = pending.length ? pending.shift() : ["status"]
    commandName = args[0]
    if (commandName === "status") refreshNeeded = false
    process.command = [cli].concat(args)
    process.running = true
  }
  function notify(text) { notice = text; clearNotice.restart() }
  Process {
    id: process
    stdout: StdioCollector { id: result }
    stderr: StdioCollector { id: failure }
    onExited: (code, status) => {
      try {
        if (result.text.length > 4000000) throw Error("Oversized reply")
        const data = JSON.parse(result.text)
        if (data.settings) panel.reply = data
        panel.error = String(data.error || (code ? failure.text || strings.t("Command failed") : "")).slice(0, 300)
        if (data.message && panel.commandName !== "status") panel.notify(String(data.message).slice(0, 240))
      } catch (e) {
        panel.error = failure.text.slice(0, 280) || strings.t("Cannot read Omachroma status")
      }
      Qt.callLater(panel.drain)
    }
  }

  function copyColor(rgb, swatch) {
    const hex = swatch || hexField.text
    if (!/^#[0-9a-fA-F]{6}$/.test(hex)) return
    const value = rgb ? "rgb(" + [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16)).join(", ") + ")" : hex
    Quickshell.execDetached(["wl-copy", value])
    notify(strings.t("Copied %1").arg(value))
  }
  function lockColor(value) {
    const next = Object.assign({}, locks)
    if (value) next[role] = value
    else delete next[role]
    set("locks", next)
  }
  function options(keys) {
    return keys.map(key => ({value: key, label: strings.t(key)}))
  }
  function hours() {
    return Array.from({length: 24}, (_, i) => ({value: String(i), label: ("0" + i).slice(-2) + ":00"}))
  }
  function localImage(path) {
    return typeof path === "string" && path.startsWith("/") ? "file://" + path.split("/").map(encodeURIComponent).join("/") : ""
  }

  component Label: Text {
    textFormat: Text.PlainText
    color: panel.fg
    font.family: Style.font.family
    font.pixelSize: Style.font.body
    elide: Text.ElideRight
  }
  component Caption: Label {
    width: parent.width
    font.pixelSize: Style.font.caption
    color: panel.dim
    wrapMode: Text.Wrap
    elide: Text.ElideNone
  }
  component Heading: Label {
    font.bold: true
    topPadding: Style.space(4)
    color: panel.accent
  }
  component Action: Button {
    foreground: panel.fg
    bordered: true
    fontSize: Style.font.body
    horizontalPadding: Style.space(7)
    opacity: enabled ? 1 : 0.48
  }
  component SwitchRow: Toggle {
    required property string field
    width: parent.width
    height: Style.space(33)
    titleSize: Style.font.body
    foreground: panel.fg
    checked: !!panel.prefs[field]
    onClicked: panel.set(field, !checked)
  }
  component Tuning: Row {
    id: tune
    required property string field
    width: parent.width
    spacing: panel.gap
    Label { anchors.verticalCenter: parent.verticalCenter; width: Style.space(110); text: strings.t(tune.field) }
    PanelSlider {
      id: slider
      width: parent.width - Style.space(150) - 2 * panel.gap
      bar: panel.widget ? panel.widget.bar : null
      fillColor: panel.accent
      knobColor: panel.fg
      minimum: 0
      maximum: 100
      integer: true
      step: 1
      value: panel.prefs[tune.field] ?? 50
      onReleased: v => panel.set(tune.field, Math.round(v))
      onRightClicked: panel.set(tune.field, 50)
    }
    Label {
      width: Style.space(40)
      anchors.verticalCenter: parent.verticalCenter
      horizontalAlignment: Text.AlignRight
      text: Commons.I18n.formatNumber(Math.round(slider.liveValue))
    }
  }
  component Strip: Row {
    id: strip
    required property var palette
    width: parent.width
    spacing: Style.space(3)
    Repeater {
      model: strip.palette
      Rectangle {
        required property string modelData
        width: (strip.width - strip.spacing * (strip.palette.length - 1)) / strip.palette.length
        height: Style.space(37)
        radius: Math.min(Style.cornerRadius, Style.space(5))
        color: modelData
        border.width: hover.containsMouse || panel.prefs.accent === modelData ? 2 : 1
        border.color: hover.containsMouse || panel.prefs.accent === modelData ? panel.fg : Qt.alpha(panel.fg, 0.17)
        MouseArea {
          id: hover
          hoverEnabled: true
          anchors.fill: parent
          cursorShape: Qt.PointingHandCursor
          acceptedButtons: Qt.LeftButton | Qt.RightButton
          onClicked: mouse => {
            if (mouse.button === Qt.RightButton) panel.copyColor(!!(mouse.modifiers & Qt.ShiftModifier), parent.modelData)
            else panel.set("accent", parent.modelData)
          }
        }
      }
    }
  }

  Row {
    id: header
    width: parent.width
    spacing: panel.gap
    Label {
      width: parent.width - toggle.width - statusText.width - panel.gap * 2
      text: "Omachroma"
      font.pixelSize: Style.font.title
      font.bold: true
    }
    Label {
      id: statusText
      anchors.verticalCenter: parent.verticalCenter
      color: panel.dim
      text: panel.busy ? strings.t("Working…") : !panel.prefs.enabled ? strings.t("Off") :
            panel.prefs.sync !== "static" && panel.widget && panel.widget.engine && panel.widget.engine.suspended ?
            strings.t("Paused") : strings.t("On")
    }
    ToggleSwitch {
      id: toggle
      anchors.verticalCenter: parent.verticalCenter
      checked: !!panel.prefs.enabled
      onToggled: panel.set("enabled", !checked)
    }
  }
  Row {
    id: navigation
    anchors.top: header.bottom
    anchors.topMargin: panel.gap
    width: parent.width
    spacing: Style.space(3)
    Repeater {
      model: panel.tabs
      Action {
        required property int index
        required property string modelData
        width: (navigation.width - navigation.spacing * 3) / 4
        bordered: false
        text: modelData
        selected: index === panel.tab
        onClicked: panel.tab = index
      }
    }
  }
  Flickable {
    id: scroll
    anchors.top: navigation.bottom
    anchors.bottom: footer.top
    anchors.topMargin: panel.gap
    anchors.bottomMargin: panel.gap
    width: parent.width
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    contentWidth: width
    contentHeight: pages.implicitHeight
    Controls.ScrollBar.vertical: Controls.ScrollBar { width: Style.space(5) }
    Column {
      id: pages
      width: scroll.width - Style.space(7)
      Column {
        width: parent.width
        visible: panel.tab === 0
        spacing: panel.gap
        Rectangle {
          width: parent.width
          height: Style.space(122)
          color: panel.colors.background || Commons.Color.background
          Image {
            id: preview
            anchors.fill: parent
            asynchronous: true
            fillMode: Image.PreserveAspectCrop
            sourceSize.width: 840
            source: panel.localImage(panel.reply.preview)
          }
          Label {
            anchors.centerIn: parent
            visible: preview.status !== Image.Ready
            color: panel.colors.foreground || panel.fg
            text: panel.reply.video ? strings.t("Wallpaper preview unavailable") : strings.t("Choose a clip in Motion Wallpaper")
          }
          Rectangle {
            anchors.bottom: parent.bottom
            width: parent.width
            height: clipTitle.implicitHeight + panel.gap
            visible: !!panel.reply.video
            color: Qt.alpha("black", 0.72)
            Label {
              id: clipTitle
              anchors.centerIn: parent
              width: parent.width - 2 * panel.gap
              text: String(panel.reply.video || "").split("/").pop()
              color: "white"
              font.pixelSize: Style.font.caption
            }
          }
        }
        Row {
          width: parent.width
          spacing: panel.gap
          Label {
            id: appearanceLabel
            anchors.verticalCenter: parent.verticalCenter
            text: strings.t("Appearance")
          }
          Repeater {
            model: ["auto", "dark", "white"]
            Action {
              required property string modelData
              width: (parent.width - appearanceLabel.width - 3 * panel.gap) / 3
              text: strings.t(modelData)
              selected: (panel.prefs.appearance || "auto") === modelData
              enabled: !panel.prefs.locked
              onClicked: panel.set("appearance", modelData)
            }
          }
        }
        Caption {
          visible: !!panel.prefs.locked || (!!panel.prefs.schedule && panel.prefs.appearance !== "auto")
          text: panel.prefs.locked ? strings.t("Unlock the palette to change appearance.") :
                strings.t("Choose Auto to resume the day and night schedule.")
        }
        Strip { palette: panel.swatches }
        Row {
          width: parent.width
          spacing: panel.gap
          visible: !!panel.colors.accent
          Rectangle {
            width: Style.space(32)
            height: Style.space(16)
            anchors.verticalCenter: parent.verticalCenter
            color: panel.colors.accent || panel.accent
            border.color: panel.dim
          }
          Label { text: strings.t("Theme accent") + "  " + String(panel.colors.accent || "").toUpperCase() }
          Label {
            visible: panel.swatches.length > 0 && panel.swatches.every(s => s.slice(1,3) === s.slice(3,5) && s.slice(3,5) === s.slice(5,7))
            color: panel.dim
            text: strings.t("Grayscale clip")
          }
        }
        Row {
          width: parent.width
          spacing: panel.gap
          Action {
            text: strings.t("Auto accent")
            selected: panel.prefs.accent === "auto"
            onClicked: panel.set("accent", "auto")
          }
          Caption {
            width: parent.width - parent.children[0].width - panel.gap
            anchors.verticalCenter: parent.verticalCenter
            text: strings.t("Click for accent. Right-click copies HEX, Shift + right-click copies RGB.")
          }
        }
        Row {
          width: parent.width
          spacing: panel.gap
          Dropdown {
            id: styleMenu
            width: (parent.width - panel.gap) / 2
            label: strings.t("Style")
            options: panel.options(["adaptive", "amoled", "dark", "light", "vibrant", "pastel", "monochrome", "accent", "cinematic"])
            value: panel.prefs.style || "adaptive"
            onChanged: v => panel.set("style", v)
          }
          Dropdown {
            id: syncMenu
            width: styleMenu.width
            label: strings.t("Synchronization")
            options: panel.options(["static", "scene", "live"])
            value: panel.prefs.sync || "static"
            onChanged: v => panel.set("sync", v)
          }
        }
        Caption {
          text: panel.prefs.sync === "live" ? strings.t("Blend shell and border accents as the clip plays.") :
                panel.prefs.sync === "scene" ? strings.t("Change shell and border accents at scene boundaries.") :
                strings.t("Use one palette for each clip.")
        }
        SwitchRow { field: "auto"; label: strings.t("Apply automatically") }
        SwitchRow { field: "locked"; label: strings.t("Lock current palette") }
        Row {
          width: parent.width
          spacing: panel.gap
          Action {
            width: (parent.width - panel.gap) / 2
            text: strings.t("Regenerate")
            onClicked: panel.run("regenerate")
          }
          Action {
            width: (parent.width - panel.gap) / 2
            text: panel.reply.profile ? strings.t("Update profile") : strings.t("Save clip profile")
            enabled: !!panel.reply.video
            onClicked: panel.run("profile")
          }
        }
        Action {
          visible: !!panel.reply.profile
          text: strings.t("Forget clip profile")
          width: parent.width
          onClicked: panel.run("unprofile")
        }
      }
      Column {
        width: parent.width
        spacing: panel.gap
        visible: panel.tab === 1
        Rectangle {
          width: parent.width
          height: Style.space(64)
          color: panel.colors.background || Commons.Color.background
          border.color: panel.colors.accent || panel.accent
          radius: Style.cornerRadius
          Column {
            anchors.centerIn: parent
            Label { text: strings.t("Palette preview"); font.bold: true; color: panel.colors.accent || panel.accent }
            Label { text: strings.t("Sample text"); color: panel.colors.foreground || panel.fg }
          }
        }
        Tuning { field: "saturation" }
        Tuning { field: "brightness" }
        Tuning { field: "contrast" }
        Tuning { field: "temperature" }
        Caption { text: strings.t("Right-click a slider to reset it.") }
        Heading { text: strings.t("Color overrides") }
        Caption {
          text: panel.prefs.locked ? strings.t("Unlock the palette on the Theme tab to apply edits.") :
                 strings.t("Edit a HEX value and lock it to keep that color across wallpapers.")
        }
        Row {
          width: parent.width
          spacing: panel.gap
          Dropdown {
            id: roleMenu
            width: parent.width - hexField.width - sample.width - panel.gap * 2
            options: Object.keys(panel.colors).filter(k => /^#[0-9a-fA-F]{6}$/.test(panel.colors[k])).map(k =>
              ({value: k, label: (panel.locks[k] ? "● " : "") + k.replace(/_/g, " ")}))
            value: panel.role
            onChanged: v => { panel.role = v; hexField.focus = false }
          }
          Rectangle {
            id: sample
            width: height
            height: roleMenu.height
            radius: Style.cornerRadius
            border.color: panel.dim
            color: hexField.acceptableInput ? hexField.text : "transparent"
          }
          TextField {
            id: hexField
            width: Style.space(110)
            height: roleMenu.height
            maximumLength: 7
            validator: RegularExpressionValidator { regularExpression: /^#[0-9A-Fa-f]{6}$/ }
            Binding on text {
              value: panel.locks[panel.role] || panel.colors[panel.role] || ""
              when: !hexField.activeFocus
              restoreMode: Binding.RestoreNone
            }
            onAccepted: { panel.lockColor(text); focus = false }
            Keys.onEscapePressed: focus = false
          }
        }
        Row {
          width: parent.width
          spacing: panel.gap
          Action { width: (parent.width - 2 * panel.gap) / 3; enabled: hexField.acceptableInput; text: strings.t("Copy HEX"); onClicked: panel.copyColor(false) }
          Action { width: (parent.width - 2 * panel.gap) / 3; enabled: hexField.acceptableInput; text: strings.t("Copy RGB"); onClicked: panel.copyColor(true) }
          Action {
            width: (parent.width - 2 * panel.gap) / 3
            enabled: hexField.acceptableInput
            text: panel.locks[panel.role] === hexField.text ? strings.t("Unlock") : strings.t("Set & lock")
            onClicked: { panel.lockColor(panel.locks[panel.role] === hexField.text ? null : hexField.text); hexField.focus = false }
          }
        }
        Action {
          width: parent.width
          text: strings.t("Clear all color overrides")
          enabled: Object.keys(panel.locks).length > 0
          onClicked: panel.set("locks", {})
        }
      }
      Column {
        width: parent.width
        spacing: Style.space(5)
        visible: panel.tab === 2
        Dropdown {
          id: monitorMenu
          width: parent.width
          label: strings.t("Wallpaper source")
          options: panel.options(["primary", "blend"]).concat((panel.reply.monitors || []).slice(0, 32).map(m => ({value:m, label:String(m).replace(/[<>]/g, "")})))
          value: panel.prefs.monitor || "primary"
          onChanged: v => panel.set("monitor", v)
        }
        SwitchRow { field: "perMonitor"; label: strings.t("Follow the focused monitor’s accent") }
        SwitchRow { field: "smooth"; label: strings.t("Smooth transitions") }
        SwitchRow { field: "fullscreen"; label: strings.t("Pause dynamic sync in fullscreen") }
        SwitchRow { field: "battery"; label: strings.t("Pause dynamic sync in power saver") }
        SwitchRow { field: "schedule"; label: strings.t("Day and night schedule") }
        Row {
          width: parent.width
          spacing: panel.gap
          visible: !!panel.prefs.schedule
          Dropdown {
            id: dayMenu
            width: (parent.width - panel.gap) / 2
            label: strings.t("Day starts")
            options: panel.hours()
            value: String(panel.prefs.dayHour ?? 7)
            onChanged: v => panel.set("dayHour", Number(v))
          }
          Dropdown {
            id: nightMenu
            width: dayMenu.width
            label: strings.t("Night starts")
            options: panel.hours()
            value: String(panel.prefs.nightHour ?? 19)
            onChanged: v => panel.set("nightHour", Number(v))
          }
        }
        Heading { text: strings.t("Apply colors to") }
        Grid {
          width: parent.width
          columns: 3
          spacing: Style.space(4)
          Repeater {
            model: panel.components
            Action {
              required property var modelData
              width: (parent.width - 2 * parent.spacing) / 3
              selected: !panel.excluded.includes(modelData[0])
              text: (selected ? "✓ " : "") + modelData[1]
              onClicked: panel.set("excluded", selected ? panel.excluded.concat([modelData[0]]) : panel.excluded.filter(x => x !== modelData[0]))
            }
          }
        }
      }
      Column {
        width: parent.width
        visible: panel.tab === 3
        spacing: panel.gap
        TextField {
          id: nameField
          width: parent.width
          placeholderText: strings.t("Palette or theme name")
          maximumLength: 56
          Keys.onEscapePressed: focus = false
          onAccepted: if (text.trim()) panel.run("favorite", text.trim())
        }
        Row {
          width: parent.width
          spacing: panel.gap
          enabled: nameField.text.trim() !== ""
          Action { width: (parent.width - panel.gap * 2) / 3; text: strings.t("Favorite"); onClicked: panel.run("favorite", nameField.text.trim()) }
          Action { width: (parent.width - panel.gap * 2) / 3; text: strings.t("Save theme"); onClicked: panel.run("export", nameField.text.trim()) }
          Action { width: (parent.width - panel.gap * 2) / 3; text: strings.t("Save JSON"); onClicked: panel.run("share", nameField.text.trim()) }
        }
        Row {
          width: parent.width
          spacing: panel.gap
          TextField {
            id: pathField
            width: parent.width - importButton.width - panel.gap
            placeholderText: strings.t("Absolute path to palette JSON")
            maximumLength: 4096
            Keys.onEscapePressed: focus = false
            onAccepted: if (text.startsWith("/")) panel.run("import", text)
          }
          Action { id: importButton; text: strings.t("Import"); enabled: pathField.text.startsWith("/"); onClicked: panel.run("import", pathField.text) }
        }
        Repeater {
          model: ["favorites", "history"]
          Column {
            id: list
            required property string modelData
            readonly property var entries: (panel.reply[modelData] || []).slice(0, 200)
            readonly property int page: Math.min(Math.max(0, Math.ceil(entries.length / 8) - 1),
                                                  modelData === "favorites" ? panel.favoritesPage : panel.historyPage)
            function turn(step) {
              if (modelData === "favorites") panel.favoritesPage = page + step
              else panel.historyPage = page + step
            }
            width: parent.width
            spacing: Style.space(4)
            Heading { text: list.modelData === "history" ? strings.t("Recent palettes") : strings.t("Favorites") }
            Caption { visible: !list.entries.length; text: strings.t("No palettes yet.") }
            Row {
              visible: list.entries.length > 8
              spacing: panel.gap
              Action { text: strings.t("Previous"); enabled: list.page > 0; onClicked: list.turn(-1) }
              Label { anchors.verticalCenter: parent.verticalCenter; text: strings.t("Page %1").arg(Commons.I18n.formatNumber(list.page + 1)) }
              Action { text: strings.t("Next"); enabled: list.page * 8 + 8 < list.entries.length; onClicked: list.turn(1) }
            }
            Repeater {
              model: list.entries.slice(list.page * 8, list.page * 8 + 8)
              Row {
                id: entry
                required property var modelData
                property bool confirming: false
                width: parent.width
                spacing: panel.gap
                Timer { id: cancel; interval: 3000; onTriggered: entry.confirming = false }
                Column {
                  anchors.verticalCenter: parent.verticalCenter
                  width: parent.width - loadButton.width - deleteButton.width - panel.gap * 2
                  spacing: Style.space(4)
                  Label { width: parent.width; text: String(entry.modelData.name || entry.modelData.id).slice(0, 120) }
                  Row {
                    id: historyStrip
                    width: parent.width
                    Repeater {
                      model: ["background", "accent", "red", "green", "blue", "foreground"]
                      Rectangle {
                        required property string modelData
                        width: historyStrip.width / 6
                        height: Style.space(6)
                        color: (entry.modelData.colors || {})[modelData] || panel.dim
                      }
                    }
                  }
                }
                Action { id: loadButton; text: strings.t("Load"); onClicked: panel.run("load", String(entry.modelData.id)) }
                Action {
                  id: deleteButton
                  text: entry.confirming ? strings.t("Confirm") : strings.t("Delete")
                  onClicked: {
                    if (entry.confirming) panel.run("delete", String(entry.modelData.id))
                    else { entry.confirming = true; cancel.restart() }
                  }
                }
              }
            }
          }
        }
      }
    }
  }
  Column {
    id: footer
    width: parent.width
    anchors.bottom: parent.bottom
    spacing: panel.gap
    Caption {
      visible: text.length > 0
      text: panel.error || panel.notice
      maximumLineCount: 3
      elide: Text.ElideRight
      color: panel.error ? panel.fg : panel.dim
    }
    Row {
      width: parent.width
      spacing: panel.gap
      Action { width: (parent.width - panel.gap) / 2; text: strings.t("Restore original"); onClicked: panel.run("restore") }
      Action { width: (parent.width - panel.gap) / 2; selected: true; text: strings.t("Apply now"); onClicked: panel.run("apply") }
    }
  }
}
